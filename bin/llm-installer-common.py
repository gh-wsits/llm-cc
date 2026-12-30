#!/usr/bin/env python3
"""Shared catalogs and config helpers for llm-cc service installers."""


import importlib.util
import os
from pathlib import Path
import shutil


import importlib.machinery
import sys

def load_llm_config():
    import sys
    if "llm_config" in sys.modules:
        return sys.modules["llm_config"]
    candidates = [
        Path(__file__).resolve().parent / "llm-config",
        Path(__file__).resolve().parent.parent.parent / "bin/llm-config",
        Path.home() / ".local/bin/llm-config",
        Path("/usr/local/bin/llm-config"),
        Path("/usr/bin/llm-config"),
    ]
    which_cfg = shutil.which("llm-config")
    if which_cfg:
        candidates.insert(0, Path(which_cfg))
    target = next((c for c in candidates if c.exists()), candidates[0])
    loader = importlib.machinery.SourceFileLoader("llm_config", str(target))
    spec = importlib.util.spec_from_file_location("llm_config", str(target), loader=loader)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["llm_config"] = mod
    spec.loader.exec_module(mod)
    return mod


llm_config = load_llm_config()

PIPER_VOICE_CATALOG = [
    {"id": "de_thorsten", "lang": "de", "label": "Deutsch – Thorsten (male)", "prefix": "de/de_DE/thorsten", "base": "de_DE-thorsten", "qualities": ["low", "medium", "high"], "default": True},
    {"id": "de_kerstin", "lang": "de", "label": "Deutsch – Kerstin (female)", "prefix": "de/de_DE/kerstin", "base": "de_DE-kerstin", "qualities": ["low"], "default": False},
    {"id": "de_eva_k", "lang": "de", "label": "Deutsch – Eva K. (female)", "prefix": "de/de_DE/eva_k", "base": "de_DE-eva_k", "qualities": ["x_low"], "default": False},
    {"id": "en_lessac", "lang": "en", "label": "English (US) – Lessac (female)", "prefix": "en/en_US/lessac", "base": "en_US-lessac", "qualities": ["low", "medium", "high"], "default": True},
    {"id": "en_amy", "lang": "en", "label": "English (US) – Amy (female)", "prefix": "en/en_US/amy", "base": "en_US-amy", "qualities": ["low", "medium"], "default": False},
    {"id": "en_alba", "lang": "en", "label": "English (UK) – Alba (female)", "prefix": "en/en_GB/alba", "base": "en_GB-alba", "qualities": ["medium"], "default": False},
    {"id": "pl_darkman", "lang": "pl", "label": "Polski – Darkman (male)", "prefix": "pl/pl_PL/darkman", "base": "pl_PL-darkman", "qualities": ["medium"], "default": False},
    {"id": "fr_siwis", "lang": "fr", "label": "Français – Siwis (female)", "prefix": "fr/fr_FR/siwis", "base": "fr_FR-siwis", "qualities": ["low", "medium"], "default": False},
    {"id": "nl_mls", "lang": "nl", "label": "Nederlands – MLS (mixed)", "prefix": "nl/nl_NL/mls", "base": "nl_NL-mls", "qualities": ["medium"], "default": False},
    {"id": "es_davefx", "lang": "es", "label": "Español – DaveFX (male)", "prefix": "es/es_ES/davefx", "base": "es_ES-davefx", "qualities": ["medium"], "default": False},
    {"id": "it_riccardo", "lang": "it", "label": "Italiano – Riccardo (male)", "prefix": "it/it_IT/riccardo", "base": "it_IT-riccardo", "qualities": ["x_low"], "default": False},
    {"id": "pt_faber", "lang": "pt", "label": "Português (BR) – Faber (male)", "prefix": "pt/pt_BR/faber", "base": "pt_BR-faber", "qualities": ["medium"], "default": False},
]

LANGUAGE_LABELS = {
    "de": "Deutsch (de)",
    "en": "English (en)",
    "pl": "Polski (pl)",
    "fr": "Français (fr)",
    "nl": "Nederlands (nl)",
    "es": "Español (es)",
    "it": "Italiano (it)",
    "pt": "Português (pt)",
}

QUALITY_INFO = {
    "low": ("Low (~18–28 MB)", "Fastest response & smallest footprint, slightly robotic tone."),
    "medium": ("Medium (~63 MB) – Recommended", "Natural voice quality with fast synthesis speed."),
    "high": ("High (~100–120 MB)", "Best voice naturalness, larger download & slightly higher latency."),
}

WHISPER_MODELS = [
    {"key": "large-v3-turbo", "label": "large-v3-turbo (Best accuracy & speed, ~1.6 GB)", "ggml": "ggml-large-v3-turbo.bin"},
    {"key": "medium", "label": "medium (Solid multilingual quality, ~1.5 GB)", "ggml": "ggml-medium.bin"},
    {"key": "small", "label": "small (Fast & lightweight, ~466 MB)", "ggml": "ggml-small.bin"},
]


def resolve_voice_artifact(voice: dict, preferred_quality: str) -> tuple[str, str, str]:
    avail = voice["qualities"]
    q = preferred_quality if preferred_quality in avail else ("medium" if "medium" in avail else avail[0])
    fname = f"{voice['base']}-{q}.onnx"
    return q, fname, f"{voice['prefix']}/{q}/{fname}"


def find_uv() -> str | None:
    found = shutil.which("uv")
    if found:
        return found
    local_uv = Path.home() / ".local/bin/uv"
    return str(local_uv) if (local_uv.exists() and os.access(local_uv, os.X_OK)) else None


def detect_native_whisper(scfg: dict) -> str | None:
    configured = scfg.get("binary", "whisper-server")
    expanded = llm_config.expand(configured)
    cand = shutil.which(configured) or (expanded if Path(expanded).exists() else None)
    if cand and Path(cand).exists():
        try:
            if b"llm-cc-faster-whisper-wrapper" not in Path(cand).read_bytes()[:128]:
                return cand
        except OSError:
            return cand
    return None


def toml_str(val: str) -> str:
    return '"' + val.replace("\\", "\\\\").replace('"', '\\"') + '"'


def upsert_toml_section(section: str, kv_pairs: dict[str, str]):
    cfg_file = llm_config.ensure_config()
    lines = cfg_file.read_text(encoding="utf-8").splitlines() if cfg_file.exists() else []
    header = f"[{section}]"
    pending = dict(kv_pairs)
    out: list[str] = []
    in_sec = seen_sec = False

    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if in_sec and pending:
                out.extend(f"{k} = {v}" for k, v in pending.items())
                pending.clear()
            in_sec = s == header
            seen_sec = seen_sec or in_sec
            out.append(line)
            continue
        if in_sec and "=" in s and not s.startswith("#"):
            key = s.split("=", 1)[0].strip()
            if key in pending:
                out.append(f"{key} = {pending.pop(key)}")
                continue
        out.append(line)

    if pending:
        if not seen_sec:
            if out and out[-1].strip():
                out.append("")
            out.append(header)
        out.extend(f"{k} = {v}" for k, v in pending.items())

    cfg_file.write_text("\n".join(out) + "\n", encoding="utf-8")
