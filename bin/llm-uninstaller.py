#!/usr/bin/env python3
"""Transparent interactive GTK3 uninstaller for llm-cc companion services."""


import importlib.util
from pathlib import Path
import shutil
import subprocess

try:
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
except ImportError:
    gi = GLib = Gtk = None  # type: ignore

def _load_common():
    p = Path(__file__).resolve().parent / "llm-installer-common.py"
    if not p.exists():
        p = Path.home() / ".local/share/llm-cc/llm-installer-common.py"
    spec = importlib.util.spec_from_file_location("llm_installer_common", p)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod

common = _load_common()
llm_config = common.llm_config

TITLES = {
    "webui": "Open WebUI",
    "tts": "Piper Text-to-Speech",
    "whisper": "Whisper Speech-to-Text",
    "searxng": "SearXNG Search",
}

DATA_CHECKBOX_LABELS = {
    "webui": "Also delete Open WebUI user data & chat database (~/.local/share/open-webui)",
    "tts": "Also delete downloaded Piper voice files",
    "whisper": "Also delete downloaded Whisper models (~/ai/whisper-models)",
    "searxng": "Also delete SearXNG repository & settings directory",
}

def remove_toml_sections(prefixes: tuple[str, ...]):
    cfg_file = llm_config.ensure_config()
    lines = cfg_file.read_text(encoding="utf-8").splitlines() if cfg_file.exists() else []
    out: list[str] = []
    skip = False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].strip()
            skip = any(sec == p or sec.startswith(p + ".") for p in prefixes)
        if not skip:
            out.append(line)
    while out and not out[-1].strip():
        out.pop()
    cfg_file.write_text(("\n".join(out) + "\n") if out else "", encoding="utf-8")

def _collect_targets(key: str, scfg: dict, include_data: bool) -> tuple[list[Path], list[list[str]]]:
    paths: list[Path] = []
    cmds: list[list[str]] = []
    uv_bin = common.find_uv()

    if key == "webui":
        uv_dir = Path.home() / ".local/share/uv/tools/open-webui"
        venv_dir = Path.home() / ".local/share/llm-cc/venvs/open-webui"
        if uv_bin and uv_dir.exists():
            cmds.append([uv_bin, "tool", "uninstall", "open-webui"])
        elif uv_dir.exists():
            paths.append(uv_dir)
        if venv_dir.exists():
            paths.append(venv_dir)
        shim = Path.home() / ".local/bin/open-webui"
        if shim.is_symlink() and not shim.exists():
            paths.append(shim)
        if include_data:
            data_dir = Path.home() / ".local/share/open-webui"
            if data_dir.exists():
                paths.append(data_dir)

    elif key == "tts":
        uv_dir = Path.home() / ".local/share/uv/tools/piper-tts"
        venv_dir = Path.home() / ".local/share/llm-cc/venvs/piper-tts"
        if uv_bin and uv_dir.exists():
            cmds.append([uv_bin, "tool", "uninstall", "piper-tts"])
        elif uv_dir.exists():
            paths.append(uv_dir)
        if venv_dir.exists():
            paths.append(venv_dir)
        shim = Path.home() / ".local/bin/piper"
        if shim.is_symlink() and not shim.exists():
            paths.append(shim)
        if include_data:
            vdir = Path(llm_config.expand(scfg.get("voices_dir", "~/ai/piper-voices")))
            if vdir.exists():
                paths.append(vdir)

    elif key == "whisper":
        venv_dir = Path.home() / ".local/share/llm-cc/venvs/whisper"
        wrapper = Path.home() / ".local/bin/whisper-server"
        if venv_dir.exists():
            paths.append(venv_dir)
        if wrapper.exists():
            try:
                if b"llm-cc-faster-whisper-wrapper" in wrapper.read_bytes()[:128]:
                    paths.append(wrapper)
            except OSError:
                pass
        if include_data:
            mdir = Path(llm_config.expand("~/ai/whisper-models"))
            if mdir.exists():
                paths.append(mdir)

    elif key == "searxng":
        wdir = Path(llm_config.expand(scfg.get("working_dir", "~/ai/searxng")))
        if wdir.exists():
            paths.append(wdir if include_data else (wdir / ".venv"))

    return [p for p in paths if p.exists()], cmds

def describe_uninstall(service_key: str, scfg: dict, include_data: bool) -> dict:
    paths, cmds = _collect_targets(service_key, scfg, include_data)
    managed_paths, _ = _collect_targets(service_key, scfg, include_data=False)
    sec = common.llm_config.get_service_section(service_key)
    external_only = not cmds and not managed_paths
    lines = ["Planned removal actions:"]
    lines += [f"• Run: {' '.join(c)}" for c in cmds]
    lines += [f"• Delete: {p}" for p in paths]
    if external_only:
        lines.append("• Keep external/system-wide installation untouched (only llm-cc config will be removed)")
    lines.append(f"• Remove [{sec}]{f' and [{sec}.voices]' if service_key == 'tts' else ''} from ~/.config/llm-cc/config.toml")
    return {"key": service_key, "title": f"Uninstall {TITLES.get(service_key, service_key)}", "has_data_option": service_key in DATA_CHECKBOX_LABELS, "data_label": DATA_CHECKBOX_LABELS.get(service_key, "Also delete service data directory"), "cmds": [" ".join(c) for c in cmds], "paths": [str(p) for p in paths], "external_only": external_only, "lines": lines}

def open_uninstaller_dialog(parent: Gtk.Window | None, service_key: str, on_uninstalled=None) -> bool:
    cfg = llm_config.load_config()
    scfg = common.llm_config.get_service_cfg(cfg, service_key)
    title = f"Uninstall {TITLES.get(service_key, service_key)}"

    dlg = Gtk.Dialog(title=title, transient_for=parent, modal=True, destroy_with_parent=True, use_header_bar=True)
    dlg.set_default_size(620, 400)
    box = dlg.get_content_area()
    box.set_spacing(10)
    for s, px in (("start", 14), ("end", 14), ("top", 12), ("bottom", 10)):
        getattr(box, f"set_margin_{s}")(px)

    hdr = Gtk.Label()
    hdr.set_markup(f"<b><big>{GLib.markup_escape_text(title)}</big></b>")
    hdr.set_xalign(0.0)
    box.pack_start(hdr, False, False, 0)

    chk_data = Gtk.CheckButton(label=DATA_CHECKBOX_LABELS.get(service_key, "Also delete service data directory"))
    chk_data.set_active(False)
    if service_key in DATA_CHECKBOX_LABELS:
        box.pack_start(chk_data, False, False, 0)

    scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
    tv = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    buf = tv.get_buffer()
    scroll.add(tv)
    box.pack_start(scroll, True, True, 0)

    def refresh_preview(*_a):
        paths, cmds = _collect_targets(service_key, scfg, chk_data.get_active())
        lines = ["Planned removal actions:"]
        for c in cmds:
            lines.append(f"• Run: {' '.join(c)}")
        for p in paths:
            lines.append(f"• Delete: {p}")
        managed_paths, _ = _collect_targets(service_key, scfg, include_data=False)
        if not cmds and not managed_paths:
            lines.append("• Keep external/system-wide installation untouched (only llm-cc config will be removed)")
        sec = common.llm_config.get_service_section(service_key)
        if service_key == "tts":
            lines.append(f"• Remove [{sec}] and [{sec}.voices] from ~/.config/llm-cc/config.toml")
        else:
            lines.append(f"• Remove [{sec}] from ~/.config/llm-cc/config.toml")
        buf.set_text("\n".join(lines))

    chk_data.connect("toggled", refresh_preview)
    refresh_preview()

    dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
    btn_del = dlg.add_button("Uninstall", Gtk.ResponseType.OK)
    btn_del.get_style_context().add_class("destructive-action")

    dlg.show_all()
    resp = dlg.run()
    include_data = chk_data.get_active()
    dlg.destroy()
    if resp != Gtk.ResponseType.OK:
        return False

    paths, cmds = _collect_targets(service_key, scfg, include_data)
    for c in cmds:
        subprocess.run(c, check=False)
    for p in paths:
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)
    remove_toml_sections((common.llm_config.get_service_section(service_key),))
    if callable(on_uninstalled):
        on_uninstalled(service_key)
    return True
