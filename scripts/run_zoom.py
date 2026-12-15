#!/usr/bin/env python3
"""Open 桃歌 at the 1.25x window layout used for manual screenshots."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from momo_uta_app.__main__ import _run_app


if __name__ == "__main__":
    try:
        _run_app(zoom=1.25, window_size=(1600, 1004))
    except Exception as exc:
        from momo_uta_app.__main__ import _show_startup_error
        _show_startup_error(exc)
        raise
