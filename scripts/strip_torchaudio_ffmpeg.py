#!/usr/bin/env python3
"""Remove torchaudio's unused FFmpeg bindings from a built macOS app."""
from __future__ import annotations

import sys
from pathlib import Path


def is_torchaudio_ffmpeg_artifact(path: Path, app: Path) -> bool:
    try:
        path.relative_to(app)
    except ValueError:
        return False
    name = path.name.lower()
    # Keep torchaudio.utils.ffmpeg_utils.py: torchaudio 2.0 imports it from
    # torchaudio.utils.__init__, and Demucs needs importing torchaudio to run.
    return name in {"libtorchaudio_ffmpeg.so", "_torchaudio_ffmpeg.so"}


def strip_torchaudio_ffmpeg(app_path: str | Path) -> list[Path]:
    app = Path(app_path).resolve()
    if app.suffix != ".app" or not (app / "Contents" / "Info.plist").is_file():
        raise ValueError(f"not a built macOS app: {app}")
    removed: list[Path] = []
    for path in app.rglob("*"):
        if not is_torchaudio_ffmpeg_artifact(path, app):
            continue
        if path.is_symlink() or path.is_file():
            path.unlink()
            removed.append(path)
    return removed


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: strip_torchaudio_ffmpeg.py APP.app", file=sys.stderr)
        return 2
    try:
        removed = strip_torchaudio_ffmpeg(argv[1])
    except (OSError, ValueError) as exc:
        print(f"cannot strip torchaudio FFmpeg artifacts: {exc}", file=sys.stderr)
        return 1
    print(f"removed {len(removed)} torchaudio FFmpeg artifact(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
