#!/usr/bin/env python3
"""Companion/custom service tabs, validation, and TOML serialization for llm-options."""

from pathlib import Path
import os
import shlex
import shutil
import tomllib

import gi
gi.require_version("Gtk", "3.0")
import re
from gi.repository import Gtk

def _expand(p: str) -> str:
    return os.path.expandvars(os.path.expanduser(str(p)))


def _toml_quote(val: str) -> str:
    esc = str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{esc}"'


def _cmd_exists(cmd_str: str) -> bool:
    parts = shlex.split(_expand(cmd_str.strip()))
    if not parts:
        return False
    return shutil.which(parts[0]) is not None or Path(parts[0]).exists()


class OptionsServicesMixin:
    def _make_service_expander(self, parent_box: Gtk.Box, name: str, chk_en: Gtk.CheckButton, spn_port: Gtk.SpinButton, expanded: bool = False) -> Gtk.Grid:
        exp = Gtk.Expander(expanded=expanded, use_markup=True)
        def _sync_hdr(*_):
            st = "Enabled" if chk_en.get_active() else "Disabled"
            exp.set_label(f"<b>{name}  ({st} • Port {int(spn_port.get_value())})</b>")
        _sync_hdr()
        chk_en.connect("toggled", _sync_hdr)
        spn_port.connect("value-changed", _sync_hdr)
        grid = Gtk.Grid(row_spacing=8, column_spacing=12, margin_start=14, margin_end=8, margin_top=8, margin_bottom=6)
        exp.add(grid)
        parent_box.pack_start(exp, False, False, 0)
        return grid

    def _build_services_tab(self):
        svcs = self.cfg.get("services", {})
        webui = svcs.get("ui", {}).get("open-webui", {})
        whisper = svcs.get("stt", {}).get("whisper", {})
        tts = svcs.get("tts", {}).get("piper", {})
        searx = svcs.get("search", {}).get("searxng", {})

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=14, margin_end=14, margin_top=12, margin_bottom=12)
        sw.add(vbox)

        self.chk_webui_en = Gtk.CheckButton(label="Enabled", active=bool(webui.get("enabled", True)))
        self.spn_webui_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.spn_webui_port.set_value(int(webui.get("port", 3000)))
        g = self._make_service_expander(vbox, "Open WebUI", self.chk_webui_en, self.spn_webui_port, expanded=False)
        r = 0
        r = self._add_row(g, r, "Status:", self.chk_webui_en, "Enable or disable Open WebUI in the Companion Services panel and tray menu.")
        self.ent_webui_lbl = Gtk.Entry(text=str(webui.get("label", "Open WebUI")))
        r = self._add_row(g, r, "Label:", self.ent_webui_lbl, "Display name shown in the Companion Services panel, log tab, and tray menu.")
        r = self._add_row(g, r, "Port:", self.spn_webui_port, "TCP port used by Open WebUI and monitored by the socket health indicator (default: 3000).")
        self.ent_webui_cmd = Gtk.Entry(text=str(webui.get("command", "open-webui serve --port 3000")))
        r = self._add_row(g, r, "Command:", self.ent_webui_cmd, "Shell command used to launch Open WebUI (default: open-webui serve --port 3000).")

        self.chk_wh_en = Gtk.CheckButton(label="Enabled", active=bool(whisper.get("enabled", True)))
        self.spn_wh_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.spn_wh_port.set_value(int(whisper.get("port", 8081)))
        g = self._make_service_expander(vbox, "Whisper STT", self.chk_wh_en, self.spn_wh_port, expanded=False)
        r = 0
        r = self._add_row(g, r, "Status:", self.chk_wh_en, "Enable or disable Whisper Speech-to-Text in the Companion Services panel and tray menu.")
        self.ent_wh_lbl = Gtk.Entry(text=str(whisper.get("label", "Whisper Speech-to-Text")))
        r = self._add_row(g, r, "Label:", self.ent_wh_lbl, "Display name shown for Whisper STT in the UI and tray menu.")
        r = self._add_row(g, r, "Port:", self.spn_wh_port, "TCP port for the OpenAI-compatible Whisper transcription server (default: 8081).")
        self.ent_wh_bin = Gtk.Entry(text=str(whisper.get("binary", "whisper-server")))
        r = self._add_row(g, r, "Binary:", self.ent_wh_bin, "Executable name or full path to whisper-server (default: whisper-server).")
        self.ent_wh_host = Gtk.Entry(text=str(whisper.get("host", "0.0.0.0")))
        r = self._add_row(g, r, "Host:", self.ent_wh_host, "Bind IP address for whisper-server (default: 0.0.0.0).")
        self.ent_wh_model = Gtk.Entry(text=str(whisper.get("model", "~/ai/whisper/ggml-large-v3-turbo.bin")))
        r = self._add_row(g, r, "Model Path:", self.ent_wh_model, "Path to the GGML Whisper model file (e.g. ~/ai/whisper/ggml-large-v3-turbo.bin).")
        self.ent_wh_lang = Gtk.Entry(text=str(whisper.get("language", "auto")))
        r = self._add_row(g, r, "Language:", self.ent_wh_lang, "Default transcription language ISO code (e.g. de, en) or auto for automatic detection.")
        self.ent_wh_args = Gtk.Entry(text=str(whisper.get("extra_args", "-fa")))
        r = self._add_row(g, r, "Extra Args:", self.ent_wh_args, "Additional CLI flags passed to whisper-server (e.g. -fa for Flash Attention).")

        self.chk_tts_en = Gtk.CheckButton(label="Enabled", active=bool(tts.get("enabled", True)))
        self.spn_tts_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.spn_tts_port.set_value(int(tts.get("port", 8082)))
        g = self._make_service_expander(vbox, "Piper TTS", self.chk_tts_en, self.spn_tts_port, expanded=False)
        r = 0
        r = self._add_row(g, r, "Status:", self.chk_tts_en, "Enable or disable Piper Text-to-Speech in the Companion Services panel and tray menu.")
        self.ent_tts_lbl = Gtk.Entry(text=str(tts.get("label", "Piper Text-to-Speech")))
        r = self._add_row(g, r, "Label:", self.ent_tts_lbl, "Display name shown for Piper TTS in the UI and tray menu.")
        r = self._add_row(g, r, "Port:", self.spn_tts_port, "TCP port for the local FastAPI /v1/audio/speech TTS proxy (default: 8082).")
        self.ent_tts_host = Gtk.Entry(text=str(tts.get("host", "127.0.0.1")))
        r = self._add_row(g, r, "Host:", self.ent_tts_host, "Bind IP address for tts-run (default: 127.0.0.1).")
        self.ent_tts_py = Gtk.Entry(text=str(tts.get("python_bin", "~/.local/share/uv/tools/piper-tts/bin/python")))
        r = self._add_row(g, r, "Python Binary:", self.ent_tts_py, "Path to the Python interpreter inside the piper-tts environment.")
        self.ent_tts_vdir = Gtk.Entry(text=str(tts.get("voices_dir", "~/ai/piper-voices")))
        r = self._add_row(g, r, "Voices Directory:", self.ent_tts_vdir, "Folder containing Piper .onnx voice models and .onnx.json metadata files.")
        self.ent_tts_lang = Gtk.Entry(text=str(tts.get("default_lang", "en")))
        r = self._add_row(g, r, "Default Language:", self.ent_tts_lang, "Fallback ISO 639-1 language code used when sentence language detection is uncertain (default: en).")
        voices = tts.get("voices", {"de": "de_DE-thorsten-high.onnx", "en": "en_US-lessac-medium.onnx"})
        self.ent_tts_voices = Gtk.Entry(text=", ".join(f"{k}={v}" for k, v in voices.items()))
        r = self._add_row(g, r, "Voices (lang=file.onnx):", self.ent_tts_voices, "Comma-separated ISO 639-1 language-to-ONNX mappings (e.g. de=de_DE-thorsten-high.onnx, en=en_US-lessac-medium.onnx).")

        self.chk_sx_en = Gtk.CheckButton(label="Enabled", active=bool(searx.get("enabled", True)))
        self.spn_sx_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.spn_sx_port.set_value(int(searx.get("port", 8888)))
        g = self._make_service_expander(vbox, "SearXNG Search", self.chk_sx_en, self.spn_sx_port, expanded=False)
        r = 0
        r = self._add_row(g, r, "Status:", self.chk_sx_en, "Enable or disable SearXNG Search in the Companion Services panel and tray menu.")
        self.ent_sx_lbl = Gtk.Entry(text=str(searx.get("label", "SearXNG Search")))
        r = self._add_row(g, r, "Label:", self.ent_sx_lbl, "Display name shown for SearXNG Search in the UI and tray menu.")
        r = self._add_row(g, r, "Port:", self.spn_sx_port, "TCP port for the local SearXNG metasearch instance (default: 8888).")
        self.ent_sx_dir = Gtk.Entry(text=str(searx.get("working_dir", "~/ai/searxng")))
        r = self._add_row(g, r, "Working Directory:", self.ent_sx_dir, "Installation directory of SearXNG (default: ~/ai/searxng).")
        self.ent_sx_py = Gtk.Entry(text=str(searx.get("python_bin", "~/ai/searxng/.venv/bin/python")))
        r = self._add_row(g, r, "Python Binary:", self.ent_sx_py, "Path to the Python interpreter inside the SearXNG virtual environment.")
        self.ent_sx_set = Gtk.Entry(text=str(searx.get("settings_path", "~/ai/searxng/settings.yml")))
        r = self._add_row(g, r, "Settings Path:", self.ent_sx_set, "Path to SearXNG settings.yml (auto-provisioned by websearch-run if missing).")
        self.ent_sx_sec = Gtk.Entry(text=str(searx.get("secret_key", "change-me-to-a-random-secret-key")))
        r = self._add_row(g, r, "Secret Key:", self.ent_sx_sec, "Cryptographic secret key written into SearXNG settings.yml.")
        self.nb.append_page(sw, Gtk.Label(label="Companion Services"))

    CUSTOM_PRESETS = {
        "comfyui": ("ComfyUI", 8188, "http://127.0.0.1:8188", "~/ai/ComfyUI/.venv/bin/python ~/ai/ComfyUI/main.py --listen 127.0.0.1 --port 8188"),
        "a1111": ("Automatic1111 WebUI", 7860, "http://127.0.0.1:7860", "~/ai/stable-diffusion-webui/webui.sh --api --port 7860"),
        "invokeai": ("InvokeAI", 9090, "http://127.0.0.1:9090", "~/ai/InvokeAI/.venv/bin/invokeai-web --port 9090"),
        "litellm": ("LiteLLM Proxy", 4000, "http://127.0.0.1:4000", "litellm --port 4000"),
        "mcpo": ("MCP OpenAPI Proxy", 8095, "http://127.0.0.1:8095", "uvx mcpo --port 8095"),
    }

    def _on_preset_changed(self, combo: Gtk.ComboBoxText):
        pid = combo.get_active_id()
        if not pid or pid not in self.CUSTOM_PRESETS:
            return
        existing = {r["id"].get_text().strip() for r in self.custom_rows}
        cid = pid
        n = 2
        while cid in existing:
            cid = f"{pid}_{n}"
            n += 1
        label, port, url, cmd = self.CUSTOM_PRESETS[pid]
        self._add_custom_entry(cid=cid, enabled=True, label=label, port=port, url=url, command=cmd, expanded=True)
        combo.set_active(0)

    def _build_custom_tab(self):
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=14, margin_end=14, margin_top=12, margin_bottom=12)
        top_bar = Gtk.Box(spacing=8)
        lbl_hint = Gtk.Label(label="Custom services ([services.custom.<id>]) for additional frontends or tools (Port = 0 if no TCP port).", xalign=0.0, hexpand=True)
        cmb_preset = Gtk.ComboBoxText()
        cmb_preset.append("", "Add Preset…")
        cmb_preset.append("comfyui", "ComfyUI (Port 8188)")
        cmb_preset.append("a1111", "Automatic1111 WebUI (Port 7860)")
        cmb_preset.append("invokeai", "InvokeAI (Port 9090)")
        cmb_preset.append("litellm", "LiteLLM Proxy (Port 4000)")
        cmb_preset.append("mcpo", "MCP OpenAPI Proxy (Port 8095)")
        cmb_preset.set_active(0)
        cmb_preset.connect("changed", self._on_preset_changed)
        btn_add = Gtk.Button(label="+ Empty Service")
        btn_add.connect("clicked", lambda *_: self._add_custom_entry(expanded=True))
        top_bar.pack_start(lbl_hint, True, True, 0)
        top_bar.pack_end(btn_add, False, False, 0)
        top_bar.pack_end(cmb_preset, False, False, 0)
        vbox.pack_start(top_bar, False, False, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.custom_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        sw.add(self.custom_list_box)
        vbox.pack_start(sw, True, True, 0)

        custom_root = self.cfg.get("services", {}).get("custom", {})
        if isinstance(custom_root, dict):
            for cid, raw in custom_root.items():
                if isinstance(raw, dict):
                    self._add_custom_entry(str(cid), bool(raw.get("enabled", True)), str(raw.get("label", cid)), int(raw.get("port", 0) or 0), str(raw.get("command", "")), url=str(raw.get("url", "") or "").strip(), expanded=False)
        self.nb.append_page(vbox, Gtk.Label(label="Custom Services"))

    def _add_custom_entry(self, cid: str = "", enabled: bool = True, label: str = "", port: int = 8090, command: str = "", url: str | None = None, expanded: bool = False):
        if url is None:
            url = f"http://127.0.0.1:{port}" if port > 0 else ""
        disp_title = f"{label or cid or 'New Custom Service'}  ({'Enabled' if enabled else 'Disabled'} • Port {port})"
        exp = Gtk.Expander(label=f"<b>{disp_title}</b>", expanded=expanded, use_markup=True)
        g = Gtk.Grid(row_spacing=8, column_spacing=12, margin_start=14, margin_end=8, margin_top=8, margin_bottom=6)
        exp.add(g)

        r = 0
        chk_en = Gtk.CheckButton(label="Enabled", active=enabled)
        btn_del = Gtk.Button(label="Remove")
        btn_del.set_image(Gtk.Image.new_from_icon_name("user-trash-symbolic", Gtk.IconSize.BUTTON))
        btn_del.set_always_show_image(True)
        status_box = Gtk.Box(spacing=8)
        status_box.pack_start(chk_en, True, True, 0)
        status_box.pack_end(btn_del, False, False, 0)
        r = self._add_row(g, r, "Status:", status_box, "Enable or disable this custom service, or remove it from config.toml.")

        ent_id = Gtk.Entry(text=cid, placeholder_text="id (e.g. comfyui)")
        r = self._add_row(g, r, "ID:", ent_id, "Unique alphanumeric section key used in [services.custom.<id>] and log filenames.")
        ent_lbl = Gtk.Entry(text=label, placeholder_text="Display Label")
        r = self._add_row(g, r, "Label:", ent_lbl, "Friendly display name shown in Companion Services, log tabs, and llm-tray.")
        spn_port = Gtk.SpinButton.new_with_range(0, 65535, 1)
        spn_port.set_value(port)
        r = self._add_row(g, r, "Port:", spn_port, "TCP port for socket health checks (1–65535), or 0 for background workers without a TCP port.")
        ent_url = Gtk.Entry(text=url, placeholder_text="Optional browser URL (e.g. http://127.0.0.1:8188)")
        r = self._add_row(g, r, "Launch URL:", ent_url, "Optional web UI URL; if set, a Launch button appears next to the service switch in the main window.")
        ent_cmd = Gtk.Entry(text=command, placeholder_text="Command (e.g. ~/ai/service/run.sh --port 8090)")
        r = self._add_row(g, r, "Command:", ent_cmd, "Shell command executed when starting this custom service (supports ~ and environment variables).")

        def _update_title(*_):
            st = "Enabled" if chk_en.get_active() else "Disabled"
            t = f"{ent_lbl.get_text().strip() or ent_id.get_text().strip() or 'New Custom Service'}  ({st} • Port {int(spn_port.get_value())})"
            exp.set_label(f"<b>{t}</b>")

        last_auto_url = [url if url == f"http://127.0.0.1:{port}" else ""]

        def _on_port_changed(*_):
            p_val = int(spn_port.get_value())
            cur_u = ent_url.get_text().strip()
            new_u = f"http://127.0.0.1:{p_val}" if p_val > 0 else ""
            if cur_u == last_auto_url[0]:
                ent_url.set_text(new_u)
                last_auto_url[0] = new_u
            _update_title()

        def _on_cmd_changed(*_):
            m = re.search(r"(?:--port(?:=|\s+)|-p\s+)(\d{1,5})\b", ent_cmd.get_text())
            if m:
                p_val = int(m.group(1))
                if 1 <= p_val <= 65535 and int(spn_port.get_value()) != p_val:
                    spn_port.set_value(p_val)

        ent_lbl.connect("changed", _update_title)
        ent_id.connect("changed", _update_title)
        spn_port.connect("value-changed", _on_port_changed)
        ent_cmd.connect("changed", _on_cmd_changed)
        chk_en.connect("toggled", _update_title)
        rec = {"expander": exp, "id": ent_id, "label": ent_lbl, "port": spn_port, "url": ent_url, "enabled": chk_en, "cmd": ent_cmd}
        self.custom_rows.append(rec)

        def _remove(_btn):
            if rec in self.custom_rows:
                self.custom_rows.remove(rec)
            self.custom_list_box.remove(exp)
            exp.destroy()

        btn_del.connect("clicked", _remove)
        self.custom_list_box.pack_start(exp, False, False, 0)
        exp.show_all()

    def _parse_voices(self) -> tuple[dict[str, str], str | None]:
        raw = self.ent_tts_voices.get_text().strip()
        if not raw:
            return {}, "Piper TTS voices mapping cannot be empty."
        out: dict[str, str] = {}
        for part in raw.split(","):
            part = part.strip()
            if not part:
                continue
            if "=" not in part:
                return {}, f"Invalid Piper voice entry '{part}' (expected lang=file.onnx)."
            k, v = part.split("=", 1)
            k, v = k.strip(), v.strip()
            if not k or not v:
                return {}, f"Invalid Piper voice entry '{part}'."
            out[k] = v
        return out, None

    def validate(self) -> tuple[list[str], list[str]]:
        errors: list[str] = []
        warnings: list[str] = []
        mdir = self.ent_models_dir.get_text().strip()
        if not mdir:
            errors.append("Models Directory cannot be empty.")
        elif not Path(_expand(mdir)).exists():
            warnings.append(f"Models Directory does not exist yet: {mdir}")
        if not self.ent_state_dir.get_text().strip():
            errors.append("State Directory cannot be empty.")
        warn_pct, crit_pct = int(self.spn_swap_warn.get_value()), int(self.spn_swap_crit.get_value())
        if warn_pct >= crit_pct:
            errors.append(f"Swap space Warning ({warn_pct}%) must be lower than Swap space Critical ({crit_pct}%).")
        llama_bin = self.ent_llama_bin.get_text().strip()
        if not llama_bin:
            errors.append("llama-server Binary cannot be empty.")
        elif not _cmd_exists(llama_bin):
            warnings.append(f"llama-server binary not found: {llama_bin}")
        _voices, v_err = self._parse_voices()
        if v_err:
            errors.append(v_err)

        used_ports: dict[int, list[str]] = {}
        def _reg_port(port: int, name: str):
            if port > 0:
                used_ports.setdefault(port, []).append(name)

        _reg_port(int(self.spn_llama_port.get_value()), "llama-server")
        if hasattr(self, "spn_web_port"):
            _reg_port(int(self.spn_web_port.get_value()), "Web UI")
        _reg_port(int(self.spn_webui_port.get_value()), "Open WebUI")
        _reg_port(int(self.spn_wh_port.get_value()), "Whisper STT")
        _reg_port(int(self.spn_tts_port.get_value()), "Piper TTS")
        _reg_port(int(self.spn_sx_port.get_value()), "SearXNG")

        seen_ids: set[str] = set()
        for idx, rec in enumerate(self.custom_rows, start=1):
            cid = rec["id"].get_text().strip()
            cmd = rec["cmd"].get_text().strip()
            lbl = rec["label"].get_text().strip() or cid or f"Custom #{idx}"
            port = int(rec["port"].get_value())
            if not cid:
                errors.append(f"Custom service #{idx}: ID cannot be empty.")
            elif not all(c.isalnum() or c in ("_", "-") for c in cid):
                errors.append(f"Custom service '{cid}': ID may only contain letters, digits, '_' or '-'.")
            elif cid in seen_ids:
                errors.append(f"Duplicate custom service ID: '{cid}'.")
            else:
                seen_ids.add(cid)
            if not cmd:
                errors.append(f"Custom service '{lbl}': Command cannot be empty.")
            elif rec["enabled"].get_active() and not _cmd_exists(cmd):
                warnings.append(f"Custom service '{lbl}': executable not found ({shlex.split(cmd)[0]}).")
            _reg_port(port, f"Custom ({lbl})")

        for port, owners in used_ports.items():
            if len(owners) > 1:
                errors.append(f"Port conflict on :{port} between {', '.join(owners)}.")
        if self.chk_webui_en.get_active() and not _cmd_exists(self.ent_webui_cmd.get_text()):
            warnings.append("Open WebUI is enabled, but its command executable was not found.")
        if self.chk_wh_en.get_active() and not _cmd_exists(self.ent_wh_bin.get_text()):
            warnings.append("Whisper STT is enabled, but its binary was not found.")
        return errors, warnings

    def _serialize_toml(self) -> str:
        gen_old = self.cfg.get("general", {})
        voices, _ = self._parse_voices()
        lines = [
            "# llm-cc configuration file", "", "[general]",
            f"models_dir = {_toml_quote(self.ent_models_dir.get_text().strip())}",
            f"state_dir = {_toml_quote(self.ent_state_dir.get_text().strip())}",
            f"refresh_interval_ms = {int(self.spn_refresh.get_value())}",
            f"include_free_swap = {'true' if bool(gen_old.get('include_free_swap', False)) else 'false'}",
            f"swap_warn_percent = {int(self.spn_swap_warn.get_value())}",
            f"swap_crit_percent = {int(self.spn_swap_crit.get_value())}",
            f"remember_window_size = {'true' if self.chk_rem_win.get_active() else 'false'}",
        ]
        for k in ("window_width", "window_height", "paned_position", "logs_collapsed", "model_conf_expanded"):
            if k in gen_old:
                v = gen_old[k]
                if isinstance(v, bool):
                    lines.append(f"{k} = {'true' if v else 'false'}")
                elif isinstance(v, int):
                    lines.append(f"{k} = {v}")
        if hasattr(self, "ent_web_host"):
            web_old = self.cfg.get("web", {})
            lines.extend(["", "[web]", f"host = {_toml_quote(self.ent_web_host.get_text().strip() or '127.0.0.1')}", f"port = {int(self.spn_web_port.get_value())}", f"token = {_toml_quote(self.ent_web_tok.get_text().strip())}", f"theme = {_toml_quote(self.cmb_web_theme.get_active_id() or 'system')}"])
            ct = web_old.get("custom_theme") if isinstance(web_old, dict) else None
            if isinstance(ct, dict) and ct:
                lines.extend(["", "[web.custom_theme]"] + [f"{ck} = {_toml_quote(str(cv))}" for ck, cv in ct.items()])
        if self.ent_browser_lbl.get_text().strip():
            lines.append(f"browser_label = {_toml_quote(self.ent_browser_lbl.get_text().strip())}")
        if self.ent_browser_url.get_text().strip():
            lines.append(f"browser_url = {_toml_quote(self.ent_browser_url.get_text().strip())}")

        lines.extend([
            "", "[llama]",
            f"binary = {_toml_quote(self.ent_llama_bin.get_text().strip())}",
            f"host = {_toml_quote(self.ent_llama_host.get_text().strip() or '0.0.0.0')}",
            f"port = {int(self.spn_llama_port.get_value())}",
            f"alias = {_toml_quote(self.ent_llama_alias.get_text().strip() or 'llm-cc')}",
            f"default_ctx_size = {int(self.spn_ctx.get_value())}",
            f"default_temp = {self.spn_temp.get_value():.2f}",
            f"default_top_p = {self.spn_top_p.get_value():.2f}",
            f"default_top_k = {int(self.spn_top_k.get_value())}",
            f"default_min_p = {self.spn_min_p.get_value():.2f}",
            f"default_cache_reuse = {int(self.spn_cache.get_value())}",
            f"global_extra_args = {_toml_quote(self.ent_llama_args.get_text().strip())}",
            f"router_models_max = {int(self.spn_router_max.get_value())}",
            f"router_memory_margin_mib = {int(self.spn_router_mem_margin.get_value())}",
            "", "[services.ui.open-webui]",
            f"enabled = {'true' if self.chk_webui_en.get_active() else 'false'}",
            f"label = {_toml_quote(self.ent_webui_lbl.get_text().strip() or 'Open WebUI')}",
            f"port = {int(self.spn_webui_port.get_value())}",
            f"command = {_toml_quote(self.ent_webui_cmd.get_text().strip())}",
            "", "[services.stt.whisper]",
            f"enabled = {'true' if self.chk_wh_en.get_active() else 'false'}",
            f"label = {_toml_quote(self.ent_wh_lbl.get_text().strip() or 'Whisper Speech-to-Text')}",
            f"port = {int(self.spn_wh_port.get_value())}",
            f"binary = {_toml_quote(self.ent_wh_bin.get_text().strip())}",
            f"host = {_toml_quote(self.ent_wh_host.get_text().strip() or '0.0.0.0')}",
            f"model = {_toml_quote(self.ent_wh_model.get_text().strip())}",
            f"language = {_toml_quote(self.ent_wh_lang.get_text().strip() or 'auto')}",
            f"extra_args = {_toml_quote(self.ent_wh_args.get_text().strip())}",
            "", "[services.tts.piper]",
            f"enabled = {'true' if self.chk_tts_en.get_active() else 'false'}",
            f"label = {_toml_quote(self.ent_tts_lbl.get_text().strip() or 'Piper Text-to-Speech')}",
            f"port = {int(self.spn_tts_port.get_value())}",
            f"host = {_toml_quote(self.ent_tts_host.get_text().strip() or '127.0.0.1')}",
            f"python_bin = {_toml_quote(self.ent_tts_py.get_text().strip())}",
            f"voices_dir = {_toml_quote(self.ent_tts_vdir.get_text().strip())}",
            f"default_lang = {_toml_quote(self.ent_tts_lang.get_text().strip() or 'en')}",
            "", "[services.tts.piper.voices]",
        ])
        for k, v in voices.items():
            lines.append(f"{k} = {_toml_quote(v)}")
        lines.extend([
            "", "[services.search.searxng]",
            f"enabled = {'true' if self.chk_sx_en.get_active() else 'false'}",
            f"label = {_toml_quote(self.ent_sx_lbl.get_text().strip() or 'SearXNG Search')}",
            f"port = {int(self.spn_sx_port.get_value())}",
            f"working_dir = {_toml_quote(self.ent_sx_dir.get_text().strip())}",
            f"python_bin = {_toml_quote(self.ent_sx_py.get_text().strip())}",
            f"settings_path = {_toml_quote(self.ent_sx_set.get_text().strip())}",
            f"secret_key = {_toml_quote(self.ent_sx_sec.get_text().strip())}",
        ])
        for rec in self.custom_rows:
            cid = rec["id"].get_text().strip()
            lines.extend([
                "", f"[services.custom.{cid}]",
                f"enabled = {'true' if rec['enabled'].get_active() else 'false'}",
                f"label = {_toml_quote(rec['label'].get_text().strip() or cid)}",
                f"port = {int(rec['port'].get_value())}",
                *( [f"url = {_toml_quote(rec['url'].get_text().strip())}"] if rec["url"].get_text().strip() else [] ),
                f"command = {_toml_quote(rec['cmd'].get_text().strip())}",
            ])
        return "\n".join(lines) + "\n"

