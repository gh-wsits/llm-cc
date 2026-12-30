#!/usr/bin/env python3
"""Headless system memory/VRAM telemetry and model.conf helpers for llm-cc."""

from pathlib import Path
import shutil
import subprocess


def format_bytes(num_bytes: int) -> str:
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0:
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} PB"


def read_memory_stats() -> dict:
    """Return detailed memory stats in bytes including RAM, GPU VRAM/GTT, OS reserve, and Swap."""
    meminfo = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2:
                meminfo[parts[0].rstrip(":")] = int(parts[1]) * 1024
    except OSError:
        pass
    ram_total = meminfo.get("MemTotal", 0)
    ram_avail = meminfo.get("MemAvailable", 0)
    raw_ram_used = max(0, ram_total - ram_avail)
    swap_total = meminfo.get("SwapTotal", 0)
    swap_free = meminfo.get("SwapFree", 0)
    swap_used = max(0, swap_total - swap_free)

    vram_used = vram_total = gtt_used = gtt_total = 0
    drm = Path("/sys/class/drm")
    if drm.exists():
        for dev in sorted(drm.glob("card*/device")):
            vu, vt = dev / "mem_info_vram_used", dev / "mem_info_vram_total"
            gu, gt = dev / "mem_info_gtt_used", dev / "mem_info_gtt_total"
            if vu.exists() and vt.exists():
                try:
                    vram_used += int(vu.read_text().strip())
                    vram_total += int(vt.read_text().strip())
                    if gu.exists() and gt.exists():
                        gtt_used += int(gu.read_text().strip())
                        gtt_total += int(gt.read_text().strip())
                except (ValueError, OSError):
                    pass

    if vram_total == 0:
        nv_smi = shutil.which("nvidia-smi")
        if nv_smi:
            try:
                res = subprocess.run(
                    [nv_smi, "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=0.5, check=True,
                )
                for line in res.stdout.strip().splitlines():
                    parts = [x.strip() for x in line.split(",")]
                    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                        vram_used += int(parts[0]) * 1024 * 1024
                        vram_total += int(parts[1]) * 1024 * 1024
            except (OSError, subprocess.SubprocessError, ValueError):
                pass

    has_gpu = vram_total > 0
    gpu_used = (vram_used + gtt_used) if (has_gpu and gtt_total > 0) else vram_used
    gpu_total = max(vram_total, gtt_total) if (has_gpu and gtt_total > 0) else vram_total
    is_uma = has_gpu and (gpu_total >= ram_total * 0.75)

    if is_uma:
        sys_ram_used = max(0, raw_ram_used - gpu_used)
        os_reserve = max(0, ram_total - gpu_total)
        free_ram = max(0, ram_total - sys_ram_used - gpu_used - os_reserve)
    else:
        sys_ram_used = raw_ram_used
        os_reserve = 0
        free_ram = max(0, ram_total - sys_ram_used)

    return {
        "ram_total": ram_total,
        "sys_ram_used": sys_ram_used,
        "free_ram": free_ram,
        "os_reserve": os_reserve,
        "has_gpu": has_gpu,
        "is_uma": is_uma,
        "gpu_used": gpu_used,
        "gpu_total": gpu_total,
        "swap_used": swap_used,
        "swap_total": swap_total,
    }


def get_free_memory_summary() -> tuple[str, int]:
    """Return (label, free_bytes) for model download memory fit checks."""
    st = read_memory_stats()
    if st.get("has_gpu") and not st.get("is_uma") and st.get("gpu_total", 0) > 0:
        free_b = max(0, int(st["gpu_total"]) - int(st.get("gpu_used", 0)))
        return "Free Dedicated VRAM", free_b
    free_b = max(0, int(st.get("free_ram", 0)))
    lbl = "Free Unified RAM" if st.get("is_uma") else "Free System RAM"
    return lbl, free_b


def parse_model_conf(conf_path: Path, defaults: dict | None = None) -> dict:
    """Parse key=value model.conf with fallback defaults from [llama]."""
    d = defaults or {}
    data = {
        "DESCRIPTION": "",
        "CTX_SIZE": str(d.get("default_ctx_size", 32768)),
        "CACHE_REUSE": str(d.get("default_cache_reuse", 256)),
        "TEMP": str(d.get("default_temp", 0.7)),
        "TOP_P": str(d.get("default_top_p", 0.9)),
        "TOP_K": str(d.get("default_top_k", 40)),
        "MIN_P": str(d.get("default_min_p", 0.05)),
        "EXTRA_ARGS": "",
    }
    if not conf_path.exists():
        return data
    for line in conf_path.read_text(encoding="utf-8", errors="replace").splitlines():
        st = line.strip()
        if not st or st.startswith("#") or "=" not in st:
            continue
        k, v = [x.strip() for x in st.split("=", 1)]
        if len(v) >= 2 and ((v[0] == v[-1] == '"') or (v[0] == v[-1] == "'")):
            v = v[1:-1]
        if k in data:
            data[k] = v
    return data
