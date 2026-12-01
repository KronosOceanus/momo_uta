#!/usr/bin/env python3
"""检查已构建的 thin/full 发布包：版本、helper、签名、zip 完整性。"""
from __future__ import annotations

import plistlib
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def version() -> str:
    m = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text("utf-8"), re.M)
    if not m:
        raise SystemExit("pyproject.toml 没有 version")
    return m.group(1)


def check(variant: str, want: str) -> bool:
    app = DIST / variant / "桃歌.app"
    z = DIST / f"桃歌-{want}-{variant}.zip"
    helper = app / "Contents" / "Helpers" / "momo-audio"
    ok = True
    if not app.is_dir():
        print(f"✗ {variant}: 缺少 {app}")
        return False
    if not z.is_file():
        print(f"✗ {variant}: 缺少 {z}")
        return False
    with (app / "Contents" / "Info.plist").open("rb") as fh:
        info = plistlib.load(fh)
    got = info.get("CFBundleShortVersionString")
    if got != want:
        print(f"✗ {variant}: plist 版本 {got} != {want}")
        ok = False
    if info.get("CFBundleDisplayName") != "桃歌" or info.get("CFBundleName") != "桃歌":
        print(f"✗ {variant}: Info.plist 显示名不是桃歌")
        ok = False
    if not helper.is_file() or not helper.stat().st_mode & 0o111:
        print(f"✗ {variant}: helper 不存在或不可执行")
        ok = False
    if shutil.which("codesign"):
        r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)],
                           capture_output=True, text=True)
        if r.returncode:
            print(f"✗ {variant}: codesign 失败\n{r.stderr.strip()}")
            ok = False
    with zipfile.ZipFile(z) as zf:
        bad = zf.testzip()
        if bad:
            print(f"✗ {variant}: zip 损坏 {bad}")
            ok = False
        names = set(zf.namelist())
        if not any(n.endswith("Contents/Helpers/momo-audio") for n in names):
            print(f"✗ {variant}: zip 内没有 Helpers/momo-audio")
            ok = False
    if ok:
        print(f"✓ {variant}: {want} / helper / codesign / zip")
    return ok


def main() -> int:
    want = version()
    results = [check(v, want) for v in ("thin", "full")]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
