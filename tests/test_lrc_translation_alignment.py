"""LRC 编辑器旧/缓存文档的 body → compact 映射不能算 metadata。"""
import unittest
from unittest.mock import patch

from momo_player.service import lrc as SVC_LRC


class TestLrcTranslationAlignment(unittest.TestCase):
    def test_timed_credits_do_not_consume_lyric_index(self):
        item = {"uid": "u0", "file": "/tmp/x.mp3", "title": "x", "artist": "",
                "key": "k"}
        doc = {
            "ok": True, "exists": False, "kind": "lrc", "text": "",
            "rows": [
                {"kind": "metadata", "t": 0.0, "text": "作词 : A"},
                {"kind": "metadata", "t": 1.0, "text": "作曲 : B"},
                {"kind": "lyric", "t": 17.27, "text": "Wake up",
                 "lid": "l1", "tokens": [], "trans": "唤醒"},
                {"kind": "lyric", "t": 18.95, "text": "Struggle",
                 "lid": "l2", "tokens": [], "trans": "挣扎"},
            ],
            "lines": [{"t": 17.27, "text": "Wake up"},
                      {"t": 18.95, "text": "Struggle"}],
            "translations": {0: "唤醒", 1: "挣扎"},
            "annotations": {}, "line_ids": {}, "token_ids": {},
            "metadata": [], "disabled": False,
        }
        with patch.object(SVC_LRC.LIB, "resolve", return_value=item), \
             patch.object(SVC_LRC.LD, "load_rows", return_value={"ok": False}), \
             patch.object(SVC_LRC, "load_lyrics", return_value=(doc, True)):
            res = SVC_LRC.lrc_action({"action": "load", "uid": "u0"})
        rows = res["lines"]
        self.assertEqual(rows[0].get("trans", ""), "")
        self.assertEqual(rows[1].get("trans", ""), "")
        self.assertEqual(rows[2]["trans"], "唤醒")
        self.assertEqual(rows[3]["trans"], "挣扎")
