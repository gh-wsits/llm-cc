#!/usr/bin/env python3
"""Service-specific installation tasks for llm-gui."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import secrets


def _load_mod(name: str, filename: str):
    p = Path(__file__).resolve().parent / filename
    if not p.exists():
        p = Path.home() / '.local/share/llm-gui' / filename
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


common = _load_mod("llm_installer_common", "llm-installer-common.py")
llm_config = common.llm_config


def install_webui(runner, scfg: dict, use_uv: bool):
    port = int(scfg.get("port", 3000))
    if use_uv:
        uv_bin = runner.ensure_uv()
        runner.status("Installing Open WebUI via uv tool...", 0.35)
        runner.run_cmd([uv_bin, "tool", "install", "--force", "--upgrade", "open-webui"])
        bin_path = "~/.local/share/uv/tools/open-webui/bin/open-webui"
    else:
        venv_dir = Path.home() / ".local/share/llm-gui/venvs/open-webui"
        runner.status("Creating virtual environment for Open WebUI...", 0.25)
        runner.create_venv(venv_dir, use_uv=False)
        runner.status("Installing Open WebUI packages...", 0.45)
        runner.pip_install(venv_dir, ["open-webui"], use_uv=False)
        bin_path = "~/.local/share/llm-gui/venvs/open-webui/bin/open-webui"

    runner.status("Updating config.toml...", 0.92)
    common.upsert_toml_section(common.llm_config.get_service_section("webui"), {
        "enabled": "true",
        "label": common.toml_str(scfg.get("label", "Open WebUI")),
        "port": str(port),
        "command": common.toml_str(f"{bin_path} serve --port {port}"),
    })


def install_tts(runner, scfg: dict, use_uv: bool, selected_voices: list[dict], quality: str, default_lang: str):
    port = int(scfg.get("port", 8082))
    host = str(scfg.get("host", "127.0.0.1"))
    voices_dir_str = str(scfg.get("voices_dir", "~/ai/piper-voices"))
    voices_dir = Path(llm_config.expand(voices_dir_str))
    pkgs = ["piper-tts", "fastapi", "uvicorn", "lingua-language-detector"]

    if use_uv:
        uv_bin = runner.ensure_uv()
        runner.status("Installing Piper TTS & FastAPI server via uv tool...", 0.30)
        runner.run_cmd([
            uv_bin, "tool", "install", "--force", "--upgrade", "piper-tts",
            "--with", "fastapi", "--with", "uvicorn", "--with", "lingua-language-detector",
        ])
        py_cfg_val = "~/.local/share/uv/tools/piper-tts/bin/python"
    else:
        venv_dir = Path.home() / ".local/share/llm-gui/venvs/piper-tts"
        runner.status("Creating virtual environment for Piper TTS...", 0.20)
        runner.create_venv(venv_dir, use_uv=False)
        runner.status("Installing Piper TTS packages...", 0.35)
        runner.pip_install(venv_dir, pkgs, use_uv=False)
        py_cfg_val = "~/.local/share/llm-gui/venvs/piper-tts/bin/python"

    base_url = "https://huggingface" + ".co/rhasspy/piper-voices/resolve/main"
    voice_map: dict[str, str] = {}
    total_v = max(1, len(selected_voices))
    for idx, v in enumerate(selected_voices):
        _q, fname, subpath = common.resolve_voice_artifact(v, quality)
        runner.status(f"Downloading voice {idx + 1}/{total_v}: {fname}...", 0.50 + 0.38 * (idx / total_v))
        runner.download_file(f"{base_url}/{subpath}?download=true", voices_dir / fname, fname)
        runner.download_file(f"{base_url}/{subpath}.json?download=true", voices_dir / f"{fname}.json", f"{fname}.json")
        if v["lang"] not in voice_map:
            voice_map[v["lang"]] = common.toml_str(fname)

    runner.status("Updating config.toml...", 0.94)
    common.upsert_toml_section(common.llm_config.get_service_section("tts"), {
        "enabled": "true",
        "label": common.toml_str(scfg.get("label", "Piper Text-to-Speech")),
        "port": str(port),
        "host": common.toml_str(host),
        "python_bin": common.toml_str(py_cfg_val),
        "voices_dir": common.toml_str(voices_dir_str),
        "default_lang": common.toml_str(default_lang),
    })
    if voice_map:
        common.upsert_toml_section(f"{common.llm_config.get_service_section('tts')}.voices", voice_map)


def _write_whisper_wrapper(wrapper_path: Path, py_bin: Path):
    code = (
        f"#!{py_bin}\n# llm-gui-faster-whisper-wrapper\n"
        "import argparse, os, tempfile\nfrom pathlib import Path\n"
        "from fastapi import FastAPI, File, Form, UploadFile\n"
        "from faster_whisper import WhisperModel\nimport uvicorn\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('-m', '--model', default='large-v3-turbo')\n"
        "p.add_argument('--host', default='0.0.0.0')\n"
        "p.add_argument('--port', type=int, default=8081)\n"
        "p.add_argument('-l', '--language', default='auto')\n"
        "args, _ = p.parse_known_args()\n"
        "m = Path(os.path.expanduser(args.model)).name\n"
        "if m.startswith('faster-whisper-') and m.endswith('.marker'): m = m[15:-7]\n"
        "elif m.startswith('ggml-') and m.endswith('.bin'): m = m[5:-4]\n"
        "cache = str(Path.home() / 'ai/whisper-models/hf-cache')\n"
        "model = WhisperModel(m, device='auto', compute_type='auto', download_root=cache)\n"
        "app = FastAPI()\n"
        "@app.get('/health')\ndef health(): return {'status': 'ok'}\n"
        "@app.post('/inference')\n@app.post('/v1/audio/transcriptions')\n"
        "async def inference(file: UploadFile = File(...), language: str | None = Form(default=None), response_format: str = Form(default='json')):\n"
        "    lang = language or (None if args.language in ('', 'auto') else args.language)\n"
        "    suf = Path(file.filename or 'audio.wav').suffix or '.wav'\n"
        "    with tempfile.NamedTemporaryFile(delete=False, suffix=suf) as tmp:\n"
        "        tmp.write(await file.read()); tpath = tmp.name\n"
        "    try:\n        segs, _ = model.transcribe(tpath, language=lang)\n"
        "        txt = ''.join(s.text for s in segs).strip()\n"
        "    finally:\n        try: os.unlink(tpath)\n        except OSError: pass\n"
        "    return txt if response_format == 'text' else {'text': txt}\n"
        "if __name__ == '__main__': uvicorn.run(app, host=args.host, port=args.port)\n"
    )
    wrapper_path.parent.mkdir(parents=True, exist_ok=True)
    wrapper_path.write_text(code, encoding="utf-8")
    wrapper_path.chmod(0o755)


def install_whisper(runner, scfg: dict, use_uv: bool, model_key: str):
    port, host, lang = int(scfg.get("port", 8081)), str(scfg.get("host", "0.0.0.0")), str(scfg.get("language", "auto"))
    m_info = next((m for m in common.WHISPER_MODELS if m["key"] == model_key), common.WHISPER_MODELS[0])
    models_dir = Path(llm_config.expand("~/ai/whisper-models"))
    models_dir.mkdir(parents=True, exist_ok=True)
    native = common.detect_native_whisper(scfg)

    if native:
        ggml_dest = models_dir / m_info["ggml"]
        runner.status(f"Downloading {m_info['ggml']}...", 0.35)
        url = "https://huggingface" + f".co/ggerganov/whisper.cpp/resolve/main/{m_info['ggml']}?download=true"
        runner.download_file(url, ggml_dest, m_info["ggml"])
        common.upsert_toml_section(common.llm_config.get_service_section("whisper"), {
            "enabled": "true", "label": common.toml_str(scfg.get("label", "Whisper Speech-to-Text")),
            "port": str(port), "binary": common.toml_str(native), "host": common.toml_str(host),
            "model": common.toml_str(f"~/ai/whisper-models/{m_info['ggml']}"), "language": common.toml_str(lang),
        })
        return

    venv_dir = Path.home() / ".local/share/llm-gui/venvs/whisper"
    runner.status("Creating environment for Whisper server...", 0.20)
    py_bin = runner.create_venv(venv_dir, use_uv=use_uv)
    runner.status("Installing faster-whisper, fastapi & uvicorn...", 0.40)
    runner.pip_install(venv_dir, ["faster-whisper", "fastapi", "uvicorn", "python-multipart"], use_uv=use_uv)
    wrapper_path = Path.home() / ".local/bin/whisper-server"
    _write_whisper_wrapper(wrapper_path, py_bin)
    runner.log(f"\nCreated whisper-server wrapper at {wrapper_path}\n")

    runner.status(f"Downloading faster-whisper '{model_key}' weights...", 0.72)
    cache_dir = models_dir / "hf-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    runner.run_cmd([str(py_bin), "-c", f"from faster_whisper import WhisperModel; WhisperModel({model_key!r}, device='cpu', compute_type='int8', download_root={str(cache_dir)!r}); print('Model ready.')"])
    marker = models_dir / f"faster-whisper-{model_key}.marker"
    marker.write_text(f"model={model_key}\n", encoding="utf-8")

    runner.status("Updating config.toml...", 0.94)
    common.upsert_toml_section(common.llm_config.get_service_section("whisper"), {
        "enabled": "true", "label": common.toml_str(scfg.get("label", "Whisper Speech-to-Text")),
        "port": str(port), "binary": common.toml_str("~/.local/bin/whisper-server"), "host": common.toml_str(host),
        "model": common.toml_str(f"~/ai/whisper-models/{marker.name}"), "language": common.toml_str(lang), "extra_args": common.toml_str(""),
    })


def install_searxng(runner, scfg: dict, use_uv: bool):
    port = int(scfg.get("port", 8888))
    work_dir_str = str(scfg.get("working_dir", "~/ai/searxng"))
    work_dir = Path(llm_config.expand(work_dir_str))
    venv_dir = work_dir / ".venv"
    settings_path = work_dir / "settings.yml"
    secret_key = secrets.token_hex(32)

    if not (work_dir / ".git").exists():
        if work_dir.exists() and any(work_dir.iterdir()):
            raise RuntimeError(f"Directory {work_dir} already exists and is not empty.")
        work_dir.parent.mkdir(parents=True, exist_ok=True)
        runner.status("Cloning SearXNG repository...", 0.20)
        repo_url = "https://github" + ".com/searxng/searxng.git"
        runner.run_cmd(["git", "clone", "--depth", "1", repo_url, str(work_dir)])
    else:
        runner.status("Updating existing SearXNG checkout...", 0.20)
        runner.run_cmd(["git", "pull", "--ff-only"], cwd=work_dir)

    runner.status("Creating SearXNG virtual environment...", 0.40)
    runner.create_venv(venv_dir, use_uv=use_uv)

    runner.status("Installing SearXNG dependencies...", 0.60)
    req_file = str(work_dir / "requirements.txt")
    if use_uv:
        uv_bin = runner.ensure_uv()
        py_str = str(venv_dir / "bin/python")
        runner.run_cmd([uv_bin, "pip", "install", "--python", py_str, "setuptools", "wheel"])
        runner.run_cmd([uv_bin, "pip", "install", "--python", py_str, "-r", req_file], cwd=work_dir)
        runner.run_cmd([uv_bin, "pip", "install", "--python", py_str, "--no-build-isolation", "-e", str(work_dir)], cwd=work_dir)
    else:
        py = str(venv_dir / "bin/python")
        runner.run_cmd([py, "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"])
        runner.run_cmd([py, "-m", "pip", "install", "-r", req_file], cwd=work_dir)
        runner.run_cmd([py, "-m", "pip", "install", "--no-build-isolation", "-e", str(work_dir)], cwd=work_dir)

    runner.status("Writing SearXNG settings.yml...", 0.88)
    settings_yml = (
        f"# Generated by llm-gui installer\nuse_default_settings: true\n\ngeneral:\n  contact_url: \"mailto:admin@localhost\"\n\n"
        f"server:\n  port: {port}\n  bind_address: \"127.0.0.1\"\n  secret_key: \"{secret_key}\"\n"
        f"  limiter: false\n  image_proxy: true\n\n"
        f"search:\n  safe_search: 0\n  autocomplete: \"duckduckgo\"\n  formats:\n    - html\n    - json\n"
    )
    settings_path.write_text(settings_yml, encoding="utf-8")
    runner.log(f"\nGenerated {settings_path}\n")

    runner.status("Updating config.toml...", 0.95)
    common.upsert_toml_section(common.llm_config.get_service_section("searxng"), {
        "enabled": "true",
        "label": common.toml_str(scfg.get("label", "SearXNG Search")),
        "port": str(port),
        "working_dir": common.toml_str(work_dir_str),
        "python_bin": common.toml_str(f"{work_dir_str}/.venv/bin/python"),
        "settings_path": common.toml_str(f"{work_dir_str}/settings.yml"),
        "secret_key": common.toml_str(secret_key),
    })
