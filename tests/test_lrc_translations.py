"""nhlrc 尾部翻译的落盘与保留。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import lrc_files as LRF
from momo_player.service import song as SONG
from tests import _rows as H


class TestLrcTranslations(unittest.TestCase):
    def test_save_and_load_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(LRF, "LYRICS", Path(tmp) / "lyrics"):
                audio = Path(tmp) / "曲.mp3"
                rows = [{"t": 1.0, "text": "君"}]
                r = H.save(LRF, audio, rows, uid="u1", title="曲", artist="歌手",
                             translations={0: "你"})
                self.assertTrue(r["ok"])
                doc = H.load(LRF, audio, "u1", "曲", "歌手")
                self.assertEqual(doc["translations"], {0: "你"})

    def test_saving_annotation_keeps_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(LRF, "LYRICS", Path(tmp) / "lyrics"):
                audio = Path(tmp) / "曲.mp3"
                rows = [{"t": 1.0, "text": "君"}]
                H.save(LRF, audio, rows, uid="u1", title="曲", artist="歌手",
                         translations={0: "你"})
                H.save(LRF, audio, rows, annotations={0: [["君", "きみ", "A"]]},
                         translations={0: "你"},
                         uid="u1", title="曲", artist="歌手")
                doc = H.load(LRF, audio, "u1", "曲", "歌手")
                self.assertEqual(doc["translations"], {0: "你"})


if __name__ == "__main__":
    unittest.main()


class TestCacheTranslation(unittest.TestCase):
    def test_cache_tlyric_is_paired_on_load(self):
        from momo_player.core import lyrics as LY
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(LRF, "LYRICS", Path(tmp) / "lyrics"), \
                 patch.object(LY, "get_lrc", return_value={
                     "lrc": "[00:01.00]君\n[00:02.00]花\n",
                     "tlyric": "[00:01.00]你\n[00:02.00]花\n"}):
                doc = H.load(LRF, Path(tmp) / "曲.mp3", "u1", "曲", "歌手")
                self.assertEqual(doc["translations"], {0: "你", 1: "花"})


class TestPayloadTranslation(unittest.TestCase):
    def test_payload_lines_carry_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(LRF, "LYRICS", Path(tmp) / "lyrics"):
                audio = Path(tmp) / "曲.mp3"
                H.save(LRF, audio, [{"t": 1.0, "text": "君"}], uid="u1",
                         title="曲", artist="歌手", translations={0: "你"})
                item = {"uid": "u1", "file": str(audio), "key": "k",
                        "title": "曲", "artist": "歌手"}
                d = SONG.song_payload(None, item)
                self.assertEqual(d["lines"][0]["trans"], "你")


class TestCacheTimedCreditAlignment(unittest.TestCase):
    def test_cache_rows_align_translation_after_timed_credits(self):
        from momo_player.core import lyrics as LY
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(LRF, "LYRICS", Path(tmp) / "lyrics"), \
                 patch.object(LY, "get_lrc", return_value={
                     "lrc": ("[00:00.00]作词 : A\n"
                             "[00:01.00]作曲 : B\n"
                             "[00:17.27]Wake up\n"
                             "[00:18.95]Struggle\n"),
                     "tlyric": ("[00:17.27]唤醒\n"
                                "[00:18.95]挣扎\n")}):
                doc = H.load(LRF, Path(tmp) / "曲.mp3", "u1", "曲", "歌手")
                rows = doc["rows"]
                self.assertEqual([r["kind"] for r in rows],
                                 ["metadata", "metadata", "lyric", "lyric"])
                self.assertEqual(rows[0].get("trans", ""), "")
                self.assertEqual(rows[1].get("trans", ""), "")
                self.assertEqual(rows[2]["trans"], "唤醒")
                self.assertEqual(rows[3]["trans"], "挣扎")
