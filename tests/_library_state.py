"""Snapshot helpers for tests using the library's controlled state API."""
from momo_player.core import library as LIB


def cache_snapshot():
    return dict(LIB.snapshot())
