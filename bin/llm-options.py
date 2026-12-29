#!/usr/bin/env python3
"""Options & Settings dialog with plausibility checks for llm-cc."""

import importlib.machinery
import importlib.util
from pathlib import Path
import os
import shutil
import sys

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

def _load_options_services():
    if "llm_options_services" in sys.modules:
        return sys.modules["llm_options_services"]
    candidates = [
        Path(__file__).resolve().parent / "llm-options-services.py",
        Path.home() / ".local/share/llm-cc/llm-options-services.py",
        Path("/usr/local/share/llm-cc/llm-options-services.py"),
        Path("/usr/share/llm-cc/llm-options-services.py"),
    ]
    env_share = os.environ.get("LLM_CC_SHARE_DIR", "").strip()
    if env_share:
        candidates.insert(0, Path(env_share) / "llm-options-services.py")
    target = next((c for c in candidates if c.exists()), candidates[0])
    spec = importlib.util.spec_from_file_location("llm_options_services", str(target))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["llm_options_services"] = mod
    spec.loader.exec_module(mod)
    return mod

_svc_mod = _load_options_services()
_expand = _svc_mod._expand
_toml_quote = _svc_mod._toml_quote
_cmd_exists = _svc_mod._cmd_exists
OptionsServicesMixin = _svc_mod.OptionsServicesMixin

class LLMOptionsDialog(OptionsServicesMixin):
    def __init__(self, parent: Gtk.Window, cfg: dict, on_saved):
        self.parent = parent
        self.cfg = cfg
        self.on_saved = on_saved
        self.custom_rows: list[dict] = []
        self._lbl_sg = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

        self.dlg = Gtk.Dialog(
            title="LLM Control Center — Options",
            transient_for=parent,
            modal=True, destroy_with_parent=True,
            use_header_bar=True,
        )
        self.dlg.set_default_size(760, 600)
        self.dlg.add_button("Validate", Gtk.ResponseType.APPLY)
        self.dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        btn_save = self.dlg.add_button("Save & Apply", Gtk.ResponseType.OK)
        btn_save.get_style_context().add_class("suggested-action")

        content = self.dlg.get_content_area()
        content.set_spacing(8)
        content.set_margin_start(12)
        content.set_margin_end(12)
        content.set_margin_top(10)
        content.set_margin_bottom(8)

        self.info_bar = Gtk.InfoBar()
        self.info_bar.set_no_show_all(True)
        self.info_lbl = Gtk.Label(xalign=0.0, wrap=True)
        self.info_lbl.show()
        self.info_bar.get_content_area().add(self.info_lbl)
        content.pack_start(self.info_bar, False, False, 0)

        self.nb = Gtk.Notebook()
        self.nb.set_vexpand(True)
        content.pack_start(self.nb, True, True, 0)

        help_frame = Gtk.Frame(label="Parameter Help")
        hlw = help_frame.get_label_widget()
        if hlw is not None:
            hlw.set_markup("<b>Parameter Help</b>")
        self.help_lbl = Gtk.Label(
            label="Focus or hover over any parameter field to view its explanation and recommended range.",
            xalign=0.0,
            yalign=0.0,
            wrap=True,
            margin_start=10,
            margin_end=10,
            margin_top=6,
            margin_bottom=8,
        )
        self.help_lbl.set_size_request(-1, 52)
        help_frame.add(self.help_lbl)
        content.pack_start(help_frame, False, False, 0)

        self._build_general_tab()
        self._build_llama_tab()
        self._build_default_model_tab()
        self._build_services_tab()
        self._build_custom_tab()
        self.dlg.show_all()

    def _show_notice(self, msg_type: Gtk.MessageType, text: str):
        self.info_bar.set_message_type(msg_type)
        self.info_lbl.set_text(text)
        self.info_bar.show()

    def _make_scrolled_grid(self) -> tuple[Gtk.ScrolledWindow, Gtk.Grid]:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        grid = Gtk.Grid(row_spacing=8, column_spacing=12, margin_start=14, margin_end=14, margin_top=12, margin_bottom=12)
        sw.add(grid)
        return sw, grid

    def _bind_help(self, widget: Gtk.Widget, title: str, desc: str):
        clean_title = title.rstrip(":")
        text = f"{clean_title}: {desc}"
        def _show(*_):
            if hasattr(self, "help_lbl"):
                self.help_lbl.set_text(text)
            return False
        widget.connect("focus-in-event", _show)
        widget.connect("enter-notify-event", _show)
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                child.connect("focus-in-event", _show)
                child.connect("enter-notify-event", _show)

    def _add_row(self, grid: Gtk.Grid, row: int, label: str, widget: Gtk.Widget, tip: str = "") -> int:
        lbl = Gtk.Label(label=label, xalign=0.0)
        self._lbl_sg.add_widget(lbl)
        if tip:
            self._bind_help(widget, label, tip)
        widget.set_hexpand(True)
        grid.attach(lbl, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)
        return row + 1

    def _build_general_tab(self):
        gen = self.cfg.get("general", {})
        sw, g = self._make_scrolled_grid()
        r = 0
        self.ent_models_dir = Gtk.Entry(text=str(gen.get("models_dir", "~/ai/models/llm-cc")))
        btn_browse = Gtk.Button(label="Browse…")
        btn_browse.connect("clicked", self._on_browse_dir, self.ent_models_dir)
        box_mdir = Gtk.Box(spacing=6)
        box_mdir.pack_start(self.ent_models_dir, True, True, 0)
        box_mdir.pack_start(btn_browse, False, False, 0)
        r = self._add_row(g, r, "Models Directory:", box_mdir, "Directory containing model folders with .gguf files")

        self.ent_state_dir = Gtk.Entry(text=str(gen.get("state_dir", "~/.local/state/llm-cc")))
        r = self._add_row(g, r, "State Directory:", self.ent_state_dir, "Directory for runtime PID files, logs, and router-presets.ini")

        self.spn_refresh = Gtk.SpinButton.new_with_range(200, 10000, 100)
        self.spn_refresh.set_value(int(gen.get("refresh_interval_ms", 800)))
        r = self._add_row(
            g, r, "Refresh Interval (ms):", self.spn_refresh,
            "Polling interval for process status, TCP socket health indicators, memory/VRAM bars, KV context slots, and live log streaming.",
        )

        self.spn_swap_warn = Gtk.SpinButton.new_with_range(1, 99, 5)
        self.spn_swap_warn.set_value(int(gen.get("swap_warn_percent", 50)))
        r = self._add_row(g, r, "Swap space Warning (%):", self.spn_swap_warn, "Swap usage threshold at which the memory bar shifts to warning orange")

        self.spn_swap_crit = Gtk.SpinButton.new_with_range(2, 100, 5)
        self.spn_swap_crit.set_value(int(gen.get("swap_crit_percent", 80)))
        r = self._add_row(g, r, "Swap space Critical (%):", self.spn_swap_crit, "Swap usage threshold at which the memory bar shifts to critical red")

        self.chk_rem_win = Gtk.CheckButton(label="Remember window size and splitter position", active=bool(gen.get("remember_window_size", True)))
        r = self._add_row(g, r, "Window Geometry:", self.chk_rem_win, "Persist main window width, height, and log splitter position across restarts.")

        self.ent_browser_lbl = Gtk.Entry(text=str(gen.get("browser_label", "")), placeholder_text="Default: Open WebUI service label")
        r = self._add_row(g, r, "Browser Button Label:", self.ent_browser_lbl, "Custom label for the browser launch button next to Open WebUI (leave empty to use the Open WebUI service label).")

        self.ent_browser_url = Gtk.Entry(text=str(gen.get("browser_url", "")), placeholder_text="Default: http://localhost:<webui-port>")
        r = self._add_row(g, r, "Browser Button URL:", self.ent_browser_url, "Custom target URL opened by the browser button (leave empty for http://localhost:<webui-port>).")
        self.nb.append_page(sw, Gtk.Label(label="General"))

    def _build_llama_tab(self):
        ll = self.cfg.get("llama", {})
        sw, g = self._make_scrolled_grid()
        r = 0
        self.ent_llama_bin = Gtk.Entry(text=str(ll.get("binary", "llama-server")))
        r = self._add_row(g, r, "llama-server Binary:", self.ent_llama_bin, "Executable name in PATH or full filesystem path to llama-server.")
        self.ent_llama_host = Gtk.Entry(text=str(ll.get("host", "0.0.0.0")))
        r = self._add_row(g, r, "Bind Host:", self.ent_llama_host, "Network interface address for llama-server (0.0.0.0 = all interfaces, 127.0.0.1 = localhost only).")
        self.spn_llama_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.spn_llama_port.set_value(int(ll.get("port", 8080)))
        r = self._add_row(g, r, "Port:", self.spn_llama_port, "TCP port for the OpenAI-compatible llama.cpp API (default: 8080).")
        self.ent_llama_alias = Gtk.Entry(text=str(ll.get("alias", "llm-cc")))
        r = self._add_row(g, r, "Default Alias:", self.ent_llama_alias, "Model identifier advertised by llama-server in single-model mode (default: llm-cc).")
        self.spn_router_max = Gtk.SpinButton.new_with_range(1, 32, 1)
        self.spn_router_max.set_value(int(ll.get("router_models_max", 1)))
        r = self._add_row(g, r, "Router Max Loaded Models:", self.spn_router_max, "Maximum models kept loaded simultaneously in Router Mode (--models-max). Set to 1 to unload previous models automatically and prevent OOM; higher values keep multiple models warm in VRAM.")
        self.spn_router_mem_margin = Gtk.SpinButton.new_with_range(0, 131072, 512)
        self.spn_router_mem_margin.set_value(int(ll.get("router_memory_margin_mib", 0)))
        r = self._add_row(g, r, "Router Memory Margin (MiB):", self.spn_router_mem_margin, "Free memory reserve in MiB for Router Mode (--models-memory-margin). Enables per-model memory tracking (weights, context, compute buffers) in /models and automatically evicts older models when free memory drops below this margin. AMD UMA / Strix Halo tip: llama-server measures free GPU/GTT pool space without subtracting host CPU processes or OS reserve—add ~8,192–12,288 MiB (8–12 GB) for system RAM + OS reserve to keep true system free memory above your target. Set to 0 to disable.")
        self.ent_llama_args = Gtk.Entry(text=str(ll.get("global_extra_args", "-fa on -ngl 99")))
        r = self._add_row(g, r, "Global Extra Args:", self.ent_llama_args, "CLI flags appended to every llama-server launch (e.g. -fa on -ngl 99 for Flash Attention and full GPU offload).")
        self.nb.append_page(sw, Gtk.Label(label="Llama Server"))

    def _build_default_model_tab(self):
        ll = self.cfg.get("llama", {})
        sw, g = self._make_scrolled_grid()
        r = 0
        self.spn_ctx = Gtk.SpinButton.new_with_range(512, 1048576, 1024)
        self.spn_ctx.set_value(int(ll.get("default_ctx_size", 32768)))
        r = self._add_row(g, r, "Default Context Size:", self.spn_ctx, "Fallback context length (-c) when not set in model.conf")
        self.spn_cache = Gtk.SpinButton.new_with_range(0, 65536, 64)
        self.spn_cache.set_value(int(ll.get("default_cache_reuse", 256)))
        r = self._add_row(g, r, "Default Cache Reuse:", self.spn_cache, "Minimum chunk size for prompt cache reuse (--cache-reuse)")
        self.spn_temp = Gtk.SpinButton.new_with_range(0.0, 2.0, 0.05)
        self.spn_temp.set_digits(2)
        self.spn_temp.set_value(float(ll.get("default_temp", 0.7)))
        r = self._add_row(g, r, "Default Temperature:", self.spn_temp, "Fallback sampling temperature (--temp) when not set in model.conf. Lower (0.1–0.3) is focused/deterministic; higher (0.7–1.0) is more varied.")
        self.spn_top_p = Gtk.SpinButton.new_with_range(0.0, 1.0, 0.05)
        self.spn_top_p.set_digits(2)
        self.spn_top_p.set_value(float(ll.get("default_top_p", 0.9)))
        r = self._add_row(g, r, "Default Top-P:", self.spn_top_p, "Fallback nucleus sampling probability threshold (--top-p, default: 0.90).")
        self.spn_top_k = Gtk.SpinButton.new_with_range(0, 500, 1)
        self.spn_top_k.set_value(int(ll.get("default_top_k", 40)))
        r = self._add_row(g, r, "Default Top-K:", self.spn_top_k, "Fallback top-k token cutoff (--top-k, default: 40; 0 disables).")
        self.spn_min_p = Gtk.SpinButton.new_with_range(0.0, 1.0, 0.01)
        self.spn_min_p.set_digits(2)
        self.spn_min_p.set_value(float(ll.get("default_min_p", 0.05)))
        r = self._add_row(g, r, "Default Min-P:", self.spn_min_p, "Fallback minimum relative token probability threshold (--min-p, default: 0.05).")
        self.nb.append_page(sw, Gtk.Label(label="Default Model Params"))

    def _on_browse_dir(self, _btn, target_entry: Gtk.Entry):
        chooser = Gtk.FileChooserDialog(title="Select Directory", transient_for=self.dlg, action=Gtk.FileChooserAction.SELECT_FOLDER)
        chooser.add_button("Cancel", Gtk.ResponseType.CANCEL)
        chooser.add_button("Select", Gtk.ResponseType.OK)
        cur = Path(_expand(target_entry.get_text().strip()))
        if cur.exists():
            chooser.set_current_folder(str(cur))
        if chooser.run() == Gtk.ResponseType.OK and chooser.get_filename():
            target_entry.set_text(chooser.get_filename())
        chooser.destroy()

    def run(self):
        while True:
            resp = self.dlg.run()
            if resp == Gtk.ResponseType.APPLY:
                errors, warnings = self.validate()
                if errors:
                    self._show_notice(Gtk.MessageType.ERROR, "Validation errors:\n• " + "\n• ".join(errors))
                elif warnings:
                    self._show_notice(Gtk.MessageType.WARNING, "Plausibility warnings:\n• " + "\n• ".join(warnings))
                else:
                    self._show_notice(Gtk.MessageType.INFO, "All settings passed plausibility checks.")
                continue
            if resp == Gtk.ResponseType.OK:
                errors, warnings = self.validate()
                if errors:
                    self._show_notice(Gtk.MessageType.ERROR, "Cannot save due to errors:\n• " + "\n• ".join(errors))
                    continue
                if warnings:
                    wdlg = Gtk.MessageDialog(transient_for=self.dlg, modal=True, use_header_bar=True, message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.YES_NO, text="Plausibility Warnings")
                    wdlg.format_secondary_text("The following warnings were detected:\n\n• " + "\n• ".join(warnings) + "\n\nSave configuration anyway?")
                    wresp = wdlg.run()
                    wdlg.destroy()
                    if wresp != Gtk.ResponseType.YES:
                        continue
                toml_text = self._serialize_toml()
                tomllib.loads(toml_text)
                cfg_file = Path(os.path.expanduser("~/.config/llm-cc/config.toml"))
                cfg_file.parent.mkdir(parents=True, exist_ok=True)
                cfg_file.write_text(toml_text, encoding="utf-8")
                self.dlg.destroy()
                if self.on_saved:
                    self.on_saved()
                return
            self.dlg.destroy()
            return


def open_options_dialog(parent: Gtk.Window, cfg: dict, on_saved=None):
    LLMOptionsDialog(parent, cfg, on_saved).run()
