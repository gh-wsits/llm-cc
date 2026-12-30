#!/usr/bin/env python3
"""Model table, model.conf editor, and llama-server single/router control for llm-cc."""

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

class ModelsUIMixin:
    def _setup_tree_columns(self):
        columns = [
            ("Model", 0, False, 0.0),
            ("Status", 4, False, 0.5),
            ("Description", 5, True, 0.0),
            ("Size", 1, False, 1.0),
            ("Context", 2, False, 1.0),
            ("Vision", 3, False, 0.5),
        ]
        for title, col_idx, expand, xalign in columns:
            renderer = Gtk.CellRendererText()
            renderer.set_property("xalign", xalign)
            if col_idx == 5:
                renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
            col = Gtk.TreeViewColumn(title, renderer, text=col_idx)
            col.set_resizable(True)
            col.set_expand(expand)
            if col_idx == 0:
                col.set_sizing(Gtk.TreeViewColumnSizing.AUTOSIZE)
            elif col_idx == 4:
                col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                col.set_fixed_width(82)
                col.set_min_width(68)
                def _status_cell_data(_col, cell, model, it, _data=None):
                    st = model[it][4] or ""
                    ctx = self.models_tree.get_style_context()
                    if st in ("Active", "Loaded"):
                        ok, rgba = ctx.lookup_color("success_color")
                        cell.set_property("foreground-rgba", rgba if ok else Gdk.RGBA(0.18, 0.56, 0.24, 1.0))
                        cell.set_property("weight", Pango.Weight.BOLD)
                    elif st.startswith("Loading"):
                        ok, rgba = ctx.lookup_color("warning_color")
                        cell.set_property("foreground-rgba", rgba if ok else Gdk.RGBA(0.90, 0.45, 0.05, 1.0))
                        cell.set_property("weight", Pango.Weight.BOLD)
                    else:
                        cell.set_property("foreground-rgba", None)
                        cell.set_property("weight", Pango.Weight.NORMAL)
                col.set_cell_data_func(renderer, _status_cell_data)
            elif col_idx == 5:
                col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                col.set_min_width(80)
            elif col_idx == 1:
                col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                col.set_fixed_width(78)
                col.set_min_width(65)
            elif col_idx == 2:
                col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                col.set_fixed_width(82)
                col.set_min_width(68)
            elif col_idx == 3:
                col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                col.set_fixed_width(66)
                col.set_min_width(58)
            col.set_sort_column_id(col_idx)
            self.models_tree.append_column(col)

    def _parse_model_conf(self, conf_path: Path) -> dict:
        data = {
            "DESCRIPTION": "",
            "CTX_SIZE": str(self.llama_cfg.get("default_ctx_size", 32768)),
            "TEMP": str(self.llama_cfg.get("default_temp", 0.7)),
            "TOP_P": str(self.llama_cfg.get("default_top_p", 0.9)),
            "TOP_K": str(self.llama_cfg.get("default_top_k", 40)),
            "MIN_P": str(self.llama_cfg.get("default_min_p", 0.05)),
            "CACHE_REUSE": str(self.llama_cfg.get("default_cache_reuse", 256)),
            "EXTRA_ARGS": "",
        }
        if not conf_path.exists():
            return data
        for line in conf_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
                v = v[1:-1]
            data[k] = v
        return data

    def _get_selected_model_name(self) -> str | None:
        model, treeiter = self.models_tree.get_selection().get_selected()
        return model[treeiter][0] if treeiter is not None else None

    def refresh_models(self):
        selected_name = self._get_selected_model_name()
        active_file = self.state_dir / "active.txt"
        active_mode = active_file.read_text(encoding="utf-8").strip() if active_file.exists() else ""
        llm_running = is_pid_running(self.state_dir / "llama.pid") is not None
        if hasattr(self, "col_status"):
            self.col_status.set_visible(llm_running)

        self.models_store.clear()
        if not self.models_dir.exists():
            self.set_status(f"Models directory not found: {self.models_dir}")
            return

        restored_iter = None
        for entry in sorted(self.models_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir():
                continue
            ggufs = [f for f in entry.iterdir() if f.is_file() and f.suffix.lower() == ".gguf" and "mmproj" not in f.name.lower()]
            if not ggufs:
                continue
            has_mmproj = any(f.is_file() and f.suffix.lower() == ".gguf" and "mmproj" in f.name.lower() for f in entry.iterdir())
            total_size = sum(f.stat().st_size for f in entry.iterdir() if f.is_file() and f.suffix.lower() == ".gguf")
            conf = self._parse_model_conf(entry / "model.conf")

            router_states = getattr(self, "_router_model_states", {})
            if llm_running and active_mode == entry.name:
                status = "Active"
            elif llm_running and active_mode in ("ROUTER", "Router Mode"):
                r_st = router_states.get(entry.name, "")
                status = "Loaded" if r_st == "loaded" else ("Loading…" if r_st == "loading" else "Router")
            else:
                status = ""
            it = self.models_store.append([
                entry.name, format_bytes(total_size), conf["CTX_SIZE"],
                "✔" if has_mmproj else "", status, conf["DESCRIPTION"] or entry.name,
            ])
            if entry.name == selected_name:
                restored_iter = it

        if restored_iter is not None:
            self.models_tree.get_selection().select_iter(restored_iter)
        elif len(self.models_store) > 0:
            self.models_tree.get_selection().select_iter(self.models_store.get_iter_first())

    def _on_refresh(self, *_):
        new_cfg = llm_config.load_config()
        if llm_config.LAST_ERROR:
            self._check_config_error(on_reload=True)
            return
        self.cfg = new_cfg
        gen = self.cfg.get("general", {})
        self.models_dir = Path(llm_config.expand(gen.get("models_dir", "~/ai/models/llm-cc")))
        self.llama_cfg = self.cfg.get("llama", {})
        self.services_cfg = self.cfg.get("services", {})
        self.window.set_title("LLM Control Center")
        self.lbl_models_path.set_text(f"Models: {self.models_dir}")
        self.service_defs["webui"]["cmd"] = shlex.split(
            llm_config.get_service_cfg(self.cfg, "webui").get("command", "open-webui serve --port 3000")
        )
        self._sync_custom_services()
        for k, ci in llm_config.get_custom_services(self.cfg).items():
            if k in self.log_views and "tab_label" in self.log_views[k]:
                self.log_views[k]["tab_label"].set_text(ci["label"])
                self.log_views[k]["tab_label"].set_tooltip_text(f"Show {ci['label']} log")
        self._apply_service_states()
        self.refresh_models()
        if getattr(llm_config, "LAST_ERROR", None):
            self._check_config_error()
        else:
            self.set_status("Reloaded config.toml and refreshed models.")

    def _on_model_selected(self, selection: Gtk.TreeSelection):
        model, treeiter = selection.get_selected()
        self.builder.get_object("btn_delete_model").set_sensitive(treeiter is not None)
        self.builder.get_object("btn_delete_model").set_sensitive(treeiter is not None)
        if treeiter is None:
            return
        name = model[treeiter][0]
        conf = self._parse_model_conf(self.models_dir / name / "model.conf")
        self.builder.get_object("ent_description").set_text(conf["DESCRIPTION"])
        self.builder.get_object("ent_ctx_size").set_text(conf["CTX_SIZE"])
        self.builder.get_object("ent_cache_reuse").set_text(conf["CACHE_REUSE"])
        self.builder.get_object("ent_temp").set_text(conf["TEMP"])
        self.builder.get_object("ent_top_p").set_text(conf["TOP_P"])
        self.builder.get_object("ent_top_k").set_text(conf["TOP_K"])
        self.builder.get_object("ent_min_p").set_text(conf["MIN_P"])
        self.builder.get_object("ent_extra_args").set_text(conf["EXTRA_ARGS"])

    def _on_save_conf(self, *_):
        name = self._get_selected_model_name()
        if not name:
            self.set_status("No model selected.")
            return
        conf_path = self.models_dir / name / "model.conf"
        fields = {
            "DESCRIPTION": self.builder.get_object("ent_description").get_text().strip(),
            "CTX_SIZE": self.builder.get_object("ent_ctx_size").get_text().strip(),
            "TEMP": self.builder.get_object("ent_temp").get_text().strip(),
            "TOP_P": self.builder.get_object("ent_top_p").get_text().strip(),
            "TOP_K": self.builder.get_object("ent_top_k").get_text().strip(),
            "MIN_P": self.builder.get_object("ent_min_p").get_text().strip(),
            "CACHE_REUSE": self.builder.get_object("ent_cache_reuse").get_text().strip(),
            "EXTRA_ARGS": self.builder.get_object("ent_extra_args").get_text().strip(),
        }
        lines = [f"{k}={shlex.quote(v)}" for k, v in fields.items()]
        conf_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.refresh_models()
        self.set_status(f"Saved model.conf for '{name}'.")

    def _on_delete_model(self, *_):
        name = self._get_selected_model_name()
        if not name:
            return
        model_dir = self.models_dir / name
        if not model_dir.exists():
            self.refresh_models()
            return

        # Prevent deleting while llama-server is running with this model (or in router mode)
        if is_pid_running(self.state_dir / "llama.pid") is not None:
            act = (self.state_dir / "active.txt").read_text(encoding="utf-8").strip() if (self.state_dir / "active.txt").exists() else ""
            if act in (name, "ROUTER", "Router Mode"):
                warn = Gtk.MessageDialog(
                    transient_for=self.window,
                    flags=Gtk.DialogFlags.MODAL, use_header_bar=True,
                    message_type=Gtk.MessageType.INFO,
                    buttons=Gtk.ButtonsType.OK,
                    text="Model Currently In Use",
                )
                warn.format_secondary_text(f"Please stop llama-server before deleting '{name}'.")
                warn.run()
                warn.destroy()
                return

        total_sz = sum(f.stat().st_size for f in model_dir.rglob("*") if f.is_file())
        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            flags=Gtk.DialogFlags.MODAL, use_header_bar=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text=f"Delete Model '{name}'?",
        )
        dlg.format_secondary_text(
            f"This will permanently remove the directory and all files inside ({format_bytes(total_sz)}):\n\n{model_dir}"
        )
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        btn_yes = dlg.add_button("Delete Permanently", Gtk.ResponseType.YES)
        btn_yes.get_style_context().add_class("destructive-action")
        resp = dlg.run()
        dlg.destroy()

        if resp == Gtk.ResponseType.YES:
            shutil.rmtree(model_dir)
            for eid in ("ent_description", "ent_ctx_size", "ent_cache_reuse", "ent_temp", "ent_top_p", "ent_top_k", "ent_min_p", "ent_extra_args"):
                self.builder.get_object(eid).set_text("")
            self.refresh_models()
            self.builder.get_object("btn_delete_model").set_sensitive(len(self.models_store) > 0)
            self.set_status(f"Deleted model '{name}' ({format_bytes(total_sz)} freed).")

    def _on_open_download_dialog(self, *_):
        def after_dl(folder_name: str):
            self.refresh_models()
            for row in self.models_store:
                if row[0] == folder_name:
                    self.models_tree.get_selection().select_iter(row.iter)
                    break
            self.set_status(f"Downloaded '{folder_name}' and created default model.conf.")
        llm_downloader.ModelDownloadDialog(self.window, self.models_dir, self.llama_cfg, after_dl)

    def _on_start_single(self, *_):
        name = self._get_selected_model_name()
        if not name:
            self.set_status("Select a model from the list first.")
            return
        act_f = self.state_dir / "active.txt"
        if is_pid_running(self.state_dir / "llama.pid") is not None and act_f.exists() and act_f.read_text(encoding="utf-8").strip() == name:
            return
        self._on_stop_llm()
        port = int(self.llama_cfg.get("port", 8080))
        if is_port_in_use(port):
            self.set_status(f"Warning: Port {port} is already occupied by an external process.")
            return
        self.log_views["llama"]["offset"] = 0
        self.log_views["llama"]["buffer"].set_text("")
        self._focus_log_tab("llama")
        if self._spawn_process(["llm-run", name], self.state_dir / "llama.pid", self.state_dir / "llama.log"):
            (self.state_dir / "active.txt").write_text(name, encoding="utf-8")
            self.set_status(f"Starting llama-server with model '{name}'...")
            self.refresh_models()

    def _on_start_router(self, *_):
        act_f = self.state_dir / "active.txt"
        if is_pid_running(self.state_dir / "llama.pid") is not None and act_f.exists() and act_f.read_text(encoding="utf-8").strip() in ("ROUTER", "Router Mode"):
            return
        self._on_stop_llm()
        port = int(self.llama_cfg.get("port", 8080))
        if is_port_in_use(port):
            self.set_status(f"Warning: Port {port} is already occupied by an external process.")
            return
        self.log_views["llama"]["offset"] = 0
        self.log_views["llama"]["buffer"].set_text("")
        self._focus_log_tab("llama")
        if self._spawn_process(["llm-router"], self.state_dir / "llama.pid", self.state_dir / "llama.log"):
            (self.state_dir / "active.txt").write_text("ROUTER", encoding="utf-8")
            self.set_status("Starting llama-server in multi-model router mode...")
            self.refresh_models()

    def _on_stop_llm(self, *_):
        self._router_model_states = {}
        self._focus_log_tab("llama")
        self._stop_process(self.state_dir / "llama.pid")
        (self.state_dir / "active.txt").unlink(missing_ok=True)
        self.set_status("Stopped llama-server.")
        self.refresh_models()

    def _poll_llm_status(self, llm_pid: int | None, active_name: str, port: int):
        btn_stop = self.builder.get_object("btn_stop_llm")
        btn_router = self.builder.get_object("btn_start_router")
        btn_single = self.builder.get_object("btn_start_single")
        btn_router.get_style_context().remove_class("active-mode-btn")
        btn_single.get_style_context().remove_class("active-mode-btn")
        sel_name = self._get_selected_model_name()

        if llm_pid is not None:
            self.lbl_llm_status.set_text(f"LLM: Running ({active_name}) • :{port}")
            stop_txt = "Stop Router" if active_name in ("ROUTER", "Router Mode") else f"Stop {active_name}"
            btn_stop.set_label(stop_txt)
            btn_stop.set_tooltip_text(stop_txt)
            btn_stop.set_sensitive(True)
            if active_name in ("ROUTER", "Router Mode"):
                btn_router.get_style_context().add_class("active-mode-btn")
                btn_router.set_sensitive(False)
                btn_single.set_sensitive(bool(sel_name))
                self._poll_router_models_async(port)
            else:
                btn_single.get_style_context().add_class("active-mode-btn")
                btn_router.set_sensitive(True)
                btn_single.set_sensitive(bool(sel_name) and sel_name != active_name)
        elif is_port_in_use(port):
            self.lbl_llm_status.set_text(f"LLM: External process on :{port}")
            btn_stop.set_label("Stop Server")
            btn_stop.set_tooltip_text("Stop Server")
            btn_stop.set_sensitive(False)
            btn_router.set_sensitive(False)
            btn_single.set_sensitive(False)
        else:
            self.lbl_llm_status.set_text("LLM: Stopped")
            btn_stop.set_label("Stop Server")
            btn_stop.set_tooltip_text("Stop Server")
            btn_stop.set_sensitive(False)
            btn_router.set_sensitive(True)
            btn_single.set_sensitive(bool(sel_name))

    def _poll_model_table_status(self, llm_running: bool, active_name: str):
        router_states = getattr(self, "_router_model_states", {})
        for row in self.models_store:
            mname = row[0]
            if llm_running and active_name == mname:
                new_st = "Active"
            elif llm_running and active_name in ("ROUTER", "Router Mode"):
                r_st = router_states.get(mname, "")
                new_st = "Loaded" if r_st == "loaded" else ("Loading…" if r_st == "loading" else "Router")
            else:
                new_st = ""
            if row[4] != new_st:
                row[4] = new_st

