#!/usr/bin/env python3
"""检查已构建的 full 包：版本、架构、helper、签名和选定格式。"""
from __future__ import annotations

import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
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
    if value not in ("app", "zip", "dmg", "both"):
        raise SystemExit(f"unsupported MOMO_PACKAGE_FORMAT={value} (use app, zip, dmg or both)")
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


def check_dmg_no_ffmpeg(dmg: Path, label: str) -> bool:
    """Mount a DMG read-only and inspect its contents, then always detach it."""
    if not shutil.which("hdiutil"):
        print(f"✗ {label}: 无法检查 DMG 内 FFmpeg（缺少 hdiutil）")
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
        result = False
        try:
            result = check_no_ffmpeg_paths(list(mountpoint.rglob("*")), label)
        finally:
            detach = subprocess.run(["hdiutil", "detach", "-quiet", str(mountpoint)],
                                    capture_output=True, text=True)
            if detach.returncode:
                print(f"✗ {label}: 无法卸载检查用 DMG\n{detach.stderr.strip()}")
                result = False
        return result


def check(variant: str, arch: str, want: str) -> bool:
    app = DIST / arch / variant / "桃歌.app"
    z = DIST / arch / f"桃歌-{want}-{variant}-{arch}.zip"
    dmg = DIST / arch / f"桃歌-{want}-{variant}-{arch}.dmg"
    fmt = package_format()
    want_zip = fmt in ("zip", "both")
    want_dmg = fmt in ("dmg", "both")
    helper = app / "Contents" / "Helpers" / "momo-audio"
    media_helper = app / "Contents" / "Helpers" / "momo-media"
    exe = app / "Contents" / "MacOS" / f"momo-uta-{variant}"
    if not app.is_dir():
        print(f"✗ {arch}/{variant}: 缺少 {app}")
        return False
    ok = check_no_ffmpeg_paths(list(app.rglob("*")), f"{arch}/{variant} app")
    if want_zip and not z.is_file():
        print(f"✗ {arch}/{variant}: 缺少 {z}")
        return False
    if want_dmg and not dmg.is_file():
        print(f"✗ {arch}/{variant}: 缺少 {dmg}")
        return False
    with (app / "Contents" / "Info.plist").open("rb") as fh:
        info = plistlib.load(fh)
    got = info.get("CFBundleShortVersionString")
    if got != want:
        print(f"✗ {arch}/{variant}: plist 版本 {got} != {want}")
        ok = False
    if info.get("CFBundleDisplayName") != "桃歌" or info.get("CFBundleName") != "桃歌":
        print(f"✗ {arch}/{variant}: Info.plist 显示名不是桃歌")
        ok = False
    if not helper.is_file() or not helper.stat().st_mode & 0o111:
        print(f"✗ {arch}/{variant}: helper 不存在或不可执行")
        ok = False
    if not media_helper.is_file() or not media_helper.stat().st_mode & 0o111:
        print(f"✗ {arch}/{variant}: momo-media 不存在或不可执行")
        ok = False
    if not exe.is_file():
        print(f"✗ {arch}/{variant}: 缺少可执行文件 {exe}")
        ok = False
    if arch == "arm64":
        resources = app / "Contents" / "Resources"
        if not any(resources.glob("demucs-*.dist-info")):
            print(f"✗ {arch}/{variant}: 缺少 demucs 分发元数据，冻结包启动预取会失效")
            ok = False
    tools = [("app", exe), ("helper", helper), ("momo-media", media_helper)]
    for label, path in tools:
        got_archs = archs(path) if path.is_file() else set()
        if arch not in got_archs:
            print(f"✗ {arch}/{variant}: {label} 架构 {sorted(got_archs) or '未知'} != {arch}")
            ok = False
    if shutil.which("codesign"):
        r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)],
                           capture_output=True, text=True)
        if r.returncode:
            print(f"✗ {arch}/{variant}: codesign 失败\n{r.stderr.strip()}")
            ok = False
    if want_dmg:
        if shutil.which("hdiutil"):
            r = subprocess.run(["hdiutil", "verify", str(dmg)], capture_output=True, text=True)
            if r.returncode:
                print(f"✗ {arch}/{variant}: DMG 校验失败")
                ok = False
        if not check_dmg_no_ffmpeg(dmg, f"{arch}/{variant} dmg"):
            ok = False
    if want_zip:
        with zipfile.ZipFile(z) as zf:
            bad = zf.testzip()
            if bad:
                print(f"✗ {arch}/{variant}: zip 损坏 {bad}")
                ok = False
            names = set(zf.namelist())
            if not check_no_ffmpeg_paths(list(names), f"{arch}/{variant} zip"):
                ok = False
            if not any(n.endswith("Contents/Helpers/momo-audio") for n in names):
                print(f"✗ {arch}/{variant}: zip 内没有 Helpers/momo-audio")
                ok = False
            if not any(n.endswith("Contents/Helpers/momo-media") for n in names):
                print(f"✗ {arch}/{variant}: zip 内没有 Helpers/momo-media")
                ok = False
            if not any(n.endswith(f"Contents/MacOS/momo-uta-{variant}") for n in names):
                print(f"✗ {arch}/{variant}: zip 内没有可执行文件")
                ok = False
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
        out.append((arch, names))
    return out


def main() -> int:
    want = version()
    results = [check(v, a, want) for a, variants in matrix() for v in variants]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
