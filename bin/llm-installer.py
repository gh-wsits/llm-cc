#!/usr/bin/env python3
"""Transparent interactive GTK3 installer for llm-cc companion services."""


import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango


def _load_mod(name: str, filename: str):
    p = Path(__file__).resolve().parent / filename
    if not p.exists():
        p = Path.home() / '.local/share/llm-cc' / filename
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


common = _load_mod("llm_installer_common", "llm-installer-common.py")
runner_mod = _load_mod("llm_installer_runner", "llm-installer-runner.py")
tasks = _load_mod("llm_installer_tasks", "llm-installer-tasks.py")
llm_config = common.llm_config


class ServiceInstallerDialog:
    TITLES = {
        "webui": "Open WebUI",
        "tts": "Piper Text-to-Speech",
        "whisper": "Whisper Speech-to-Text",
        "searxng": "SearXNG Search",
    }

    def __init__(self, parent: Gtk.Window | None, service_key: str, on_installed=None):
        self.parent = parent
        self.service_key = service_key
        self.on_installed = on_installed
        self.cfg = llm_config.load_config()
        self.scfg = common.llm_config.get_service_cfg(self.cfg, service_key)

        self._proc: subprocess.Popen | None = None
        self._cancel_requested = False
        self._running = False
        self._succeeded = False

        self.uv_path = common.find_uv()
        self.native_whisper = common.detect_native_whisper(self.scfg)
        self.voice_checks: dict[str, Gtk.CheckButton] = {}
        self.quality_combo: Gtk.ComboBoxText | None = None
        self.lbl_quality_hint: Gtk.Label | None = None
        self.default_lang_combo: Gtk.ComboBoxText | None = None
        self.whisper_model_combo: Gtk.ComboBoxText | None = None
        self.radio_use_uv: Gtk.RadioButton | None = None
        self.radio_use_venv: Gtk.RadioButton | None = None
        self.chk_auto_start: Gtk.CheckButton | None = None
        self._build_ui()

    def _build_ui(self):
        title = f"Install {self.TITLES.get(self.service_key, self.service_key)}"
        self.dialog = Gtk.Dialog(
            title=title, transient_for=self.parent,
            modal=True, destroy_with_parent=True,
            use_header_bar=True,
        )
        self.dialog.set_default_size(740, 620)
        self.dialog.connect("delete-event", self._on_delete_event)

        content = self.dialog.get_content_area()
        content.set_spacing(10)
        for side, px in (("start", 14), ("end", 14), ("top", 12), ("bottom", 10)):
            getattr(content, f"set_margin_{side}")(px)

        header = Gtk.Label()
        header.set_markup(f"<b><big>{GLib.markup_escape_text(title)}</big></b>")
        header.set_xalign(0.0)
        content.pack_start(header, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        content.pack_start(self.stack, True, True, 0)

        self.stack.add_named(self._build_review_page(), "review")
        self.stack.add_named(self._build_progress_page(), "progress")
        self.stack.set_visible_child_name("review")

        self.btn_cancel = self.dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.btn_cancel.connect("clicked", self._on_cancel_clicked)
        self.btn_start = self.dialog.add_button("Start Installation", Gtk.ResponseType.APPLY)
        self.btn_start.get_style_context().add_class("suggested-action")
        self.btn_start.connect("clicked", self._on_start_clicked)
        self.btn_close = self.dialog.add_button("Close", Gtk.ResponseType.OK)
        self.btn_close.set_no_show_all(True)
        self.btn_close.connect("clicked", lambda *_: self.dialog.response(Gtk.ResponseType.OK))
        self._refresh_plan()

    def _framed_box(self, title_markup: str) -> tuple[Gtk.Frame, Gtk.Box]:
        frame = Gtk.Frame()
        lw = Gtk.Label()
        lw.set_markup(title_markup)
        frame.set_label_widget(lw)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for side, px in (("start", 10), ("end", 10), ("top", 6), ("bottom", 8)):
            getattr(box, f"set_margin_{side}")(px)
        frame.add(box)
        return frame, box

    def _build_review_page(self) -> Gtk.Widget:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_end(6)
        scroll.add(box)

        env_frame, env_box = self._framed_box("<b>1. Python Environment Method</b>")
        if self.uv_path:
            lbl = Gtk.Label(label=f"Detected 'uv' at {self.uv_path}. Isolated environments will be managed via uv.")
            lbl.set_xalign(0.0)
            lbl.set_line_wrap(True)
            env_box.pack_start(lbl, False, False, 0)
        else:
            info = Gtk.Label(label="'uv' is not installed yet. Choose how Python packages should be installed:")
            info.set_xalign(0.0)
            info.set_line_wrap(True)
            env_box.pack_start(info, False, False, 0)
            self.radio_use_uv = Gtk.RadioButton.new_with_label_from_widget(
                None, "Install 'uv' to ~/.local/bin/uv (Recommended, fast & isolated)"
            )
            self.radio_use_venv = Gtk.RadioButton.new_with_label_from_widget(
                self.radio_use_uv, "Use built-in 'python3 -m venv' in ~/.local/share/llm-cc/venvs"
            )
            self.radio_use_uv.set_active(True)
            self.radio_use_uv.connect("toggled", lambda *_: self._refresh_plan())
            env_box.pack_start(self.radio_use_uv, False, False, 0)
            env_box.pack_start(self.radio_use_venv, False, False, 0)
        box.pack_start(env_frame, False, False, 0)

        if self.service_key == "tts":
            box.pack_start(self._build_tts_options(), False, False, 0)
        elif self.service_key == "whisper":
            box.pack_start(self._build_whisper_options(), False, False, 0)

        plan_frame, plan_box = self._framed_box("<b>Planned Changes on Your System</b>")
        ps = Gtk.ScrolledWindow()
        ps.set_min_content_height(185)
        ps.set_shadow_type(Gtk.ShadowType.IN)
        self.plan_view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        for side, px in (("left", 8), ("right", 8), ("top", 6), ("bottom", 6)):
            getattr(self.plan_view, f"set_{side}_margin")(px)
        self.plan_buf = self.plan_view.get_buffer()
        ps.add(self.plan_view)
        plan_box.pack_start(ps, True, True, 0)
        box.pack_start(plan_frame, True, True, 0)

        self.chk_auto_start = Gtk.CheckButton(label="Start service after installation")
        self.chk_auto_start.set_active(True)
        box.pack_start(self.chk_auto_start, False, False, 0)
        return scroll

    def _build_tts_options(self) -> Gtk.Widget:
        frame, vbox = self._framed_box("<b>2. Voice Quality &amp; Language Selection</b>")

        q_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        q_row.pack_start(Gtk.Label(label="Global Voice Quality:"), False, False, 0)
        self.quality_combo = Gtk.ComboBoxText()
        for qkey, (qtitle, _qdesc) in common.QUALITY_INFO.items():
            self.quality_combo.append(qkey, qtitle)
        self.quality_combo.set_active_id("medium")
        self.quality_combo.connect("changed", lambda *_: self._refresh_plan())
        q_row.pack_start(self.quality_combo, True, True, 0)
        vbox.pack_start(q_row, False, False, 0)

        self.lbl_quality_hint = Gtk.Label()
        self.lbl_quality_hint.set_xalign(0.0)
        self.lbl_quality_hint.set_line_wrap(True)
        vbox.pack_start(self.lbl_quality_hint, False, False, 0)

        for v in common.PIPER_VOICE_CATALOG:
            cb = Gtk.CheckButton(label=f"{v['label']}  [available: {', '.join(v['qualities'])}]")
            cb.set_active(v["default"])
            cb.connect("toggled", lambda *_: self._refresh_plan())
            self.voice_checks[v["id"]] = cb
            vbox.pack_start(cb, False, False, 0)

        l_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        l_row.pack_start(Gtk.Label(label="Fallback Language:"), False, False, 0)
        self.default_lang_combo = Gtk.ComboBoxText()
        for code, label in common.LANGUAGE_LABELS.items():
            self.default_lang_combo.append(code, label)
        configured_default = str(self.scfg.get("default_lang", "de")).lower()
        self.default_lang_combo.set_active_id(configured_default if configured_default in common.LANGUAGE_LABELS else "de")
        self.default_lang_combo.connect("changed", lambda *_: self._refresh_plan())
        l_row.pack_start(self.default_lang_combo, False, False, 0)
        vbox.pack_start(l_row, False, False, 0)
        return frame

    def _build_whisper_options(self) -> Gtk.Widget:
        frame, vbox = self._framed_box("<b>2. Whisper Backend &amp; Model</b>")
        msg = (
            f"Native 'whisper-server' found at {self.native_whisper} (only model download needed)."
            if self.native_whisper else
            "No native 'whisper-server' found. A Python wrapper (faster-whisper) will be installed to ~/.local/bin/whisper-server (no cmake needed)."
        )
        lbl = Gtk.Label(label=msg)
        lbl.set_xalign(0.0)
        lbl.set_line_wrap(True)
        vbox.pack_start(lbl, False, False, 0)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.pack_start(Gtk.Label(label="Whisper Model:"), False, False, 0)
        self.whisper_model_combo = Gtk.ComboBoxText()
        for m in common.WHISPER_MODELS:
            self.whisper_model_combo.append(m["key"], m["label"])
        self.whisper_model_combo.set_active_id("large-v3-turbo")
        self.whisper_model_combo.connect("changed", lambda *_: self._refresh_plan())
        row.pack_start(self.whisper_model_combo, True, True, 0)
        vbox.pack_start(row, False, False, 0)
        return frame

    def _build_progress_page(self) -> Gtk.Widget:
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.lbl_step = Gtk.Label(label="Preparing installation...")
        self.lbl_step.set_xalign(0.0)
        vbox.pack_start(self.lbl_step, False, False, 0)
        self.progress = Gtk.ProgressBar(show_text=True)
        vbox.pack_start(self.progress, False, False, 0)
        scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log_view.modify_font(Pango.FontDescription("Monospace 9"))
        self.log_buf = self.log_view.get_buffer()
        scroll.add(self.log_view)
        vbox.pack_start(scroll, True, True, 0)
        return vbox

    def _will_use_uv(self) -> bool:
        return bool(self.uv_path or (self.radio_use_uv and self.radio_use_uv.get_active()))

    def _selected_voices(self) -> list[dict]:
        return [v for v in common.PIPER_VOICE_CATALOG if self.voice_checks.get(v["id"]) and self.voice_checks[v["id"]].get_active()]

    def _refresh_plan(self):
        use_uv = self._will_use_uv()
        lines: list[str] = []
        if not self.uv_path and use_uv:
            lines.append("• Install 'uv' package manager into ~/.local/bin/uv")

        if self.service_key == "webui":
            port = int(self.scfg.get("port", 3000))
            loc = "~/.local/share/uv/tools/open-webui" if use_uv else "~/.local/share/llm-cc/venvs/open-webui"
            lines.append(f"• Install 'open-webui' into {loc}")
            lines.append(f"• Configure [services.ui.open-webui] in ~/.config/llm-cc/config.toml (port {port})")

        elif self.service_key == "tts":
            q = self.quality_combo.get_active_id() if self.quality_combo else "medium"
            if self.lbl_quality_hint and q in common.QUALITY_INFO:
                self.lbl_quality_hint.set_markup(f"<i>{GLib.markup_escape_text(common.QUALITY_INFO[q][1])}</i>")
            sel = self._selected_voices()
            loc = "~/.local/share/uv/tools/piper-tts" if use_uv else "~/.local/share/llm-cc/venvs/piper-tts"
            lines.append(f"• Install Piper TTS + local API dependencies into {loc}")
            lines.append(f"• Download {len(sel)} voice(s) into {self.scfg.get('voices_dir', '~/ai/piper-voices')}:")
            for v in sel:
                resolved_q, fname, _ = common.resolve_voice_artifact(v, q)
                note = "" if resolved_q == q else f" (fallback: {resolved_q})"
                lines.append(f"    - {fname}{note}")
            lines.append("• Configure [services.tts.piper] and [services.tts.piper.voices] in config.toml")

        elif self.service_key == "whisper":
            mkey = self.whisper_model_combo.get_active_id() if self.whisper_model_combo else "large-v3-turbo"
            if self.native_whisper:
                lines.append(f"• Download GGML model '{mkey}' into ~/ai/whisper-models/")
            else:
                lines.append("• Install 'faster-whisper' server wrapper into ~/.local/bin/whisper-server")
                lines.append(f"• Download Whisper '{mkey}' weights into ~/ai/whisper-models/hf-cache")
            lines.append("• Configure [services.stt.whisper] in ~/.config/llm-cc/config.toml")

        elif self.service_key == "searxng":
            wdir = self.scfg.get("working_dir", "~/ai/searxng")
            lines.append(f"• Clone SearXNG into {wdir} and create {wdir}/.venv")
            lines.append(f"• Generate {wdir}/settings.yml with JSON search format & random secret_key")
            lines.append("• Configure [services.search.searxng] in ~/.config/llm-cc/config.toml")

        lines.append("\nAll changes stay strictly inside your home directory (no root/sudo required).")
        self.plan_buf.set_text("\n".join(lines))
        self.btn_start.set_sensitive(len(self._selected_voices()) > 0 if self.service_key == "tts" else True)

    def _append_log(self, text: str):
        def _do():
            self.log_buf.insert(self.log_buf.get_end_iter(), text)
            self.log_view.scroll_to_iter(self.log_buf.get_end_iter(), 0.0, False, 0.0, 1.0)
            return False
        GLib.idle_add(_do)

    def _set_status(self, step_text: str, fraction: float | None = None):
        def _do():
            self.lbl_step.set_text(step_text)
            if fraction is not None:
                self.progress.set_fraction(max(0.0, min(1.0, fraction)))
                self.progress.set_text(f"{int(fraction * 100)}%")
            return False
        GLib.idle_add(_do)

    def _worker(self, use_uv: bool, q: str, voices: list[dict], def_lang: str, w_model: str):
        runner = runner_mod.InstallRunner(
            log_cb=self._append_log, status_cb=self._set_status,
            proc_cb=lambda p: setattr(self, "_proc", p),
            is_cancelled_cb=lambda: self._cancel_requested,
        )
        try:
            if self.service_key == "webui":
                tasks.install_webui(runner, self.scfg, use_uv)
            elif self.service_key == "tts":
                tasks.install_tts(runner, self.scfg, use_uv, voices, q, def_lang)
            elif self.service_key == "whisper":
                tasks.install_whisper(runner, self.scfg, use_uv, w_model)
            elif self.service_key == "searxng":
                tasks.install_searxng(runner, self.scfg, use_uv)
            self._succeeded = True
            self._set_status("Installation completed successfully.", 1.0)
            self._append_log("\n=== Installation finished successfully! ===\n")
        except Exception as exc:
            self._set_status(f"Installation stopped: {exc}", None)
            self._append_log(f"\n[ERROR] {exc}\n")
        finally:
            self._running = False
            GLib.idle_add(self._on_finished)

    def _on_finished(self):
        self.btn_cancel.hide()
        self.btn_start.hide()
        self.btn_close.show()
        if self._succeeded and callable(self.on_installed):
            auto_start = bool(self.chk_auto_start and self.chk_auto_start.get_active())
            try:
                self.on_installed(self.service_key, auto_start)
            except TypeError:
                self.on_installed(self.service_key)
        return False

    def _on_start_clicked(self, *_args):
        use_uv = self._will_use_uv()
        q = self.quality_combo.get_active_id() if self.quality_combo else "medium"
        voices = self._selected_voices()
        def_lang = self.default_lang_combo.get_active_id() if self.default_lang_combo else "de"
        w_model = self.whisper_model_combo.get_active_id() if self.whisper_model_combo else "large-v3-turbo"
        self._running, self._cancel_requested = True, False
        self.btn_start.set_sensitive(False)
        self.stack.set_visible_child_name("progress")
        threading.Thread(target=self._worker, args=(use_uv, q, voices, def_lang, w_model), daemon=True).start()

    def _on_cancel_clicked(self, *_args):
        if not self._running:
            self.dialog.response(Gtk.ResponseType.CANCEL)
            return
        self._cancel_requested = True
        self.btn_cancel.set_sensitive(False)
        self._set_status("Cancelling installation...", None)
        if self._proc and self._proc.poll() is None:
            try:
                os.killpg(os.getpgid(self._proc.pid), signal.SIGTERM)
            except OSError:
                pass

    def _on_delete_event(self, *_args):
        if self._running:
            self._on_cancel_clicked()
            return True
        return False

    def run(self) -> bool:
        self.dialog.show_all()
        self.btn_close.hide()
        while True:
            resp = self.dialog.run()
            if resp == Gtk.ResponseType.APPLY:
                continue
            if resp == Gtk.ResponseType.CANCEL and self._running:
                continue
            break
        self.dialog.destroy()
        return self._succeeded

def open_installer_dialog(parent: Gtk.Window | None, service_key: str, on_installed=None) -> bool:
    return ServiceInstallerDialog(parent=parent, service_key=service_key, on_installed=on_installed).run()

if __name__ == "__main__":
    open_installer_dialog(None, sys.argv[1] if len(sys.argv) > 1 else "tts")
