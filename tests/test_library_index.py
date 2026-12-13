"""曲库索引：全量扫描裁剪失效路径。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import fingerprint as FP
from momo_player.core import library as LIB
from momo_player.core import lrc_files as LRF
from momo_player.core import library_index as LI
from tests._library_state import cache_snapshot


class TestLibraryIndex(unittest.TestCase):
    def setUp(self):
        self.old = cache_snapshot()
        self.old_missing = LIB.missing_snapshot()
        LIB.reset_library_state()
        self.old_lyrics = LRF.LYRICS
        self._lyr_tmp = tempfile.TemporaryDirectory()
        LRF.LYRICS = Path(self._lyr_tmp.name) / "lyrics"

    def tearDown(self):
        LIB.reset_library_state(cache=self.old, last_missing=self.old_missing)
        LRF.LYRICS = self.old_lyrics
        self._lyr_tmp.cleanup()

    def test_full_scan_prunes_stale_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "X - A.mp3"; real.touch()
            stale = root / "X - B.mp3"; stale.touch()
            with patch.object(LI, "INDEX", root / "index.json"), \
                 patch.object(LI, "_data", {}), patch.object(LI, "_dirty", False), \
                 patch.object(FP, "INDEX", root / "fp.json"), \
                 patch.object(FP, "_CACHE", {}), patch.object(FP, "_DIRTY", False), \
                 patch.object(LIB, "music_dirs", return_value=[root]), \
                 patch.object(LIB, "load_imports", return_value=[]):
                LI.put({"file": str(stale), "uid": "stale", "title": "B",
                        "artist": "X", "stem": stale.stem, "group": "g"})
                self.assertIn(str(stale), LI.paths_by_uid().get("stale", []))
                stale.unlink()
                LIB.scan_library()
                remaining = {p for paths in LI.paths_by_uid().values() for p in paths}
            self.assertIn(str(real), remaining)
            self.assertNotIn(str(stale), remaining)


if __name__ == "__main__":
    unittest.main()


class TestTargetedPrune(unittest.TestCase):
    def test_prune_paths_only_removes_given_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = root / "a.mp3"; b = root / "b.mp3"
            a.touch(); b.touch()
            with patch.object(LI, "INDEX", root / "index.json"), \
                 patch.object(LI, "_data", {}), patch.object(LI, "_dirty", False):
                LI.put({"file": str(a), "uid": "a", "title": "A",
                        "artist": "X", "stem": a.stem, "group": "g"})
                LI.put({"file": str(b), "uid": "b", "title": "B",
                        "artist": "X", "stem": b.stem, "group": "g"})
                LI.prune_paths([str(a)])
                remaining = {p for paths in LI.paths_by_uid().values() for p in paths}
            self.assertNotIn(str(a), remaining)
            self.assertIn(str(b), remaining)

class TestMalformedIndex(unittest.TestCase):
    def test_non_object_or_bad_records_are_empty(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "index.json"
            p.write_text("[]", encoding="utf-8")
            with patch.object(LI, "INDEX", p), \
                 patch.object(LI, "_data", None), patch.object(LI, "_dirty", False):
                self.assertEqual(LI.paths_by_uid(), {})
            p.write_text(json.dumps({"_v": LI.VERSION, "records": []}), encoding="utf-8")
            with patch.object(LI, "INDEX", p), \
                 patch.object(LI, "_data", None), patch.object(LI, "_dirty", False):
                self.assertEqual(LI.paths_by_uid(), {})
