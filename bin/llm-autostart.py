#!/usr/bin/env python3
"""Cross-platform background service & autostart manager for llm-web."""

from __future__ import annotations
import os, plistlib, shutil, subprocess, sys
from pathlib import Path

CRON_TAG = "# llm-cc:llm-web"
PLIST_LABEL = "io.github.gh-wsits.llm-web"


def _resolve_llm_cc_web() -> list[str]:
    local_bin = Path.home() / ".local/bin/llm-cc"
    if local_bin.exists():
        return [str(local_bin), "--web"]
    found = shutil.which("llm-cc")
    if found:
        return [found, "--web"]
    sibling = Path(__file__).resolve().parent / "llm-cc"
    return [str(sibling), "--web"] if sibling.exists() else ["llm-cc", "--web"]


def detect_backend() -> str:
    if sys.platform == "darwin":
        return "launchd"
    if Path("/run/systemd/system").is_dir() and shutil.which("systemctl"):
        res = subprocess.run(["systemctl", "--user", "--version"], capture_output=True, text=True)
        if res.returncode == 0:
            return "systemd"
    if shutil.which("crontab"):
        return "cron"
    return "xdg"


def _systemd_unit_path() -> Path:
    return Path.home() / ".config/systemd/user/llm-web.service"


def _launchd_plist_path() -> Path:
    return Path.home() / f"Library/LaunchAgents/{PLIST_LABEL}.plist"


def _xdg_desktop_path() -> Path:
    return Path.home() / ".config/autostart/llm-web.desktop"


def _get_linger_state() -> tuple[bool, bool]:
    user = os.environ.get("USER") or ""
    if not user or not shutil.which("loginctl"):
        return False, False
    res = subprocess.run(["loginctl", "show-user", user, "-p", "Linger"], capture_output=True, text=True)
    if res.returncode != 0:
        return False, False
    return True, res.stdout.strip().split("=", 1)[-1].strip().lower() == "yes"


def get_autostart_status() -> dict:
    backend = detect_backend()
    cmd = _resolve_llm_cc_web(); exe = ' '.join(cmd)
    if backend == "systemd":
        unit = _systemd_unit_path()
        en = subprocess.run(["systemctl", "--user", "is-enabled", "llm-web.service"], capture_output=True, text=True)
        ac = subprocess.run(["systemctl", "--user", "is-active", "llm-web.service"], capture_output=True, text=True)
        enabled = en.returncode == 0 and en.stdout.strip() in ("enabled", "static", "linked")
        active = ac.returncode == 0 and ac.stdout.strip() == "active"
        can_linger, linger = _get_linger_state()
        return {"backend": "systemd", "label": "systemd --user", "installed": unit.exists(), "enabled": enabled, "active": active, "unit_path": str(unit), "can_linger": can_linger, "linger": linger, "exec": exe}
    if backend == "launchd":
        plist = _launchd_plist_path()
        chk = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{PLIST_LABEL}"], capture_output=True, text=True)
        return {"backend": "launchd", "label": "macOS launchd Agent", "installed": plist.exists(), "enabled": plist.exists(), "active": chk.returncode == 0, "unit_path": str(plist), "can_linger": False, "linger": True, "exec": exe}
    if backend == "cron":
        res = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        installed = res.returncode == 0 and any(CRON_TAG in ln for ln in res.stdout.splitlines())
        active = subprocess.run(["pgrep", "-f", "llm-cc.*--web|llm-web"], capture_output=True, text=True).returncode == 0
        return {"backend": "cron", "label": "cron @reboot", "installed": installed, "enabled": installed, "active": active, "unit_path": "user crontab (@reboot)", "can_linger": False, "linger": True, "exec": exe}
    desk = _xdg_desktop_path()
    active = subprocess.run(["pgrep", "-f", "llm-cc.*--web|llm-web"], capture_output=True, text=True).returncode == 0
    return {"backend": "xdg", "label": "XDG Autostart (Desktop Login)", "installed": desk.exists(), "enabled": desk.exists(), "active": active, "unit_path": str(desk), "can_linger": False, "linger": False, "exec": exe}


def install_autostart() -> tuple[bool, str]:
    backend = detect_backend()
    cmd = _resolve_llm_cc_web(); exe = ' '.join(cmd)
    if backend == "systemd":
        unit = _systemd_unit_path()
        unit.parent.mkdir(parents=True, exist_ok=True)
        unit.write_text(f"[Unit]\nDescription=LLM Control Center Web UI (llm-cc --web)\nAfter=network-online.target\nWants=network-online.target\n\n[Service]\nType=simple\nEnvironment=\"PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin\"\nExecStart={exe}\nRestart=on-failure\nRestartSec=3\n\n[Install]\nWantedBy=default.target\n", encoding="utf-8")
        r1 = subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, text=True)
        if r1.returncode != 0:
            return False, (r1.stderr or r1.stdout or "daemon-reload failed").strip()
        r2 = subprocess.run(["systemctl", "--user", "enable", "--now", "llm-web.service"], capture_output=True, text=True)
        if r2.returncode != 0:
            return False, (r2.stderr or r2.stdout or "systemctl enable failed").strip()
        return True, f"Installed and started systemd user service ({unit})."
    if backend == "launchd":
        plist = _launchd_plist_path()
        plist.parent.mkdir(parents=True, exist_ok=True)
        log_f = Path.home() / ".local/state/llm-cc/web.log"
        log_f.parent.mkdir(parents=True, exist_ok=True)
        with open(plist, "wb") as fp:
            plistlib.dump({"Label": PLIST_LABEL, "ProgramArguments": cmd, "RunAtLoad": True, "KeepAlive": True, "StandardOutPath": str(log_f), "StandardErrorPath": str(log_f)}, fp)
        uid = os.getuid()
        subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(plist)], capture_output=True, text=True)
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist)], capture_output=True, text=True)
        return (r.returncode == 0, f"Installed launchd agent ({plist})." if r.returncode == 0 else (r.stderr or "launchctl failed").strip())
    if backend == "cron":
        res = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        existing = [ln for ln in (res.stdout.splitlines() if res.returncode == 0 else []) if CRON_TAG not in ln]
        st_dir = Path.home() / ".local/state/llm-cc"
        st_dir.mkdir(parents=True, exist_ok=True)
        entry = f"@reboot PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin nohup {exe} >> {st_dir / 'web.log'} 2>&1 & {CRON_TAG}"
        wr = subprocess.run(["crontab", "-"], input="\n".join(existing + [entry]).strip() + "\n", capture_output=True, text=True)
        return (wr.returncode == 0, "Installed @reboot entry in user crontab." if wr.returncode == 0 else (wr.stderr or "crontab failed").strip())
    desk = _xdg_desktop_path()
    desk.parent.mkdir(parents=True, exist_ok=True)
    desk.write_text(f"[Desktop Entry]\nType=Application\nName=LLM Control Center (Web)\nExec={exe}\nTerminal=false\nX-GNOME-Autostart-enabled=true\n", encoding="utf-8")
    return True, f"Installed XDG autostart entry ({desk})."


def remove_autostart() -> tuple[bool, str]:
    backend = detect_backend()
    if backend == "systemd":
        subprocess.run(["systemctl", "--user", "disable", "--now", "llm-web.service"], capture_output=True, text=True)
        _systemd_unit_path().unlink(missing_ok=True)
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, text=True)
        return True, "Disabled and removed systemd user service."
    if backend == "launchd":
        plist = _launchd_plist_path()
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], capture_output=True, text=True)
        plist.unlink(missing_ok=True)
        return True, "Unloaded and removed launchd agent."
    if backend == "cron":
        res = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        if res.returncode == 0:
            kept = [ln for ln in res.stdout.splitlines() if CRON_TAG not in ln]
            subprocess.run(["crontab", "-"], input="\n".join(kept) + "\n", capture_output=True, text=True) if kept else subprocess.run(["crontab", "-r"], capture_output=True, text=True)
        return True, "Removed @reboot entry from user crontab."
    _xdg_desktop_path().unlink(missing_ok=True)
    return True, "Removed XDG autostart entry."


def enable_systemd_linger() -> tuple[bool, str]:
    user = os.environ.get("USER") or ""
    if not user or not shutil.which("loginctl"):
        return False, "loginctl or USER not available."
    res = subprocess.run(["loginctl", "enable-linger", user], capture_output=True, text=True)
    return (res.returncode == 0, f"Enabled systemd linger for '{user}'." if res.returncode == 0 else (res.stderr or "loginctl enable-linger failed").strip())


def start_autostart_service() -> tuple[bool, str]:
    backend = detect_backend()
    if backend == "systemd":
        r = subprocess.run(["systemctl", "--user", "start", "llm-web.service"], capture_output=True, text=True)
        return (r.returncode == 0, "Started llm-cc --web background service." if r.returncode == 0 else (r.stderr or "start failed").strip())
    if backend == "launchd":
        r = subprocess.run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{PLIST_LABEL}"], capture_output=True, text=True)
        return (r.returncode == 0, "Started llm-cc --web launchd agent." if r.returncode == 0 else (r.stderr or "kickstart failed").strip())
    cmd = _resolve_llm_cc_web()
    st_dir = Path.home() / ".local/state/llm-cc"
    st_dir.mkdir(parents=True, exist_ok=True)
    with open(st_dir / "web.log", "a", encoding="utf-8") as lf:
        subprocess.Popen(cmd, stdout=lf, stderr=lf, stdin=subprocess.DEVNULL, start_new_session=True)
    return True, "Started llm-cc --web in background."

def stop_autostart_service() -> tuple[bool, str]:
    backend = detect_backend()
    if backend == "systemd":
        r = subprocess.run(["systemctl", "--user", "stop", "llm-web.service"], capture_output=True, text=True)
        return (r.returncode == 0, "Stopped llm-cc --web service (autostart stays enabled; running AI services remain untouched)." if r.returncode == 0 else (r.stderr or "stop failed").strip())
    if backend == "launchd":
        plist = _launchd_plist_path()
        r = subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], capture_output=True, text=True)
        return (r.returncode == 0, "Stopped llm-cc --web agent (running AI services remain untouched)." if r.returncode == 0 else (r.stderr or "bootout failed").strip())
    subprocess.run(["pkill", "-f", "llm-cc.*--web|llm-web"], capture_output=True, text=True)
    return True, "Stopped llm-cc --web process (autostart entry kept; running AI services remain untouched)."
