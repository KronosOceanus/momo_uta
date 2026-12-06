"""V2-only 读写闭环：缓存/旧 LRC 进入 rows，编辑器 rows 保存回 V2。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import library as LIB
from momo_player.core import lrc_files as LRF
from momo_player.core.lyrics import audio as AUDIO
from momo_player.core.lyrics import automatic
from momo_player.service import lrc as SVC_LRC


class TestV2OnlyFlow(unittest.TestCase):
    def test_editor_load_and_save_rows_keep_metadata_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "曲.mp3"
            audio.touch()
            item = {"uid": "u1", "file": str(audio), "key": "k",
                    "title": "曲", "artist": "歌手"}
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LIB, "resolve", return_value=item), \
                 patch.object(LIB, "refresh", return_value={}), \
                 patch.object(automatic, "get_lrc", return_value={
                     "lrc": ("[00:00.00]作词 : A\n"
                             "[00:01.00]作曲 : B\n"
                             "[00:17.27]Wake up\n"
                             "[00:18.95]Struggle\n"),
                     "tlyric": "[00:17.27]唤醒\n[00:18.95]挣扎\n"}):
                load = SVC_LRC.lrc_action({"action": "load", "uid": "u1"})
                self.assertTrue(load["ok"])
                rows = load["rows"]
                self.assertEqual([r["kind"] for r in rows],
                                 ["metadata", "metadata", "lyric", "lyric"])
                self.assertEqual(rows[2]["trans"], "唤醒")
                saved = SVC_LRC.lrc_action({
                    "action": "save_rows", "uid": "u1", "rows": rows,
                    "version": load["version"]})
                self.assertTrue(saved["ok"], saved)
                again = LRF.load_rows(audio, "u1", "曲", "歌手")
                self.assertTrue(again["ok"])
                got = again["rows"]
                self.assertEqual([r["kind"] for r in got],
                                 ["metadata", "metadata", "lyric", "lyric"])
                self.assertEqual(got[2]["trans"], "唤醒")
                self.assertEqual(got[3]["trans"], "挣扎")
                self.assertEqual(got[2]["t"], 17.27)

    def test_edit_reading_plain_rows_explains_missing_token(self):
        from momo_player.service import lyric_document as LD
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "曲.mp3"
            audio.touch()
            item = {"uid": "u1", "file": str(audio), "key": "k",
                    "title": "曲", "artist": "歌手"}
            LRF.save_rows(audio, [{"kind": "lyric", "t": 1.0, "text": "君",
                                   "lid": "l_a", "tokens": []}], uid="u1")
            with patch.object(LIB, "resolve", return_value=item):
                out = LD.edit_reading("u1", "l_a", "t_missing", "きみ")
            self.assertFalse(out["ok"])
            self.assertIn("没有 token", out["error"])

    def test_save_rows_allows_metadata_and_blank_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", Path(tmp) / "lyrics"):
                rows = [{"kind": "metadata", "text": "[ar:X]", "t": None},
                        {"kind": "blank", "text": "", "t": None}]
                out = LRF.save_rows(audio, rows, uid="u1")
                self.assertTrue(out["ok"], out)
                got = LRF.load_rows(audio, "u1")["rows"]
                self.assertEqual([r["kind"] for r in got], ["metadata", "blank"])

    def test_empty_rows_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", Path(tmp) / "lyrics"):
                self.assertFalse(LRF.save_rows(audio, [], uid="u1")["ok"])

    def test_plain_untimed_cache_is_pending(self):
        from momo_player.service import song as SONG
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "曲.mp3"
            audio.touch()
            item = {"uid": "u1", "file": str(audio), "key": "k",
                    "title": "曲", "artist": "歌手"}
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(automatic, "get_lrc", return_value={"lrc": "だけの歌詞\n"}), \
                 patch.object(SONG.LIB, "idx_for", return_value="0"), \
                 patch.object(AUDIO, "audio_duration", return_value=60), \
                 patch.object(SONG.META, "get", return_value=None), \
                 patch.object(SONG.VOC, "status", return_value={}):
                d = SONG.song_payload(None, item)
            self.assertTrue(d["pending"])
            self.assertEqual(d["lines"], [])
