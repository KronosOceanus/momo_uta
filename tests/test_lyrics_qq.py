"""QQ adapter fixtures and multi-source search outcomes without live requests."""
import json
import tempfile
import unittest
from pathlib import Path
from threading import Barrier, Event
from time import monotonic
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from momo_player.core import jobs as JOBS
from momo_player.core import lyrics as LY
from momo_player.core import lyrics_http as HTTP
from momo_player.core import lyrics_qq as QQ
from momo_player.service import song as SONG


MID = "00aBc123"
TITLE = "らぶじゅてーむ"
ARTIST = "甲田まひる"


def response(*songs):
    return json.dumps({"code": 0, "data": {"song": {"list": songs}}})


class TestQQ(unittest.TestCase):
    def setUp(self):
        self.controls = dict(deadline=monotonic() + 5, cancel_event=Event())

    def test_search_falls_back_to_known_artist_scoped_alias(self):
        song = {"songmid": MID, "songname": "LoveJetaime", "interval": 195,
                "singer": [{"name": ARTIST + " (Mappy)"}]}
        with patch.object(HTTP, "fetch_text", side_effect=[response(), response(song)]) as get:
            row, = QQ.search(TITLE, ARTIST, **self.controls)
        self.assertEqual((row["id"], row["name"], row["duration"]), (MID, "LoveJetaime", 195.0))
        self.assertEqual(QQ.matching_title(TITLE, ARTIST, row), TITLE)
        self.assertEqual(QQ.matching_title(TITLE, "別の歌手", row), "LoveJetaime")
        self.assertEqual(QQ.matching_title(TITLE, ARTIST, {**row, "artists": ["別の歌手"]}),
                         "LoveJetaime")
        self.assertEqual(QQ.matching_title(TITLE, ARTIST, {**row, "name": "LoveJetaime (Live)"}),
                         "LoveJetaime (Live)")
        queries = [parse_qs(urlsplit(call.args[0]).query)["w"][0] for call in get.call_args_list]
        self.assertEqual(queries, [f"{TITLE} {ARTIST}", f"LoveJetaime {ARTIST}"])
        self.assertTrue(all(call.kwargs["https_only"] for call in get.call_args_list))

    def test_search_formats_multiple_artists_without_separator_spaces(self):
        song = {"songmid": MID, "songname": "New York", "interval": 242,
                "singer": [{"name": "MC 몽"}, {"name": "白智英"}]}
        with patch.object(HTTP, "fetch_text", return_value=response(song)):
            row, = QQ.search("New York", "MC 몽,白智英", **self.controls)
        self.assertEqual(row["artist"], "MC 몽,白智英")

    def test_ineligible_version_does_not_stop_alias_search(self):
        first = {"songmid": "A1", "songname": TITLE, "interval": 999,
                 "singer": [{"name": ARTIST}]}
        exact = {**first, "songmid": MID, "songname": "LoveJetaime", "interval": 195}
        with patch.object(HTTP, "fetch_text", side_effect=[response(first), response(exact)]) as get:
            rows = QQ.search(TITLE, ARTIST, duration=195, **self.controls)
        self.assertEqual([row["id"] for row in rows], [MID])
        self.assertEqual(get.call_count, 2)
        self.assertTrue(all(call.kwargs["deadline"] == self.controls["deadline"] and
                            call.kwargs["cancel_event"] is self.controls["cancel_event"]
                            for call in get.call_args_list))

    def test_title_normalization_adds_a_distinct_query(self):
        song = {"songmid": MID, "songname": "Sample", "interval": 63,
                "singer": [{"name": "Singer"}]}
        with patch.object(HTTP, "fetch_text", side_effect=[response(), response(song)]) as get:
            rows = QQ.search("Ｓａｍｐｌｅ", "Singer", duration=60, **self.controls)
        self.assertEqual([row["id"] for row in rows], [MID])
        self.assertEqual([parse_qs(urlsplit(call.args[0]).query)["w"][0] for call in get.call_args_list],
                         ["Ｓａｍｐｌｅ Singer", "Sample Singer"])

    def test_artist_only_query_requires_artist_duration_and_title_evidence(self):
        song = {"songmid": MID, "songname": "Sample", "interval": 60,
                "singer": [{"name": "Singer"}]}
        others = [
            {**song, "songmid": "A1", "songname": "Completely Different"},
            {**song, "songmid": "A2", "singer": [{"name": "Other"}]},
            {**song, "songmid": "A3", "interval": 999},
            {**song, "songmid": "A4", "interval": 0},
            {**song, "songmid": "A5", "songname": "Sample (Live)"},
        ]
        with patch.object(HTTP, "fetch_text", side_effect=[response(), response(), response(*others, song)]) as get:
            rows = QQ.search("Sample", "Singer", duration=60, **self.controls)
        self.assertEqual([row["id"] for row in rows], [MID])
        self.assertEqual([parse_qs(urlsplit(call.args[0]).query)["w"][0] for call in get.call_args_list],
                         ["Sample Singer", "Sample", "Singer"])
        with patch.object(HTTP, "fetch_text", return_value=response()) as get:
            self.assertEqual(QQ.search("Sample", "Singer", **self.controls), [])
            self.assertEqual(get.call_count, 2)

    def test_alias_rules_support_additional_tracks_in_both_directions(self):
        rule = {"canonical": "別の曲", "artist": "歌手", "titles": ["Other Title"],
                "artist_aliases": ["Singer"], "evidence": "test fixture"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "aliases.json"
            path.write_text(json.dumps({"aliases": [rule]}), encoding="utf-8")
            with patch.object(QQ, "_ALIAS_FILE", path):
                try:
                    QQ._alias_rules.cache_clear()
                    for title, candidate_title in (("別の曲", "Other Title"), ("Other Title", "別の曲")):
                        row = {"id": MID, "name": candidate_title, "artists": ["Singer"], "duration": 60}
                        self.assertEqual(QQ.matching_title(title, "歌手", row), title)
                        self.assertIsNotNone(QQ.comparison_candidate(title, "歌手", 60, row))
                        self.assertIsNone(QQ.comparison_candidate(title, "別人", 60, row))
                        self.assertIsNone(QQ.comparison_candidate(title, "歌手", 999, row))
                finally:
                    QQ._alias_rules.cache_clear()

    def test_missing_or_malformed_alias_file_does_not_guess_at_aliases(self):
        row = {"name": "LoveJetaime", "artists": [ARTIST]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "aliases.json"
            with patch.object(QQ, "_ALIAS_FILE", path):
                try:
                    QQ._alias_rules.cache_clear()
                    self.assertEqual(QQ.matching_title(TITLE, ARTIST, row), row["name"])
                    path.write_text('{"aliases":[null, {"canonical":42}]}', encoding="utf-8")
                    QQ._alias_rules.cache_clear()
                    self.assertEqual(QQ.matching_title(TITLE, ARTIST, row), row["name"])
                finally:
                    QQ._alias_rules.cache_clear()

    def test_valid_empty_is_not_invalid_schema(self):
        with patch.object(HTTP, "fetch_text", return_value=response()):
            self.assertEqual(QQ.search("曲", "歌手", **self.controls), [])
        for body in ("<html>", "{}", '{"code":1}', response({"songid": 123})):
            with self.subTest(body=body), patch.object(HTTP, "fetch_text", return_value=body):
                with self.assertRaises(QQ.BadResponse):
                    QQ.search("曲", "歌手", **self.controls)

    def test_fetch_normalizes_offset_and_shared_tags_without_nhlrc_payload(self):
        payload = {"retcode": 0, "trans": "unused", "lyric": (
            "\ufeff[ti:sample]\r\n[offset:+1000]\r\n[00:03][00:00.25]行！\r\n"
            "[00:02.5]別の行\r\n#NHLRC\r\n{\"v\":2,\"disabled\":true}\r\n")}
        with patch.object(HTTP, "fetch_text", return_value=json.dumps(payload)) as get:
            out = QQ.fetch(MID, **self.controls)
        self.assertEqual(out, {"lrc": "[ti:sample]\n[00:00.000]行！\n[00:01.500]別の行\n[00:02.000]行！",
                               "tlyric": ""})
        query = parse_qs(urlsplit(get.call_args.args[0]).query)
        self.assertEqual(query["songmid"], [MID])
        self.assertEqual(get.call_args.kwargs["headers"]["Referer"], "https://y.qq.com/")

    def test_no_lyric_and_invalid_fetch_responses(self):
        for payload in ({"retcode": -1901}, {"retcode": 0, "lyric": ""}):
            with self.subTest(payload=payload), patch.object(HTTP, "fetch_text", return_value=json.dumps(payload)):
                self.assertEqual(QQ.fetch(MID, **self.controls)["lrc"], "")
        for payload in ({"retcode": 0, "lyric": []}, {"retcode": 2}, {"lyric": "x"}):
            with self.subTest(payload=payload), patch.object(HTTP, "fetch_text", return_value=json.dumps(payload)):
                with self.assertRaises(QQ.BadResponse):
                    QQ.fetch(MID, **self.controls)

    def test_id_is_a_bounded_case_sensitive_ascii_string(self):
        self.assertTrue(QQ.valid_id(MID))
        for candidate in (123, None, "Ａ0", "a/b", "00Ab\n", "A" * 33, ""):
            with self.subTest(candidate=candidate):
                self.assertFalse(QQ.valid_id(candidate))


class TestMultiSource(unittest.TestCase):
    def setUp(self):
        self.item = {"stem": "歌手 - 曲", "file": "unused"}
        self.row = {"id": "123", "name": "曲", "artist": "歌手", "duration": 60}
        self.cancel = Event()
        self.controls = dict(deadline=monotonic() + 5, cancel_event=self.cancel, multi_source=True)

    def search(self):
        return SONG.search_manual_candidates(self.item, 60, **self.controls)

    def test_searches_concurrently_and_deduplicates_only_within_each_source(self):
        ready = Barrier(2)

        def search(_title, _artist, *, deadline, cancel_event, duration=None):
            self.assertEqual(deadline, self.controls["deadline"])
            self.assertIs(cancel_event, self.cancel)
            ready.wait(2)
            return [self.row, self.row]

        with patch.object(LY, "search_candidates", side_effect=search), patch.object(QQ, "search", side_effect=search):
            result = self.search()
        self.assertEqual([(c["source"], c["id"]) for c in result["candidates"]],
                         [("netease", "123"), ("qq", "123")])

    def test_partial_search_result_and_all_failure_codes(self):
        failure = QQ.BadResponse("fixture")
        for rows, status in (([self.row], "ok"), ([], "partial")):
            with self.subTest(status=status), patch.object(LY, "search_candidates", return_value=rows), \
                    patch.object(QQ, "search", side_effect=failure):
                result = self.search()
                self.assertEqual(result["status"], status)
                self.assertEqual(result["sources"][1], {"name": "qq", "status": "bad_response"})
        with patch.object(LY, "search_candidates", return_value=[]), patch.object(QQ, "search", return_value=[]):
            self.assertEqual(self.search()["status"], "no_match")
        for second, code in ((LY.ManualSearchTimeout("fixture"), "timeout"), (failure, "network_error")):
            with self.subTest(code=code), patch.object(LY, "search_candidates", side_effect=LY.ManualSearchTimeout), \
                    patch.object(QQ, "search", side_effect=second), self.assertRaises(JOBS.JobError) as err:
                self.search()
            self.assertEqual(err.exception.code, code)
            self.assertEqual(len(err.exception.result["sources"]), 2)

    def test_cancel_drains_both_workers_before_returning(self):
        ready = Barrier(2, action=self.cancel.set)
        finished = [Event(), Event()]

        def search(index):
            def run(*_args, deadline, cancel_event, duration=None):
                try:
                    ready.wait(2)
                    LY.check_search_budget(deadline, cancel_event)
                finally:
                    finished[index].set()
            return run

        with patch.object(LY, "search_candidates", side_effect=search(0)), \
                patch.object(QQ, "search", side_effect=search(1)), self.assertRaises(LY.ManualSearchCanceled):
            self.search()
        self.assertTrue(all(event.is_set() for event in finished))
