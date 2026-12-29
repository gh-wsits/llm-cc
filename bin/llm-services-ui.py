#!/usr/bin/env python3
"""Companion services grid, custom service presets, WebUI wiring, and status polling for llm-cc."""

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

class ServicesUIMixin:
    def _on_install_service(self, _btn, service_key: str):
        def _after_install(installed_key: str, auto_start: bool = False):
            self.cfg = llm_config.load_config()
            self.llama_cfg = self.cfg.get("llama", {})
            self.services_cfg = self.cfg.get("services", {})
            self._apply_service_states()
            self._update_browser_button()
            self._update_custom_launch_buttons()
            if installed_key in ("tts", "whisper", "searxng") and "webui" in self.service_defs:
                w_svc = self.service_defs["webui"]
                if is_pid_running(w_svc["pid"]) is not None:
                    self._stop_process(w_svc["pid"])
                    if self._spawn_process(w_svc["cmd"], w_svc["pid"], w_svc["log"], extra_env=self._build_webui_env()):
                        self.set_status(f"Installed {installed_key} and restarted Open WebUI to wire integration.")
            if auto_start and installed_key in self.service_defs:
                svc = self.service_defs[installed_key]
                if svc["switch"].get_sensitive() and not svc["switch"].get_active():
                    svc["switch"].set_active(True)

        llm_installer.open_installer_dialog(self.window, service_key, on_installed=_after_install)

    def _on_uninstall_service(self, _btn, service_key: str):
        def _after_uninstall(_key: str):
            self.cfg = llm_config.load_config()
            self.llama_cfg = self.cfg.get("llama", {})
            self.services_cfg = self.cfg.get("services", {})
            self._apply_service_states()

        llm_uninstaller.open_uninstaller_dialog(self.window, service_key, on_uninstalled=_after_uninstall)

    def _is_service_installed(self, key: str) -> bool:
        return llm_config.is_service_installed(self.cfg, key)

    def _apply_service_states(self):
        for key, svc in self.service_defs.items():
            scfg = llm_config.get_service_cfg(self.cfg, key)
            enabled = bool(scfg.get("enabled", True))
            svc["box"].set_visible(True)
            installed = self._is_service_installed(key)
            stk = self.builder.get_object(f"stk_{key}")
            if stk is not None:
                stk.show_all()
                stk.set_visible_child_name("switch" if installed else "install")
            svc["box"].set_sensitive(enabled)
            svc["switch"].set_sensitive(enabled and installed)
            if "label" in scfg:
                (svc["label"].set_label(str(scfg["label"])) if hasattr(svc["label"], "set_label") else svc["label"].set_text(str(scfg["label"])))
            if "port" in scfg:
                svc["port"] = int(scfg["port"] or 0)
            if svc.get("custom") and "command" in scfg:
                svc["cmd"] = shlex.split(expand_cmd(str(scfg["command"])))
            disp_name = svc["label"].get_label() if hasattr(svc["label"], "get_label") else svc["label"].get_text()
            svc_descs = {
                "webui": f"Open WebUI – Browser chat interface for local LLMs (Port {svc['port']})",
                "whisper": f"Whisper Speech-to-Text – Local audio transcription server (Port {svc['port']})",
                "tts": f"Piper Text-to-Speech – Local voice synthesis server (Port {svc['port']})",
                "searxng": f"SearXNG Search – Local privacy-respecting metasearch engine (Port {svc['port']})",
            }
            if enabled:
                svc["box"].set_tooltip_text(None)
                svc["label"].set_tooltip_text(svc_descs.get(key, f"{disp_name} (Port {svc['port']})"))
            else:
                tip = "Service disabled — enable under Settings > Options > Companion Services"
                svc["box"].set_tooltip_text(tip)
                svc["label"].set_tooltip_text(tip)
                self._syncing_switches = True
                svc["switch"].set_active(False)
                self._syncing_switches = False
            is_on = svc["switch"].get_active()
            svc["switch"].set_tooltip_text(f"{'Deactivate' if is_on else 'Activate'} {disp_name}")
            btn_inst = self.builder.get_object(f"btn_install_{key}")
            if btn_inst is not None:
                btn_inst.set_tooltip_text(f"Install {disp_name}")
            btn_un = getattr(self, "_uninst_btns", {}).get(key)
            if btn_un is not None:
                btn_un.set_tooltip_text(f"Uninstall {disp_name}")

    def _setup_services(self):
        self.service_defs = {
            "webui": {
                "box": self.builder.get_object("box_svc_webui"),
                "label": self.builder.get_object("lbl_svc_webui"),
                "switch": self.builder.get_object("sw_webui"),
                "pid": self.state_dir / "webui.pid",
                "log": self.state_dir / "webui.log",
                "cmd": shlex.split(llm_config.get_service_cfg(self.cfg, "webui").get("command", "open-webui serve --port 3000")),

                "port": int(llm_config.get_service_cfg(self.cfg, "webui").get("port", 3000)),
            },
            "whisper": {
                "box": self.builder.get_object("box_svc_whisper"),
                "label": self.builder.get_object("lbl_svc_whisper"),
                "switch": self.builder.get_object("sw_whisper"),
                "pid": self.state_dir / "whisper.pid",
                "log": self.state_dir / "whisper.log",
                "cmd": ["whisper-run"],
                "port": int(llm_config.get_service_cfg(self.cfg, "whisper").get("port", 8081)),
            },
            "tts": {
                "box": self.builder.get_object("box_svc_tts"),
                "label": self.builder.get_object("lbl_svc_tts"),
                "switch": self.builder.get_object("sw_tts"),
                "pid": self.state_dir / "tts.pid",
                "log": self.state_dir / "tts.log",
                "cmd": ["tts-run"],
                "port": int(llm_config.get_service_cfg(self.cfg, "tts").get("port", 8082)),
            },
            "searxng": {
                "box": self.builder.get_object("box_svc_searxng"),
                "label": self.builder.get_object("lbl_svc_searxng"),
                "switch": self.builder.get_object("sw_searxng"),
                "pid": self.state_dir / "searxng.pid",
                "log": self.state_dir / "searxng.log",
                "cmd": ["websearch-run"],
                "port": int(llm_config.get_service_cfg(self.cfg, "searxng").get("port", 8888)),
            },
        }
        for key, svc in self.service_defs.items():
            dot = Gtk.Image.new_from_icon_name("media-playback-stop-symbolic", Gtk.IconSize.MENU)
            dot.set_valign(Gtk.Align.CENTER)
            dot.get_style_context().add_class("svc-status-off")
            svc["box"].pack_start(dot, False, False, 0)
            svc["box"].reorder_child(dot, 0)
            dot.show()
            svc["dot"] = dot
            svc["switch"].connect("notify::active", self._on_service_switch, key)
        self._sg_left = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self._sg_right = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self._sync_custom_services()
        self._apply_service_states()
        sg_left = self._sg_left
        sg_left.add_widget(self.builder.get_object("lbl_svc_tts"))
        sg_left.add_widget(self.builder.get_object("lbl_svc_searxng"))
        sg_right = self._sg_right
        sg_right.add_widget(self.builder.get_object("lbl_svc_whisper"))
        sg_right.add_widget(self.builder.get_object("lbl_svc_webui"))

    def _sync_custom_services(self):
        grid = self.builder.get_object("services_grid")
        if grid is None:
            return
        all_customs = llm_config.get_custom_services(self.cfg)
        customs = {k: ci for k, ci in all_customs.items() if ci.get("enabled", True)}
        for k, svc in list(self.service_defs.items()):
            if svc.get("custom") and k not in customs:
                svc["box"].set_visible(False)
                svc["box"].set_sensitive(False)
                if svc["box"].get_parent() is grid:
                    grid.remove(svc["box"])
                if hasattr(self, "log_views") and k in self.log_views and "tab_btn" in self.log_views[k]:
                    self.log_views[k]["tab_btn"].set_visible(False)
                    self._reflow_log_tabs()
        for idx, (k, ci) in enumerate(customs.items()):
            col, row = idx % 2, 2 + (idx // 2)
            if k in self.service_defs:
                svc = self.service_defs[k]
                svc["cmd"] = shlex.split(expand_cmd(ci["command"]))
                svc["port"] = ci["port"]
                svc["url"] = ci.get("url", "")
                svc["label"].set_text(ci["label"])
                if "launch_btn" in svc:
                    svc["launch_btn"].set_visible(bool(svc["url"]))
                if svc["box"].get_parent() is grid:
                    grid.remove(svc["box"])
                grid.attach(svc["box"], col, row, 1, 1)
                svc["box"].set_visible(True)
                svc["box"].set_sensitive(True)
                if hasattr(self, "log_views") and k in self.log_views:
                    lv = self.log_views[k]
                    if "tab_btn" in lv:
                        lv["tab_btn"].set_label(ci["label"])
                    lv["tab_btn"].set_visible(True)
                    self._reflow_log_tabs()
                continue
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
            dot = Gtk.Image.new_from_icon_name("media-playback-stop-symbolic", Gtk.IconSize.MENU)
            dot.set_valign(Gtk.Align.CENTER)
            dot.get_style_context().add_class("svc-status-off")
            lbl = Gtk.Label(label=ci["label"], xalign=0.0)
            ctrl_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            ctrl_box.set_valign(Gtk.Align.CENTER)
            sw = Gtk.Switch(valign=Gtk.Align.CENTER)
            btn_launch = Gtk.Button(label="Launch")
            btn_launch.set_image(Gtk.Image.new_from_icon_name("web-browser-symbolic", Gtk.IconSize.BUTTON))
            btn_launch.set_always_show_image(True)
            btn_launch.set_valign(Gtk.Align.CENTER)
            btn_launch.connect("clicked", self._on_open_custom_url, k)
            ctrl_box.pack_start(sw, False, False, 0)
            ctrl_box.pack_start(btn_launch, False, False, 0)
            box.pack_start(dot, False, False, 0)
            box.pack_start(lbl, False, False, 0)
            box.pack_start(ctrl_box, False, False, 0)
            box.show_all()
            btn_launch.set_visible(bool(ci.get("url")))
            col, row = idx % 2, 2 + (idx // 2)
            grid.attach(box, col, row, 1, 1)
            (self._sg_left if col == 0 else self._sg_right).add_widget(lbl)
            self.service_defs[k] = {
                "box": box, "label": lbl, "switch": sw, "dot": dot, "launch_btn": btn_launch,
                "pid": self.state_dir / f"{k}.pid", "log": self.state_dir / f"{k}.log",
                "cmd": shlex.split(expand_cmd(ci["command"])), "port": ci["port"],
                "url": ci.get("url", ""), "custom": True,
            }
            sw.connect("notify::active", self._on_service_switch, k)
            if getattr(self, "_log_tabs_ready", False) and k not in self.log_views:
                self._add_log_tab(k, ci["label"], self.service_defs[k]["log"])

    def _build_webui_env(self) -> dict[str, str]:
        return llm_config.build_webui_env(self.cfg)

    def _on_service_switch(self, switch: Gtk.Switch, _pspec, key: str):
        if self._syncing_switches:
            return
        svc = self.service_defs[key]
        label = svc["label"].get_label() if hasattr(svc["label"], "get_label") else svc["label"].get_text()
        if switch.get_active():
            if svc["port"] > 0 and is_port_in_use(svc["port"]):
                self.set_status(f"Warning: Port {svc['port']} ({label}) is already in use.")
                return
            if key in self.log_views:
                self.log_views[key]["offset"] = 0
                self.log_views[key]["buffer"].set_text("")
            self._focus_log_tab(key)
            extra_env = self._build_webui_env() if key == "webui" else None
            if self._spawn_process(svc["cmd"], svc["pid"], svc["log"], extra_env=extra_env):
                self.set_status(f"Started {label} (port {svc['port']}).")
            else:
                self._syncing_switches = True
                switch.set_active(False)
                self._syncing_switches = False
        else:
            self._focus_log_tab(key)
            self._stop_process(svc["pid"])
            self.set_status(f"Stopped {label}.")

    def _get_browser_target(self) -> tuple[str, str]:
        gen = self.cfg.get("general", {})
        wcfg = llm_config.get_service_cfg(self.cfg, "webui")
        port = int(wcfg.get("port", 3000))
        default_url = "http://localhost(.)".replace("(.)", f":{port}")
        url = str(gen.get("browser_url", "")).strip() or default_url
        label = str(gen.get("browser_label", "")).strip() or str(wcfg.get("label", "Open WebUI"))
        return label, url

    def _update_browser_button(self):
        if getattr(self, "btn_open_browser", None) is not None:
            label, url = self._get_browser_target()
            parsed = urllib.parse.urlparse(url)
            b_port = parsed.port or (443 if parsed.scheme == "https" else 80)
            reachable = is_port_in_use(b_port)
            self.btn_open_browser.set_label("Launch")
            self.btn_open_browser.set_sensitive(reachable)
            if reachable:
                self.btn_open_browser.set_tooltip_text(f"Open {label} ({url}) in default browser")
            else:
                self.btn_open_browser.set_tooltip_text(f"{label} ({url}) is not reachable yet (start the service first)")

    def _on_open_browser(self, *_):
        _label, url = self._get_browser_target()
        webbrowser.open(url)

    def _on_open_custom_url(self, _btn, key: str):
        svc = self.service_defs.get(key, {})
        url = str(svc.get("url", "")).strip()
        if url:
            webbrowser.open(url)

    def _update_custom_launch_buttons(self):
        for key, svc in self.service_defs.items():
            if not svc.get("custom"):
                continue
            btn = svc.get("launch_btn")
            if btn is None:
                continue
            url = str(svc.get("url", "")).strip()
            btn.set_visible(bool(url))
            if not url:
                continue
            parsed = urllib.parse.urlparse(url)
            c_port = parsed.port or int(svc.get("port", 0) or 0) or (443 if parsed.scheme == "https" else 80)
            running = svc["switch"].get_active() and (is_port_in_use(c_port) if c_port > 0 else True)
            btn.set_sensitive(running)
            btn.set_tooltip_text(
                f"Open {url} in default browser" if running else f"{url} is not reachable yet (start the service first)"
            )

    def _poll_services_status(self):
        self._syncing_switches = True
        for key, svc in self.service_defs.items():
            dot = svc.get("dot")
            if not svc["box"].get_sensitive():
                self._set_status_icon(dot, "media-playback-stop-symbolic", "svc-status-off", "Service disabled")
                continue
            pid_alive = is_pid_running(svc["pid"]) is not None
            port_open = is_port_in_use(svc["port"]) if svc["port"] > 0 else False
            was_active = svc["switch"].get_active()
            running = pid_alive or port_open
            if was_active != running:
                svc["switch"].set_active(running)
            if port_open:
                self._set_status_icon(dot, "emblem-ok-symbolic", "svc-status-ok", f"Ready — socket reachable on :{svc['port']}")
            elif pid_alive and svc["port"] <= 0:
                self._set_status_icon(dot, "emblem-ok-symbolic", "svc-status-ok", "Running (process active, no TCP port)")
            elif pid_alive:
                self._set_status_icon(dot, "emblem-synchronizing-symbolic", "svc-status-warn", f"Starting — waiting for socket on :{svc['port']}...")
            elif was_active:
                self._set_status_icon(dot, "dialog-error-symbolic", "svc-status-err", f"Error — socket unreachable on :{svc['port']} (service exited)")
            else:
                self._set_status_icon(dot, "media-playback-stop-symbolic", "svc-status-off", f"Stopped (Port {svc['port']})")
            disp_name = svc["label"].get_label() if hasattr(svc["label"], "get_label") else svc["label"].get_text()
            svc["switch"].set_tooltip_text(f"{'Deactivate' if running else 'Activate'} {disp_name}")
            ubtn = getattr(self, "_uninst_btns", {}).get(key)
            if ubtn is not None:
                ubtn.set_sensitive(not running)
        self._syncing_switches = False
        self._update_browser_button()
        self._update_custom_launch_buttons()

