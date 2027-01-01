#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
cmd="${1:-}"
ver="${2:-}"
ver="${ver#v}"

case "$cmd" in
  bump)
    [[ "$ver" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Usage: $0 bump <X.Y.Z>"; exit 1; }
    [[ -z "$(git status --porcelain)" ]] || { echo "Error: Working tree not clean."; exit 1; }
    python3 - "$ver" <<'PY'
import re, sys
from pathlib import Path

v = sys.argv[1]
rules = [
    ("docs/gui-tour.md", [(r"`llm-cc` v[0-9]+\.[0-9]+\.[0-9]+", f"`llm-cc` v{v}")]),
    ("packaging/arch/PKGBUILD", [(r"(?m)^pkgver=.*$", f"pkgver={v}")]),
    ("packaging/arch/.SRCINFO", [
        (r"(?m)^(\s*pkgver\s*=\s*).*$", rf"\g<1>{v}"),
        (r"llm-cc-[0-9]+\.[0-9]+\.[0-9]+\.tar\.gz", f"llm-cc-{v}.tar.gz"),
        (r"/v[0-9]+\.[0-9]+\.[0-9]+\.tar\.gz", f"/v{v}.tar.gz"),
    ]),
    ("packaging/nix/default.nix", [(r'version \? "[0-9]+\.[0-9]+\.[0-9]+"', f'version ? "{v}"')]),
    ("packaging/build-packages.py", [(r'"[0-9]+\.[0-9]+\.[0-9]+"', f'"{v}"')]),
]
for path, subs in rules:
    p = Path(path)
    txt = p.read_text(encoding="utf-8")
    for pat, rep in subs:
        txt, n = re.subn(pat, rep, txt)
        assert n > 0, f"Pattern {pat!r} not matched in {path}"
    p.write_text(txt, encoding="utf-8")
PY
    git add docs/gui-tour.md packaging/arch/PKGBUILD packaging/arch/.SRCINFO packaging/nix/default.nix packaging/build-packages.py
    git commit -m "chore(release): bump version to ${ver}"
    git push origin main
    echo "OK: Bumped and pushed v${ver}"
    ;;
  tag)
    [[ "$ver" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Usage: $0 tag <X.Y.Z>"; exit 1; }
    [[ -z "$(git status --porcelain)" ]] || { echo "Error: Working tree not clean."; exit 1; }
    git tag -a "v${ver}" -m "Release v${ver}"
    git push origin "v${ver}"
    echo "OK: Pushed tag v${ver} (GitHub Release workflow triggered)"
    ;;
  sync)
    git pull --ff-only origin main
    grep -E "pkgver|sha256sums" packaging/arch/PKGBUILD packaging/arch/.SRCINFO
    ;;
  aur)
    AUR_DIR="${AUR_DIR:-$HOME/Projects/aur-llm-cc}"
    if [[ ! -d "$AUR_DIR/.git" ]]; then
      git clone ssh://aur@aur.archlinux.org/llm-cc.git "$AUR_DIR"
    fi
    git -C "$AUR_DIR" pull --ff-only || true
    cp packaging/arch/PKGBUILD packaging/arch/.SRCINFO "$AUR_DIR/"
    ver_cur="$(grep '^pkgver=' packaging/arch/PKGBUILD | cut -d= -f2)"
    git -C "$AUR_DIR" add PKGBUILD .SRCINFO
    if ! git -C "$AUR_DIR" diff --cached --quiet; then
      git -C "$AUR_DIR" commit -m "Update to v${ver_cur}"
      git -C "$AUR_DIR" push origin master
      echo "OK: Published v${ver_cur} to AUR"
    else
      echo "OK: AUR already up to date (v${ver_cur})"
    fi
    ;;
  *)
    echo "Usage: $0 {bump <X.Y.Z> | tag <X.Y.Z> | sync | aur}"
    exit 1
    ;;
esac
