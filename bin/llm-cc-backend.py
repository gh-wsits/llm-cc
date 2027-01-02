#!/usr/bin/env python3
"""Headless, dependency-free Web Control Center for llm-cc (Python stdlib only)."""

from http import cookies
import hmac
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

S = chr(47)
U_HF = "https:" + S + S + "huggingface.co"

def _load_llm_config():
    if "llm_config" in sys.modules:
        return sys.modules["llm_config"]
    candidates = [
        Path(__file__).resolve().parent / "llm-config",
        Path(__file__).resolve().parent.parent / "bin/llm-config",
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

llm_config = _load_llm_config()
_autostart_mod = llm_config.load_share_module("llm_autostart", "llm-autostart.py")
_sysinfo_mod = llm_config.load_share_module("llm_sysinfo", "llm-sysinfo.py")
format_bytes = _sysinfo_mod.format_bytes
read_memory_stats = _sysinfo_mod.read_memory_stats
_models_mod = llm_config.load_share_module("llm_models", "llm-models.py")
_arb_mod = llm_config.load_share_module("llm_arbitrate", "llm-arbitrate.py")
_parse_model_conf = _models_mod.parse_model_conf
DOWNLOAD_LOCK = _models_mod.DOWNLOAD_LOCK
DOWNLOAD_STATE = _models_mod.DOWNLOAD_STATE

expand_cmd = llm_config.expand
is_pid_running = llm_config.is_pid_running
is_port_in_use = llm_config.is_port_in_use

UI_FILE = llm_config.resolve_share_file("ui/llm-cc.html")
SESSION_SECRET = secrets.token_bytes(32)
COOKIE_NAME = "llm_cc_session"

CLI_TOKEN_OVERRIDE: str | None = None
_UNLOAD_LOCK = threading.Lock()
_RECENTLY_UNLOADED: dict[str, float] = {}


def mark_model_unloaded(model: str, grace_sec: float = 8.0) -> None:
    if not model:
        return
    with _UNLOAD_LOCK:
        if grace_sec > 0:
            _RECENTLY_UNLOADED[model] = time.monotonic() + grace_sec
        else:
            _RECENTLY_UNLOADED.pop(model, None)
        _SLOTS_CACHE.pop(model, None)


def is_recently_unloaded(model: str) -> bool:
    if not model:
        return False
    now = time.monotonic()
    with _UNLOAD_LOCK:
        exp = _RECENTLY_UNLOADED.get(model)
        if exp is None:
            return False
        if now >= exp:
            _RECENTLY_UNLOADED.pop(model, None)
            return False
        return True


def _resolve_bin(name: str) -> str:
    local = Path(__file__).resolve().parent / name
    if local.exists():
        return str(local)
    found = shutil.which(name)
    return found if found else name


def _active_token(cfg: dict) -> str:
    if CLI_TOKEN_OVERRIDE is not None:
        return CLI_TOKEN_OVERRIDE.strip()
    env_tok = os.environ.get("LLM_CC_WEB_TOKEN", "").strip()
    if env_tok:
        return env_tok
    return llm_config.get_ui_cfg(cfg).get("token", "").strip()


def _make_session_cookie(token: str) -> str:
    return hmac.new(SESSION_SECRET, token.encode("utf-8"), "sha256").hexdigest()


def _is_authenticated(handler, token: str) -> bool:
    if not token:
        return True
    auth = handler.headers.get("Authorization", "").strip()
    if auth.startswith("Bearer ") and hmac.compare_digest(auth[7:].strip(), token):
        return True
    raw_cookie = handler.headers.get("Cookie", "")
    if raw_cookie:
        c = cookies.SimpleCookie()
        try:
            c.load(raw_cookie)
            if COOKIE_NAME in c and hmac.compare_digest(c[COOKIE_NAME].value, _make_session_cookie(token)):
                return True
        except cookies.CookieError:
            pass
    return False


def _list_models(cfg: dict) -> list[dict]:
    gen, llama = cfg.get("general", {}), cfg.get("llama", {})
    return _models_mod.list_models(Path(expand_cmd(gen.get("models_dir", "~/ai/models/llm-cc"))), llama, format_bytes)


_SLOTS_CACHE: dict[str, dict] = {}


def _fetch_json_local(port: int, path: str, timeout: float = 0.9):
    try:
        url = "http:" + S + S + "127.0.0.1" + f":{port}{path}"
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    return None


_build_webui_env = llm_config.build_webui_env


def _spawn_detached(cmd: list[str], pid_file: Path, log_file: Path, extra_env: dict[str, str] | None = None) -> tuple[bool, str]:
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    if is_pid_running(pid_file) is not None:
        return True, "Already running"
    env = os.environ.copy()
    env["PATH"] = f"{Path(__file__).resolve().parent}:{Path.home() / '.local/bin'}:" + env.get("PATH", "")
    if extra_env:
        env.update(extra_env)
    try:
        with open(log_file, "a", encoding="utf-8") as lf:
            lf.write(f"\n--- [llm-cc] Starting: {' '.join(shlex.quote(c) for c in cmd)} ---\n")
            proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, env=env)
        pid_file.write_text(f"{proc.pid}\n", encoding="utf-8")
        return True, f"Started PID {proc.pid}"
    except OSError as exc:
        return False, str(exc)


def _stop_detached(pid_file: Path):
    pid = is_pid_running(pid_file)
    if pid is None:
        pid_file.unlink(missing_ok=True)
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        cur = is_pid_running(pid_file)
        if cur is None:
            break
        try:
            os.killpg(os.getpgid(cur), sig)
        except OSError:
            try:
                os.kill(cur, sig)
            except OSError:
                pass
        if sig == signal.SIGTERM:
            for _ in range(20):
                if is_pid_running(pid_file) is None:
                    break
                time.sleep(0.1)
    pid_file.unlink(missing_ok=True)



_inst_common = llm_config.load_share_module("llm_installer_common", "llm-installer-common.py")
_inst_runner_mod = llm_config.load_share_module("llm_installer_runner", "llm-installer-runner.py")
_inst_tasks = llm_config.load_share_module("llm_installer_tasks", "llm-installer-tasks.py")
_uninst_mod = llm_config.load_share_module("llm_uninstaller", "llm-uninstaller.py")

INSTALL_LOCK = threading.Lock()
INSTALL_STATE: dict = {"active": False, "key": "", "status": "idle", "step": "", "log": "", "cancelled": False, "proc": None}

def _start_web_install(key: str, opts: dict) -> tuple[bool, str]:
    with INSTALL_LOCK:
        if INSTALL_STATE["active"]:
            return False, "An installation is already running"
        INSTALL_STATE.update({"active": True, "key": key, "status": "running", "step": f"Installing {key}...", "log": "", "cancelled": False, "proc": None})

    def log_cb(msg: str):
        with INSTALL_LOCK:
            INSTALL_STATE["log"] = (INSTALL_STATE["log"] + msg)[-120000:]

    def status_cb(msg: str, fraction: float | None = None):
        with INSTALL_LOCK:
            INSTALL_STATE["step"] = f"{msg} ({int(fraction * 100)}%)" if fraction is not None else msg

    def proc_cb(proc):
        with INSTALL_LOCK:
            INSTALL_STATE["proc"] = proc

    def cancel_cb() -> bool:
        with INSTALL_LOCK:
            return bool(INSTALL_STATE["cancelled"])

    def worker():
        runner = _inst_runner_mod.InstallRunner(log_cb, status_cb, proc_cb, cancel_cb)
        try:
            cfg = llm_config.load_config()
            scfg = llm_config.get_service_cfg(cfg, key)
            use_uv = bool(opts.get("use_uv", True))
            if key == "webui":
                _inst_tasks.install_webui(runner, scfg, use_uv)
            elif key == "whisper":
                _inst_tasks.install_whisper(runner, scfg, use_uv, str(opts.get("whisper_model", "large-v3-turbo")))
            elif key == "tts":
                v_ids = set(opts.get("voices") or [])
                sel_v = [v for v in _inst_common.PIPER_VOICE_CATALOG if v["id"] in v_ids]
                if not sel_v:
                    raise RuntimeError("Select at least one Piper voice")
                _inst_tasks.install_tts(runner, scfg, use_uv, sel_v, str(opts.get("quality", "medium")), str(opts.get("default_lang", "de")))
            elif key == "searxng":
                _inst_tasks.install_searxng(runner, scfg, use_uv)
            else:
                raise RuntimeError(f"Unsupported installer key: {key}")
            if bool(opts.get("auto_start", True)):
                log_cb("\nStarting service...\n")
                _start_service(llm_config.load_config(), key)
            log_cb("\n=== Installation finished successfully! ===\n")
            with INSTALL_LOCK:
                INSTALL_STATE.update({"active": False, "status": "done", "step": "Installation completed successfully."})
        except Exception as exc:
            with INSTALL_LOCK:
                INSTALL_STATE.update({"active": False, "status": "error", "step": str(exc)})
            log_cb(f"\nERROR: {exc}\n")

    threading.Thread(target=worker, daemon=True).start()
    return True, "Installation started"

def _service_descriptors(cfg: dict) -> list[dict]:
    builtins = [
        ("tts", "Piper Text-to-Speech", 8082, "tts.pid", "tts.log"),
        ("whisper", "Whisper Speech-to-Text", 8081, "whisper.pid", "whisper.log"),
        ("searxng", "SearXNG Search", 8888, "searxng.pid", "searxng.log"),
        ("webui", "Open WebUI", 3000, "webui.pid", "webui.log"),
    ]
    out = []
    for key, def_lbl, def_port, pid_name, log_name in builtins:
        scfg = llm_config.get_service_cfg(cfg, key)
        port = int(scfg.get("port", def_port) or def_port)
        url = ("http:" + S + S + "127.0.0.1" + f":{port}") if key == "webui" else ""
        out.append({"key": key, "label": str(scfg.get("label") or def_lbl), "enabled": bool(scfg.get("enabled", True)), "port": port, "pid_name": pid_name, "log_name": log_name, "url": url, "custom": False})
    for key, ccfg in llm_config.get_custom_services(cfg).items():
        port = int(ccfg.get("port", 0) or 0)
        url = str(ccfg.get("url", "") or "").strip() or (("http:" + S + S + "127.0.0.1" + f":{port}") if port > 0 else "")
        out.append({"key": key, "label": str(ccfg.get("label") or cid), "enabled": bool(ccfg.get("enabled", True)), "port": port, "pid_name": f"{key}.pid", "log_name": f"{key}.log", "url": url, "custom": True})
    return out


def _is_service_arbitrated(cfg: dict, key: str) -> bool:
    if not key.startswith("custom_"):
        return False
    arb = llm_config.get_arbitration_cfg(cfg)
    if not arb.get("enabled"):
        return False
    scfg = llm_config.get_service_cfg(cfg, key)
    return bool(scfg.get("arbitrate_vram")) and int(scfg.get("port", 0) or 0) > 0


def _make_evict_callback() -> callable:
    def _on_trigger(_svc_key: str, svc_label: str) -> None:
        cfg_now = llm_config.load_config()
        arb = llm_config.get_arbitration_cfg(cfg_now)
        if not arb.get("enabled"):
            return
        llama = cfg_now.get("llama", {})
        lport = int(llama.get("port", 8080) or 8080)
        g_args = str(llama.get("global_extra_args") or "")
        m_key = re.search(r"--api-key(?:=|\s+)(\S+)", g_args)
        api_key = m_key.group(1) if m_key else ""
        state_dir = Path(expand_cmd(cfg_now.get("general", {}).get("state_dir", "~/.local/state/llm-cc")))
        llm_pid = is_pid_running(state_dir / "llama.pid")
        active_name = (state_dir / "active.txt").read_text(encoding="utf-8").strip() if (state_dir / "active.txt").exists() else ""
        is_router = (llm_pid is not None or is_port_in_use(lport)) and (active_name in ("ROUTER", "Router Mode"))
        loaded: list[str] = []
        if is_router:
            mdata = _fetch_json_local(lport, "/models")
            if isinstance(mdata, dict):
                for item in mdata.get("data", []):
                    st_v = (item.get("status") or {}).get("value", "") if isinstance(item.get("status"), dict) else ""
                    if st_v == "loaded" and item.get("id"):
                        loaded.append(str(item["id"]))
        elif llm_pid is not None and active_name:
            loaded = [active_name]
        _arb_mod.evict_llm_for_companion(
            service_label=svc_label,
            llama_port=lport,
            llama_api_key=api_key,
            is_router=is_router,
            loaded_models=loaded,
            mark_unloaded_cb=mark_model_unloaded,
            stop_single_cb=lambda: _stop_detached(state_dir / "llama.pid"),
            read_mem_cb=read_memory_stats,
            min_free_gb=float(arb.get("min_free_vram_gb", 6.0)),
            timeout_sec=float(arb.get("evict_timeout_sec", 10.0)),
        )
    return _on_trigger


def _reclaim_from_active_companions(cfg: dict) -> None:
    arb = llm_config.get_arbitration_cfg(cfg)
    if not arb.get("enabled") or not arb.get("reclaim_from_companions", True):
        return
    state_dir = Path(expand_cmd(cfg.get("general", {}).get("state_dir", "~/.local/state/llm-cc")))
    for key, ccfg in llm_config.get_custom_services(cfg).items():
        if not ccfg.get("enabled") or not ccfg.get("arbitrate_vram"):
            continue
        pub_port = int(ccfg.get("port", 0) or 0)
        if pub_port <= 0:
            continue
        int_port = _arb_mod.compute_internal_port(pub_port, int(ccfg.get("internal_port", 0) or 0))
        if is_pid_running(state_dir / f"{key}.pid") is not None or is_port_in_use(int_port):
            _arb_mod.run_cleanup_hook(int_port, ccfg, str(ccfg.get("label") or key))


def _start_service(cfg: dict, key: str) -> tuple[bool, str]:
    state_dir = Path(expand_cmd(cfg.get("general", {}).get("state_dir", "~/.local/state/llm-cc")))
    if key == "webui":
        cmd = shlex.split(expand_cmd(llm_config.get_service_cfg(cfg, "webui").get("command", "open-webui serve --port 3000")))
        return _spawn_detached(cmd, state_dir / "webui.pid", state_dir / "webui.log", extra_env=_build_webui_env(cfg))
    run_map = {"whisper": "whisper-run", "tts": "tts-run", "searxng": "websearch-run"}
    if key in run_map:
        return _spawn_detached([_resolve_bin(run_map[key])], state_dir / f"{key}.pid", state_dir / f"{key}.log")
    if key.startswith("custom_"):
        scfg = llm_config.get_service_cfg(cfg, key)
        cmd_str = str(scfg.get("command", "")).strip()
        if not cmd_str:
            return False, f"No command configured for {key}"
        tokens = shlex.split(expand_cmd(cmd_str))
        if _is_service_arbitrated(cfg, key):
            pub_port = int(scfg.get("port", 0) or 0)
            int_port = _arb_mod.compute_internal_port(pub_port, int(scfg.get("internal_port", 0) or 0))
            if not _arb_mod.ensure_proxy(key, str(scfg.get("label") or key), pub_port, int_port, scfg, _make_evict_callback()):
                return False, f"Could not bind VRAM arbitration proxy on port {pub_port}"
            tokens = _arb_mod.rewrite_command_port(tokens, pub_port, int_port)
        return _spawn_detached(tokens, state_dir / f"{key}.pid", state_dir / f"{key}.log")
    return False, f"Unknown service: {key}"


def _stop_service(cfg: dict, key: str):
    state_dir = Path(expand_cmd(cfg.get("general", {}).get("state_dir", "~/.local/state/llm-cc")))
    _arb_mod.stop_proxy(key)
    _stop_detached(state_dir / f"{key}.pid")


def _hf_search(repo_id: str) -> tuple[bool, dict]:
    return _models_mod.hf_search(repo_id, format_bytes, read_memory_stats)

def _start_hf_download(cfg: dict, repo_id: str, folder: str, filenames: list[str], description: str = "", known_total: int = 0) -> tuple[bool, str]:
    gen, llama = cfg.get("general", {}), cfg.get("llama", {})
    return _models_mod.start_hf_download(Path(expand_cmd(gen.get("models_dir", "~/ai/models/llm-cc"))), llama, repo_id, folder, filenames, description, known_total, read_memory_stats(), bool(gen.get("include_free_swap", False)))

def _collect_status(req_host: str) -> dict:
    cfg = llm_config.load_config()
    gen, llama, web_cfg = cfg.get("general", {}), cfg.get("llama", {}), llm_config.get_ui_cfg(cfg)
    state_dir = Path(expand_cmd(gen.get("state_dir", "~/.local/state/llm-cc")))
    state_dir.mkdir(parents=True, exist_ok=True)
    llm_pid = is_pid_running(state_dir / "llama.pid")
    active_name = (state_dir / "active.txt").read_text(encoding="utf-8").strip() if (state_dir / "active.txt").exists() else ""
    lport = int(llama.get("port", 8080))
    mem_stats = read_memory_stats()
    models_root = Path(expand_cmd(gen.get("models_dir", "~/ai/models/llm-cc")))
    router_mem: dict[str, dict[str, int]] = {}

    def _parse_slots(slots_obj, mname: str) -> dict | None:
        if not isinstance(slots_obj, list) or not slots_obj:
            return None
        n_ctx = max(1, max(int(sl.get("n_ctx", 0)) for sl in slots_obj))
        used_tok = 0
        for sl in slots_obj:
            pt = int(sl.get("n_prompt_tokens", 0))
            pc = int(sl.get("n_prompt_tokens_cache", 0))
            nt_list = sl.get("next_token") or []
            dec = sum(int(nt.get("n_decoded", 0)) for nt in nt_list if isinstance(nt, dict))
            used_tok = max(used_tok, max(pt, pc) + dec)
        if mname in router_mem and router_mem[mname]["weights"] > 0:
            weights = router_mem[mname]["weights"]
            kv_total = max(0, router_mem[mname]["context"] + router_mem[mname]["compute"])
        else:
            mdir = models_root / mname
            weights = sum(f.stat().st_size for f in mdir.iterdir() if f.is_file() and f.suffix.lower() == ".gguf") if mdir.exists() else 0
            gpu_used = max(weights, int(mem_stats.get("gpu_used", 0)))
            kv_total = max(0, gpu_used - weights)
        kv_used = int(kv_total * (used_tok / n_ctx))
        kv_free = max(0, kv_total - kv_used)
        return {"model": mname, "total_ctx": n_ctx, "used_ctx": used_tok, "slots": len(slots_obj), "weights_bytes": weights, "kv_used_bytes": kv_used, "kv_free_bytes": kv_free}

    port_up = is_port_in_use(lport)
    is_router = (llm_pid is not None or port_up) and (active_name in ("ROUTER", "Router Mode"))
    llama_state, ctx_info, loaded_models, router_models, loaded_model = "stopped", None, [], {}, ""
    if llm_pid is not None or port_up:
        if not is_router and llm_pid is None and port_up:
            mprobe = _fetch_json_local(lport, "/models")
            if isinstance(mprobe, dict) and len(mprobe.get("data", [])) > 1:
                is_router = True
        if is_router:
            mdata = _fetch_json_local(lport, "/models")
            if isinstance(mdata, dict):
                llama_state = "ready"
                loaded_list = []
                for item in mdata.get("data", []):
                    if mid := item.get("id", ""):
                        st_obj = item.get("status") or {}
                        st_v = st_obj.get("value", "") if isinstance(st_obj, dict) else ""
                        if is_recently_unloaded(mid):
                            st_v = "unloaded"
                        router_models[mid] = st_v
                        mem_obj = item.get("memory") or (st_obj.get("memory") if isinstance(st_obj, dict) else None)
                        if isinstance(mem_obj, dict) and mem_obj.get("status") == "measured":
                            bucket = mem_obj.get("effective") or mem_obj.get("max") or mem_obj.get("min")
                            devs = bucket.get("devices", []) if isinstance(bucket, dict) else []
                            gpu_devs = [d for d in devs if isinstance(d, dict) and d.get("kind") == "device"]
                            use_devs = gpu_devs or [d for d in devs if isinstance(d, dict)]
                            wb = sum(int(d.get("model", 0) or 0) for d in use_devs)
                            cb = sum(int(d.get("context", 0) or 0) for d in use_devs)
                            compb = sum(int(d.get("compute", 0) or 0) for d in use_devs)
                            if wb + cb + compb > 0:
                                router_mem[mid] = {"weights": wb, "context": cb, "compute": compb}
                        if st_v == "loaded":
                            loaded_list.append(mid)
                for k_stale in [k for k in _SLOTS_CACHE if k not in loaded_list]:
                    _SLOTS_CACHE.pop(k_stale, None)
                for mid in loaded_list:
                    if is_recently_unloaded(mid):
                        continue
                    parsed = _parse_slots(_fetch_json_local(lport, f"/slots?model={urllib.parse.quote(mid)}"), mid)
                    if parsed:
                        _SLOTS_CACHE[mid] = parsed
                    elif mid in _SLOTS_CACHE:
                        parsed = _SLOTS_CACHE[mid]
                    elif mid in router_mem:
                        rm = router_mem[mid]
                        parsed = {"model": mid, "total_ctx": 0, "used_ctx": 0, "slots": 0, "weights_bytes": rm["weights"], "kv_used_bytes": 0, "kv_free_bytes": max(0, rm["context"] + rm["compute"])}
                    if parsed:
                        loaded_models.append(parsed)
                if loaded_list:
                    loaded_model = loaded_list[-1]
                    ctx_info = loaded_models[-1] if loaded_models else None
            else:
                llama_state = "starting"
        else:
            loaded_model = active_name
            slots = _fetch_json_local(lport, "/slots")
            if isinstance(slots, list):
                llama_state = "ready"
                ctx_info = _parse_slots(slots, active_name)
                if ctx_info:
                    _SLOTS_CACHE[active_name] = ctx_info
                    loaded_models = [ctx_info]
            elif active_name in _SLOTS_CACHE and port_up:
                llama_state = "ready"
                ctx_info = _SLOTS_CACHE[active_name]
                loaded_models = [ctx_info]
            else:
                llama_state = "loading" if is_port_in_use(lport) else "starting"

    hostname = req_host.split(":")[0] if req_host else "127.0.0.1"
    svcs = []
    for sd in _service_descriptors(cfg):
        pid = is_pid_running(state_dir / sd["pid_name"])
        arb_on = _is_service_arbitrated(cfg, sd["key"])
        check_port = sd["port"]
        if arb_on and sd["port"] > 0:
            scfg = llm_config.get_service_cfg(cfg, sd["key"])
            check_port = _arb_mod.compute_internal_port(sd["port"], int(scfg.get("internal_port", 0) or 0))
            if pid is not None or is_port_in_use(check_port):
                _arb_mod.ensure_proxy(sd["key"], sd["label"], sd["port"], check_port, scfg, _make_evict_callback())
            else:
                _arb_mod.stop_proxy(sd["key"])
        else:
            _arb_mod.stop_proxy(sd["key"])
        reachable = is_port_in_use(check_port) if check_port > 0 else False
        st = ("ready" if (reachable or sd["port"] <= 0) else "starting") if pid is not None else ("ready" if reachable else "stopped")
        lurl = sd["url"]
        if lurl and hostname not in ("127.0.0.1", "localhost"):
            lurl = lurl.replace("127.0.0.1", hostname).replace("localhost", hostname)
        svcs.append({"key": sd["key"], "label": sd["label"], "enabled": sd["enabled"], "installed": llm_config.is_service_installed(cfg, sd["key"]), "port": sd["port"], "pid": pid, "status": st, "url": lurl, "custom": sd["custom"], "arbitrated": arb_on})

    with DOWNLOAD_LOCK:
        dl = dict(DOWNLOAD_STATE)
    return {
        "memory": mem_stats,
        "include_free_swap": bool(gen.get("include_free_swap", False)),
        "swap_warn_percent": float(gen.get("swap_warn_percent", 50)),
        "swap_crit_percent": float(gen.get("swap_crit_percent", 80)),
        "llama": {"pid": llm_pid, "state": llama_state, "active_name": ("Router Mode" if is_router else (active_name or loaded_model)) if (llm_pid or port_up) else "", "loaded_model": loaded_model, "loaded_models": loaded_models, "is_router": is_router, "port": lport, "ctx_info": ctx_info, "router_models": router_models},
        "models": _list_models(cfg),
        "services": svcs,
        "download": dl,
        "arbitration_event": _arb_mod.get_last_event(20.0),
        "web": {"host": web_cfg["host"], "port": web_cfg["port"], "token_protected": bool(_active_token(cfg)), "autostart": (_autostart_mod.get_autostart_status() if _autostart_mod else None)},
        "cfg": cfg,
        "config_error": llm_config.LAST_ERROR or "",
    }


