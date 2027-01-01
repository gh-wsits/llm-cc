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
        meta = inspect_gguf(ggufs[0])
        vram = estimate_vram_bytes(sz, meta, conf)
        out.append({
            "name": d.name, "description": conf["DESCRIPTION"] or d.name,
            "size_bytes": sz, "size_human": fmt_bytes(sz),
            "vision": bool(mmprojs), "mmproj_files": [m.name for m in mmprojs],
            "gguf_files": [g.name for g in ggufs], "meta": meta,
            "vram": {**vram, "kv_human": fmt_bytes(vram["kv_bytes"]), "total_human": fmt_bytes(vram["total_bytes"])},
            "conf": conf,
        })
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

def start_hf_download(models_dir: Path, llama_cfg: dict, repo_id: str, folder: str, filenames: list[str], description: str = "", known_total: int = 0, mem: dict | None = None, include_swap: bool = False) -> tuple[bool, str]:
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
            if not (dest_dir / "model.conf").exists():
                ggufs = sorted(f for f in dest_dir.glob("*.gguf") if "mmproj" not in f.name.lower())
                mms = sorted(f for f in dest_dir.glob("*.gguf") if "mmproj" in f.name.lower())
                tot_sz = sum(f.stat().st_size for f in dest_dir.glob("*.gguf") if f.is_file())
                conf = build_preset_conf(safe, inspect_gguf(ggufs[0]) if ggufs else {}, llama_cfg, dest_dir, mms[0].name if mms else "", description.strip(), tot_sz, mem, include_swap)
                write_model_conf(dest_dir / "model.conf", conf, llama_cfg)
            with DOWNLOAD_LOCK: DOWNLOAD_STATE.update({"active": False, "status": "done"})
        except Exception as exc:
            with DOWNLOAD_LOCK: DOWNLOAD_STATE.update({"active": False, "status": "error", "error": str(exc)})
    threading.Thread(target=worker, daemon=True).start()
    return True, f"Downloading {len(filenames)} file(s) into {safe}"

import struct

_FTYPE_MAP = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1", 10: "Q2_K", 11: "Q3_K_S", 12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M", 16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K", 19: "IQ2_XXS", 20: "IQ2_XS", 22: "IQ3_XXS", 23: "IQ1_S", 24: "IQ4_NL", 25: "IQ3_S", 26: "IQ3_M", 27: "IQ2_S", 28: "IQ2_M", 29: "IQ4_XS", 30: "IQ1_M", 31: "BF16", 32: "BF16"}
_SCALAR_FMT = {0: ("<B", 1), 1: ("<b", 1), 2: ("<H", 2), 3: ("<h", 2), 4: ("<I", 4), 5: ("<i", 4), 6: ("<f", 4), 7: ("<?", 1), 10: ("<Q", 8), 11: ("<q", 8), 12: ("<d", 8)}

def _gguf_str(fp) -> str:
    raw = fp.read(8)
    if len(raw) < 8: return ""
    n = struct.unpack("<Q", raw)[0]
    return fp.read(min(n, 65536)).decode("utf-8", errors="replace") if n <= 65536 else ""

def _gguf_val(fp, vtype: int, keep: bool):
    if vtype == 8:
        n = struct.unpack("<Q", fp.read(8))[0]
        if keep and n <= 4096: return fp.read(n).decode("utf-8", errors="replace")
        fp.seek(n, 1); return None
    if vtype in _SCALAR_FMT:
        fmt, sz = _SCALAR_FMT[vtype]
        val = struct.unpack(fmt, fp.read(sz))[0]
        return val if keep else None
    if vtype == 9:
        et, alen = struct.unpack("<IQ", fp.read(12))
        if et in _SCALAR_FMT: fp.seek(alen * _SCALAR_FMT[et][1], 1)
        else:
            for _ in range(alen): _gguf_val(fp, et, False)
        return None
    raise ValueError("Unknown GGUF vtype")

_GGUF_CACHE: dict[tuple[str, int, int], dict] = {}

def inspect_gguf(path: Path) -> dict:
    try:
        st = path.stat()
        ck = (str(path), st.st_mtime_ns, st.st_size)
        if ck in _GGUF_CACHE:
            return dict(_GGUF_CACHE[ck])
    except OSError:
        ck = None
    meta = {"arch": "", "model_name": "", "quant": "", "layers": 0, "ctx_train": 0, "embd": 0, "heads": 0, "heads_kv": 0, "head_dim": 0}
    try:
        with open(path, "rb") as fp:
            if fp.read(4) != b"GGUF": return meta
            ver = struct.unpack("<I", fp.read(4))[0]
            if ver not in (2, 3): return meta
            _, kv_cnt = struct.unpack("<QQ", fp.read(16))
            wanted = {"general.architecture", "general.name", "general.file_type"}
            for _ in range(min(kv_cnt, 4096)):
                k = _gguf_str(fp)
                vt = struct.unpack("<I", fp.read(4))[0]
                is_w = k in wanted or k.endswith((".block_count", ".context_length", ".embedding_length", ".attention.head_count", ".attention.head_count_kv", ".attention.key_length"))
                val = _gguf_val(fp, vt, is_w)
                if not is_w or val is None: continue
                if k == "general.architecture": meta["arch"] = str(val)
                elif k == "general.name": meta["model_name"] = str(val)
                elif k == "general.file_type": meta["quant"] = _FTYPE_MAP.get(int(val), f"FT{val}")
                elif k.endswith(".block_count"): meta["layers"] = int(val)
                elif k.endswith(".context_length"): meta["ctx_train"] = int(val)
                elif k.endswith(".embedding_length"): meta["embd"] = int(val)
                elif k.endswith(".attention.head_count"): meta["heads"] = int(val)
                elif k.endswith(".attention.head_count_kv"): meta["heads_kv"] = int(val)
                elif k.endswith(".attention.key_length"): meta["head_dim"] = int(val)
    except Exception: pass
    if not meta["head_dim"] and meta["embd"] and meta["heads"]:
        meta["head_dim"] = meta["embd"] // meta["heads"]
    if ck is not None and meta["arch"]:
        _GGUF_CACHE[ck] = dict(meta)
    return meta

def estimate_vram_bytes(size_bytes: int, meta: dict, conf: dict) -> dict:
    ctx = int(conf.get("CTX_SIZE") or 32768)
    extra = str(conf.get("EXTRA_ARGS") or "")
    def _q_bytes(flag: str) -> float:
        m = re.search(rf"{flag}\s+(f32|f16|bf16|q8_0|q5_1|q5_0|q4_1|q4_0)", extra)
        t = m.group(1) if m else "f16"
        return {"f32": 4.0, "f16": 2.0, "bf16": 2.0, "q8_0": 1.06, "q5_1": 0.75, "q5_0": 0.69, "q4_1": 0.625, "q4_0": 0.56}.get(t, 2.0)
    layers = meta.get("layers") or 32
    h_kv = meta.get("heads_kv") or meta.get("heads") or 8
    h_dim = meta.get("head_dim") or 128
    kv_bytes = int(layers * ctx * h_kv * h_dim * (_q_bytes("-ctk") + _q_bytes("-ctv")))
    overhead = int(384 * 1024 * 1024 + size_bytes * 0.03)
    return {"weights_bytes": size_bytes, "kv_bytes": kv_bytes, "total_bytes": size_bytes + kv_bytes + overhead}

def sanitize_slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-")

def rename_model(models_dir: Path, old_name: str, new_name: str, running: bool, active_name: str) -> tuple[int, dict]:
    slug = sanitize_slug(new_name)
    src = (models_dir / old_name).resolve()
    dst = (models_dir / slug).resolve()
    if not old_name or not slug or src.parent != models_dir.resolve() or dst.parent != models_dir.resolve():
        return 400, {"ok": False, "error": "Invalid model name"}
    if not src.is_dir():
        return 404, {"ok": False, "error": "Source model not found"}
    if dst.exists():
        return 409, {"ok": False, "error": f"Target '{slug}' already exists"}
    if running and active_name == old_name:
        return 409, {"ok": False, "error": "Stop the active model before renaming it"}
    src.rename(dst)
    conf_p = dst / "model.conf"
    if conf_p.exists():
        c_txt = conf_p.read_text(encoding="utf-8", errors="replace")
        conf_p.write_text(c_txt.replace(f"/{old_name}/", f"/{slug}/"), encoding="utf-8")
    return 200, {"ok": True, "name": slug}

def clone_model(models_dir: Path, src_name: str, new_name: str, new_desc: str = "") -> tuple[int, dict]:
    slug = sanitize_slug(new_name)
    src = (models_dir / src_name).resolve()
    dst = (models_dir / slug).resolve()
    if not src_name or not slug or src.parent != models_dir.resolve() or dst.parent != models_dir.resolve():
        return 400, {"ok": False, "error": "Invalid model name"}
    if not src.is_dir():
        return 404, {"ok": False, "error": "Source model not found"}
    if dst.exists():
        return 409, {"ok": False, "error": f"Target '{slug}' already exists"}
    dst.mkdir(parents=True)
    for g in src.glob("*.gguf"):
        (dst / g.name).symlink_to(g.resolve())
    conf = parse_model_conf(src / "model.conf")
    conf["DESCRIPTION"] = new_desc.strip() or f"{conf['DESCRIPTION'] or src_name} ({slug})"
    write_model_conf(dst / "model.conf", conf)
    return 200, {"ok": True, "name": slug}

def build_preset_conf(slug: str, meta: dict, llama_cfg: dict, dest_dir: Path, mmproj_name: str = "", desc: str = "", size_bytes: int = 0, mem: dict | None = None, include_swap: bool = False, cur_extra: str = "") -> dict:
    arch, name = (meta.get("arch") or "").lower(), (meta.get("model_name") or slug).lower()
    is_coder = any(k in name for k in ("coder", "devstral", "codestral", "deepseek-coder"))
    is_think = any(k in arch or k in name for k in ("qwen3", "r1", "qwq", "reasoning")) and not is_coder
    mem = mem or {}
    is_uma, has_gpu = bool(mem.get("is_uma", False)), bool(mem.get("has_gpu", False))
    gpu_tot, gpu_used = int(mem.get("gpu_total") or 0), int(mem.get("gpu_used") or 0)
    ram_free = int(mem.get("free_ram") or 0)
    swap_free = max(0, int(mem.get("swap_total") or 0) - int(mem.get("swap_used") or 0)) if include_swap else 0

    if is_uma:
        max_budget = ram_free + gpu_used + swap_free
        free_now = ram_free + swap_free
    elif has_gpu and gpu_tot > 0:
        max_budget = gpu_tot
        free_now = max(0, gpu_tot - gpu_used)
    else:
        max_budget = ram_free + swap_free
        free_now = max_budget
    if max_budget <= 0:
        max_budget = free_now = 32 * 1024**3

    ctx_cap = min(131072, int(meta.get("ctx_train") or 32768))
    candidates = [c for c in (131072, 65536, 32768, 16384, 8192, 4096) if c <= ctx_cap] or [4096]
    chosen_ctx, kv_q = candidates[-1], "q8_0"
    if size_bytes > 0:
        for q_try in ("q8_0", "q4_0"):
            found = False
            for c_try in candidates:
                est = estimate_vram_bytes(size_bytes, meta, {"CTX_SIZE": c_try, "EXTRA_ARGS": f"-ctk {q_try} -ctv {q_try}"})["total_bytes"]
                if est <= max_budget * 0.88:
                    chosen_ctx, kv_q, found = c_try, q_try, True
                    break
            if found:
                break
    else:
        chosen_ctx = min(32768, ctx_cap)

    g_args = str(llama_cfg.get("global_extra_args") or "")
    extra = []
    if "--jinja" not in g_args:
        extra.append("--jinja")
    if "-fa" not in g_args:
        extra.append("-fa")
    extra.extend([f"-ctk {kv_q}", f"-ctv {kv_q}"])
    if (is_uma or has_gpu) and "-ngl" not in g_args:
        extra.append("-ngl 99")
    if is_think:
        extra.append("--reasoning-format deepseek")
        t, tp, tk, mp = 0.6, 0.95, 20, 0.0
    elif is_coder:
        t, tp, tk, mp = 0.2, 0.85, 20, 0.05
    else:
        t, tp, tk, mp = float(llama_cfg.get("default_temp", 0.7)), float(llama_cfg.get("default_top_p", 0.9)), int(llama_cfg.get("default_top_k", 40)), float(llama_cfg.get("default_min_p", 0.05))
    if cur_extra:
        for tok in cur_extra.split():
            if tok not in " ".join(extra) and tok not in g_args:
                extra.append(tok)
    est_final = estimate_vram_bytes(size_bytes, meta, {"CTX_SIZE": chosen_ctx, "EXTRA_ARGS": " ".join(extra)}) if size_bytes > 0 else {}
    return {
        "DESCRIPTION": desc.strip() or f"{meta.get('model_name') or slug} ({meta.get('quant') or 'GGUF'})",
        "CTX_SIZE": chosen_ctx, "CACHE_REUSE": int(llama_cfg.get("default_cache_reuse", 256)),
        "TEMP": t, "TOP_P": tp, "TOP_K": tk, "MIN_P": mp, "EXTRA_ARGS": " ".join(extra),
        "_hw_note": {"budget_bytes": max_budget, "free_now": free_now, "is_uma": is_uma, "has_gpu": has_gpu, "est_bytes": est_final.get("total_bytes", 0), "kv_bytes": est_final.get("kv_bytes", 0), "has_mmproj": bool(mmproj_name)},
    }

def scan_import_sources(target_dir: str, fmt_bytes) -> dict:
    scan_p = Path(os.path.expanduser(target_dir.strip() or "~/Downloads"))
    if not scan_p.is_dir():
        return {"ok": False, "error": f"Directory not found: {scan_p}", "scan_dir": str(scan_p), "items": []}
    items = []
    m_root, b_root = scan_p / "manifests", scan_p / "blobs"
    if m_root.is_dir() and b_root.is_dir():
        for mf in sorted(m_root.rglob("*")):
            if not mf.is_file(): continue
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                blobs = [b_root / str(l.get("digest", "")).replace(":", "-") for l in data.get("layers", [])]
                blobs = [b for b in blobs if b.is_file() and b.stat().st_size > 1024 * 1024]
                if not blobs: continue
                blobs.sort(key=lambda x: x.stat().st_size, reverse=True)
                main_b = blobs[0]
                mm_b = next((b for b in blobs[1:] if any(k in inspect_gguf(b).get("arch", "").lower() for k in ("mmproj", "clip"))), None)
                meta = inspect_gguf(main_b)
                if not meta.get("arch"): continue
                rel = mf.relative_to(m_root).parts
                tag = f"{rel[-2]}-{rel[-1]}" if len(rel) >= 2 else mf.name
                slug = sanitize_slug(tag.replace(":latest", ""))
                sz = main_b.stat().st_size + (mm_b.stat().st_size if mm_b else 0)
                files = [{"src": str(main_b), "dst": f"{slug}.gguf"}] + ([{"src": str(mm_b), "dst": f"mmproj-{slug}.gguf"}] if mm_b else [])
                items.append({"source": "ollama", "label": f"{rel[-2]}:{rel[-1]}" if len(rel) >= 2 else mf.name, "suggested_name": slug, "size_bytes": sz, "size_human": fmt_bytes(sz), "vision": bool(mm_b), "meta": meta, "files": files})
            except Exception: continue
    else:
        for gf in sorted(scan_p.rglob("*.gguf")):
            if "mmproj" in gf.name.lower() or not gf.is_file(): continue
            meta = inspect_gguf(gf)
            slug = sanitize_slug(gf.stem)
            mms = sorted(m for m in gf.parent.glob("*mmproj*.gguf") if m.is_file())
            sz = gf.stat().st_size + sum(m.stat().st_size for m in mms)
            files = [{"src": str(gf), "dst": gf.name}] + [{"src": str(m), "dst": m.name} for m in mms]
            items.append({"source": "gguf", "label": str(gf.relative_to(scan_p)), "suggested_name": slug, "size_bytes": sz, "size_human": fmt_bytes(sz), "vision": bool(mms), "meta": meta, "files": files})
    return {"ok": True, "scan_dir": str(scan_p), "items": items}

def import_local_model(models_dir: Path, llama_cfg: dict, folder: str, files: list[dict], mode: str = "symlink", desc: str = "", mem: dict | None = None, include_swap: bool = False) -> tuple[int, dict]:
    slug = sanitize_slug(folder)
    if not slug or not files: return 400, {"ok": False, "error": "Invalid folder name or empty file list"}
    dest = (models_dir / slug).resolve()
    if dest.parent != models_dir.resolve(): return 400, {"ok": False, "error": "Invalid target path"}
    if dest.exists(): return 409, {"ok": False, "error": f"Model '{slug}' already exists"}
    dest.mkdir(parents=True)
    main_gguf, mmproj_name = None, ""
    try:
        for f in files:
            src, dst = Path(str(f["src"])), dest / Path(str(f["dst"])).name
            if not src.is_file(): raise FileNotFoundError(f"Missing source: {src}")
            if mode == "hardlink": os.link(src, dst)
            elif mode == "copy": shutil.copy2(src, dst)
            else: dst.symlink_to(src.resolve())
            if "mmproj" in dst.name.lower(): mmproj_name = dst.name
            elif main_gguf is None: main_gguf = dst
        meta = inspect_gguf(main_gguf) if main_gguf else {}
        tot_sz = sum(f.stat().st_size for f in dest.glob("*.gguf") if f.is_file())
        conf = build_preset_conf(slug, meta, llama_cfg, dest, mmproj_name, desc, tot_sz, mem, include_swap)
        write_model_conf(dest / "model.conf", conf, llama_cfg)
    except Exception as exc:
        shutil.rmtree(dest, ignore_errors=True)
        return 500, {"ok": False, "error": str(exc)}
    return 200, {"ok": True, "name": slug}
