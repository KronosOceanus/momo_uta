"""外部工具解析：优先显式路径，其次包内，再其次常见安装目录。"""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

from momo_yomi.paths import BUNDLE


def _candidates(name: str) -> list[Path]:
    out = []
    b = BUNDLE / "bin"
    if b.is_dir():
        out.append(b / name)
    machine = Path("/opt/homebrew/bin") / name
    intel = Path("/usr/local/bin") / name
    out += [machine, intel, Path.home() / ".local" / "bin" / name,
            Path.home() / ".pyenv" / "shims" / name]
    found = shutil.which(name)
    if found:
        out.append(Path(found))
    return out


def find_tool(name: str, env: str | None = None) -> str | None:
    """返回可执行工具路径；env 指定的路径优先。"""
    if env:
        value = os.environ.get(env)
        if value:
            p = Path(value)
            try:
                if p.is_file() and os.access(p, os.X_OK):
                    return str(p)
            except OSError:
                pass
    for p in _candidates(name):
        try:
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
        except OSError:
            pass
    return None


def media_path() -> str | None:
    """Locate the native helper; release defaults remain independent of FFmpeg."""
    candidates: list[Path] = []
    explicit = os.environ.get("MOMO_MEDIA")
    if explicit:
        candidates.append(Path(explicit))

    if getattr(sys, "frozen", False):
        contents = Path(sys.executable).resolve().parent.parent
        candidates.extend((contents / "Helpers" / "momo-media",
                          BUNDLE.parent / "Helpers" / "momo-media",
                          BUNDLE / "Helpers" / "momo-media"))
    if not getattr(sys, "frozen", False):
        candidates.append(BUNDLE / "dist" / "native" / "momo-media")

    for path in candidates:
        try:
            if path.is_file() and os.access(path, os.X_OK):
                return str(path.resolve())
        except OSError:
            continue
    return None


def external_ffmpeg() -> str | None:
    """Return only an explicitly configured executable outside application resources."""
    value = os.environ.get("MOMO_FFMPEG")
    if not value:
        return None
    candidate = Path(value)
    if not candidate.is_absolute():
        return None
    try:
        resolved = candidate.resolve(strict=True)
        if not resolved.is_file() or not os.access(resolved, os.X_OK):
            return None
        forbidden = {BUNDLE.resolve()}
        if getattr(sys, "frozen", False):
            forbidden.add(Path(sys.executable).resolve().parent)
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                forbidden.add(Path(meipass).resolve())
        # Reject both a bundle-local alias pointing out and an external alias pointing in.
        lexical = Path(os.path.normpath(candidate))
        if any(parent.suffix.lower() == ".app" for path in (candidate, lexical, resolved)
               for parent in path.parents):
            return None
        if any(path.is_relative_to(root) for path in (lexical, resolved) for root in forbidden):
            return None
        return str(resolved)
    except (OSError, RuntimeError, ValueError):
        return None


def selected_media_backend() -> str:
    """Return an explicitly selected media backend; release default remains legacy FFmpeg."""
    value = os.environ.get("MOMO_MEDIA_BACKEND", "ffmpeg").strip().lower()
    if value not in {"native", "ffmpeg", "auto"}:
        raise ValueError("MOMO_MEDIA_BACKEND must be native, ffmpeg, or auto")
    return value


def demucs_available() -> bool:
    """full 包里 demucs 是 Python 模块，thin 里可能是外部命令。"""
    if find_tool("demucs", "MOMO_DEMUCS"):
        return True
    try:
        return importlib.util.find_spec("demucs") is not None
    except (ImportError, ValueError):
        return False


def missing_tools() -> list[str]:
    missing = []
    try:
        backend = selected_media_backend()
    except ValueError:
        missing.append("media_backend")
        backend = "ffmpeg"
    if backend in {"native", "auto"}:
        if not media_path():
            missing.append("momo-media")
    elif not find_tool("ffmpeg", "MOMO_FFMPEG"):
        missing.append("ffmpeg")
    if not demucs_available():
        missing.append("demucs")
    return missing
