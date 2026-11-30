"""重新匹配：候选只来自网络；选中后重写歌词、读音重来。"""
import tempfile
import unittest
from pathlib import Path
from threading import Event
from time import monotonic
from unittest.mock import patch

from momo_player.core import library as LIB
from momo_player.core import lrc_files as LRF
from momo_player.core import lyrics as LY
from momo_player.core import lyrics_cache as LC
from momo_player.core.library import CACHE
from momo_player.service import song as SONG
from tests import _rows as H


def item(audio):
    return {"key": "k", "uid": LRF.uid_of(audio), "file": str(audio),
            "stem": audio.stem, "orig": "曲", "title": "曲",
            "artist": "歌手", "has_lyric": True, "group": ""}


class TestRematch(unittest.TestCase):
    def test_candidates_are_network_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "歌手 - 曲.mp3"
            audio.touch()
            it = item(audio); CACHE.clear(); CACHE["0"] = it; LIB.BY_UID[it["uid"]] = it
            with patch.object(LY, "search_candidates", return_value=[]), \
                 patch.object(LY, "get_lrc", return_value={"id": 999, "lrc": "[00:01.00]旧"}):
                d = SONG.rematch(it["uid"], 60)
            self.assertEqual(d, {"stem": it["stem"], "candidates": [], "status": "no_match"})

    def test_rematch_does_not_touch_lyrics_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "歌手 - 曲.mp3"
            audio.touch()
            it = item(audio); CACHE.clear(); CACHE["0"] = it; LIB.BY_UID[it["uid"]] = it
            cand = {"id": 999, "name": "曲", "artist": "歌手", "duration": 60.0}
            root = Path(tmp)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(LY, "search_candidates", return_value=[cand]), \
                 patch.object(LY, "get_lrc") as gl, \
                 patch.object(LY, "fetch_lyrics_by_id") as detail:
                H.save(LRF, audio, [{"t": 1.0, "text": "旧歌词"}], {})
                lyrics_path = LRF.store_path(audio)
                cache_path = LC.cache_path("曲", "歌手")
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(b'{"lrc":"cached"}')
                before = lyrics_path.read_bytes()
                d = SONG.rematch(it["uid"], 60)
                self.assertEqual(lyrics_path.read_bytes(), before)
                self.assertEqual(cache_path.read_bytes(), b'{"lrc":"cached"}')
            self.assertEqual(d["candidates"][0]["id"], 999)
            self.assertNotIn("current", d["candidates"][0])
            gl.assert_not_called()
            detail.assert_not_called()

    def test_shared_sorting_and_stages(self):
        it = item(Path("歌手 - 曲.mp3"))
        rows = [
            {"id": 13, "name": "曲", "artist": "歌手", "duration": 0},
            {"id": 23, "name": "曲", "artist": "别人", "duration": 63.0},
            {"id": 53, "name": "曲", "artist": "歌手", "duration": 59.8},
            {"id": 10, "name": "别的歌", "artist": "歌手", "duration": 60.0},
        ]
        stages = []
        event = Event()
        deadline = monotonic() + 5

        with patch.object(LIB, "resolve", return_value=it), \
             patch.object(LY, "search_candidates", return_value=rows) as search:
            direct = SONG.search_manual_candidates(it, 60, deadline=deadline,
                                                   cancel_event=event, on_stage=stages.append)
            search.assert_called_once_with("曲", "歌手", deadline=deadline, cancel_event=event)
            self.assertEqual(SONG.rematch(it["uid"], 60), direct)

        self.assertEqual(stages, ["searching", "filtering"])
        self.assertEqual(direct["status"], "ok")
        self.assertEqual([c["id"] for c in direct["candidates"]], [53, 23, 13])
        self.assertEqual([c["delta"] for c in direct["candidates"]], [-0.2, 3.0, None])
        self.assertTrue(all(c["source"] == "netease" for c in direct["candidates"]))

    def test_all_filtered(self):
        it = item(Path("歌手 - 曲.mp3"))
        rows = [{"id": 1, "name": "别的歌", "artist": "歌手", "duration": 60}]
        with patch.object(LY, "search_candidates", return_value=rows):
            result = SONG.search_manual_candidates(it, 60, deadline=monotonic() + 5,
                                                   cancel_event=None)
        self.assertEqual(result, {"stem": it["stem"], "candidates": [], "status": "no_lyrics"})

    def test_cancel_after_duration_read_skips_search(self):
        it = item(Path("歌手 - 曲.mp3"))
        event = Event()
        with patch.object(LY, "audio_duration", side_effect=lambda _: event.set()), \
             patch.object(LY, "search_candidates") as search:
            with self.assertRaises(SONG.ManualSearchCanceled):
                SONG.search_manual_candidates(it, None, deadline=monotonic() + 5,
                                              cancel_event=event)
        search.assert_not_called()

    def test_legacy_maps_failure_to_network_error(self):
        it = item(Path("歌手 - 曲.mp3"))
        for error in (SONG.ManualSearchNetworkError, SONG.ManualSearchTimeout):
            with self.subTest(error=error), patch.object(LIB, "resolve", return_value=it), \
                 patch.object(LY, "search_candidates", side_effect=error):
                self.assertEqual(SONG.rematch(it["uid"], 60),
                                 {"stem": it["stem"], "candidates": [], "status": "network_error"})
        with patch.object(LIB, "resolve", return_value=None):
            self.assertEqual(SONG.rematch("missing", 0), {"stem": "", "candidates": []})

    def test_pick_rewrites_lyrics_and_resets_readings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            it = item(audio); CACHE.clear(); CACHE["0"] = it; LIB.BY_UID[it["uid"]] = it
            new = "[00:05.00]新しい歌詞\n[00:09.00]二行目\n[00:13.00]三行目\n"
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(LRF.LY, "audio_duration", return_value=60), \
                 patch.object(LIB, "refresh", return_value=1), \
                 patch.object(LY, "fetch_lyrics_by_id",
                              return_value={"lrc": new, "tlyric": "[00:05.00]新翻译\n"}):
                H.save(LRF, audio, [{"t": 1.0, "text": "旧歌词"}],
                         {0: [["旧歌词", "ふるうた", "A"]]})
                res = SONG.pick(it["uid"], 123)
                raw = LRF.store_path(audio).read_text(encoding="utf-8")
                doc = H.load(LRF, audio)
            self.assertTrue(res["ok"])
            self.assertIn("新しい歌詞", raw)
            self.assertNotIn("旧歌词", raw)
            self.assertNotIn("ふるうた", raw)          # 旧读音不保留
            self.assertEqual(doc["lines"][0]["text"], "新しい歌詞")
            self.assertEqual(doc["translations"], {0: "新翻译"})


    def test_pick_rejects_untimed_lyrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            it = item(audio); CACHE.clear(); CACHE["0"] = it; LIB.BY_UID[it["uid"]] = it
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(LRF.LY, "audio_duration", return_value=60), \
                 patch.object(LY, "fetch_lyrics_by_id", return_value={"lrc": "作词 : X\nあの日\n今も\n空を", "tlyric": ""}):
                H.save(LRF, audio, [{"t": 1.0, "text": "旧歌词"}], {})
                before = LRF.store_path(audio).read_text(encoding="utf-8")
                res = SONG.pick(it["uid"], 123)
                after = LRF.store_path(audio).read_text(encoding="utf-8")
            self.assertFalse(res["ok"])
            self.assertIn("时间轴", res["error"])
            self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
