"""Snapshot and internal invariant helpers for library state tests."""
from momo_player.core import library as LIB


def cache_snapshot():
    return dict(LIB.snapshot())


def capture_library_state():
    """Capture seed objects, preserving a selected duplicate only if it is cache-owned."""
    state = LIB._STATE
    with state.lock:
        cache = dict(state.cache)
        by_uid = dict(state.by_uid)
        cache_uids = {str(entry["uid"]) for entry in cache.values() if entry.get("uid")}
        preserves_identity = (
            set(by_uid) == cache_uids
            and all(any(entry is indexed for entry in cache.values())
                    for indexed in by_uid.values())
        )
        return cache, by_uid if preserves_identity else None, list(state.last_missing)


def restore_library_state(cache, by_uid, last_missing):
    kwargs = {"cache": cache, "last_missing": last_missing}
    if by_uid is not None:
        kwargs["by_uid"] = by_uid
    LIB.reset_library_state(**kwargs)


def assert_uid_index_is(uid, expected):
    """Assert a specific internal index points to the exact expected object."""
    state = LIB._STATE
    with state.lock:
        if state.by_uid.get(str(uid)) is not expected:
            raise AssertionError(f"by_uid[{uid!r}] is not the expected object")


def assert_uid_index_is_cache_entry(uid):
    """Assert the selected UID entry is one of the cache-owned objects."""
    state = LIB._STATE
    with state.lock:
        indexed = state.by_uid.get(str(uid))
        if indexed is None or not any(entry is indexed for entry in state.cache.values()):
            raise AssertionError(f"by_uid[{uid!r}] is not a cache-owned object")


def assert_all_uid_indexes_are_cache_entries():
    """Assert full index coverage after reset/publish (not during every refresh)."""
    state = LIB._STATE
    with state.lock:
        cache_uids = {
            str(entry["uid"]) for entry in state.cache.values() if entry.get("uid")
        }
        if set(state.by_uid) != cache_uids:
            raise AssertionError("by_uid keys do not cover cache UIDs exactly")
        for uid in cache_uids:
            assert_uid_index_is_cache_entry(uid)
