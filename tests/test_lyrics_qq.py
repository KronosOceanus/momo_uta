"""QQ adapter fixtures and multi-source search outcomes without live requests."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event
from time import monotonic
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from momo_player.core import jobs as JOBS
from momo_player.core.lyrics.sources import netease
from momo_player.core.lyrics import http as HTTP
from momo_player.core.lyrics.sources import qq as QQ
from momo_player.core.lyrics.types import Candidate
from momo_player.service import lyrics as LYRICS


MID = "00aBc123"
TITLE = "らぶじゅてーむ"
ARTIST = "甲田まひる"


def response(*songs):
    return json.dumps({"code": 0, "data": {"song": {"list": songs}}})


class TestQQ(unittest.TestCase):
    def setUp(self):
        self.controls = dict(deadline=monotonic() + 5, cancel_event=Event())

    def search_pages(self, pages, title="Sample", artist="Singer", duration=60):
        def fetch(url, **kwargs):
            params = parse_qs(urlsplit(url).query)
            self.assertEqual(params["p"], ["1"])
            self.assertTrue(kwargs["https_only"])
            self.assertEqual(kwargs["timeout_s"], 10)
            self.assertIs(kwargs["cancel_event"], self.controls["cancel_event"])
            outcome = pages[params["w"][0]]
            if isinstance(outcome, Exception):
                raise outcome
            return response(*outcome)

        with patch.object(HTTP, "fetch_text", side_effect=fetch) as get:
            result = QQ.search_candidate_records(title, artist, duration=duration, **self.controls)
        queries = [parse_qs(urlsplit(call.args[0]).query)["w"][0] for call in get.call_args_list]
        return result, queries

    def test_search_includes_known_artist_scoped_alias(self):
        song = {"songmid": MID, "songname": "LoveJetaime", "interval": 195,
                "singer": [{"name": ARTIST + " (Mappy)"}]}
        wrong_version = {**song, "songmid": "A1", "interval": 999}
        pages = {f"{TITLE} {ARTIST}": [wrong_version], TITLE: [], f"LoveJetaime {ARTIST}": [song]}
        result, queries = self.search_pages(pages, TITLE, ARTIST, 195)
        record, = result.candidates
        self.assertEqual(record, Candidate("qq", MID, "LoveJetaime", (ARTIST + " (Mappy)",), 195.0))
        self.assertEqual(QQ.matching_title(TITLE, ARTIST, record), TITLE)
        self.assertEqual(QQ.matching_title(TITLE, "別の歌手", record), "LoveJetaime")
        self.assertEqual(QQ.matching_title(TITLE, ARTIST, replace(record, artists=("別の歌手",))),
                         "LoveJetaime")
        self.assertEqual(QQ.matching_title(TITLE, ARTIST, replace(record, name="LoveJetaime (Live)")),
                         "LoveJetaime (Live)")
        self.assertEqual(queries, list(pages))

    def test_search_formats_multiple_artists_without_separator_spaces(self):
        song = {"songmid": MID, "songname": "New York", "interval": 242,
                "singer": [{"name": "MC 몽"}, {"name": "白智英"}]}
        with patch.object(HTTP, "fetch_text", return_value=response(song)):
            result = QQ.search_candidate_records("New York", "MC 몽,白智英", **self.controls)
        record, = result.candidates
        self.assertEqual(record, Candidate("qq", MID, "New York", ("MC 몽", "白智英"), 242.0))
        self.assertEqual(record.artist, "MC 몽,白智英")

    def test_normalized_title_adds_a_distinct_query(self):
        song = {"songmid": MID, "songname": "Sample", "interval": 63,
                "singer": [{"name": "Singer"}]}
        pages = {"Ｓａｍｐｌｅ Singer": [], "Ｓａｍｐｌｅ": [], "Sample Singer": [song]}
        result, queries = self.search_pages(pages, "Ｓａｍｐｌｅ")
        self.assertEqual([row.id for row in result.candidates], [MID])
        self.assertEqual(queries, list(pages))

    def test_merges_and_ranks_independently_of_page_order(self):
        song = {"songmid": MID, "songname": "Sample", "interval": 65,
                "singer": [{"name": "Singer"}]}
        combined = [song, {**song, "songmid": "B", "interval": 61},
                    {**song, "songmid": "Live", "songname": "Sample (Live)", "interval": 60}]
        title = [{**song, "interval": 60}, {**song, "songmid": "A", "interval": 61},
                 {**song, "songmid": "Unknown", "interval": 0},
                 {**song, "songmid": "Cover", "singer": [{"name": "Other"}]}]
        for combined_page, title_page in ((combined, title), (combined[::-1], title[::-1])):
            pages = {"Sample Singer": combined_page, "Sample": title_page}
            result, queries = self.search_pages(pages)
            self.assertEqual(queries, list(pages))
            self.assertEqual([row.id for row in result.candidates],
                             ["A", "B", MID, "Unknown", "Cover", "Live"])
            self.assertEqual(result.candidates[2].duration, 65)

    def test_first_query_rate_limit_prevents_starting_the_second_query(self):
        result, queries = self.search_pages({"Sample Singer": HTTP.LyricsRateLimited("429")})
        self.assertEqual(queries, ["Sample Singer"])
        self.assertEqual(result, QQ.SearchResult((), "rate_limited", False))

    def test_nonempty_title_page_and_failed_title_page_skip_artist_fallback(self):
        unrelated = {"songmid": MID, "songname": "Different", "interval": 60,
                     "singer": [{"name": "Singer"}]}
        for combined, title, expected in (([unrelated], [], "no_match"),
                                          ([], HTTP.LyricsNetworkError("offline"), "partial"),
                                          (HTTP.LyricsNetworkError("offline"), [], "partial")):
            with self.subTest(combined=combined, title=title):
                pages = {"Sample Singer": combined, "Sample": title}
                result, queries = self.search_pages(pages)
                self.assertEqual(result, QQ.SearchResult((), expected, True))
                self.assertCountEqual(queries, pages)

    def test_all_queries_failed_keeps_distinct_source_status(self):
        pages = {"Sample Singer": HTTP.LyricsNetworkError("offline"),
                 "Sample": HTTP.LyricsRequestTimeout("title timed out")}
        result, queries = self.search_pages(pages)
        self.assertEqual(result, QQ.SearchResult((), "timeout", False))
        self.assertCountEqual(queries, pages)

    def test_rate_limit_skips_later_queries_and_keeps_candidates(self):
        song = {"songmid": MID, "songname": TITLE, "interval": 195, "singer": [{"name": ARTIST}]}
        pages = {f"{TITLE} {ARTIST}": [song], TITLE: HTTP.LyricsRateLimited("429")}
        result, queries = self.search_pages(pages, TITLE, ARTIST, 195)
        self.assertEqual([row.id for row in result.candidates], [MID])
        self.assertEqual(result.status, "partial")
        self.assertCountEqual(queries, pages)

    def test_transient_failures_retry_one_title_query_and_recover_candidates(self):
        row = Candidate("qq", MID, "Sample", ("Singer",), 60)
        combined_attempts = 0

        def search(query, **_kwargs):
            nonlocal combined_attempts
            if query == "Sample Singer":
                combined_attempts += 1
                if combined_attempts == 2:
                    return [row]
            raise HTTP.LyricsTransientError("receiving data failed")

        with patch.object(QQ, "_search_query", side_effect=search) as get:
            result = QQ.search_candidate_records("Sample", "Singer", duration=60, **self.controls)
        self.assertEqual(result, QQ.SearchResult((row,), "partial", True))
        self.assertEqual(get.call_count, 3)
        self.assertEqual(get.call_args.args, ("Sample Singer",))
        self.assertTrue(all(call.kwargs == self.controls for call in get.call_args_list))

    def test_failed_retry_stops_after_one_extra_request(self):
        with patch.object(QQ, "_search_query", side_effect=HTTP.LyricsTransientError) as get:
            result = QQ.search_candidate_records("Sample", "Singer", duration=60, **self.controls)
        self.assertEqual(result, QQ.SearchResult((), "network_error", False))
        self.assertEqual(get.call_count, 3)

    def test_rate_limit_blocks_retry_even_with_a_transient_failure(self):
        pages = {"Sample Singer": HTTP.LyricsTransientError("connection reset"),
                 "Sample": HTTP.LyricsRateLimited("429")}
        result, queries = self.search_pages(pages)
        self.assertEqual(result, QQ.SearchResult((), "rate_limited", False))
        self.assertCountEqual(queries, pages)

    def test_provider_deadline_preserves_completed_page(self):
        row = Candidate("qq", MID, "Sample", ("Singer",), 60)
        with patch.object(QQ, "monotonic", return_value=100), patch.object(HTTP, "monotonic", return_value=100):
            def search(query, *, deadline, cancel_event):
                self.assertEqual(deadline, 112)
                if query == "Sample":
                    raise HTTP.ManualSearchTimeout("fixture")
                return [row]

            with patch.object(QQ, "_search_query", side_effect=search):
                result = QQ.search_candidate_records("Sample", "Singer", duration=60,
                                                     deadline=140, cancel_event=self.controls["cancel_event"])
        self.assertEqual(result, QQ.SearchResult((row,), "partial", True))

    def test_artist_only_query_requires_empty_title_pages_and_strict_evidence(self):
        song = {"songmid": MID, "songname": "Sample", "interval": 60,
                "singer": [{"name": "Singer"}]}
        others = [
            {**song, "songmid": "A1", "songname": "Completely Different"},
            {**song, "songmid": "A2", "singer": [{"name": "Other"}]},
            {**song, "songmid": "A3", "interval": 999},
            {**song, "songmid": "A4", "interval": 0},
            {**song, "songmid": "A5", "songname": "Sample (Live)"},
        ]
        result, queries = self.search_pages({"Sample Singer": [], "Sample": [], "Singer": [*others, song]})
        self.assertEqual([row.id for row in result.candidates], [MID])
        self.assertCountEqual(queries[:2], ["Sample Singer", "Sample"])
        self.assertEqual(queries[2:], ["Singer"])
        result, queries = self.search_pages({"Sample Singer": [], "Sample": []}, duration=0)
        self.assertEqual(result, QQ.SearchResult((), "no_match", True))
        self.assertCountEqual(queries, ["Sample Singer", "Sample"])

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
                        row = Candidate("qq", MID, candidate_title, ("Singer",), 60)
                        self.assertEqual(QQ.matching_title(title, "歌手", row), title)
                        self.assertIsNotNone(QQ.comparison_candidate(title, "歌手", 60, row))
                        self.assertIsNone(QQ.comparison_candidate(title, "別人", 60, row))
                        self.assertIsNone(QQ.comparison_candidate(title, "歌手", 999, row))
                finally:
                    QQ._alias_rules.cache_clear()

    def test_missing_or_malformed_alias_file_does_not_guess_at_aliases(self):
        row = Candidate("qq", MID, "LoveJetaime", (ARTIST,))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "aliases.json"
            with patch.object(QQ, "_ALIAS_FILE", path):
                try:
                    QQ._alias_rules.cache_clear()
                    self.assertEqual(QQ.matching_title(TITLE, ARTIST, row), row.name)
                    path.write_text('{"aliases":[null, {"canonical":42}]}', encoding="utf-8")
                    QQ._alias_rules.cache_clear()
                    self.assertEqual(QQ.matching_title(TITLE, ARTIST, row), row.name)
                finally:
                    QQ._alias_rules.cache_clear()

    def test_valid_empty_is_not_invalid_schema(self):
        with patch.object(HTTP, "fetch_text", return_value=response()):
            self.assertEqual(QQ.search_candidate_records("曲", "歌手", **self.controls),
                             QQ.SearchResult((), "no_match", True))
        for body in ("<html>", "{}", '{"code":1}', response({"songid": 123})):
            with self.subTest(body=body), patch.object(HTTP, "fetch_text", return_value=body):
                self.assertEqual(QQ.search_candidate_records("曲", "歌手", **self.controls),
                                 QQ.SearchResult((), "bad_response", False))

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
        self.row = Candidate("netease", "123", "曲", ("歌手",), 60)
        self.cancel = Event()
        self.controls = dict(deadline=monotonic() + 5, cancel_event=self.cancel, multi_source=True)

    def search(self):
        return LYRICS.search_manual_candidates(self.item, 60, **self.controls)

    def test_searches_concurrently_and_deduplicates_only_within_each_source(self):
        ready = Barrier(2)

        def search(_title, _artist, *, source, deadline, cancel_event, duration=None):
            self.assertEqual(deadline, self.controls["deadline"])
            self.assertIs(cancel_event, self.cancel)
            ready.wait(2)
            candidate = Candidate(source, "123", "曲", ("歌手",), 60)
            return [candidate, candidate]

        def netease_search(title, artist, *, deadline, cancel_event):
            return search(title, artist, source="netease", deadline=deadline,
                          cancel_event=cancel_event)

        def qq_search(title, artist, *, duration, deadline, cancel_event):
            rows = search(title, artist, source="qq", duration=duration,
                          deadline=deadline, cancel_event=cancel_event)
            return QQ.SearchResult(tuple(rows), "ok", True)

        with patch.object(netease, "search_candidate_records", side_effect=netease_search), patch.object(QQ, "search_candidate_records", side_effect=qq_search):
            result = self.search()
        self.assertEqual([(c["source"], c["id"]) for c in result["candidates"]],
                         [("netease", "123"), ("qq", "123")])

    def test_alias_scores_like_exact_title_without_rewriting_display_name(self):
        self.item["stem"] = f"{ARTIST} - {TITLE}"
        alias = Candidate("qq", MID, "LoveJetaime", (ARTIST,), 60)
        exact = Candidate("qq", "other123", TITLE, (ARTIST,), 60)
        with patch.object(netease, "search_candidate_records", return_value=[]), \
             patch.object(QQ, "search_candidate_records", return_value=QQ.SearchResult((alias, exact), "ok", True)):
            result = self.search()
        first, second = result["candidates"]
        self.assertEqual(first, {"id": MID, "name": "LoveJetaime", "artist": ARTIST,
                                 "duration": 60, "delta": 0, "source": "qq",
                                 "score": second["score"]})
        self.assertEqual(second["name"], TITLE)

    def test_partial_search_result_and_all_failure_codes(self):
        failure = QQ.SearchResult((), "bad_response", False)
        for rows in ([self.row], []):
            with self.subTest(has_candidates=bool(rows)), \
                    patch.object(netease, "search_candidate_records", return_value=rows), \
                    patch.object(QQ, "search_candidate_records", return_value=failure):
                result = self.search()
                self.assertEqual(result["status"], "partial")
                self.assertEqual(len(result["candidates"]), len(rows))
                self.assertEqual(result["sources"][1], {"name": "qq", "status": "bad_response"})
        with patch.object(netease, "search_candidate_records", return_value=[]), patch.object(QQ, "search_candidate_records", return_value=QQ.SearchResult((), "no_match", True)):
            self.assertEqual(self.search()["status"], "no_match")
        for second, code in ((QQ.SearchResult((), "timeout", False), "timeout"), (failure, "network_error")):
            with self.subTest(code=code), patch.object(netease, "search_candidate_records", side_effect=HTTP.ManualSearchTimeout), \
                    patch.object(QQ, "search_candidate_records", return_value=second), self.assertRaises(JOBS.JobError) as err:
                self.search()
            self.assertEqual(err.exception.code, code)
            self.assertEqual(len(err.exception.result["sources"]), 2)

        with patch.object(netease, "search_candidate_records", side_effect=QQ.BadResponse("fixture")), \
                patch.object(QQ, "search_candidate_records", return_value=failure), self.assertRaises(JOBS.JobError) as err:
            self.search()
        self.assertEqual(err.exception.code, "bad_response")

    def test_partial_qq_source_makes_search_incomplete_even_with_candidates(self):
        qq_row = Candidate("qq", MID, "曲", ("歌手",), 60)
        partial = QQ.SearchResult((qq_row,), "partial", True)
        with patch.object(netease, "search_candidate_records", return_value=[self.row]), \
             patch.object(QQ, "search_candidate_records", return_value=partial):
            result = self.search()
        self.assertEqual(result["status"], "partial")
        self.assertEqual([row["id"] for row in result["candidates"]], ["123", MID])
        self.assertEqual(result["sources"][1], {"name": "qq", "status": "partial"})

    def test_empty_partial_qq_source_with_no_other_candidates_still_reports_partial(self):
        partial = QQ.SearchResult((), "partial", True)
        with patch.object(netease, "search_candidate_records", return_value=[]), \
             patch.object(QQ, "search_candidate_records", return_value=partial):
            result = self.search()
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["sources"], [{"name": "netease", "status": "no_match"},
                                             {"name": "qq", "status": "partial"}])

    def test_cancel_drains_both_workers_before_returning(self):
        ready = Barrier(2, action=self.cancel.set)
        finished = [Event(), Event()]

        def search(index):
            def run(*_args, deadline, cancel_event, duration=None):
                try:
                    ready.wait(2)
                    HTTP.check_search_budget(deadline, cancel_event)
                finally:
                    finished[index].set()
            return run

        with patch.object(netease, "search_candidate_records", side_effect=search(0)), \
                patch.object(QQ, "search_candidate_records", side_effect=search(1)), self.assertRaises(HTTP.ManualSearchCanceled):
            self.search()
        self.assertTrue(all(event.is_set() for event in finished))
