"""歌词数据层：LRC 解析、匹配规则、打分、语言判定。"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))
from momo_yomi.config import LY as LY_CFG  # noqa: E402
from momo_player.core.lyrics import automatic, document, matching, normalize, text  # noqa: E402
from momo_player.core.lyrics.sources import netease  # noqa: E402
from momo_player.core.lyrics.types import Candidate  # noqa: E402




class TestArtistFormat(unittest.TestCase):
    def test_comma_spacing_is_canonical_for_display_and_cache_key(self):
        from momo_player.core.lyrics import cache as LC
        canonical = "MC 몽,白智英"
        for artist in (canonical, "MC 몽, 白智英", "MC 몽 ， 白智英"):
            with self.subTest(artist=artist):
                self.assertEqual(normalize.format_artist(artist), canonical)
                self.assertEqual(normalize.split_name(f"{artist} - New York"), (canonical, "New York"))
                self.assertEqual(LC._key("New York", artist), "1231e5afcb0431be")


class TestTimedLyrics(unittest.TestCase):
    def test_multiline_regex(self):
        self.assertTrue(document.has_timed("[00:00.000] a\n[00:12.212] b\n"))

    def test_content_validation_accepts_legacy_timestamps_and_skips_credits(self):
        from momo_player.core.lyrics import document as DOC

        lyrics = "[00:01.00-1]あの日\n[00:03.00]今も\n[00:05.00]空を"
        credits = "[00:00.00]作詞：歌手\n[00:00.50]\n"
        with patch.dict(LY_CFG, {"min_content_lines": 3}):
            self.assertTrue(DOC.valid_lrc(credits + lyrics))
            self.assertTrue(document.valid_lrc(credits + lyrics))
            self.assertFalse(document.valid_lrc(credits + "\n".join(lyrics.splitlines()[:2])))
        self.assertEqual(DOC.content_lines(credits + lyrics), 3)

    def test_untimed_rejected(self):
        self.assertFalse(document.has_timed("作词 : X\nあの日\n今も"))
        self.assertTrue(document.valid_lrc("[00:01.00]あの日\n[00:03.00]今も\n[00:05.00]空を"))
        self.assertFalse(document.valid_lrc("[00:01.00]あの日\n[00:03.00]今も"))


class TestLocalOnlyLoad(unittest.TestCase):
    def test_local_only_does_not_call_network(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(automatic, "cache_path", return_value=Path(tmp) / "none.json"), \
                 patch.object(automatic, "auto_match_status", side_effect=AssertionError("不该联网")):
                self.assertIsNone(automatic.get_lrc("曲", "歌手", network=False))


class TestSearchUsesPayload(unittest.TestCase):
    def test_search_uses_search_payload_without_detail(self):
        import json
        payload = {"result": {"songs": [{
            "id": 94214994, "name": "群青",
            "artists": [{"name": "MC 몽"}, {"name": "白智英"}], "duration": 248444,
            "album": {"name": "群青"}}]}}
        with patch.object(netease, "_get", return_value=json.dumps(payload)) as get:
            out = netease.search_candidate_records("群青", "YOASOBI", limit=1)
        self.assertEqual(out, [Candidate("netease", 94214994, "群青",
                                         ("MC 몽", "白智英"), 248.4, "群青")])
        self.assertEqual(out[0].artist, "MC 몽,白智英")
        self.assertFalse(any("song/detail" in c.args[0] for c in get.call_args_list))

    def test_search_deduplicates_and_preserves_artist_names(self):
        import json

        song = {"id": "42", "name": "曲", "artists": [{"name": "甲， 乙"}, {"name": "MC 몽"}],
                "duration": 60123, "album": {"name": "专辑"}}
        first = json.dumps({"result": {"songs": [song, {**song, "name": "重复项"}]}})
        empty = json.dumps({"result": {"songs": []}})
        with patch.object(netease, "_get", side_effect=[first, empty, empty]):
            candidates = netease.search_candidate_records("曲", "甲")
        self.assertEqual(candidates, [
            Candidate("netease", 42, "曲", ("甲， 乙", "MC 몽"), 60.1, "专辑"),
        ])
        self.assertEqual(candidates[0].artist, "甲,乙,MC 몽")

    def test_auto_flow_keeps_hit_payload(self):
        import json

        search_result = json.dumps({"result": {"songs": [{
            "id": 42, "name": "曲", "artists": [{"name": "歌手"}], "duration": 60000,
        }]}})
        lrc = "[00:01.00]あの日\n[00:03.00]今も\n[00:05.00]空を"
        tlyric = "[00:01.00]那一天"
        lyric_result = json.dumps({"lrc": {"lyric": lrc}, "tlyric": {"lyric": tlyric}})
        stages = []
        with patch.object(netease, "_get", side_effect=[search_result] * 3 + [lyric_result]):
            hit, status = automatic.auto_match_status("曲", "歌手", 60, on_stage=stages.append)
        lang, ratio = document.lang_guess(lrc)
        self.assertEqual(stages, ["searching", "fetching"])
        self.assertEqual(status, automatic.MATCH_OK)
        self.assertEqual(hit, {
            "source": "netease", "id": 42, "name": "曲", "artist": "歌手", "duration": 60.0,
            "score": automatic.score_candidate(Candidate("netease", 42, "曲", ("歌手",), 60), "曲", "歌手", 60),
            "lrc": lrc, "tlyric": tlyric, "lang": lang, "kana_ratio": ratio,
        })


class TestUnifiedMatch(unittest.TestCase):
    def test_auto_match_uses_immutable_typed_candidates_internally(self):

        row = Candidate("netease", 2, "曲", ("歌手",), 60.0)
        hit = {"id": 2, "name": "曲", "lrc": "[00:01.00]あの日"}
        seen = []

        def fetch(candidate, **_kwargs):
            seen.append(candidate)
            return hit

        with (
            patch.object(netease, "search_candidate_records", return_value=[row]),
            patch.object(netease, "fetch_candidate", side_effect=fetch),
        ):
            self.assertEqual(automatic.auto_match_status("曲", "歌手", 60), (hit, automatic.MATCH_OK))
        self.assertEqual(len(seen), 1)
        self.assertIsInstance(seen[0], Candidate)
        self.assertEqual(seen[0].score, automatic.score_candidate(row, "曲", "歌手", 60))
        from dataclasses import FrozenInstanceError
        with self.assertRaises(FrozenInstanceError):
            seen[0].name = "改写"

    def test_auto_skips_candidate_without_valid_lyrics(self):
        c1 = Candidate("netease", 1, "曲", ("歌手",), 60.0)
        c2 = Candidate("netease", 2, "曲", ("歌手",), 60.0)
        hit = {"id": 2, "name": "曲", "lrc": "[00:01.00]あの日"}
        with patch.object(netease, "search_candidate_records", return_value=[c1, c2]), \
             patch.object(netease, "fetch_candidate", side_effect=[None, hit]):
            self.assertEqual(automatic.auto_match_status("曲", "歌手", 60), (hit, automatic.MATCH_OK))


class TestMatch(unittest.TestCase):
    def test_same(self):
        self.assertTrue(matching.match_title("オレンジ", "オレンジ", min_length=LY_CFG["name_min_len"]))

    def test_suffix_tolerated(self):
        self.assertTrue(matching.match_title("打上花火", "打上花火 (Cover)", min_length=LY_CFG["name_min_len"]))
        self.assertTrue(matching.match_title("君の名は", "君の名は。", min_length=LY_CFG["name_min_len"]))

    def test_different_song_rejected(self):
        self.assertFalse(matching.match_title("愛唄", "バレンタイン・キッス", min_length=LY_CFG["name_min_len"]))

    def test_short_title_not_substring(self):
        """3 字以内不做包含匹配，否则 レイン 会命中 ドット・ブレイン。"""
        self.assertFalse(matching.match_title("レイン", "ドット・ブレイン", min_length=LY_CFG["name_min_len"]))


class TestMatchingPolicy(unittest.TestCase):
    def test_admission_uses_supplied_title_and_duration_limits(self):
        from momo_player.core.lyrics import matching as MATCH

        candidate = Candidate("netease", 1, "ＡＢＣＤ (Live)", ("歌手",), 90)
        policy = dict(min_length=4, max_delta=30, is_excluded=lambda _: False)
        self.assertTrue(MATCH.accept_candidate(candidate, "abcd", 60, **policy))
        self.assertFalse(MATCH.accept_candidate(candidate, "abc", 60, **policy))
        self.assertFalse(MATCH.accept_candidate(candidate, "abcd", 59.9, **policy))
        self.assertTrue(MATCH.accept_candidate(candidate, "abcd", 0, **policy))
        policy["is_excluded"] = lambda name: name.endswith("(Live)")
        self.assertFalse(MATCH.accept_candidate(candidate, "abcd", 60, **policy))

    def test_scoring_uses_supplied_weights_and_inclusive_duration_tiers(self):
        from momo_player.core.lyrics import matching as MATCH

        candidate = Candidate("netease", 1, "曲", ("歌手",), 60)
        policy = dict(min_length=4, weights={"title": 2, "artist": 3, "duration": 10},
                      delta_tiers=(1, 2, 3))
        for duration, expected in ((61, 15), (62, 12), (63, 8), (63.1, 5), (0, 5)):
            with self.subTest(duration=duration):
                self.assertEqual(MATCH.score_candidate(candidate, "曲", "歌手", duration,
                                                       **policy), expected)

    def test_automatic_match_skips_candidates_beyond_duration_limit(self):

        limit = LY_CFG["fallback_max_delta"]
        for delta, accepted in ((limit, True), (limit + 1, False)):
            with self.subTest(delta=delta):
                candidate = Candidate("netease", 1, "曲", ("歌手",), 60 + delta)
                with patch.object(netease, "search_candidate_records", return_value=[candidate]), \
                     patch.object(netease, "fetch_candidate", return_value={"id": 1}) as fetch:
                    hit, status = automatic.auto_match_status("曲", "歌手", 60)
                if accepted:
                    self.assertEqual((hit, status), ({"id": 1}, automatic.MATCH_OK))
                    fetch.assert_called_once()
                else:
                    self.assertEqual((hit, status), (None, automatic.MATCH_NO_LYRICS))
                    fetch.assert_not_called()


class TestScore(unittest.TestCase):
    def test_duration_close_scores_higher(self):
        a = Candidate("netease", 1, "X", ("A",), 200)
        b = Candidate("netease", 2, "X", ("A",), 320)
        self.assertGreater(automatic.score_candidate(a, "X", "A", 201),
                           automatic.score_candidate(b, "X", "A", 201))

    def test_title_mismatch_loses_points(self):
        mismatch = Candidate("netease", 1, "別の歌", ("A",), 200)
        exact = Candidate("netease", 2, "X", ("A",), 200)
        self.assertLess(automatic.score_candidate(mismatch, "X", "A", 200),
                        automatic.score_candidate(exact, "X", "A", 200))


class TestLangAndExclude(unittest.TestCase):
    def test_lang_guess(self):
        ja, _ = document.lang_guess("あの日見渡した渚を歩いた今も思い出すんだ君の後ろ姿")
        self.assertEqual(ja, "ja")
        zh, _ = document.lang_guess("我们曾经并肩走过那片沙滩那些日子再也不会回来了")
        self.assertEqual(zh, "other")

    def test_exclude_patterns(self):
        self.assertTrue(text.is_excluded("愛唄 -Instrumental-"))
        self.assertTrue(text.is_excluded("打上花火 カラオケ"))
        self.assertFalse(text.is_excluded("打上花火"))


if __name__ == "__main__":
    unittest.main()

class TestLyricsNetworkStatus(unittest.TestCase):
    def test_detail_network_error_does_not_write_negative_cache(self):
        import tempfile
        from unittest.mock import patch
        from pathlib import Path

        c = Candidate("netease", 1, "曲", ("歌手",), 60.0)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "miss.json"
            with patch.object(automatic, "cache_path", return_value=p), \
                 patch.object(netease, "search_candidate_records", return_value=[c]), \
                 patch.object(netease, "fetch_candidate", side_effect=netease.LyricsNetworkError("timeout")):
                hit, status = automatic.get_lrc_status("曲", "歌手", use_cache=False,
                                                force=True, duration=60)
            self.assertIsNone(hit)
            self.assertEqual(status, automatic.MATCH_NETWORK)
            self.assertFalse(p.exists())

    def test_empty_valid_response_still_reaches_no_lyrics(self):
        from unittest.mock import patch

        c = Candidate("netease", 1, "曲", ("歌手",), 60.0)
        with patch.object(netease, "search_candidate_records", return_value=[c]), \
             patch.object(netease, "fetch_candidate", return_value=None):
            hit, status = automatic.auto_match_status("曲", "歌手", 60)
        self.assertIsNone(hit)
        self.assertEqual(status, automatic.MATCH_NO_LYRICS)

    def test_fetch_by_id_reports_network_error(self):
        from unittest.mock import patch
        with patch.object(netease, "_get", side_effect=netease.LyricsNetworkError("down")):
            self.assertTrue(netease.fetch_lyrics_by_id(1).get("network_error"))
