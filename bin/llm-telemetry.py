#!/usr/bin/env python3
"""Telemetry, memory/VRAM accounting, and Cairo bar rendering for llm-cc."""

import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import threading
import urllib.parse
import urllib.request
import webbrowser

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk, Pango
except ImportError:
    gi = None  # type: ignore
    Gdk = GLib = Gtk = Pango = None  # type: ignore

import sys
if "llm_config" in sys.modules:
    llm_config = sys.modules["llm_config"]
else:
    _cfg_candidates = [
        Path(__file__).resolve().parent / "llm-config",
        Path(__file__).resolve().parent.parent / "bin/llm-config",
        Path.home() / ".local/bin/llm-config",
        Path("/usr/local/bin/llm-config"),
        Path("/usr/bin/llm-config"),
    ]
    _which_cfg = shutil.which("llm-config")
    if _which_cfg:
        _cfg_candidates.insert(0, Path(_which_cfg))
    _CFG_MOD_PATH = next((p for p in _cfg_candidates if p.exists()), _cfg_candidates[0])
    _loader = importlib.machinery.SourceFileLoader("llm_config", str(_CFG_MOD_PATH))
    _spec = importlib.util.spec_from_file_location("llm_config", str(_CFG_MOD_PATH), loader=_loader)
    llm_config = importlib.util.module_from_spec(_spec)
    sys.modules["llm_config"] = llm_config
    _spec.loader.exec_module(llm_config)



expand_cmd = llm_config.expand
is_port_in_use = llm_config.is_port_in_use
is_pid_running = llm_config.is_pid_running

def format_bytes(num_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} PB"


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


class TelemetryMixin:
    def _on_include_free_swap_toggled(self, btn: Gtk.CheckButton):
        if getattr(self, "_syncing_free_swap", False):
            return
        self.cfg.setdefault("general", {})["include_free_swap"] = btn.get_active()
        llm_config.update_general_keys({"include_free_swap": btn.get_active()})
        self._update_memory_legend()
        self.mem_da.queue_draw()

    def _swap_rgba(self, st: dict) -> tuple[float, float, float, float]:
        gen = self.cfg.get("general", {})
        warn_pct = float(gen.get("swap_warn_percent", 50))
        crit_pct = float(gen.get("swap_crit_percent", 80))
        pct = (st["swap_used"] / st["swap_total"] * 100.0) if st["swap_total"] > 0 else 0.0
        if pct >= crit_pct:
            return (0.90, 0.11, 0.14, 0.95)
        if pct >= warn_pct:
            return (0.96, 0.49, 0.00, 0.92)
        return (0.85, 0.62, 0.12, 0.85)

    def _init_memory_legend(self):
        self.legend_items = {}
        leg_box = self.builder.get_object("mem_legend_box")
        specs = [
            ("ram", (0.21, 0.52, 0.89, 0.90), "Active operating system and application RAM"),
            ("gpu", (0.57, 0.25, 0.67, 0.90), "GPU memory (VRAM / dynamic AMD GTT allocation)"),
            ("free", (0.69, 0.69, 0.71, 0.65), "Available fast physical memory before swapping"),
            ("reserve", (0.37, 0.36, 0.39, 0.75), "OS-Reserved RAM: Hardware/UEFI UMA carveout (MemTotal vs. GTT limit) plus Linux kernel slab, page tables, driver buffers, and vm.min_free_kbytes"),
            ("swap", (0.90, 0.11, 0.14, 0.95), f"Used swap space (Warn: {self.cfg.get('general', {}).get('swap_warn_percent', 50)}% • Critical: {self.cfg.get('general', {}).get('swap_crit_percent', 80)}% in config.toml)"),
            ("free_swap", (0.95, 0.72, 0.35, 0.35), "Remaining unused swap capacity"),
        ]
        for key, rgba, tip in specs:
            item_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5, valign=Gtk.Align.CENTER)
            item_box.set_tooltip_text(tip)
            swatch = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
            swatch.set_size_request(10, 10)
            swatch.connect("draw", self._draw_swatch, key)
            lbl = Gtk.Label(valign=Gtk.Align.CENTER)
            item_box.pack_start(swatch, False, False, 0)
            item_box.pack_start(lbl, False, False, 0)
            item_box.show_all()
            leg_box.insert(item_box, -1)
            fb_child = item_box.get_parent()
            if fb_child is not None:
                fb_child.set_can_focus(False)
            self.legend_items[key] = {"box": fb_child or item_box, "swatch": swatch, "lbl": lbl, "rgba": rgba}

    def _draw_swatch(self, widget: Gtk.DrawingArea, cr, key: str):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        cr.set_source_rgba(*self.legend_items[key]["rgba"])
        cr.rectangle(0, 0, w, h)
        cr.fill()
        return False

    def _update_memory_legend(self):
        st = self.mem_stats
        self.legend_items["ram"]["lbl"].set_markup(f"RAM: <b>{format_bytes(st['sys_ram_used'])}</b>")

        if st["has_gpu"]:
            g_lbl = "VRAM/GTT" if st["is_uma"] else "VRAM"
            self.legend_items["gpu"]["lbl"].set_markup(f"{g_lbl}: <b>{format_bytes(st['gpu_used'])}</b>")
            self.legend_items["gpu"]["box"].set_visible(True)
        else:
            self.legend_items["gpu"]["box"].set_visible(False)

        self.legend_items["free"]["lbl"].set_markup(f"Free: <b>{format_bytes(st['free_ram'])}</b>")

        if st["is_uma"] and st["os_reserve"] > 0:
            self.legend_items["reserve"]["lbl"].set_markup(f"Reserve: <b>{format_bytes(st['os_reserve'])}</b>")
            self.legend_items["reserve"]["box"].set_visible(True)
        else:
            self.legend_items["reserve"]["box"].set_visible(False)

        if st["swap_total"] > 0:
            gen = self.cfg.get("general", {})
            warn_pct = float(gen.get("swap_warn_percent", 50))
            swap_pct = (st["swap_used"] / st["swap_total"]) * 100.0
            self.legend_items["swap"]["rgba"] = self._swap_rgba(st)
            self.legend_items["swap"]["swatch"].queue_draw()
            prefix = "⚠ " if swap_pct >= warn_pct else ""
            self.legend_items["swap"]["lbl"].set_markup(
                f"{prefix}Swap: <b>{format_bytes(st['swap_used'])}</b> / {format_bytes(st['swap_total'])} ({swap_pct:.0f}%)"
            )
            self.legend_items["swap"]["box"].set_visible(True)
            free_swap = max(0, st["swap_total"] - st["swap_used"])
            if bool(gen.get("include_free_swap", False)) and free_swap > 0:
                self.legend_items["free_swap"]["lbl"].set_markup(f"Free Swap: <b>{format_bytes(free_swap)}</b>")
                self.legend_items["free_swap"]["box"].set_visible(True)
            else:
                self.legend_items["free_swap"]["box"].set_visible(False)
        else:
            self.legend_items["swap"]["box"].set_visible(False)
            self.legend_items["free_swap"]["box"].set_visible(False)

        tt_lines = [
            f"System RAM: {format_bytes(st['sys_ram_used'])}",
            f"GPU Memory: {format_bytes(st['gpu_used'])} / {format_bytes(st['gpu_total'])}",
            f"Free Fast RAM: {format_bytes(st['free_ram'])}",
        ]
        if st["os_reserve"] > 0:
            tt_lines.append(f"OS Reserved RAM: {format_bytes(st['os_reserve'])}")
        if st["swap_total"] > 0:
            tt_lines.append(f"Swap: {format_bytes(st['swap_used'])} / {format_bytes(st['swap_total'])}")
        self.mem_da.set_tooltip_text("\n".join(tt_lines))

    def _ctx_breakdown(self, info: dict) -> tuple[int, int, int, int, int, float]:
        mname = info["model"]
        rmem = getattr(self, "_router_model_mem", {})
        if mname in rmem and rmem[mname]["weights"] > 0:
            weights = rmem[mname]["weights"]
            kv_total = max(0, rmem[mname]["context"] + rmem[mname]["compute"])
        else:
            weights = max(0, int(info.get("weights_bytes", 0)))
            gpu_used = max(weights, int(self.mem_stats.get("gpu_used", 0)))
            kv_total = max(0, gpu_used - weights)
        n_ctx = max(1, int(info.get("n_ctx", 1)))
        used_tok = max(0, min(n_ctx, int(info.get("used_tokens", 0))))
        pct = (used_tok / n_ctx) * 100.0
        kv_used = int(kv_total * (used_tok / n_ctx))
        kv_free = max(0, kv_total - kv_used)
        return weights, kv_used, kv_free, used_tok, n_ctx, pct

    def _draw_single_ctx_bar(self, widget: Gtk.DrawingArea, cr, info: dict | None):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        if w <= 2 or h <= 2:
            return False
        if not info:
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.10); cr.rectangle(0, 0, w, h); cr.fill()
            return False
        weights, kv_used, kv_free, _, _, _ = self._ctx_breakdown(info)
        total = max(1, weights + kv_used + kv_free)
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.14); cr.rectangle(0, 0, w, h); cr.fill()
        x = 0.0
        for val, rgba in ((weights, (0.57, 0.25, 0.67, 0.90)), (kv_used, (0.16, 0.63, 0.60, 0.95)), (kv_free, (0.57, 0.25, 0.67, 0.28))):
            if val <= 0:
                continue
            seg_w = max(3.0, (val / total) * w) if val == kv_used else (val / total) * w
            cr.set_source_rgba(*rgba); cr.rectangle(x, 0, seg_w, h); cr.fill(); x += seg_w
        return False

    def _on_draw_context(self, widget: Gtk.DrawingArea, cr):
        items = getattr(self, "_ctx_list", None) or ([self._ctx_info] if getattr(self, "_ctx_info", None) else [])
        return self._draw_single_ctx_bar(widget, cr, items[0] if items else None)

    def _ensure_extra_ctx_box(self) -> Gtk.Box:
        box = getattr(self, "_extra_ctx_box", None)
        if box is None:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            parent = self.lbl_ctx_legend.get_parent()
            if isinstance(parent, Gtk.Box):
                parent.pack_start(box, False, False, 2)
            self._extra_ctx_box = box
        return box

    def _format_ctx_row(self, info: dict) -> tuple[str, str]:
        mname = info["model"]
        weights, kv_used, kv_free, used_tok, n_ctx, pct = self._ctx_breakdown(info)
        rmem = getattr(self, "_router_model_mem", {})
        mk = (
            f'<b>{GLib.markup_escape_text(mname)}</b> • '
            f'<span foreground="#8e24aa">■</span> Weights: <b>{format_bytes(weights)}</b>  '
            f'<span foreground="#00897b">■</span> Context: <b>{used_tok:,}</b> / {n_ctx:,} tok ({pct:.1f}%)  '
            f'<span foreground="#9140ab" alpha="45%">■</span> Free KV: <b>{format_bytes(kv_free)}</b>'
        )
        tip = "\n".join([
            f"VRAM Breakdown for {mname}:",
            f"• Model Weights: {format_bytes(weights)}",
            f"• Active KV Context: {used_tok:,} / {n_ctx:,} tokens ({pct:.1f}%, ~{format_bytes(kv_used)})",
            f"• Pre-allocated Free KV Cache: {format_bytes(kv_free)} across {info.get('slots_count', 1)} slot(s)",
        ])
        if mname in rmem:
            tip += f"\n• /models Buffers: Weights {format_bytes(rmem[mname]['weights'])}, Context {format_bytes(rmem[mname]['context'])}, Compute {format_bytes(rmem[mname]['compute'])}"
        return mk, tip

    def _update_context_bar(self):
        items = getattr(self, "_ctx_list", None) or ([self._ctx_info] if getattr(self, "_ctx_info", None) else [])
        extra_box = self._ensure_extra_ctx_box()
        for ch in list(extra_box.get_children()):
            extra_box.remove(ch)
        self.ctx_da.set_size_request(-1, 16)
        if not items:
            self.lbl_ctx_header.set_label("Model & KV Context")
            self.lbl_ctx_header.set_sensitive(False); self.lbl_ctx_legend.set_sensitive(False)
            self.lbl_ctx_legend.set_text("No model loaded")
            self.ctx_da.set_tooltip_text("Start a model or load one in Router mode to inspect VRAM breakdown and context usage.")
            extra_box.hide()
            self.ctx_da.queue_draw(); return

        self.lbl_ctx_header.set_sensitive(True); self.lbl_ctx_legend.set_sensitive(True)
        self.lbl_ctx_header.set_label(f"Model & KV Context ({len(items)} models loaded)" if len(items) > 1 else "Model & KV Context")
        mk0, tip0 = self._format_ctx_row(items[0])
        self.lbl_ctx_legend.set_markup(mk0)
        self.ctx_da.set_tooltip_text(tip0)
        self.ctx_da.queue_draw()

        if len(items) > 1:
            for info in items[1:]:
                row_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                da = Gtk.DrawingArea()
                da.set_size_request(-1, 14)
                da.connect("draw", self._draw_single_ctx_bar, info)
                mk, tip = self._format_ctx_row(info)
                da.set_tooltip_text(tip)
                lbl = Gtk.Label(xalign=0)
                lbl.set_markup(mk)
                row_box.pack_start(da, False, False, 0)
                row_box.pack_start(lbl, False, False, 0)
                extra_box.pack_start(row_box, False, False, 0)
            extra_box.show_all()
        else:
            extra_box.hide()
    def _poll_model_context_async(self, port: int, model_names: list[str], is_router: bool):
        if getattr(self, "_ctx_poll_inflight", False):
            return
        self._ctx_poll_inflight = True

        def worker():
            results: list[dict] = []
            for model_name in model_names:
                try:
                    q = f"?model={urllib.parse.quote(model_name)}" if is_router else ""
                    url = "http://127.0.0.1" + f":{port}/slots{q}"
                    with urllib.request.urlopen(url, timeout=1.5) as resp:
                        slots = json.loads(resp.read().decode("utf-8", errors="replace"))
                    if isinstance(slots, list) and slots:
                        n_ctx = max(int(s.get("n_ctx", 0)) for s in slots)
                        used_tok = 0
                        for s in slots:
                            pt = int(s.get("n_prompt_tokens", 0))
                            pc = int(s.get("n_prompt_tokens_cache", 0))
                            nt_list = s.get("next_token") or []
                            dec = sum(int(nt.get("n_decoded", 0)) for nt in nt_list if isinstance(nt, dict))
                            used_tok = max(used_tok, max(pt, pc) + dec)
                        mdir = self.models_dir / model_name
                        weights = sum(f.stat().st_size for f in mdir.iterdir() if f.is_file() and f.suffix.lower() == ".gguf") if mdir.exists() else 0
                        results.append({"model": model_name, "weights_bytes": weights, "n_ctx": n_ctx, "used_tokens": used_tok, "slots_count": len(slots)})
                except Exception:
                    pass

            def apply_ctx():
                self._ctx_poll_inflight = False
                self._ctx_list = results
                self._ctx_info = results[-1] if results else None
                self._update_context_bar()
                return False

            GLib.idle_add(apply_ctx)

        threading.Thread(target=worker, daemon=True).start()

    def _on_draw_memory(self, widget: Gtk.DrawingArea, cr):
        st = self.mem_stats
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        if w <= 2 or h <= 2:
            return False

        # Background track
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.18)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        inc_fswap = bool(self.cfg.get("general", {}).get("include_free_swap", False))
        free_swap = max(0, st["swap_total"] - st["swap_used"]) if inc_fswap else 0
        if st["is_uma"]:
            total = st["ram_total"] + st["swap_used"] + free_swap
            if total <= 0:
                return False
            segments = [
                (st["sys_ram_used"], (0.21, 0.52, 0.89, 0.90)),
                (st["gpu_used"], (0.57, 0.25, 0.67, 0.90)),
                (st["free_ram"], (0.69, 0.69, 0.71, 0.30)),
                (st["os_reserve"], (0.37, 0.36, 0.39, 0.55)),
                (st["swap_used"], self._swap_rgba(st)),
                (free_swap, (0.95, 0.72, 0.35, 0.25)),
            ]
            x = 0.0
            for val, rgba in segments:
                if val <= 0:
                    continue
                seg_w = (val / total) * w
                cr.set_source_rgba(*rgba)
                cr.rectangle(x, 0, seg_w, h)
                cr.fill()
                x += seg_w
        else:
            # Dedicated GPU: split bar horizontally (left 65% RAM+Swap, right 35% Dedicated VRAM)
            ram_pool = st["ram_total"] + st["swap_used"]
            left_w = w * 0.63 if st["has_gpu"] else w
            if ram_pool > 0:
                x = 0.0
                for val, rgba in [
                    (st["sys_ram_used"], (0.21, 0.52, 0.89, 0.90)),
                    (st["free_ram"], (0.69, 0.69, 0.71, 0.30)),
                    (st["swap_used"], self._swap_rgba(st)),
                ]:
                    if val > 0:
                        sw = (val / ram_pool) * left_w
                        cr.set_source_rgba(*rgba)
                        cr.rectangle(x, 0, sw, h)
                        cr.fill()
                        x += sw
            if st["has_gpu"] and st["gpu_total"] > 0:
                rx = w * 0.65
                rw = w * 0.35
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.18)
                cr.rectangle(rx, 0, rw, h)
                cr.fill()
                cr.set_source_rgba(0.57, 0.25, 0.67, 0.90)
                cr.rectangle(rx, 0, min(1.0, st["gpu_used"] / st["gpu_total"]) * rw, h)
                cr.fill()

        # Subtle border around bar
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.45)
        cr.set_line_width(1.0)
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.stroke()
        return False

    def _poll_router_models_async(self, port: int):
        if getattr(self, "_router_poll_inflight", False):
            return
        self._router_poll_inflight = True

        def worker():
            new_states: dict[str, str] | None = None
            try:
                url = "http://127.0.0.1" + f":{port}/models"
                with urllib.request.urlopen(url, timeout=2.0) as resp:
                    payload = json.loads(resp.read().decode("utf-8", errors="replace"))
                parsed: dict[str, str] = {}
                new_mem: dict[str, dict[str, int]] = {}
                for item in payload.get("data", []):
                    mid = item.get("id")
                    st_obj = item.get("status") or {}
                    st = st_obj.get("value", "") if isinstance(st_obj, dict) else ""
                    if mid:
                        parsed[mid] = st
                        mem_obj = item.get("memory") or (st_obj.get("memory") if isinstance(st_obj, dict) else None)
                        if isinstance(mem_obj, dict) and mem_obj.get("status") == "measured":
                            bucket = mem_obj.get("effective") or mem_obj.get("max") or mem_obj.get("min")
                            devs = bucket.get("devices", []) if isinstance(bucket, dict) else []
                            gpu_devs = [d for d in devs if isinstance(d, dict) and d.get("kind") == "device"]
                            use_devs = gpu_devs or [d for d in devs if isinstance(d, dict)]
                            wb = sum(int(d.get("model", 0) or 0) for d in use_devs)
                            cb = sum(int(d.get("context", 0) or 0) for d in use_devs)
                            compb = sum(int(d.get("compute", 0) or 0) for d in use_devs)
                            totb = wb + cb + compb
                            if totb > 0:
                                new_mem[mid] = {
                                    "weights": wb,
                                    "context": cb,
                                    "compute": compb,
                                    "total": totb,
                                    "effective": mem_obj.get("effective") is not None,
                                }
                new_states = parsed
            except Exception:
                new_states, new_mem = None, {}

            def apply_states():
                self._router_poll_inflight = False
                if new_states is None:
                    return False
                states_changed = new_states != getattr(self, "_router_model_states", {})
                if states_changed:
                    self._router_model_states = new_states
                    for row in self.models_store:
                        r_st = new_states.get(row[0], "")
                        row[4] = "Loaded" if r_st == "loaded" else ("Loading…" if r_st == "loading" else "Router")
                if new_mem != getattr(self, "_router_model_mem", {}):
                    self._router_model_mem = new_mem
                    self._update_context_bar()
                if states_changed:
                    loaded = [m for m, sv in new_states.items() if sv == "loaded"]
                    if loaded:
                        self._poll_model_context_async(port, loaded, is_router=True)
                return False

            GLib.idle_add(apply_states)

        threading.Thread(target=worker, daemon=True).start()

    def _poll_memory_and_context(self, llm_pid: int | None, active_name: str, port: int):
        self.mem_stats = read_memory_stats()
        self._update_memory_legend()
        self.mem_da.queue_draw()
        if llm_pid is not None:
            if active_name in ("ROUTER", "Router Mode"):
                loaded = [m for m, st_val in getattr(self, "_router_model_states", {}).items() if st_val == "loaded"]
                if loaded:
                    self._poll_model_context_async(port, loaded, is_router=True)
                else:
                    self._ctx_list = []
                    self._ctx_info = None
                    self._update_context_bar()
            else:
                self._poll_model_context_async(port, [active_name], is_router=False)
        else:
            self._ctx_list = []
            self._ctx_info = None
            self._update_context_bar()

