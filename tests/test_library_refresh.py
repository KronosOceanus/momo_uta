"""CACHE 刷新：单条替换不动其它条目，全量重建换掉整个索引。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import library as LIB
from momo_player.core.library import CACHE


def item(uid, title):
    return {"key": uid, "uid": uid, "file": f"/tmp/{uid}.mp3", "stem": f"X - {title}",
            "orig": title, "title": title, "artist": "X", "group": "",
            "has_lyric": False, "lang": "unknown", "suspect": False}


class TestCacheRefresh(unittest.TestCase):
    def setUp(self):
        self.old = dict(CACHE)
        self.old_missing = list(LIB.LAST_MISSING)
        CACHE.clear()
        LIB.LAST_MISSING = []
        CACHE.update({"0": item("u1", "A"), "1": item("u2", "B")})

    def tearDown(self):
        CACHE.clear()
        CACHE.update(self.old)
        LIB.LAST_MISSING = self.old_missing

    def test_single_uid_replaces_in_place(self):
        with patch.object(LIB, "scan_library", side_effect=AssertionError("不该全库扫描")), \
             patch.object(LIB, "_entry", return_value=item("u1", "A2")):
            n = LIB.refresh("u1")
        self.assertEqual(n, 2)
        self.assertEqual(CACHE["0"]["title"], "A2")
        self.assertEqual(CACHE["1"]["title"], "B")     # 其它条目没动

    def test_changed_uid_marks_old_uid_missing(self):
        with patch.object(LIB, "_entry", return_value=item("u2", "A2")), \
             patch.object(LIB, "_live_copy", return_value=None), \
             patch.object(LIB, "LI"):
            LIB.refresh("u1")
        self.assertEqual(LIB.LAST_MISSING, ["u1"])
        self.assertEqual(CACHE["0"]["uid"], "u2")

    def test_missing_file_is_removed_and_marked_missing(self):
        with patch.object(LIB, "_entry", return_value=None), \
             patch.object(LIB, "_live_copy", return_value=None), \
             patch.object(LIB, "LI"), patch.object(LIB, "FP"):
            LIB.refresh("u1")
        self.assertNotIn("0", CACHE)
        self.assertEqual(LIB.LAST_MISSING, ["u1"])

    def test_unknown_uid_does_not_scan(self):
        with patch.object(LIB, "_resolve_uid", return_value=None), \
             patch.object(LIB, "scan_library", side_effect=AssertionError("不该全库扫描")):
            n = LIB.refresh("nope")
        self.assertEqual(n, 2)
        self.assertEqual(CACHE["0"]["title"], "A")

    def test_add_paths_appends_without_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "X - A.mp3"; a.touch()
            b = Path(tmp) / "X - B.mp3"; b.touch()
            with patch.object(LIB, "scan_library", side_effect=AssertionError("不该全库扫描")), \
                 patch.object(LIB, "FP") as fp, \
                 patch.object(LIB, "_entry", side_effect=lambda p, g: item(str(p), p.stem)):
                fp.flush.return_value = None
                out = LIB.add_paths([a, b, a])
            self.assertEqual(len(out), 2)
            self.assertEqual(list(CACHE), ["0", "1", "2", "3"])
            self.assertEqual(CACHE["2"]["title"], "X - A")
            self.assertEqual(CACHE["3"]["title"], "X - B")

    def test_refresh_recomputes_has_lyric_from_nhlrc(self):
        from momo_player.core import fingerprint as FP
        from momo_player.core import lrc_files as LRF
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "a.mp3"
            audio.touch()
            uid = FP.fingerprint(audio)
            old_cache = dict(CACHE)
            old_by = dict(LIB.BY_UID)
            try:
                CACHE.clear(); LIB.BY_UID.clear()
                CACHE["0"] = {"key": uid, "uid": uid, "file": str(audio),
                              "stem": "X - A", "orig": "A", "title": "A",
                              "artist": "X", "group": "", "has_lyric": False}
                LIB.BY_UID[uid] = CACHE["0"]
                with patch.object(LRF, "LYRICS", root / "lyrics"):
                    store = LRF.store_path(audio, uid)
                    store.parent.mkdir(parents=True, exist_ok=True)
                    store.write_text("[00:05.00]君\n[00:10.00]花\n[00:15.00]夜\n",
                                     encoding="utf-8")
                with patch.object(LRF, "LYRICS", root / "lyrics"), \
                     patch.object(LIB.LI, "get", return_value=None), \
                     patch.object(LIB.LI, "put"), \
                     patch.object(LIB.LI, "flush"), \
                     patch.object(LIB.FP, "flush"):
                    LIB.refresh(uid, flush=False)
                self.assertTrue(CACHE["0"]["has_lyric"])
            finally:
                CACHE.clear(); CACHE.update(old_cache)
                LIB.BY_UID.clear(); LIB.BY_UID.update(old_by)

    def test_full_refresh_rebuilds(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "c.mp3"
            audio.touch()
            with patch.object(LIB, "music_dirs", return_value=[audio.parent]), \
                 patch.object(LIB, "load_imports", return_value=[]), \
                 patch.object(LIB, "LI"), patch.object(LIB, "FP"), \
                 patch.object(LIB, "_entry", return_value=dict(item("u3", "C"), file=str(audio))):
                n = LIB.refresh()
        self.assertEqual(n, 1)
        self.assertEqual(list(CACHE), ["0"])
        self.assertEqual(CACHE["0"]["title"], "C")

    def test_deleted_file_refresh_removes_ghost(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "a.mp3"
            a.touch()
            old = {"uid": "u1", "title": "A", "file": str(a)}
            old_cache = dict(CACHE)
            old_by = dict(LIB.BY_UID)
            try:
                CACHE.clear(); CACHE["0"] = old
                LIB.BY_UID.clear(); LIB.BY_UID["u1"] = old
                a.unlink()
                with patch.object(LIB.LI, "flush"), patch.object(LIB.FP, "flush"):
                    LIB.refresh("u1")
                self.assertNotIn("0", CACHE)
                self.assertNotIn("u1", LIB.BY_UID)
                self.assertEqual(LIB.LAST_MISSING, ["u1"])
            finally:
                CACHE.clear(); CACHE.update(old_cache)
                LIB.BY_UID.clear(); LIB.BY_UID.update(old_by)

    def test_refresh_can_defer_index_flush(self):
        with patch.object(LIB, "_entry", return_value=item("u1", "A2")), \
             patch.object(LIB.LI, "flush") as li_flush, \
             patch.object(LIB.FP, "flush") as fp_flush:
            LIB.refresh("u1", flush=False)
            li_flush.assert_not_called()
            fp_flush.assert_not_called()
            LIB.flush_indexes()
            li_flush.assert_called_once()
            fp_flush.assert_called_once()


if __name__ == "__main__":
    unittest.main()
