#!/usr/bin/env python3
"""Clean explicitly selected, reconstructible application state directories."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from momo_yomi.paths import CACHE, SOURCE_ROOT, STATE_DATA, TMP, VOCALS


def targets_for(kind: str) -> tuple[Path, ...]:
    if kind == "cache":
        return (CACHE / "lyrics", CACHE / "wave", CACHE / "annotations")
    if kind == "index":
        return (CACHE / "library_index.json", CACHE / "fingerprints.json")
    if kind == "vocals":
        return (VOCALS, TMP / "vocals")
    if kind == "tmp":
        return (TMP,)
    raise ValueError(f"unknown cleanup kind: {kind}")


def clean(kind: str, *, state_data: Path = STATE_DATA,
          source_root: Path = SOURCE_ROOT) -> list[Path]:
    """Remove only allowlisted targets contained in STATE_DATA, never source files."""
    root = state_data.resolve()
    source = source_root.resolve()
    removed: list[Path] = []
    for target in targets_for(kind):
        # Tests and explicit callers may override the root; keep target suffixes
        # relative to STATE_DATA rather than trusting arbitrary absolute paths.
        rel = target.relative_to(STATE_DATA)
        candidate = state_data / rel
        resolved = candidate.resolve()
        if not resolved.is_relative_to(root) or resolved.is_relative_to(source):
            raise RuntimeError(f"refusing to clean outside state root: {candidate}")
        if candidate.is_symlink():
            raise RuntimeError(f"refusing to clean symlink: {candidate}")
        if candidate.is_dir():
            shutil.rmtree(candidate)
            removed.append(candidate)
        elif candidate.is_file():
            candidate.unlink()
            removed.append(candidate)
    return removed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=("cache", "index", "vocals", "tmp"))
    args = parser.parse_args()
    for path in clean(args.kind):
        print(f"removed {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
