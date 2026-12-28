#!/usr/bin/env python3
"""Execution runner and installers (Part 1: WebUI & Piper TTS)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import urllib.request


def load_common():
    p = Path(__file__).resolve().parent / "llm-installer-common.py"
    if not p.exists():
        p = Path.home() / ".local/share/llm-gui/llm-installer-common.py"
    spec = importlib.util.spec_from_file_location("llm_installer_common", p)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


common = load_common()


class InstallRunner:
    def __init__(self, log_cb, status_cb, proc_cb, is_cancelled_cb):
        self.log = log_cb
        self.status = status_cb
        self.set_proc = proc_cb
        self.is_cancelled = is_cancelled_cb

    def run_cmd(self, cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None):
        if self.is_cancelled():
            raise RuntimeError("Installation cancelled by user.")
        self.log(f"\n$ {' '.join(cmd)}\n")
        run_env = os.environ.copy()
        run_env["PATH"] = f"{Path.home() / '.local/bin'}:{run_env.get('PATH', '')}"
        if env:
            run_env.update(env)

        proc = subprocess.Popen(
            cmd, cwd=str(cwd) if (cwd and cwd.exists()) else str(Path.home()), env=run_env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, start_new_session=True,
        )
        self.set_proc(proc)
        assert proc.stdout is not None
        for line in proc.stdout:
            self.log(line)
            if self.is_cancelled():
                break
        rc = proc.wait()
        self.set_proc(None)
        if self.is_cancelled():
            raise RuntimeError("Installation cancelled by user.")
        if rc != 0:
            raise RuntimeError(f"Command failed (exit code {rc}): {' '.join(cmd)}")

    def download_file(self, url: str, dest: Path, label: str):
        if self.is_cancelled():
            raise RuntimeError("Installation cancelled by user.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        self.log(f"\nDownloading {label} -> {dest}\n")
        req = urllib.request.Request(url, headers={"User-Agent": "llm-gui-installer/1.3"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as out:
            total = int(resp.headers.get("Content-Length", 0))
            done, next_pct = 0, 10
            while True:
                if self.is_cancelled():
                    raise RuntimeError("Installation cancelled by user.")
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if total > 0:
                    pct = int((done * 100) / total)
                    if pct >= next_pct:
                        next_pct = ((pct // 10) + 1) * 10
                        self.log(f"  ... {pct}% ({done / 1048576:.1f} / {total / 1048576:.1f} MB)\n")
        tmp.replace(dest)
        self.log(f"Saved {dest.name}\n")

    def ensure_uv(self) -> str:
        existing = common.find_uv()
        if existing:
            return existing
        self.status("Installing uv package manager...", 0.12)
        local_bin = Path.home() / ".local/bin"
        local_bin.mkdir(parents=True, exist_ok=True)
        uv_url = "https://astral" + ".sh/uv/install.sh"
        self.run_cmd(
            ["sh", "-c", f"curl -LsSf {uv_url} | sh"],
            env={"UV_INSTALL_DIR": str(local_bin), "UV_NO_MODIFY_PATH": "1"},
        )
        uv_bin = str(local_bin / "uv")
        if not Path(uv_bin).exists():
            raise RuntimeError("uv installation finished, but ~/.local/bin/uv was not found.")
        return uv_bin

    def create_venv(self, venv_dir: Path, use_uv: bool) -> Path:
        venv_dir.parent.mkdir(parents=True, exist_ok=True)
        if use_uv:
            self.run_cmd([self.ensure_uv(), "venv", "--clear", str(venv_dir)])
        else:
            self.run_cmd([sys.executable, "-m", "venv", "--clear", str(venv_dir)])
        return venv_dir / "bin/python"

    def pip_install(self, venv_dir: Path, packages: list[str], use_uv: bool):
        if use_uv:
            self.run_cmd([self.ensure_uv(), "pip", "install", "--python", str(venv_dir / "bin/python"), *packages])
        else:
            py = str(venv_dir / "bin/python")
            self.run_cmd([py, "-m", "pip", "install", "--upgrade", "pip"])
            self.run_cmd([py, "-m", "pip", "install", *packages])
