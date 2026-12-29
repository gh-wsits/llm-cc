#!/usr/bin/env python3
"""Multi-row live log tabs and incremental byte-offset log reader for llm-cc."""

import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import threading
import urllib.parse
import urllib.request
import webbrowser

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango

import sys
if "llm_config" in sys.modules:
    llm_config = sys.modules["llm_config"]
else:
    _cfg_candidates = [
        Path(__file__).resolve().parent / "llm-config",
        Path(__file__).resolve().parent.parent / "bin/llm-config",
        Path.home() / ".local/bin/llm-config",
        Path("/usr/local/bin/llm-config"),
        Path("/usr/bin/llm-config"),
    ]
    _which_cfg = shutil.which("llm-config")
    if _which_cfg:
        _cfg_candidates.insert(0, Path(_which_cfg))
    _CFG_MOD_PATH = next((p for p in _cfg_candidates if p.exists()), _cfg_candidates[0])
    _loader = importlib.machinery.SourceFileLoader("llm_config", str(_CFG_MOD_PATH))
    _spec = importlib.util.spec_from_file_location("llm_config", str(_CFG_MOD_PATH), loader=_loader)
    llm_config = importlib.util.module_from_spec(_spec)
    sys.modules["llm_config"] = llm_config
    _spec.loader.exec_module(llm_config)

llm_downloader = llm_config.load_share_module("llm_downloader", "llm-downloader.py")
llm_installer = llm_config.load_share_module("llm_installer", "llm-installer.py")
llm_uninstaller = llm_config.load_share_module("llm_uninstaller", "llm-uninstaller.py")
llm_options = llm_config.load_share_module("llm_options", "llm-options.py")

expand_cmd = llm_config.expand
is_port_in_use = llm_config.is_port_in_use
is_pid_running = llm_config.is_pid_running

_telemetry_mod = llm_config.load_share_module("llm_telemetry", "llm-telemetry.py")
format_bytes = _telemetry_mod.format_bytes
read_memory_stats = _telemetry_mod.read_memory_stats

class LogsMixin:
    def _ensure_log_container(self):
        if hasattr(self, "log_stack") and hasattr(self, "log_tabs_layout"):
            return
        notebook = self.builder.get_object("log_notebook")
        parent = notebook.get_parent()
        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.log_tabs_layout = Gtk.Layout()
        self.log_tabs_layout.set_hexpand(True)
        self.log_tabs_layout.set_halign(Gtk.Align.FILL)
        self.log_tabs_layout.set_size_request(120, 28)
        self._last_tab_bar_width = 0
        self.log_tabs_layout.connect("size-allocate", self._on_log_tabs_allocate)

        css = Gtk.CssProvider()
        css.load_from_data(b"""
            button.log-tab-btn { padding: 2px 8px; margin: 0; min-height: 22px; min-width: 0; border-radius: 4px; font-size: 0.92em; }
        """)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        frame = Gtk.Frame()
        frame.set_shadow_type(Gtk.ShadowType.IN)
        self.log_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, vexpand=True, hexpand=True)
        frame.add(self.log_stack)

        wrap.pack_start(self.log_tabs_layout, False, False, 0)
        wrap.pack_start(frame, True, True, 0)
        wrap.show_all()

        if isinstance(parent, Gtk.Box):
            expand, fill, pad, pack_type = parent.query_child_packing(notebook)
            pos = parent.get_children().index(notebook)
            parent.remove(notebook)
            parent.pack_start(wrap, expand, fill, pad)
            parent.reorder_child(wrap, pos)
        else:
            parent.remove(notebook)
            parent.add(wrap)
        self._tab_radio_group = None
        self._active_log_key = None
        self._tab_buttons = []

    def _on_log_tabs_allocate(self, widget, alloc):
        if alloc.width > 20 and alloc.width != getattr(self, "_last_tab_bar_width", 0):
            self._last_tab_bar_width = alloc.width
            self._reflow_log_tabs(alloc.width)

    def _reflow_log_tabs(self, avail_w: int = 0):
        if not hasattr(self, "log_tabs_layout"):
            return False
        if avail_w <= 20:
            avail_w = max(200, self.log_tabs_layout.get_allocated_width())
        x, y, row_h = 0, 0, 24
        for btn in getattr(self, "_tab_buttons", []):
            if not btn.get_visible():
                continue
            bw = btn.get_preferred_width()[1]
            bh = max(22, btn.get_preferred_height()[1])
            row_h = max(row_h, bh)
            if x > 0 and x + bw > avail_w:
                x = 0
                y += row_h + 2
            self.log_tabs_layout.move(btn, x, y)
            x += bw + 2
        total_h = y + row_h
        self.log_tabs_layout.set_size(max(120, avail_w), total_h)
        if self.log_tabs_layout.get_size_request()[1] != total_h:
            self.log_tabs_layout.set_size_request(120, total_h)
        return False

    def _on_log_tab_toggled(self, btn: Gtk.RadioButton, key: str):
        if btn.get_active():
            self._active_log_key = key
            self.log_stack.set_visible_child_name(key)

    def _add_log_tab(self, key: str, title: str, log_path: Path):
        if key in self.log_views:
            return
        self._ensure_log_container()
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        tv = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, name="log_view")
        sw.add(tv)
        sw.show_all()
        self.log_stack.add_named(sw, key)

        btn = Gtk.RadioButton.new_with_label_from_widget(self._tab_radio_group, title)
        if self._tab_radio_group is None:
            self._tab_radio_group = btn
        btn.set_mode(False)
        btn.get_style_context().add_class("log-tab-btn")
        btn.set_tooltip_text(f"Show {title} log")
        btn.connect("toggled", self._on_log_tab_toggled, key)
        btn.show()
        self.log_tabs_layout.put(btn, 0, 0)
        self._tab_buttons.append(btn)
        self._reflow_log_tabs()

        self.log_views[key] = {
            "path": log_path,
            "offset": 0,
            "scrolled": sw,
            "textview": tv,
            "buffer": tv.get_buffer(),
            "tab_btn": btn,
        }
        if self._active_log_key is None:
            btn.set_active(True)
            self._active_log_key = key
            self.log_stack.set_visible_child_name(key)

    def _setup_log_tabs(self):
        self._ensure_log_container()
        tabs = [("llama", "llama-server", self.state_dir / "llama.log")]
        for key in ("tts", "whisper", "searxng", "webui"):
            scfg = llm_config.get_service_cfg(self.cfg, key)
            tabs.append((key, scfg.get("label", key.capitalize()), self.service_defs[key]["log"]))
        for k, svc in self.service_defs.items():
            if svc.get("custom"):
                tabs.append((k, svc["label"].get_text(), svc["log"]))
        for key, title, log_path in tabs:
            self._add_log_tab(key, title, log_path)
        self._log_tabs_ready = True

    def _persist_general_bool(self, key: str, value: bool):
        self.cfg.setdefault("general", {})[key] = value
        llm_config.update_general_keys({key: value})

    def _set_logs_collapsed(self, collapsed: bool, persist: bool = True):
        left_blk = self.builder.get_object("left_block")
        right_blk = self.builder.get_object("right_block")
        btn_tog = self.btn_toggle_logs
        paned = self.builder.get_object("main_hpaned")
        if right_blk is None or btn_tog is None:
            return
        self._suppress_geom_save = True
        was_collapsed = getattr(self, "_logs_collapsed", False)
        self._logs_collapsed = collapsed
        btn_tog.set_label("Show Logs ▸" if collapsed else "◂ Hide Logs")
        cur_w, cur_h = self.window.get_size()
        if collapsed:
            if not was_collapsed and cur_w > 1100:
                self._saved_full_width = cur_w
            alloc_w = left_blk.get_allocated_width() if left_blk is not None else 0
            if not was_collapsed and alloc_w > 400:
                self._saved_paned_pos = alloc_w + 10
            elif not was_collapsed and paned is not None and paned.get_position() > 400:
                self._saved_paned_pos = paned.get_position()
            saved_pos = getattr(self, "_saved_paned_pos", int(self.cfg.get("general", {}).get("paned_position", 820)))
            left_w = max(400, saved_pos - 10)
            if left_blk is not None:
                left_blk.set_margin_end(0)
                left_blk.set_size_request(left_w, -1)
            if paned is not None:
                paned.set_size_request(left_w, -1)
            right_blk.set_visible(False)
            self.lbl_models_path.set_visible(False)
            target_w = left_w + 24
            self.window.set_size_request(440, 720)
            self.window.set_default_size(target_w, cur_h)
            self.window.resize(target_w, cur_h)
        else:
            self.window.set_size_request(1100, 720)
            if left_blk is not None:
                left_blk.set_size_request(-1, -1)
                left_blk.set_margin_end(10)
            if paned is not None:
                paned.set_size_request(-1, -1)
            right_blk.set_visible(True)
            self.lbl_models_path.set_visible(True)
            full_w = getattr(self, "_saved_full_width", int(self.cfg.get("general", {}).get("window_width", 1760)))
            saved_pos = getattr(self, "_saved_paned_pos", int(self.cfg.get("general", {}).get("paned_position", 820)))
            target_full = max(full_w, saved_pos + 380)
            self.window.set_default_size(target_full, cur_h)
            self.window.resize(target_full, cur_h)
            if paned is not None:
                paned.set_position(saved_pos)
        def _release_suppress():
            self._suppress_geom_save = False
            return False
        GLib.timeout_add(150, _release_suppress)
        if persist:
            self._persist_general_bool("logs_collapsed", collapsed)

    def _on_toggle_logs(self, *_):
        self._set_logs_collapsed(not getattr(self, "_logs_collapsed", False))

    def _focus_log_tab(self, key: str):
        if getattr(self, "_logs_collapsed", False):
            self._set_logs_collapsed(False)
        info = self.log_views.get(key)
        if info is not None:
            self._active_log_key = key
            if "tab_btn" in info:
                info["tab_btn"].set_active(True)
            if hasattr(self, "log_stack"):
                self.log_stack.set_visible_child_name(key)

    def _on_jump_bottom(self, *_):
        key = getattr(self, "_active_log_key", None) or (self.log_stack.get_visible_child_name() if hasattr(self, "log_stack") else None)
        info = self.log_views.get(key) if key else None
        if info is not None:
            info["textview"].scroll_to_iter(info["buffer"].get_end_iter(), 0.0, False, 0.0, 1.0)

    def _on_clear_log(self, *_):
        key = getattr(self, "_active_log_key", None) or (self.log_stack.get_visible_child_name() if hasattr(self, "log_stack") else None)
        info = self.log_views.get(key) if key else None
        if info is not None:
            info["path"].write_text("", encoding="utf-8")
            info["offset"] = 0
            info["buffer"].set_text("")
            self.set_status(f"Cleared {info['path'].name}.")

    def _update_logs_incremental(self):
        autoscroll = self.builder.get_object("chk_autoscroll").get_active()
        for info in self.log_views.values():
            path: Path = info["path"]
            if not path.exists():
                continue
            size = path.stat().st_size
            if size < info["offset"]:
                info["offset"] = 0
                info["buffer"].set_text("")
            if size == info["offset"]:
                continue

            vadj = info["scrolled"].get_vadjustment()
            was_at_bottom = (vadj.get_value() + vadj.get_page_size()) >= (vadj.get_upper() - 24)

            with open(path, "rb") as f:
                f.seek(info["offset"])
                chunk = f.read().decode("utf-8", errors="replace")
                info["offset"] = f.tell()

            buf: Gtk.TextBuffer = info["buffer"]
            buf.insert(buf.get_end_iter(), chunk)

            if autoscroll and was_at_bottom:
                GLib.idle_add(
                    lambda tv=info["textview"], b=buf: tv.scroll_to_iter(b.get_end_iter(), 0.0, False, 0.0, 1.0) and False
                )

