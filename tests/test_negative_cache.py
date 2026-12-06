"""歌词负缓存 TTL。"""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from momo_player.core.lyrics import cache as LC
from momo_player.core.lyrics import automatic as LF
from momo_player.core.lyrics.sources import netease
from momo_player.core.lyrics.types import Candidate


class TestNegativeCache(unittest.TestCase):
    def test_legacy_miss_uses_mtime_at_expiry_boundary(self):
        now = 1_700_000_000
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(LC, "CACHE", Path(tmp)), \
             patch.dict(LC.CFG, {"negative_ttl_days": 1}), \
             patch.object(LC.time, "time", return_value=now):
            path = LC.cache_path("曲", "歌手")
            miss = {"miss": True, "reason": "no_lyrics"}
            path.write_text(json.dumps(miss), encoding="utf-8")
            fresh = now - 86400 + 1
            os.utime(path, (fresh, fresh))
            self.assertEqual(LF.get_lrc_status("曲", "歌手", network=False), (miss, "no_lyrics"))
            expired = now - 86400
            os.utime(path, (expired, expired))
            self.assertEqual(LF.get_lrc_status("曲", "歌手", network=False), (None, "offline"))

    def test_fresh_miss_is_reused_and_expired_is_retried(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(LC, "CACHE", Path(tmp)), \
             patch.dict(LC.CFG, {"negative_ttl_days": 7}):
            p = LC.cache_path("曲", "歌手")
            p.write_text(json.dumps({"miss": True, "checked_at": time.time()}),
                         encoding="utf-8")
            with patch.object(LF, "auto_match_status", return_value=(None, "no_match")) as am:
                self.assertTrue(LF.get_lrc("曲", "歌手")["miss"])
                am.assert_not_called()

            p.write_text(json.dumps({"miss": True, "checked_at": time.time() - 8 * 86400}),
                         encoding="utf-8")
            with patch.object(LF, "auto_match_status", return_value=(None, "no_match")) as am:
                self.assertIsNone(LF.get_lrc("曲", "歌手"))
                am.assert_called_once()
                self.assertIn("checked_at", json.loads(p.read_text(encoding="utf-8")))


class TestMatchStatus(unittest.TestCase):
    def test_invalid_cache_is_replaced_and_read_offline(self):
        lrc = "[00:01.00]あの日\n[00:03.00]今も\n[00:05.00]空を"
        hit = {"id": 42, "duration": 60, "lrc": lrc}
        invalid_entries = ("{broken", "[]", json.dumps({"lrc": "untimed", "duration": 60}),
                           json.dumps({"lrc": lrc}))
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(LC, "CACHE", Path(tmp)), \
             patch.dict(LC.CFG, {"min_content_lines": 3}):
            path = LC.cache_path("曲", "歌手")
            for entry in invalid_entries:
                with self.subTest(entry=entry):
                    path.write_text(entry, encoding="utf-8")

                    def before_commit():
                        self.assertEqual(path.read_text(encoding="utf-8"), entry)

                    commit = Mock(side_effect=before_commit)
                    with patch.object(LF, "auto_match_status", return_value=(hit, LF.MATCH_OK)) as am:
                        result = LF.get_lrc_status("曲", "歌手", duration=60, begin_commit=commit)
                        self.assertEqual(result, (hit, LF.MATCH_OK))
                        am.assert_called_once_with("曲", "歌手", 60)
                    commit.assert_called_once_with()
                    stored = {**hit, "title": "曲", "artist_q": "歌手"}
                    self.assertEqual(json.loads(path.read_text(encoding="utf-8")), stored)
                    self.assertEqual(LF.get_lrc_status("曲", "歌手", duration=60, network=False),
                                     (stored, LF.MATCH_OK))

    def test_network_error_is_not_negative_cached(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(LC, "CACHE", Path(tmp)):
            with patch.object(netease, "_get", return_value=""):
                hit, status = LF.get_lrc_status("曲", "歌手")
            self.assertIsNone(hit)
            self.assertEqual(status, LF.MATCH_NETWORK)
            self.assertFalse(LC.cache_path("曲", "歌手").exists())

    def test_no_match_is_negative_cached_with_reason(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(LC, "CACHE", Path(tmp)):
            with patch.object(netease, "_get", return_value=json.dumps({"result": {"songs": []}})):
                hit, status = LF.get_lrc_status("曲", "歌手")
            self.assertIsNone(hit)
            self.assertEqual(status, LF.MATCH_NO_MATCH)
            raw = json.loads(LC.cache_path("曲", "歌手").read_text(encoding="utf-8"))
            self.assertTrue(raw["miss"])
            self.assertEqual(raw["reason"], "no_match")

    def test_no_lyrics_is_negative_cached_with_reason(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(LC, "CACHE", Path(tmp)):
            candidate = Candidate("netease", 1, "曲", ("歌手",), 60.0)
            with patch.object(netease, "search_candidate_records", return_value=[candidate]), \
                 patch.object(netease, "fetch_candidate", return_value=None):
                hit, status = LF.get_lrc_status("曲", "歌手", use_cache=False,
                                               force=True, duration=60)
            self.assertIsNone(hit)
            self.assertEqual(status, LF.MATCH_NO_LYRICS)
            raw = json.loads(LC.cache_path("曲", "歌手").read_text(encoding="utf-8"))
            self.assertTrue(raw["miss"])
            self.assertEqual(raw["reason"], "no_lyrics")

if __name__ == "__main__":
    unittest.main()
