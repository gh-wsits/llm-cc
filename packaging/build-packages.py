#!/usr/bin/env python3
import io, shutil, subprocess, sys, tarfile, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def stage(dst_root: Path) -> int:
    for d in ("usr/bin", "usr/share/llm-cc", "usr/lib/systemd/user", "usr/share/icons/hicolor/scalable/apps", "usr/share/applications", "usr/share/doc/llm-cc"):
        (dst_root / d).mkdir(parents=True, exist_ok=True)
    for f in sorted((ROOT / "bin").iterdir()):
        if f.is_file():
            t = dst_root / ("usr/share/llm-cc" if f.suffix == ".py" else "usr/bin") / f.name
            shutil.copy2(f, t); t.chmod(0o644 if f.suffix == ".py" else 0o755)
    for rel, sub in [("ui/llm-cc.ui", "usr/share/llm-cc/llm-cc.ui"), ("ui/llm-web.html", "usr/share/llm-cc/llm-web.html"), ("config/config.example.toml", "usr/share/llm-cc/config.example.toml"), ("docs/logo.svg", "usr/share/llm-cc/logo.svg"), ("docs/logo.svg", "usr/share/icons/hicolor/scalable/apps/llm-cc.svg"), ("share/llm-cc.desktop", "usr/share/applications/llm-cc.desktop"), ("share/systemd/llm-web.service", "usr/lib/systemd/user/llm-web.service"), ("LICENSE", "usr/share/doc/llm-cc/LICENSE")]:
        shutil.copy2(ROOT / rel, dst_root / sub); (dst_root / sub).chmod(0o644)
    return max(1, sum(p.stat().st_size for p in dst_root.rglob("*") if p.is_file()) // 1024)

def tgz(src: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.GNU_FORMAT) as tf:
        for p in sorted(src.rglob("*")):
            ti = tarfile.TarInfo(name=f"./{p.relative_to(src).as_posix()}")
            ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = 1735466400, 0, 0, "root", "root"
            if p.is_dir():
                ti.type, ti.mode = tarfile.DIRTYPE, 0o755; tf.addfile(ti)
            elif p.is_file():
                ti.type, ti.size, ti.mode = tarfile.REGTYPE, p.stat().st_size, (0o755 if p.stat().st_mode & 0o111 else 0o644)
                with open(p, "rb") as fp: tf.addfile(ti, fp)
    return buf.getvalue()

def ar_item(name: str, data: bytes, ts: int) -> bytes:
    hdr = f"{name:<16}{ts:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n".encode("ascii")
    return hdr + data + (b"\n" if len(data) % 2 else b"")

def build_deb(ver: str, out: Path) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        d_dir, c_dir = Path(tmp) / "data", Path(tmp) / "ctrl"
        c_dir.mkdir()
        kb = stage(d_dir)
        (c_dir / "control").write_text(f"Package: llm-cc\nVersion: {ver}\nSection: utils\nPriority: optional\nArchitecture: all\nMaintainer: gh-wsits\nInstalled-Size: {kb}\nDepends: python3 (>= 3.11), python3-gi, gir1.2-gtk-3.0\nDescription: Native GTK3 Control Center for local llama.cpp models\n", encoding="utf-8")
        ts = int(time.time())
        deb = out / f"llm-cc_{ver}_all.deb"
        deb.write_bytes(b"!<arch>\n" + ar_item("debian-binary", b"2.0\n", ts) + ar_item("control.tar.gz", tgz(c_dir), ts) + ar_item("data.tar.gz", tgz(d_dir), ts))
        return deb

def build_rpm(ver: str, out: Path) -> Path | None:
    if not shutil.which("rpmbuild"):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        top = Path(tmp) / "rpm"
        for s in ("BUILD", "RPMS", "SOURCES", "SPECS", "SRPMS"): (top / s).mkdir(parents=True)
        src = Path(tmp) / f"llm-cc-{ver}"
        stage(src)
        with tarfile.open(top / "SOURCES" / f"llm-cc-{ver}.tar.gz", "w:gz") as tf: tf.add(src, arcname=f"llm-cc-{ver}")
        spec = top / "SPECS/llm-cc.spec"
        spec.write_text(f"Name: llm-cc\nVersion: {ver}\nRelease: 1%{{?dist}}\nSummary: Native GTK3 Control Center for local llama.cpp models\nLicense: AGPL-3.0-or-later\nSource0: %{{name}}-%{{version}}.tar.gz\nBuildArch: noarch\nRequires: python3 >= 3.11, python3-gobject, gtk3\n%description\nNative GTK3 Control Center for local llama.cpp models.\n%prep\n%setup -q\n%install\ncp -a usr %{{buildroot}}/\n%files\n/usr/bin/*\n/usr/share/llm-cc/*\n/usr/share/icons/hicolor/scalable/apps/llm-cc.svg\n/usr/share/applications/llm-cc.desktop\n/usr/lib/systemd/user/llm-web.service\n%license /usr/share/doc/llm-cc/LICENSE\n", encoding="utf-8")
        subprocess.run(["rpmbuild", "--define", f"_topdir {top}", "-bb", str(spec)], check=True)
        rpms = list((top / "RPMS").rglob("*.rpm"))
        if rpms:
            dst = out / rpms[0].name; shutil.copy2(rpms[0], dst); return dst
    return None

def build_appimage(ver: str, out: Path) -> Path | None:
    tool = shutil.which("appimagetool")
    if not tool:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        appdir = Path(tmp) / "LLM_Control_Center.AppDir"
        stage(appdir)
        shutil.copy2(ROOT / "share/llm-cc.desktop", appdir / "llm-cc.desktop")
        shutil.copy2(ROOT / "docs/logo.svg", appdir / "llm-cc.svg")
        (appdir / ".DirIcon").symlink_to("llm-cc.svg")
        apprun = appdir / "AppRun"
        apprun.write_text('#!/usr/bin/env bash\nHERE="$(dirname "$(readlink -f "${0}")")"\nexport PATH="$HERE/usr/bin:$PATH"\nexec "$HERE/usr/bin/llm-cc" "$@"\n', encoding="utf-8")
        apprun.chmod(0o755)
        dst = out / f"LLM_Control_Center-{ver}-x86_64.AppImage"
        env = dict(**__import__("os").environ, ARCH="x86_64", APPIMAGE_EXTRACT_AND_RUN="1")
        subprocess.run([tool, "--no-appstream", str(appdir), str(dst)], check=True, env=env)
        dst.chmod(0o755)
        return dst

def build_nix(ver: str, out: Path) -> Path:
    tpl = (ROOT / "packaging/nix/default.nix").read_text(encoding="utf-8")
    rendered = tpl.replace('version ? "2.3.0"', f'version ? "{ver}"')
    dst = out / "llm-cc.nix"
    dst.write_text(rendered, encoding="utf-8")
    return dst

if __name__ == "__main__":
    v = sys.argv[1].lstrip("v") if len(sys.argv) > 1 else "2.3.0"
    dist = ROOT / "dist"; dist.mkdir(exist_ok=True)
    print("DEB:", build_deb(v, dist))
    rpm = build_rpm(v, dist)
    print("RPM:", rpm if rpm else "skipped (no rpmbuild)")
    appimg = build_appimage(v, dist)
    print("AppImage:", appimg if appimg else "skipped (no appimagetool)")
    print("NIX:", build_nix(v, dist))
