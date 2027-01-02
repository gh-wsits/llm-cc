#!/usr/bin/env python3
"""Zero-dependency HTTP/1.1 + WebSocket reverse-proxy & VRAM arbiter for llm-cc."""

from __future__ import annotations

import json
import re
import selectors
import socket
import threading
import time
import urllib.error
import urllib.request
from typing import Callable

ARBITRATION_PRESETS: dict[str, dict[str, str]] = {
    "comfyui": {
        "label": "ComfyUI",
        "trigger_method": "POST",
        "trigger_path": r"^/prompt/?$",
        "cleanup_method": "POST",
        "cleanup_path": "/free",
        "cleanup_body": '{"unload_models": true, "free_memory": true}',
    },
    "a1111": {
        "label": "Automatic1111 / Forge",
        "trigger_method": "POST",
        "trigger_path": r"^/sdapi/v1/(txt2img|img2img)/?$",
        "cleanup_method": "POST",
        "cleanup_path": "/sdapi/v1/unload-checkpoint",
        "cleanup_body": "{}",
    },
    "invokeai": {
        "label": "InvokeAI",
        "trigger_method": "POST",
        "trigger_path": r"^/api/v1/queue/[^/]+/enqueue_batch/?$",
        "cleanup_method": "POST",
        "cleanup_path": "/api/v1/models/empty_model_cache",
        "cleanup_body": "{}",
    },
    "generic": {
        "label": "Custom / Generic",
        "trigger_method": "POST",
        "trigger_path": r"^/(generate|predict|infer|prompt)/?$",
        "cleanup_method": "",
        "cleanup_path": "",
        "cleanup_body": "",
    },
}

_LOCK = threading.Lock()
_PROXIES: dict[str, "_ServiceProxy"] = {}
_LAST_EVENT: dict[str, object] = {}


def compute_internal_port(public_port: int, explicit_internal: int = 0) -> int:
    if explicit_internal and explicit_internal > 0:
        return int(explicit_internal)
    if public_port <= 0:
        return 0
    cand = public_port + 10000
    return cand if cand <= 65535 else max(1024, public_port - 1000)


def rewrite_command_port(cmd_tokens: list[str], public_port: int, internal_port: int) -> list[str]:
    if public_port <= 0 or internal_port <= 0 or public_port == internal_port:
        return list(cmd_tokens)
    out: list[str] = []
    replaced = False
    i = 0
    p_str = str(public_port)
    i_str = str(internal_port)
    while i < len(cmd_tokens):
        tok = cmd_tokens[i]
        if tok in ("--port", "-p") and i + 1 < len(cmd_tokens):
            out.append(tok)
            if cmd_tokens[i + 1] == p_str:
                out.append(i_str)
                replaced = True
            else:
                out.append(cmd_tokens[i + 1])
            i += 2
            continue
        if tok.startswith("--port=") and tok.split("=", 1)[1] == p_str:
            out.append(f"--port={i_str}")
            replaced = True
            i += 1
            continue
        out.append(tok)
        i += 1
    if not replaced:
        for idx in range(len(out) - 1, 0, -1):
            if out[idx] == p_str:
                out[idx] = i_str
                replaced = True
                break
    if not replaced:
        out.extend(["--port", i_str])
    return out


def resolve_rule(svc_cfg: dict) -> dict[str, str]:
    preset_key = str(svc_cfg.get("arbitration_preset") or "comfyui").strip().lower()
    base = dict(ARBITRATION_PRESETS.get(preset_key, ARBITRATION_PRESETS["generic"]))
    for field in ("trigger_method", "trigger_path", "cleanup_method", "cleanup_path", "cleanup_body"):
        override = str(svc_cfg.get(field) or "").strip()
        if override:
            base[field] = override
    base["preset"] = preset_key if preset_key in ARBITRATION_PRESETS else "generic"
    return base


def record_event(kind: str, service: str, detail: str) -> None:
    with _LOCK:
        _LAST_EVENT.clear()
        _LAST_EVENT.update({"ts": time.time(), "kind": kind, "service": service, "detail": detail})


def get_last_event(max_age_sec: float = 20.0) -> dict[str, object] | None:
    with _LOCK:
        if not _LAST_EVENT:
            return None
        if time.time() - float(_LAST_EVENT.get("ts", 0)) > max_age_sec:
            return None
        return dict(_LAST_EVENT)


def _relay_sockets(client_sock: socket.socket, upstream_sock: socket.socket, idle_timeout: float = 300.0) -> None:
    sel = selectors.DefaultSelector()
    try:
        client_sock.setblocking(False)
        upstream_sock.setblocking(False)
        sel.register(client_sock, selectors.EVENT_READ, upstream_sock)
        sel.register(upstream_sock, selectors.EVENT_READ, client_sock)
        while True:
            events = sel.select(timeout=idle_timeout)
            if not events:
                break
            for key, _ in events:
                src: socket.socket = key.fileobj  # type: ignore[assignment]
                dst: socket.socket = key.data
                try:
                    chunk = src.recv(65536)
                except (BlockingIOError, InterruptedError):
                    continue
                except OSError:
                    return
                if not chunk:
                    return
                try:
                    dst.sendall(chunk)
                except OSError:
                    return
    finally:
        sel.close()


def _read_http_head(sock: socket.socket, max_bytes: int = 65536) -> tuple[bytes, bytes]:
    buf = bytearray()
    while b"\r\n\r\n" not in buf and len(buf) < max_bytes:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buf.extend(chunk)
    idx = buf.find(b"\r\n\r\n")
    if idx == -1:
        return bytes(buf), b""
    return bytes(buf[: idx + 4]), bytes(buf[idx + 4 :])


def _parse_headers(head_bytes: bytes) -> tuple[str, str]:
    lines = head_bytes.decode("latin-1", errors="replace").split("\r\n")
    parts = (lines[0] if lines else "").split(" ")
    method = parts[0].upper() if len(parts) >= 1 else "GET"
    path = (parts[1] if len(parts) >= 2 else "/").split("?", 1)[0]
    return method, path


class _ServiceProxy:
    key: str
    label: str
    public_port: int
    internal_port: int
    rule: dict[str, str]
    evict_cb: Callable[[str, str], None]
    _stop: threading.Event
    _sock: socket.socket | None
    _rx: re.Pattern[str]

    @classmethod
    def create(cls, key: str, label: str, public_port: int, internal_port: int, rule: dict[str, str], evict_cb: Callable[[str, str], None]) -> "_ServiceProxy":
        obj = cls()
        obj.key = key
        obj.label = label
        obj.public_port = public_port
        obj.internal_port = internal_port
        obj.rule = rule
        obj.evict_cb = evict_cb
        obj._stop = threading.Event()
        obj._sock = None
        obj._rx = re.compile(rule.get("trigger_path") or r"^$")
        return obj

    def start(self) -> bool:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind(("0.0.0.0", self.public_port))
            srv.listen(64)
            srv.settimeout(1.0)
        except OSError:
            srv.close()
            return False
        self._sock = srv
        threading.Thread(target=self._accept_loop, name=f"arb-proxy-{self.key}", daemon=True).start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _accept_loop(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                client, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(client,), daemon=True).start()

    def _handle_client(self, client: socket.socket) -> None:
        upstream: socket.socket | None = None
        try:
            client.settimeout(15.0)
            head, initial_body = _read_http_head(client)
            if not head:
                return
            method, path = _parse_headers(head)
            if method == (self.rule.get("trigger_method") or "POST").upper() and self._rx.search(path):
                try:
                    self.evict_cb(self.key, self.label)
                except Exception:
                    pass
            upstream = socket.create_connection(("127.0.0.1", self.internal_port), timeout=10.0)
            upstream.sendall(head)
            if initial_body:
                upstream.sendall(initial_body)
            _relay_sockets(client, upstream)
        except OSError:
            pass
        finally:
            for s in (client, upstream):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass


def ensure_proxy(key: str, label: str, public_port: int, internal_port: int, svc_cfg: dict, evict_cb: Callable[[str, str], None]) -> bool:
    rule = resolve_rule(svc_cfg)
    with _LOCK:
        old = _PROXIES.get(key)
        if old is not None:
            if old.public_port == public_port and old.internal_port == internal_port and old.rule == rule:
                return True
            old.stop()
            _PROXIES.pop(key, None)
        px = _ServiceProxy.create(key, label, public_port, internal_port, rule, evict_cb)
        if not px.start():
            return False
        _PROXIES[key] = px
        return True


def stop_proxy(key: str) -> None:
    with _LOCK:
        px = _PROXIES.pop(key, None)
    if px is not None:
        px.stop()


def stop_all_proxies() -> None:
    with _LOCK:
        items = list(_PROXIES.values())
        _PROXIES.clear()
    for px in items:
        px.stop()


def run_cleanup_hook(internal_port: int, svc_cfg: dict, label: str) -> bool:
    if internal_port <= 0:
        return False
    rule = resolve_rule(svc_cfg)
    method = (rule.get("cleanup_method") or "").upper()
    path = rule.get("cleanup_path") or ""
    if not method or not path:
        return False
    body_str = rule.get("cleanup_body") or ""
    data = body_str.encode("utf-8") if body_str else None
    hdrs = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(f"http://127.0.0.1:{internal_port}{path}", data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            resp.read(256)
        record_event("reclaim", label, f"Reclaimed VRAM from {label} via {method} {path}")
        return True
    except (urllib.error.URLError, OSError):
        return False


def evict_llm_for_companion(
    service_label: str,
    llama_port: int,
    llama_api_key: str,
    is_router: bool,
    loaded_models: list[str],
    mark_unloaded_cb: Callable[[str, float], None],
    stop_single_cb: Callable[[], None],
    read_mem_cb: Callable[[], dict],
    min_free_gb: float = 6.0,
    timeout_sec: float = 10.0,
) -> bool:
    mem = read_mem_cb()
    free_bytes = int(mem.get("free_ram", 0) if mem.get("is_uma") else max(0, int(mem.get("gpu_total", 0)) - int(mem.get("gpu_used", 0))))
    need_bytes = int(max(0.0, float(min_free_gb)) * (1024 ** 3))
    if need_bytes > 0 and free_bytes >= need_bytes:
        return False
    if not loaded_models and not is_router:
        return False

    evicted_any = False
    if is_router and loaded_models:
        hdrs = {"Content-Type": "application/json"}
        if llama_api_key:
            hdrs["Authorization"] = f"Bearer {llama_api_key}"
        for mid in list(loaded_models):
            mark_unloaded_cb(mid, 12.0)
            req = urllib.request.Request(
                f"http://127.0.0.1:{llama_port}/models/unload",
                data=json.dumps({"model": mid}).encode("utf-8"),
                headers=hdrs,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=6.0) as resp:
                    resp.read(256)
                evicted_any = True
            except Exception:
                pass
    elif not is_router and loaded_models:
        stop_single_cb()
        evicted_any = True

    if not evicted_any:
        return False

    deadline = time.monotonic() + max(1.0, float(timeout_sec))
    while time.monotonic() < deadline:
        m_now = read_mem_cb()
        f_now = int(m_now.get("free_ram", 0) if m_now.get("is_uma") else max(0, int(m_now.get("gpu_total", 0)) - int(m_now.get("gpu_used", 0))))
        if need_bytes <= 0 or f_now >= need_bytes:
            break
        time.sleep(0.25)

    record_event("evict", service_label, f"Unloaded LLM to free VRAM for {service_label}")
    return True
