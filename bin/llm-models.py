#!/usr/bin/env python3
"""Centralized model management and Hugging Face downloader for llm-cc."""
import json, os, re, shutil, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

U_HF = "https:" + chr(47) * 2 + "huggingface.co"
DOWNLOAD_LOCK = threading.Lock()
DOWNLOAD_STATE = {"active": False, "repo_id": "", "folder": "", "current_file": "", "done_bytes": 0, "total_bytes": 0, "status": "idle", "error": ""}

def parse_model_conf(conf_path: Path, defaults: dict | None = None) -> dict:
    d = defaults or {}
    data = {"DESCRIPTION": "", "CTX_SIZE": str(d.get("default_ctx_size", 32768)), "CACHE_REUSE": str(d.get("default_cache_reuse", 256)), "TEMP": str(d.get("default_temp", 0.7)), "TOP_P": str(d.get("default_top_p", 0.9)), "TOP_K": str(d.get("default_top_k", 40)), "MIN_P": str(d.get("default_min_p", 0.05)), "EXTRA_ARGS": ""}
    if not conf_path.exists(): return data
    for line in conf_path.read_text(encoding="utf-8", errors="replace").splitlines():
        st = line.strip()
        if not st or st.startswith("#") or "=" not in st: continue
        k, v = [x.strip() for x in st.split("=", 1)]
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"): v = v[1:-1]
        if k in data: data[k] = v
    return data

def write_model_conf(conf_path: Path, conf: dict, defaults: dict | None = None) -> None:
    d = defaults or {}
    desc = str(conf.get("DESCRIPTION", "")).replace('"', '\\"')
    extra = str(conf.get("EXTRA_ARGS", "")).replace('"', '\\"')
    lines = [f'DESCRIPTION="{desc}"', f'CTX_SIZE={int(conf.get("CTX_SIZE", d.get("default_ctx_size", 32768)))}', f'CACHE_REUSE={int(conf.get("CACHE_REUSE", d.get("default_cache_reuse", 256)))}', f'TEMP={float(conf.get("TEMP", d.get("default_temp", 0.7)))}', f'TOP_P={float(conf.get("TOP_P", d.get("default_top_p", 0.9)))}', f'TOP_K={int(conf.get("TOP_K", d.get("default_top_k", 40)))}', f'MIN_P={float(conf.get("MIN_P", d.get("default_min_p", 0.05)))}', f'EXTRA_ARGS="{extra}"']
    conf_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

def list_models(models_dir: Path, llama_cfg: dict, fmt_bytes) -> list[dict]:
    if not models_dir.exists(): return []
    out = []
    for d in sorted(models_dir.iterdir()):
        if not d.is_dir(): continue
        ggufs = sorted(f for f in d.glob("*.gguf") if "mmproj" not in f.name.lower())
        if not ggufs: continue
        mmprojs = sorted(f for f in d.glob("*.gguf") if "mmproj" in f.name.lower())
        sz = sum(f.stat().st_size for f in d.glob("*.gguf") if f.is_file())
        conf = parse_model_conf(d / "model.conf", llama_cfg)
        out.append({"name": d.name, "description": conf["DESCRIPTION"] or d.name, "size_bytes": sz, "size_human": fmt_bytes(sz), "vision": bool(mmprojs), "conf": conf})
    return out

def delete_model(models_dir: Path, model: str, running: bool, active_name: str) -> tuple[int, dict]:
    m_dir = (models_dir / model).resolve()
    if not model or m_dir.parent != models_dir.resolve() or not m_dir.is_dir(): return 400, {"ok": False, "error": "Invalid model directory"}
    if running and active_name == model: return 409, {"ok": False, "error": "Stop the active model before deleting it"}
    shutil.rmtree(m_dir)
    return 200, {"ok": True}

def hf_token() -> str:
    tok = os.environ.get("HF_TOKEN", "").strip()
    if not tok and (Path.home() / ".cache/huggingface/token").exists():
        tok = (Path.home() / ".cache/huggingface/token").read_text(encoding="utf-8").strip()
    return tok

def hf_search(repo_id: str, fmt_bytes, read_mem) -> tuple[bool, dict]:
    repo_id = re.sub(r"^https?://huggingface[.]co/", "", repo_id.strip()).strip("/")
    if "/" not in repo_id: return False, {"error": "Enter a valid Hugging Face repo ID"}
    api_url = f"{U_HF}/api/models/{urllib.parse.quote(repo_id, safe='/')}?blobs=true"
    tok = hf_token()
    req = urllib.request.Request(api_url, headers={"User-Agent": "llm-cc-web/2.6"})
    if tok: req.add_header("Authorization", f"Bearer {tok}")
    try:
        try: resp = urllib.request.urlopen(req, timeout=15)
        except urllib.error.HTTPError as err:
            if err.code == 401 and tok: resp = urllib.request.urlopen(urllib.request.Request(api_url, headers={"User-Agent": "llm-cc-web/2.6"}), timeout=15)
            else: raise
        with resp: info = json.loads(resp.read().decode("utf-8"))
    except Exception as exc: return False, {"error": f"Hugging Face lookup failed: {exc}"}
    files = [{"filename": s.get("rfilename", ""), "size_bytes": int(s.get("size") or (s.get("lfs") or {}).get("size") or 0), "size_human": fmt_bytes(int(s.get("size") or (s.get("lfs") or {}).get("size") or 0)) or "Unknown", "is_mmproj": "mmproj" in s.get("rfilename", "").lower()} for s in info.get("siblings", []) if s.get("rfilename", "").lower().endswith(".gguf")]
    files.sort(key=lambda x: x["filename"].lower())
    suggested = re.sub(r"[^A-Za-z0-9._-]+", "-", repo_id.split("/")[-1]).strip("-")
    mem = read_mem()
    return True, {"repo_id": repo_id, "suggested_folder": suggested, "files": files, "has_token": bool(tok), "free_ram": mem.get("free_ram", 0), "gpu_total": mem.get("gpu_total", 0), "gpu_free": max(0, mem.get("gpu_total", 0) - mem.get("gpu_used", 0)), "is_uma": bool(mem.get("is_uma", False))}

def start_hf_download(models_dir: Path, llama_cfg: dict, repo_id: str, folder: str, filenames: list[str], description: str = "", known_total: int = 0) -> tuple[bool, str]:
    with DOWNLOAD_LOCK:
        if DOWNLOAD_STATE["active"]: return False, "A download is already in progress"
    if not filenames: return False, "No files selected"
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", folder.strip()).strip("-")
    if not safe: return False, "Invalid target folder name"
    dest_dir = models_dir / safe
    with DOWNLOAD_LOCK:
        DOWNLOAD_STATE.update({"active": True, "cancelled": False, "repo_id": repo_id, "folder": safe, "file_idx": 1, "file_count": len(filenames), "current_file": Path(filenames[0]).name, "done_bytes": 0, "total_bytes": max(0, int(known_total)), "speed_bps": 0, "status": "downloading", "error": ""})
    def worker():
        t0 = time.monotonic()
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            tok = hf_token()
            for idx, fn in enumerate(filenames, 1):
                with DOWNLOAD_LOCK:
                    if DOWNLOAD_STATE.get("cancelled"): raise RuntimeError("Download cancelled by user.")
                    DOWNLOAD_STATE.update({"file_idx": idx, "current_file": Path(fn).name})
                req = urllib.request.Request(f"{U_HF}/{urllib.parse.quote(repo_id, safe='/')}/resolve/main/{urllib.parse.quote(fn, safe='/')}", headers={"User-Agent": "llm-cc-web/2.6"})
                if tok: req.add_header("Authorization", f"Bearer {tok}")
                out_f, tmp_f = dest_dir / Path(fn).name, dest_dir / (Path(fn).name + ".part")
                with urllib.request.urlopen(req, timeout=60) as resp:
                    cl = int(resp.headers.get("Content-Length") or 0)
                    if known_total <= 0 and cl > 0:
                        with DOWNLOAD_LOCK: DOWNLOAD_STATE["total_bytes"] += cl
                    with open(tmp_f, "wb") as fp:
                        while chunk := resp.read(524288):
                            with DOWNLOAD_LOCK:
                                if DOWNLOAD_STATE.get("cancelled"): raise RuntimeError("Download cancelled by user.")
                                DOWNLOAD_STATE["done_bytes"] += len(chunk)
                                DOWNLOAD_STATE["speed_bps"] = int(DOWNLOAD_STATE["done_bytes"] / max(0.1, time.monotonic() - t0))
                            fp.write(chunk)
                tmp_f.replace(out_f)
            if not (dest_dir / "model.conf").exists(): write_model_conf(dest_dir / "model.conf", {"DESCRIPTION": description.strip() or safe}, llama_cfg)
            with DOWNLOAD_LOCK: DOWNLOAD_STATE.update({"active": False, "status": "done"})
        except Exception as exc:
            with DOWNLOAD_LOCK: DOWNLOAD_STATE.update({"active": False, "status": "error", "error": str(exc)})
    threading.Thread(target=worker, daemon=True).start()
    return True, f"Downloading {len(filenames)} file(s) into {safe}"
