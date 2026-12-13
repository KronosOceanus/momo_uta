"""曲库重排后，uid 必须仍然指向同一首歌。"""
import tempfile
import unittest
from pathlib import Path

from momo_player.core import library as LIB
from tests._library_state import (
    assert_all_uid_indexes_are_cache_entries,
    assert_uid_index_is,
    assert_uid_index_is_cache_entry,
    capture_library_state,
    restore_library_state,
)


class TestLibraryIdentity(unittest.TestCase):
    def setUp(self):
        self.cache, self.by_uid, self.missing = capture_library_state()
        LIB.reset_library_state()

    def tearDown(self):
        restore_library_state(self.cache, self.by_uid, self.missing)

    def test_uid_survives_reindex(self):
        a = {"uid": "aaa", "title": "A", "file": "/tmp/a.mp3"}
        b = {"uid": "bbb", "title": "B", "file": "/tmp/b.mp3"}
        LIB._publish([a, b])
        assert_all_uid_indexes_are_cache_entries()
        self.assertEqual(LIB.resolve("aaa"), a)
        self.assertEqual(LIB.idx_for("aaa"), "0")

        LIB._publish([b, a])
        assert_all_uid_indexes_are_cache_entries()
        self.assertEqual(LIB.resolve("aaa"), a)
        self.assertEqual(LIB.resolve("bbb"), b)
        self.assertEqual(LIB.idx_for("aaa"), "1")
        self.assertEqual(LIB.idx_for("bbb"), "0")
        self.assertIsNone(LIB.resolve("0"))     # idx 不再是身份
        self.assertIsNone(LIB.resolve("1"))

    def test_readers_cannot_mutate_published_entries(self):
        entry = {"uid": "aaa", "title": "A", "file": "/tmp/a.mp3"}
        LIB._publish([entry])
        assert_all_uid_indexes_are_cache_entries()
        resolved = LIB.resolve("aaa")
        snapshot = LIB.snapshot()[0][1]
        resolved["title"] = "other"
        snapshot["match_status"] = "other"
        LIB.set_match_status("aaa", "no_match")
        self.assertEqual(LIB.resolve("aaa"), {**entry, "title": "A", "match_status": "no_match"})
        self.assertNotIn("match_status", resolved)

    def test_idx_is_not_a_song_identity(self):
        a = {"uid": "aaa", "title": "A", "file": "/tmp/a.mp3"}
        b = {"uid": "bbb", "title": "B", "file": "/tmp/b.mp3"}
        LIB._publish([a, b])
        assert_all_uid_indexes_are_cache_entries()
        self.assertIsNone(LIB.resolve("0"))
        self.assertEqual(LIB.resolve("aaa"), a)

    def test_refresh_removes_old_uid_mapping(self):
        from unittest.mock import patch
        old = {"uid": "old", "title": "A", "file": "/tmp/a.mp3"}
        new = {"uid": "new", "title": "A", "file": "/tmp/a.mp3"}
        LIB.reset_library_state(cache={"0": old}, by_uid={"old": old})
        assert_all_uid_indexes_are_cache_entries()
        with patch.object(LIB, "_entry", return_value=new), \
             patch.object(LIB.LI, "flush"):
            LIB.refresh("old")
        assert_uid_index_is("new", new)
        assert_uid_index_is_cache_entry("new")
        self.assertIsNone(LIB.resolve("old"))
        self.assertEqual(LIB.resolve("new"), new)
        self.assertEqual(dict(LIB.snapshot())["0"], new)

    def test_refresh_keeps_old_uid_if_another_copy_remains(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "a.mp3"; a.touch()
            c = Path(tmp) / "a-copy.mp3"; c.touch()
            old = {"uid": "same", "title": "A", "file": str(a)}
            copy = {"uid": "same", "title": "A", "file": str(c)}
            new = {"uid": "new", "title": "A", "file": str(a)}
            LIB.reset_library_state(cache={"0": old, "1": copy}, by_uid={"same": old})
            assert_all_uid_indexes_are_cache_entries()
            def entry(path, group, **kw):
                return new if str(path) == str(a) else copy
            with patch.object(LIB, "_entry", side_effect=entry), \
                 patch.object(LIB.LI, "flush"):
                LIB.refresh("same")
            assert_uid_index_is("same", copy)
            assert_uid_index_is("new", new)
            assert_uid_index_is_cache_entry("new")
            self.assertEqual(LIB.resolve("same"), copy)   # 旧 uid 指向剩余副本
            self.assertEqual(LIB.resolve("new"), new)
            self.assertEqual(dict(LIB.snapshot())["0"], new)

    def test_refresh_live_copy_not_stale_cache(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            old = "old"
            a, b, c = (Path(tmp) / n for n in ("a.mp3", "b.mp3", "c.mp3"))
            for p in (a, b, c): p.touch()
            ea = {"uid": old, "title": "A", "file": str(a), "group": ""}
            eb = {"uid": old, "title": "A", "file": str(b), "group": ""}
            ec = {"uid": old, "title": "A", "file": str(c), "group": ""}
            LIB.reset_library_state(cache={"0": ea, "1": eb, "2": ec}, by_uid={old: ea})

            def entry(path, group, **kw):
                f = str(path)
                return {"uid": "new-" + f[-5:], "file": f, "title": "A", "group": group}

            with patch.object(LIB, "_entry", side_effect=entry), \
                 patch.object(LIB.LI, "flush"):
                LIB.refresh(old)
            self.assertIsNone(LIB.resolve(old))       # B/C 都已替换

    def test_refresh_keeps_live_copy_after_stale_sibling(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            old = "old"
            a, b, c = (Path(tmp) / n for n in ("a.mp3", "b.mp3", "c.mp3"))
            for p in (a, b, c): p.touch()
            ea = {"uid": old, "title": "A", "file": str(a), "group": ""}
            eb = {"uid": old, "title": "A", "file": str(b), "group": ""}
            ec = {"uid": old, "title": "A", "file": str(c), "group": ""}
            LIB.reset_library_state(cache={"0": ea, "1": eb, "2": ec}, by_uid={old: ea})

            def entry(path, group, **kw):
                f = str(path)
                return {"uid": old if f == str(c) else "new-" + f[-5:],
                        "file": f, "title": "A", "group": group}

            with patch.object(LIB, "_entry", side_effect=entry), \
                 patch.object(LIB.LI, "flush"):
                LIB.refresh(old)
            self.assertEqual(LIB.resolve(old)["file"], str(c))   # 只有 C 仍然匹配
            self.assertEqual(LIB.resolve(old)["file"], str(c))

    def test_real_wav_three_copies_uses_live_file(self):
        import struct
        import wave
        from unittest.mock import patch
        from momo_player.core import fingerprint as FP
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / n for n in ("a.wav", "b.wav", "c.wav")]
            def make(path, sample):
                with wave.open(str(path), "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
                    w.writeframes(struct.pack("<h", sample) * 800)
            make(paths[0], 100); make(paths[1], 100); make(paths[2], 100)
            uid = FP.fingerprint(paths[0], force=True)
            make(paths[0], 2000); make(paths[1], 3000)   # A/B 内容被替换，C 仍完好
            items = [{"uid": uid, "title": "A", "file": str(p), "group": ""}
                     for p in paths]
            LIB.reset_library_state(cache={str(i): x for i, x in enumerate(items)},
                                     by_uid={uid: items[0]})
            with patch.object(LIB.LI, "put"), patch.object(LIB.LI, "flush"):
                LIB.refresh(uid)
            self.assertIsNotNone(LIB.resolve(uid))
            self.assertEqual(LIB.resolve(uid)["file"], str(paths[2]))
            self.assertNotEqual(FP.fingerprint(paths[0], force=True), uid)
            self.assertNotEqual(FP.fingerprint(paths[1], force=True), uid)

    def test_reset_seeds_state_and_missing_snapshot_is_detached(self):
        entry = {"uid": "seed", "title": "seed", "file": "/tmp/seed.mp3"}
        LIB.reset_library_state(cache={"4": entry}, by_uid={"seed": entry},
                                last_missing=["lost"])
        assert_all_uid_indexes_are_cache_entries()

        missing = LIB.missing_snapshot()
        missing.clear()

        self.assertEqual(LIB.resolve("seed"), entry)
        self.assertEqual(LIB.idx_for("seed"), "4")
        self.assertEqual(LIB.missing_snapshot(), ["lost"])

    def test_reset_duplicate_uid_defaults_to_last_cache_entry(self):
        first = {"uid": "duplicate", "title": "first", "file": "/tmp/first.mp3"}
        last = {"uid": "duplicate", "title": "last", "file": "/tmp/last.mp3"}
        LIB.reset_library_state(cache={"0": first, "1": last})
        self.assertEqual(LIB.resolve("duplicate"), last)
        assert_all_uid_indexes_are_cache_entries()

        LIB.reset_library_state(cache={"0": first, "1": last},
                                by_uid={"duplicate": first})
        self.assertEqual(LIB.resolve("duplicate"), first)
        assert_all_uid_indexes_are_cache_entries()

    def test_reset_rejects_detached_or_incomplete_uid_index(self):
        entry = {"uid": "seed", "title": "seed", "file": "/tmp/seed.mp3"}
        other = {"uid": "other", "title": "other", "file": "/tmp/other.mp3"}
        with self.assertRaisesRegex(ValueError, "requires cache"):
            LIB.reset_library_state(by_uid={"seed": entry})
        with self.assertRaisesRegex(ValueError, "omit by_uid"):
            LIB.reset_library_state(cache={"0": entry}, by_uid=None)
        with self.assertRaisesRegex(ValueError, "cache seed object"):
            LIB.reset_library_state(cache={"0": entry}, by_uid={"seed": dict(entry)})
        with self.assertRaisesRegex(ValueError, "does not match"):
            LIB.reset_library_state(cache={"0": entry}, by_uid={"other": entry})
        with self.assertRaisesRegex(ValueError, "cover every UID"):
            LIB.reset_library_state(cache={"0": entry, "1": other},
                                    by_uid={"seed": entry})
        self.assertEqual(LIB.snapshot(), [])
        assert_all_uid_indexes_are_cache_entries()

    def test_unknown_ref(self):
        LIB._publish([])
        self.assertIsNone(LIB.resolve("nope"))
        self.assertIsNone(LIB.idx_for("nope"))


if __name__ == "__main__":
    unittest.main()
