"""V2-only 读写闭环：缓存/旧 LRC 进入 rows，编辑器 rows 保存回 V2。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import library as LIB
from momo_player.core import lrc_files as LRF
from momo_player.core import lyrics as LY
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
                 patch.object(LY, "get_lrc", return_value={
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
