"""Cancellation, deadlines, and cleanup for the real manual search transport."""
import json
import os
import shutil
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from time import monotonic
from unittest.mock import patch

from momo_player.core import lyrics_fetch as LF
from momo_player.core import lyrics_http as HTTP


_HEADERS = {"User-Agent": "momo-test", "Referer": "https://example.test/", "X-Provider": "test"}


class TestSearchBudget(unittest.TestCase):
    def test_cancel_between_queries(self):
        cancel = Event()

        def response(*args, **kwargs):
            cancel.set()
            return '{"result":{"songs":[]}}'

        with patch.object(HTTP, "fetch_text", side_effect=response) as get:
            with self.assertRaises(HTTP.ManualSearchCanceled):
                LF.search_candidates("曲", "歌手", deadline=monotonic() + 5, cancel_event=cancel)
        self.assertEqual(get.call_count, 1)

    def test_request_timeout_retries_with_same_deadline(self):
        result = {"result": {"songs": [{"id": 12, "name": "曲", "duration": 59800}]}}
        deadline = monotonic() + 5
        cancel = Event()
        with patch.object(HTTP, "fetch_text", side_effect=[
                HTTP.LyricsNetworkError("上游请求超时"), json.dumps(result), "not JSON"]) as get:
            rows = LF.search_candidates("曲", "歌手", deadline=deadline, cancel_event=cancel)
        self.assertEqual(rows[0]["id"], 12)
        self.assertEqual(rows[0]["duration"], 59.8)
        self.assertEqual(get.call_count, 3)
        self.assertTrue(all(c.kwargs == {"deadline": deadline, "cancel_event": cancel,
                                          "headers": LF.UA, "https_only": False}
                            for c in get.call_args_list))

    def test_all_invalid_responses_and_valid_empty_are_distinct(self):
        with patch.object(HTTP, "fetch_text", side_effect=[
                HTTP.LyricsNetworkError("down"), "not JSON", '{"result":{"songs":null}}']):
            with self.assertRaises(LF.ManualSearchNetworkError):
                LF.search_candidates("曲", "歌手", deadline=monotonic() + 5)
        with patch.object(HTTP, "fetch_text", return_value='{"result":{"songs":[]}}'):
            self.assertEqual(LF.search_candidates("曲", "歌手", deadline=monotonic() + 5), [])

    def test_deadline_after_read_overrides_an_earlier_valid_response(self):
        current = 1.0
        count = 0

        def response(*args, **kwargs):
            nonlocal current, count
            count += 1
            if count == 2:
                current = 3.0
            return '{"result":{"songs":[]}}'

        with patch.object(HTTP, "monotonic", side_effect=lambda: current), \
             patch.object(HTTP, "fetch_text", side_effect=response) as get:
            with self.assertRaises(HTTP.ManualSearchTimeout):
                LF.search_candidates("曲", "歌手", deadline=2.0)
        self.assertEqual(get.call_count, 2)


class _DripHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.server.received_headers = dict(self.headers.items())
        self.send_response(200)
        if self.path.partition("?")[0] == "/complete":
            body = b'{"result":{"songs":[]}}'
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.end_headers()
        try:
            while not self.server.stop.is_set():
                self.wfile.write(b" " * 2048)
                self.server.started.set()
                self.server.stop.wait(0.01)
        except (BrokenPipeError, ConnectionResetError):
            self.server.disconnected.set()


@unittest.skipUnless(sys.platform == "darwin" or (os.name == "posix" and shutil.which("curl")),
                     "curl with POSIX pipes is required")
class TestBoundedTransport(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _DripHandler)
        server.stop = Event()
        server.started = Event()
        server.disconnected = Event()
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.server = server
        self.url = f"http://127.0.0.1:{server.server_port}/"
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        self.addCleanup(server.stop.set)
        self.enterContext(patch.object(HTTP, "_curl_env", return_value=dict(os.environ, no_proxy="*")))

    def test_complete_response_reaches_candidate_parser(self):
        with patch.object(LF, "_SEARCH_URL", self.url + "complete?"):
            self.assertEqual(LF.search_candidates("曲", "歌手", deadline=monotonic() + 5), [])

    def test_fetch_forwards_provider_headers(self):
        body = HTTP.fetch_text(self.url + "complete", deadline=monotonic() + 5,
                               cancel_event=None, headers=_HEADERS, https_only=False)
        self.assertEqual(body, '{"result":{"songs":[]}}')
        self.assertEqual(self.server.received_headers["X-Provider"], "test")
        self.assertEqual(self.server.received_headers["User-Agent"], "momo-test")

    def test_continuous_response_cannot_outlast_search_deadline(self):
        started = monotonic()
        with patch.dict(HTTP.CFG, http_timeout_s=3):
            with self.assertRaises(HTTP.ManualSearchTimeout):
                HTTP.fetch_text(self.url, deadline=started + 0.4, cancel_event=None, headers=_HEADERS, https_only=False)
        self.assertTrue(self.server.started.is_set())
        self.assertLess(monotonic() - started, 1.5)
        self.assertTrue(self.server.disconnected.wait(1))

    def test_cancellation_closes_inflight_response(self):
        cancel = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            call = pool.submit(HTTP.fetch_text, self.url, deadline=monotonic() + 3, cancel_event=cancel, headers=_HEADERS, https_only=False)
            self.assertTrue(self.server.started.wait(1))
            cancel.set()
            with self.assertRaises(HTTP.ManualSearchCanceled):
                call.result(timeout=1)
        self.assertTrue(self.server.disconnected.wait(1))

    def test_per_request_timeout_does_not_become_search_timeout(self):
        with patch.dict(HTTP.CFG, http_timeout_s=0.25):
            with self.assertRaises(HTTP.LyricsRequestTimeout):
                HTTP.fetch_text(self.url, deadline=monotonic() + 3, cancel_event=None, headers=_HEADERS, https_only=False)
        self.assertTrue(self.server.started.is_set())
        self.assertTrue(self.server.disconnected.wait(1))

    def test_oversized_response_is_closed(self):
        with patch.object(HTTP, "_MAX_RESPONSE_BYTES", 4096):
            with self.assertRaisesRegex(HTTP.LyricsNetworkError, "上游响应过大"):
                HTTP.fetch_text(self.url, deadline=monotonic() + 3, cancel_event=None, headers=_HEADERS, https_only=False)
        self.assertTrue(self.server.disconnected.wait(1))


if __name__ == "__main__":
    unittest.main()
