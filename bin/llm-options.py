#!/usr/bin/env python3
"""Options & Settings dialog with plausibility checks for llm-cc."""

import importlib.machinery
import importlib.util
from pathlib import Path
import os
import sys

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
import tomllib

def _load_autostart():
    if "llm_autostart" in sys.modules:
        return sys.modules["llm_autostart"]
    for c in (Path(__file__).resolve().parent / "llm-autostart.py", Path.home() / ".local/share/llm-cc/llm-autostart.py", Path("/usr/local/share/llm-cc/llm-autostart.py"), Path("/usr/share/llm-cc/llm-autostart.py")):
        if c.exists():
            spec = importlib.util.spec_from_file_location("llm_autostart", str(c))
            mod = importlib.util.module_from_spec(spec)
            sys.modules["llm_autostart"] = mod
            spec.loader.exec_module(mod)
            return mod
    return None

_autostart_mod = _load_autostart()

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
        self._build_web_tab()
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

    def _build_web_tab(self):
        import secrets
        web = self.cfg.get("web", {})
        sw, g = self._make_scrolled_grid()
        r = 0
        self.ent_web_host = Gtk.Entry(text=str(web.get("host", "127.0.0.1")))
        r = self._add_row(g, r, "Web Bind Host:", self.ent_web_host, "Interface for llm-cc --web (127.0.0.1 = local only, 0.0.0.0 = LAN/VPN — set an access token when exposing!).")
        self.spn_web_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.spn_web_port.set_value(int(web.get("port", 8099) or 8099))
        r = self._add_row(g, r, "Web Port:", self.spn_web_port, "TCP port for the built-in Python HTTP control server (default: 8099).")
        tok_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.ent_web_tok = Gtk.Entry(text=str(web.get("token", "") or ""), placeholder_text="Leave empty to disable auth")
        btn_rnd = Gtk.Button(label="Random")
        btn_rnd.connect("clicked", lambda *_: self.ent_web_tok.set_text(secrets.token_hex(16)))
        tok_box.pack_start(self.ent_web_tok, True, True, 0)
        tok_box.pack_start(btn_rnd, False, False, 0)
        r = self._add_row(g, r, "Access Token:", tok_box, "Bearer/cookie secret protecting the Web UI API (leave empty to disable authentication).")
        self.cmb_web_theme = Gtk.ComboBoxText()
        for tid, tlabel in [("system","System (Auto)"),("catppuccin-latte","Catppuccin Latte"),("catppuccin-mocha","Catppuccin Mocha"),("cool-grey-light","Cool Grey Light"),("dark","Dark (Default)"),("dracula","Dracula"),("gruvbox-dark","Gruvbox Dark"),("light","Light"),("nord","Nord"),("solarized-dark","Solarized Dark"),("solarized-light","Solarized Light"),("tokyo-night","Tokyo Night"),("custom","Custom (config.toml)")]:
            self.cmb_web_theme.append(tid, tlabel)
        if not self.cmb_web_theme.set_active_id(str(web.get("theme", "system") or "system").strip().lower()):
            self.cmb_web_theme.set_active_id("system")
        r = self._add_row(g, r, "Web UI Theme:", self.cmb_web_theme, "Color palette used by llm-cc --web (System Auto, 11 built-in presets, or Custom [web.custom_theme]).")
        g.attach(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL, margin_top=6, margin_bottom=4), 0, r, 2, 1)
        r += 1
        hdr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hdr_lbl = Gtk.Label(xalign=0.0)
        hdr_lbl.set_markup(f"<b>Background Service &amp; Boot Autostart (llm-cc --web)</b>")
        hdr_box.pack_start(hdr_lbl, True, True, 0)
        self.btn_as_install = Gtk.Button(label="Start on Login (Install)")
        self.btn_as_install.get_style_context().add_class("suggested-action")
        self._bind_help(self.btn_as_install, "Start on Login (Install Service)", "Registers llm-cc --web as a user-space background service (systemd --user, or cron @reboot / launchd fallback) inside your home directory—no root/sudo privileges required.")
        self.btn_as_install.connect("clicked", lambda *_: self._run_autostart_btn("install"))
        self.btn_as_linger = Gtk.Button(label="Start at Boot (Enable Linger)")
        self._bind_help(self.btn_as_linger, "Start at Boot Without Login (Enable Linger)", "Runs loginctl enable-linger in user space (no root required on standard systemd setups) so llm-cc --web starts immediately when the machine boots—before any login—and stays running after logout.")
        self.btn_as_linger.connect("clicked", lambda *_: self._run_autostart_btn("linger"))
        self.btn_as_toggle = Gtk.Button(label="Stop")
        self._bind_help(self.btn_as_toggle, "Start / Stop Web UI Service", "Starts or stops only the llm-cc --web background service while keeping autostart configured. Running AI backends (llama-server, Open WebUI, Whisper, Piper, SearXNG) stay running untouched and are automatically re-detected when llm-cc or llm-cc --web is opened again.")
        self.btn_as_toggle.connect("clicked", lambda *_: self._run_autostart_btn(getattr(self, "_as_toggle_act", "stop")))
        self.btn_as_remove = Gtk.Button(label="Remove")
        self.btn_as_remove.get_style_context().add_class("destructive-action")
        self._bind_help(self.btn_as_remove, "Remove Service", "Stops llm-cc --web, disables autostart, and deletes the user-space service/autostart file. Running AI backends are not affected and are automatically re-detected next time.")
        self.btn_as_remove.connect("clicked", lambda *_: self._run_autostart_btn("remove"))
        self.btn_as_linger.set_no_show_all(True)
        self.btn_as_toggle.set_no_show_all(True)
        for b in (self.btn_as_install, self.btn_as_linger, self.btn_as_toggle, self.btn_as_remove):
            hdr_box.pack_start(b, False, False, 0)
        g.attach(hdr_box, 0, r, 2, 1); r += 1
        info_grid = Gtk.Grid(row_spacing=4, column_spacing=14, margin_top=4)
        self.lbl_as_backend, self.lbl_as_status, self.lbl_as_linger, self.lbl_as_target = Gtk.Label(xalign=0.0), Gtk.Label(xalign=0.0), Gtk.Label(xalign=0.0), Gtk.Label(xalign=0.0, selectable=True)
        for idx, (kt, vl) in enumerate([("Service Manager:", self.lbl_as_backend), ("Service Status:", self.lbl_as_status), ("Boot Without Login:", self.lbl_as_linger), ("Service Target:", self.lbl_as_target)]):
            kl = Gtk.Label(label=kt, xalign=0.0); kl.get_style_context().add_class("dim-label")
            info_grid.attach(kl, 0, idx, 1, 1); info_grid.attach(vl, 1, idx, 1, 1)
        g.attach(info_grid, 0, r, 2, 1); r += 1
        self.lbl_as_msg = Gtk.Label(xalign=0.0, wrap=True, margin_top=4); self.lbl_as_msg.get_style_context().add_class("dim-label")
        g.attach(self.lbl_as_msg, 0, r, 2, 1)
        self._refresh_autostart_ui()
        self.nb.append_page(sw, Gtk.Label(label="Web UI"))

    def _refresh_autostart_ui(self):
        if not _autostart_mod:
            self.lbl_as_backend.set_text("Unavailable"); return
        st = _autostart_mod.get_autostart_status()
        self.lbl_as_backend.set_text(st.get("label", "—"))
        self.lbl_as_status.set_text(("Installed & Running (starts automatically on login)" if st.get("active") else "Installed (Stopped)") if st.get("installed") else "Not installed (manual start only)")
        self.lbl_as_linger.set_text(("Enabled (starts on system boot even without login)" if st.get("linger") else "Disabled (starts only after user login; stops on logout)") if st.get("backend") == "systemd" else ("Supported via @reboot (starts on system boot without login)" if st.get("backend") == "cron" else "Login session only"))
        self.lbl_as_target.set_text(st.get("unit_path", "—"))
        inst, act = bool(st.get("installed")), bool(st.get("active"))
        self.btn_as_remove.set_sensitive(inst); self.btn_as_toggle.set_visible(inst)
        self.btn_as_toggle.set_label("Stop" if act else "Start"); self._as_toggle_act = "stop" if act else "start"
        self.btn_as_linger.set_visible(st.get("backend") == "systemd" and bool(st.get("can_linger")) and not bool(st.get("linger")))

    def _run_autostart_btn(self, action: str):
        fn = getattr(_autostart_mod, {"install": "install_autostart", "linger": "enable_systemd_linger", "start": "start_autostart_service", "stop": "stop_autostart_service", "remove": "remove_autostart"}.get(action, ""), None) if _autostart_mod else None
        if fn:
            _, msg = fn(); self.lbl_as_msg.set_text(msg); self._refresh_autostart_ui()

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
