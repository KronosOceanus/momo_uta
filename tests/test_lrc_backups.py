"""快照与最初备份的选择语义。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import lrc_files as LRF


def rows(text):
    return [{"kind": "lyric", "text": text, "t": 1.0, "lid": "l_a",
             "tokens": [{"tid": "t_a", "start": 0, "end": len(text),
                         "base": text, "ruby": None, "level": "K"}]}]


class TestLrcBackups(unittest.TestCase):
    def test_snapshot_only_does_not_fall_back_to_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"):
                self.assertTrue(LRF.save_rows(audio, rows("A"))["ok"])
                self.assertTrue(LRF.save_rows(audio, rows("B"))["ok"])
                self.assertTrue(LRF.store_backup(audio).is_file())
                self.assertFalse(LRF.backup_status(audio, snapshots_only=True)["exists"])
                self.assertTrue(LRF.backup_status(audio)["exists"])
                bad = LRF.restore_backup(audio, snapshots_only=True)
                self.assertFalse(bad["ok"])
                self.assertIn("快照", bad["error"])

    def test_snapshot_is_restored_instead_of_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"):
                self.assertTrue(LRF.save_rows(audio, rows("A"))["ok"])
                self.assertTrue(LRF.save_rows(audio, rows("B"))["ok"])
                self.assertTrue(LRF.snapshot_current(audio, reason="test")["ok"])
                self.assertTrue(LRF.save_rows(audio, rows("C"))["ok"])
                st = LRF.backup_status(audio, snapshots_only=True)
                self.assertTrue(st["exists"])
                res = LRF.restore_backup(audio, snapshots_only=True)
                self.assertTrue(res["ok"])
                self.assertEqual(LRF.load_rows(audio)["rows"][0]["text"], "B")

    def test_snapshot_status_uses_creation_time(self):
        import os
        import time
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"):
                self.assertTrue(LRF.save_rows(audio, rows("A"))["ok"])
                path = LRF.store_path(audio)
                old = time.time() - 3600
                os.utime(path, (old, old))
                self.assertTrue(LRF.snapshot_current(audio, reason="test")["ok"])
                st = LRF.backup_status(audio, snapshots_only=True)
                self.assertTrue(st["exists"])
                self.assertLess(abs(st["mtime"] - time.time()), 5)

    def test_snapshot_keeps_only_five(self):
        import time
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"):
                self.assertTrue(LRF.save_rows(audio, rows("A"))["ok"])
                for i in range(7):
                    self.assertTrue(LRF.snapshot_current(audio, reason=f"test-{i}")["ok"])
                    time.sleep(0.003)
                self.assertEqual(len(LRF.snapshot_candidates(audio)), 5)
