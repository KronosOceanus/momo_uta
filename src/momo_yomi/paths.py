"""Application paths: immutable resources and writable state have separate roots."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

_FROZEN = bool(getattr(sys, "frozen", False))
SOURCE_ROOT = (Path(sys._MEIPASS) if _FROZEN else Path(__file__).resolve().parents[2])
BUNDLE = SOURCE_ROOT

_OLD_HOME = Path.home() / "Library" / "Application Support" / "nihonco uta"
_NEW_HOME = Path.home() / "Library" / "Application Support" / "momo uta"
_DEV_HOME = Path.home() / "Library" / "Application Support" / "momo uta dev"

# Preserve the packaged app's old-brand rename and fallback, independent of overrides.
if _FROZEN and not _NEW_HOME.exists() and _OLD_HOME.is_dir():
    try:
        _OLD_HOME.rename(_NEW_HOME)
    except OSError:
        _NEW_HOME = _OLD_HOME

_state_override = (os.environ.get("MOMO_STATE_HOME") or os.environ.get("MOMO_HOME")
                   or os.environ.get("NIHONCO_HOME"))
if _state_override:
    STATE_ROOT = Path(_state_override).expanduser()
else:
    STATE_ROOT = _NEW_HOME if _FROZEN else _DEV_HOME

SOURCE_DATA = SOURCE_ROOT / "data"
SOURCE_CURATED = SOURCE_DATA / "curated"
STATE_DATA = STATE_ROOT / "data"

# ROOT and DATA remain application-state aliases for existing runtime modules.
ROOT = STATE_ROOT
DATA = STATE_DATA
TOOLS = BUNDLE / "tools"

# Immutable resources are always resolved from the checkout or frozen bundle.
TABLES = SOURCE_DATA / "tables"
CORPUS = SOURCE_DATA / "corpus"
CONFIG = SOURCE_ROOT / "config"
EVAL = SOURCE_ROOT / "eval"
GOLD = EVAL / "gold"
REPORTS = EVAL / "reports"

# Mutable application state.
SOURCES = STATE_DATA / "sources"
CURATED = STATE_DATA / "curated"
CACHE = STATE_DATA / "cache"
LYRICS = STATE_DATA / "lyrics"
VOCALS = STATE_DATA / "vocals"
TMP = STATE_DATA / "tmp"
APP_LOCK = STATE_DATA / "app.lock"


def curated_file(name: str) -> Path:
    """Prefer configured resource override, then state copy, then bundled seed."""
    override = os.environ.get("MOMO_CURATED_ROOT")
    if override:
        return Path(override).expanduser() / name
    candidate = CURATED / name
    if candidate.is_file():
        return candidate
    seed = SOURCE_CURATED / name
    return seed if seed.is_file() else candidate


def bootstrap() -> None:
    """Create app state dirs and seed missing curated defaults; never migrate repo state."""
    for directory in (CURATED, CACHE, LYRICS, VOCALS, SOURCES, TMP, STATE_ROOT / "tmp"):
        directory.mkdir(parents=True, exist_ok=True)
    for name in ("lyrics_exclude.json", "glossary_lyrics.json", "counters.json"):
        seed = SOURCE_CURATED / name
        target = CURATED / name
        if not target.exists() and seed.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".tmp")
            try:
                shutil.copy2(seed, temporary)
                os.replace(temporary, target)
            finally:
                try:
                    temporary.unlink()
                except FileNotFoundError:
                    pass
