#!/usr/bin/env python3
"""清理 dist 中的旧版本包；保留当前版本 app、native helper 和 build 中间目录。"""
from __future__ import annotations

import os
import plistlib
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = Path(os.environ.get("MOMO_DIST_ROOT", ROOT / "dist")).resolve()


def current_version() -> str:
    match = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text("utf-8"), re.M)
    if not match:
        raise SystemExit("pyproject.toml 没有 version")
    return match.group(1)


def app_version(app: Path) -> str | None:
    try:
        with (app / "Contents" / "Info.plist").open("rb") as fh:
            value = plistlib.load(fh).get("CFBundleShortVersionString")
        return value if isinstance(value, str) else None
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None


def _prune_empty(path: Path, stop: Path) -> None:
    while path != stop and path.is_dir():
        try:
            path.rmdir()
        except OSError:
            break
        path = path.parent


def clean(dist: Path = DIST, version: str | None = None) -> dict[str, list[str]]:
    """Remove stale packages, keeping the current version and build/native dirs."""
    dist = dist.resolve()
    version = version or current_version()
    removed: list[str] = []
    kept: list[str] = []

    # Keep the PyInstaller work root on purpose: repeated builds reuse it.
    for name in ("test", "tools"):
        target = dist / name
        if target.exists():
            shutil.rmtree(target)
            removed.append(str(target))

    for arch in ("arm64", "x86_64"):
        thin_dir = dist / arch / "thin"
        thin_app = thin_dir / "桃歌.app"
        if thin_app.is_dir():
            shutil.rmtree(thin_app)
            removed.append(str(thin_app))
        if thin_dir.is_dir():
            # Remove the whole retired variant directory, including Finder
            # metadata left behind after deleting the app.
            shutil.rmtree(thin_dir)
            removed.append(str(thin_dir))
            _prune_empty(thin_dir.parent, dist)

        app = dist / arch / "full" / "桃歌.app"
        if app.is_dir():
            if app_version(app) == version:
                kept.append(str(app))
            else:
                shutil.rmtree(app)
                removed.append(str(app))
            _prune_empty(app.parent, dist)

        arch_dir = dist / arch
        if arch_dir.is_dir():
            for artifact in sorted(arch_dir.iterdir()):
                if not artifact.is_file() or artifact.suffix not in (".zip", ".dmg"):
                    continue
                if artifact.suffix == ".zip":
                    artifact.unlink()
                    removed.append(str(artifact))
                    continue
                if "-thin-" in artifact.name:
                    artifact.unlink()
                    removed.append(str(artifact))
                    continue
                match = re.search(r"(\d+\.\d+\.\d+)", artifact.name)
                if match and match.group(1) == version:
                    kept.append(str(artifact))
                else:
                    artifact.unlink()
                    removed.append(str(artifact))
            _prune_empty(arch_dir, dist)
    return {"removed": removed, "kept": kept}


def main() -> int:
    result = clean()
    print(f"clean-dist: 保留 {len(result['kept'])} 个当前产物，删除 {len(result['removed'])} 个旧产物")
    for path in result["removed"]:
        print(f"  - {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
