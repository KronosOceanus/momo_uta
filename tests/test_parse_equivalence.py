"""V2 与普通 LRC 的播放投影应保持一致。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import lrc_files as LRF
from tests import _rows as H


def playable(doc):
    return [(ln.get("t"), ln.get("text"), ln.get("trans", ""))
            for ln in doc.get("lines") or []]


def body(doc):
    return [(row.get("t"), row.get("text"))
            for row in doc.get("body_rows") or []]


class TestParseEquivalence(unittest.TestCase):
    def test_plain_lrc_and_v2_have_same_playback_projection(self):
        text = ("[ar:歌手]\n"
                "[00:01.00]君\n"
                "[00:02.00]\n"
                "[00:03.00]花\n"
                "[00:04.00]空\n")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"):
                path = LRF.store_path(audio)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                plain = H.load(LRF, audio)
                self.assertEqual(plain["kind"], "lrc")

                saved = LRF.import_text(audio, text)
                self.assertTrue(saved["ok"])
                v2 = H.load(LRF, audio)
                self.assertEqual(v2["kind"], "nhlrc")

        self.assertEqual(playable(plain), playable(v2))
        self.assertEqual(body(plain), body(v2))
        self.assertEqual([m.get("text") for m in plain["metadata"]],
                         [m.get("text") for m in v2["metadata"]])
