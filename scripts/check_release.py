#!/usr/bin/env python3
"""检查已构建的 full 包：版本、架构、helper、签名、包内内容与 VERSIONS 清单。"""
from __future__ import annotations

import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = Path(os.environ.get("MOMO_DIST_ROOT", ROOT / "dist")).resolve()


def version() -> str:
    m = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text("utf-8"), re.M)
    if not m:
        raise SystemExit("pyproject.toml 没有 version")
    return m.group(1)


def package_format() -> str:
    value = os.environ.get("MOMO_PACKAGE_FORMAT", "app")
    if value not in ("app", "dmg"):
        raise SystemExit(f"unsupported MOMO_PACKAGE_FORMAT={value} (use app or dmg)")
    return value


def archs(path: Path) -> set[str]:
    r = subprocess.run(["lipo", "-archs", str(path)], capture_output=True, text=True)
    if r.returncode:
        return set()
    return set(r.stdout.split())


def ffmpeg_artifact(path: str | Path) -> bool:
    """Recognize FFmpeg executables and their commonly bundled shared libraries."""
    names = [part.lower() for part in Path(path).parts]
    executables = {"ffmpeg", "ffprobe", "ffplay"}
    libraries = ("libavcodec", "libavformat", "libavutil", "libavfilter", "libavdevice",
                 "libswresample", "libswscale", "libpostproc", "libtorchaudio_ffmpeg",
                 "_torchaudio_ffmpeg")
    return any(name in executables or name.startswith(libraries) for name in names)


def check_no_ffmpeg_paths(paths: list[str | Path], label: str) -> bool:
    found = [str(path) for path in paths if ffmpeg_artifact(path)]
    if found:
        print(f"✗ {label}: 包含不应打包的 FFmpeg 文件: {', '.join(found)}")
        return False
    return True


def _plist_checks(info: dict, want: str, label: str) -> bool:
    ok = True
    got = info.get("CFBundleShortVersionString")
    if got != want:
        print(f"✗ {label}: plist 版本 {got} != {want}")
        ok = False
    if info.get("CFBundleDisplayName") != "桃歌" or info.get("CFBundleName") != "桃歌":
        print(f"✗ {label}: Info.plist 显示名不是桃歌")
        ok = False
    return ok


def _demucs_metadata_present(app: Path) -> bool:
    return any(path.is_file() for path in app.glob("Contents/**/demucs-*.dist-info/METADATA"))


def inspect_notices(app: Path, label: str) -> bool:
    """Check that the bundled third-party/data notices and license texts are present."""
    resources = app / "Contents" / "Resources"
    notice = resources / "THIRD_PARTY_NOTICES.md"
    ok = True
    if not notice.is_file():
        print(f"✗ {label}: 缺少 THIRD_PARTY_NOTICES.md")
        return False
    text = notice.read_text(encoding="utf-8", errors="ignore").lower()
    for marker in ("jmdict", "edrdg", "cc by-sa 4.0", "sudachipy", "torch", "demucs",
                   "tinytag", "lameenc", "pyinstaller", "openssl", "python"):
        if marker not in text:
            print(f"✗ {label}: THIRD_PARTY_NOTICES.md 缺少 {marker} 声明")
            ok = False
    licenses = resources / "licenses"
    required_dirs = (
        "tinytag", "torch", "demucs", "sudachipy", "lameenc", "numpy",
        "native/python", "native/pyinstaller", "native/openssl",
    )
    for rel in required_dirs:
        d = licenses / rel
        if not d.is_dir() or not any(d.iterdir()):
            print(f"✗ {label}: 缺少许可文本 licenses/{rel}")
            ok = False
    for rel in ("data/tables/NOTICE.md", "data/tables/LICENSE-CC-BY-SA-4.0.txt", "data/corpus/NOTICE.md"):
        if not (resources / rel).is_file():
            print(f"✗ {label}: 缺少数据许可文件 {rel}")
            ok = False
    return ok


def inspect_app(app: Path, arch: str, variant: str, want: str, label: str) -> bool:
    """Validate an unpacked (or mounted) macOS app bundle."""
    if not app.is_dir():
        print(f"✗ {label}: 缺少 {app}")
        return False
    ok = check_no_ffmpeg_paths(list(app.rglob("*")), label)
    helper = app / "Contents" / "Helpers" / "momo-audio"
    media_helper = app / "Contents" / "Helpers" / "momo-media"
    exe = app / "Contents" / "MacOS" / f"momo-uta-{variant}"
    plist = app / "Contents" / "Info.plist"
    try:
        with plist.open("rb") as fh:
            info = plistlib.load(fh)
    except (OSError, plistlib.InvalidFileException, ValueError) as exc:
        print(f"✗ {label}: 无法读取 Info.plist: {exc}")
        return False
    if not _plist_checks(info, want, label):
        ok = False
    if not helper.is_file() or not helper.stat().st_mode & 0o111:
        print(f"✗ {label}: helper 不存在或不可执行")
        ok = False
    if not media_helper.is_file() or not media_helper.stat().st_mode & 0o111:
        print(f"✗ {label}: momo-media 不存在或不可执行")
        ok = False
    if not exe.is_file():
        print(f"✗ {label}: 缺少可执行文件 {exe}")
        ok = False
    if arch == "arm64" and not _demucs_metadata_present(app):
        print(f"✗ {label}: 缺少 demucs 分发元数据，冻结包启动预取会失效")
        ok = False
    demo_driver = app / "Contents" / "Frameworks" / "momo_uta_app" / "demo_driver.js"
    if not demo_driver.is_file():
        print(f"✗ {label}: 缺少 demo_driver.js，冻结包 --demo 无法启动")
        ok = False
    tools = [("app", exe), ("helper", helper), ("momo-media", media_helper)]
    for tool_label, path in tools:
        got_archs = archs(path) if path.is_file() else set()
        if arch not in got_archs:
            print(f"✗ {label}: {tool_label} 架构 {sorted(got_archs) or '未知'} != {arch}")
            ok = False
    if shutil.which("codesign"):
        r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)],
                           capture_output=True, text=True)
        if r.returncode:
            print(f"✗ {label}: codesign 失败\n{r.stderr.strip()}")
            ok = False
    if not inspect_notices(app, label):
        ok = False
    return ok


def inspect_dmg(dmg: Path, arch: str, variant: str, want: str, label: str) -> bool:
    """Verify, mount and inspect a DMG; always detach it."""
    if not shutil.which("hdiutil"):
        print(f"✗ {label}: 无法检查 DMG（缺少 hdiutil）")
        return False
    verify = subprocess.run(["hdiutil", "verify", str(dmg)], capture_output=True, text=True)
    if verify.returncode:
        print(f"✗ {label}: DMG 校验失败")
        return False
    with tempfile.TemporaryDirectory(prefix="momo-release-check-") as tmp:
        mountpoint = Path(tmp) / "mount"
        mountpoint.mkdir()
        attach = subprocess.run(
            ["hdiutil", "attach", "-quiet", "-readonly", "-nobrowse",
             "-mountpoint", str(mountpoint), str(dmg)], capture_output=True, text=True)
        if attach.returncode:
            print(f"✗ {label}: 无法挂载 DMG 检查内容\n{attach.stderr.strip()}")
            return False
        ok = False
        try:
            ok = check_no_ffmpeg_paths(list(mountpoint.rglob("*")), label)
            ok = inspect_app(mountpoint / "桃歌.app", arch, variant, want,
                             f"{label} app") and ok
        finally:
            detach = subprocess.run(["hdiutil", "detach", "-quiet", str(mountpoint)],
                                    capture_output=True, text=True)
            if detach.returncode:
                print(f"✗ {label}: 无法卸载检查用 DMG\n{detach.stderr.strip()}")
                ok = False
        return ok


def version_entries(manifest: Path) -> list[tuple[str, str, str, str]]:
    """Return (arch, variant, path, sha256) entries from a VERSIONS.txt manifest."""
    entries: list[tuple[str, str, str, str]] = []
    if not manifest.is_file():
        return entries
    for line in manifest.read_text("utf-8", errors="replace").splitlines():
        m = re.match(r"^(arm64|x86_64)/(full)\s+(.+?)\s+sha256=([0-9a-f]{64})$", line.strip())
        if m:
            entries.append((m.group(1), m.group(2), m.group(3), m.group(4)))
    return entries


def verify_version_manifest(manifest: Path, arch: str, variant: str, artifact: Path) -> bool:
    """Ensure the matching manifest entry exists and its sha256 equals the artifact."""
    if not artifact.is_file():
        print(f"✗ {arch}/{variant}: 缺少待校验产物 {artifact}")
        return False
    if not manifest.is_file():
        print(f"✗ {arch}/{variant}: 缺少版本清单 {manifest}")
        return False
    entries = version_entries(manifest)
    candidates = [entry for entry in entries
                  if entry[0] == arch and entry[1] == variant
                  and Path(entry[2]).name == artifact.name]
    if not candidates:
        print(f"✗ {arch}/{variant}: 版本清单缺少 {artifact.name}")
        return False
    digest = hashlib.sha256()
    with artifact.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    expected = {entry[3] for entry in candidates}
    if expected != {actual}:
        print(f"✗ {arch}/{variant}: {artifact.name} sha256 与版本清单不一致")
        print(f"  manifest={', '.join(sorted(expected))}")
        print(f"  actual={actual}")
        return False
    return True


def check(variant: str, arch: str, want: str) -> bool:
    app = DIST / arch / variant / "桃歌.app"
    dmg = DIST / arch / f"桃歌-{want}-{variant}-{arch}.dmg"
    fmt = package_format()
    want_dmg = fmt == "dmg"
    ok = inspect_app(app, arch, variant, want, f"{arch}/{variant} app")
    if want_dmg:
        if not dmg.is_file():
            print(f"✗ {arch}/{variant}: 缺少 {dmg}")
            ok = False
        else:
            ok = inspect_dmg(dmg, arch, variant, want, f"{arch}/{variant} dmg") and ok
            ok = verify_version_manifest(DIST / "VERSIONS.txt", arch, variant, dmg) and ok
    if ok:
        print(f"✓ {arch}/{variant}: {want} / {arch} / helper / codesign / {fmt}")
    return ok


def matrix() -> list[tuple[str, list[str]]]:
    """默认发布矩阵：arm64 与 x86_64 都提供 full。"""
    raw = os.environ.get("MOMO_RELEASE_MATRIX", "arm64:full;x86_64:full")
    out: list[tuple[str, list[str]]] = []
    for item in raw.split(";"):
        item = item.strip()
        if not item:
            continue
        if ":" not in item:
            raise SystemExit(f"bad MOMO_RELEASE_MATRIX item: {item}")
        arch, variants = item.split(":", 1)
        arch = arch.strip()
        if arch not in ("arm64", "x86_64"):
            raise SystemExit(f"unsupported arch: {arch}")
        names = [v.strip() for v in variants.split(",") if v.strip()]
        bad = [v for v in names if v != "full"]
        if bad:
            raise SystemExit(f"unsupported variant: {', '.join(bad)}")
        if not names:
            raise SystemExit(f"empty variants for arch: {arch}")
        out.append((arch, names))
    if not out:
        raise SystemExit("release matrix is empty")
    return out


def main() -> int:
    want = version()
    results = [check(v, a, want) for a, variants in matrix() for v in variants]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
