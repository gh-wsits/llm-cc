#!/usr/bin/env python3
"""Self-contained static code & UI audit for llm-cc."""
from __future__ import annotations

import ast
import py_compile
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LT = chr(60)


def main() -> int:
    py_files = sorted(p for p in (ROOT / "bin").iterdir() if p.is_file()) + [
        ROOT / "packaging/build-packages.py",
        Path(__file__).resolve(),
    ]
    all_defs: dict[str, list[str]] = {}
    all_text = ""
    ignore_dups = {"main", "do_GET", "do_POST", "log_message", "_send_json", "worker"}

    for p in py_files:
        txt = p.read_text(encoding="utf-8")
        first = txt.splitlines()[:1]
        if p.suffix != ".py" and not (first and "python" in first[0]):
            continue
        py_compile.compile(str(p), doraise=True)
        all_text += "\n" + txt
        tree = ast.parse(txt, filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                all_defs.setdefault(node.name, []).append(f"{p.relative_to(ROOT)}:{node.lineno}")
        print(f"OK: {str(p.relative_to(ROOT)):28} ({len(txt.splitlines()):4} lines)")

    errors = 0
    for fn, locs in sorted(all_defs.items()):
        if len(locs) > 1 and fn not in ignore_dups:
            print(f"WARN duplicate Python def: {fn} -> {locs}")
        if not fn.startswith("__") and not fn.startswith("do_") and fn != "log_message":
            if len(re.findall(rf"\b{re.escape(fn)}\b", all_text)) <= 1:
                print(f"ERROR unused Python def: {fn} -> {locs}")
                errors += 1

    html_path = ROOT / "ui/llm-cc.html"
    html = html_path.read_text(encoding="utf-8")
    if ("$" + LT) in html:
        print("ERROR stray $< in ui/llm-cc.html")
        errors += 1
    if re.search(r"\b(alert|confirm|prompt)\s*\(", html):
        print("ERROR native alert/confirm/prompt call in ui/llm-cc.html")
        errors += 1

    js_funcs = re.findall(r"(?m)^[ \t]*(?:async\s+)?function\s+([a-zA-Z0-9_]+)\s*\(", html)
    for jf in js_funcs:
        if len(re.findall(rf"\b{re.escape(jf)}\b", html)) <= 1:
            print(f"ERROR unused JS function: {jf}")
            errors += 1

    scripts = re.findall(LT + r"script[^>]*>(.*?)" + LT + r"/script>", html, flags=re.S)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
        tf.write("\n".join(scripts))
        jp = tf.name
    try:
        subprocess.run(["node", "--check", jp], check=True)
    finally:
        Path(jp).unlink(missing_ok=True)
    print(f"OK: ui/llm-cc.html               ({len(html.splitlines()):4} lines, {len(js_funcs)} JS functions)")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
