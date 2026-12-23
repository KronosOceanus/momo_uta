"""service/jobs：vocals / match / rebuild 的统一任务入口。"""
import os
import threading
import time
import unittest
from unittest.mock import patch

from momo_player.core import jobs as JOBS
from momo_player.core import library as LIB
from momo_player.core import vocals as VOC
from momo_player.core.lyrics import http as LYRIC_HTTP
from momo_player.service import jobs as SJ
from momo_player.service import lyrics as LYRICS


def wait(job_id, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        job = JOBS.get(job_id)
        if job and job["state"] in ("done", "failed", "canceled"):
            return job
        time.sleep(0.01)
    raise AssertionError("job timeout")


class TestJobService(unittest.TestCase):
    def setUp(self):
        self.old = {idx: item for idx, item in LIB.snapshot()}
        self.old_missing = LIB.missing_snapshot()
        LIB.reset_library_state(cache={"0": {
            "uid": "u-test", "file": "/tmp/x.mp3", "title": "x",
            "artist": "a", "key": "k", "has_lyric": False,
        }})

    def tearDown(self):
        LIB.reset_library_state(cache=self.old, last_missing=self.old_missing)

    def test_match_job(self):
        with patch.object(LYRICS, "lazy_match", return_value="ok") as lazy:
            job = SJ.start("match", "u-test")
            done = wait(job["id"])
        lazy.assert_called_once()
        self.assertEqual(done["state"], "done")

    def test_rematch_jobs_are_independent_and_cancel_only_one_event(self):
        entered = threading.Barrier(3)
        release = threading.Event()
        events = []

        def search(item, duration, *, deadline, cancel_event, multi_source=False, on_stage):
            self.assertFalse(multi_source)
            self.assertGreater(deadline, time.monotonic())
            self.assertEqual(duration, 123.5)
            events.append(cancel_event)
            on_stage("searching")
            entered.wait(3)
            release.wait(3)
            return {"stem": "x", "status": "no_match", "candidates": []}

        with patch.object(LYRICS, "search_manual_candidates", side_effect=search), \
             patch.object(SJ, "MAX_ACTIVE_REMATCH", 2):
            first = SJ.start("rematch", "u-test", duration=123.5)
            second = SJ.start("rematch", "u-test", duration=123.5)
            try:
                entered.wait(2)
                self.assertNotEqual(first["id"], second["id"])
                self.assertEqual(JOBS.get(first["id"])["stage"], "searching")
                SJ.cancel_job(first["id"])
                self.assertEqual(sum(event.is_set() for event in events), 1)
                with self.assertRaises(SJ.JobBusy):
                    SJ.start("rematch", "u-test")
            finally:
                release.set()
            self.assertEqual(wait(first["id"])["error_code"], "canceled")
            self.assertEqual(wait(second["id"])["result"]["status"], "no_match")

    def test_rematch_maps_search_failures(self):
        failures = ((LYRIC_HTTP.ManualSearchTimeout, "timeout"),
                    (LYRIC_HTTP.ManualSearchNetworkError, "network_error"))
        for exception, code in failures:
            with self.subTest(code=code), \
                 patch.object(LYRICS, "search_manual_candidates", side_effect=exception("失败")):
                out = wait(SJ.start("rematch", "u-test")["id"])
                self.assertEqual((out["state"], out["error_code"]), ("failed", code))
                self.assertIsNone(out["result"])

    def test_rematch_rejects_invalid_duration(self):
        for duration in (True, "3", -1, float("nan"), float("inf"), 10 ** 400):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                SJ.start("rematch", "u-test", duration=duration)

    def test_waveform_and_vocals_reject_invalid_media_backend_before_job(self):
        with patch.dict(os.environ, {"MOMO_MEDIA_BACKEND": "auto"}):
            for kind in ("waveform", "vocals"):
                with self.subTest(kind=kind), \
                     self.assertRaisesRegex(ValueError, "only supports native"):
                    SJ.start(kind, "u-test", source="mix")
        self.assertEqual(JOBS.active("waveform"), [])
        self.assertEqual(JOBS.active("vocals"), [])

    def test_vocals_job_returns_committed_analysis_metadata(self):
        ticket = object()

        def status(uid, *, ticket=None):
            if ticket is not None:
                return {"state": "done", "uid": uid}
            return {"state": "done", "uid": uid, "has_vocals": True,
                    "ratio": 0.874, "floor": 40.7, "threshold": 200.0}

        with patch.object(VOC, "ensure", return_value={"state": "queued", "ticket": ticket}):
            with patch.object(VOC, "status", side_effect=status) as get_status:
                job = SJ.start("vocals", "u-test")
                done = wait(job["id"])
        self.assertEqual(done["result"]["has_vocals"], True)
        self.assertEqual(done["result"]["ratio"], 0.874)
        get_status.assert_any_call("u-test", ticket=ticket)
        get_status.assert_any_call("u-test")

    def test_vocals_job(self):
        with patch.object(VOC, "ensure", return_value={"state": "queued"}), \
             patch.object(VOC, "status", return_value={"state": "done", "has_vocals": True}):
            job = SJ.start("vocals", "u-test")
            done = wait(job["id"])
        self.assertEqual(done["result"]["has_vocals"], True)


    def test_vocals_cancel_waits_for_executor_and_retains_slot(self):
        entered = threading.Event()
        drained = threading.Event()
        ticket = object()

        def status(uid, *, ticket):
            entered.set()
            return {"state": "canceled" if drained.is_set() else "running"}

        with patch.object(VOC, "ensure", return_value={"state": "queued", "ticket": ticket}), \
             patch.object(VOC, "status", side_effect=status), \
             patch.object(VOC, "cancel") as cancel, patch.object(SJ, "MAX_ACTIVE_VOCALS", 1), \
             patch.dict(SJ.JOB, {"vocals_poll_ms": 10}):
            job = SJ.start("vocals", "u-test")
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(SJ.cancel_job(job["id"])["state"], "canceling")
                cancel.assert_called_once_with("u-test", ticket=ticket)
                with self.assertRaises(SJ.JobBusy):
                    SJ.start("vocals", "u-test")
            finally:
                drained.set()
            done = wait(job["id"])
        self.assertEqual((done["state"], done["error_code"]), ("canceled", "canceled"))

    def test_vocals_same_uid_retry_is_busy_until_worker_drains(self):
        entered = threading.Event()
        release = threading.Event()
        tickets = []

        def separate(uid, audio, *, ticket):
            tickets.append(ticket)
            if len(tickets) == 1:
                entered.set()
                if not release.wait(3):
                    raise AssertionError("first ticket was not released")
                raise VOC.Cancelled()
            ticket._begin_commit()

        with patch.object(VOC, "meta", return_value=None), \
             patch.object(VOC, "_discard_outputs"), \
             patch.object(VOC, "_separate", side_effect=separate), \
             patch.object(SJ, "MAX_ACTIVE_VOCALS", 2), \
             patch.dict(SJ.JOB, {"vocals_poll_ms": 10}):
            first = SJ.start("vocals", "u-test")
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(SJ.start("vocals", "u-test")["id"], first["id"])
                self.assertEqual(SJ.cancel_job(first["id"])["state"], "canceling")
                self.assertEqual(VOC.status("u-test")["state"], "canceling")
                with self.assertRaises(SJ.JobBusy):
                    SJ.start("vocals", "u-test")
                self.assertEqual([job["id"] for job in SJ.active_vocals()], [first["id"]])
            finally:
                release.set()
            self.assertEqual(wait(first["id"])["state"], "canceled")
            retry = SJ.start("vocals", "u-test")
            done = wait(retry["id"])
            self.assertNotEqual(first["id"], retry["id"])
            self.assertEqual((done["state"], done["committing"]), ("done", True))
            self.assertEqual(len(tickets), 2)
            self.assertIsNot(tickets[0], tickets[1])

    def test_vocals_defers_when_only_executor_is_canceling(self):
        waiting = threading.Event()
        drained = threading.Event()
        new_ticket = object()

        def ensure(uid, audio, *, begin_commit):
            if not drained.is_set():
                waiting.set()
                return {"state": "canceling"}
            return {"state": "queued", "ticket": new_ticket}

        with patch.object(VOC, "ensure", side_effect=ensure), \
             patch.object(VOC, "status", return_value={"state": "done"}) as status, \
             patch.dict(SJ.JOB, {"vocals_poll_ms": 10}):
            job = SJ.start("vocals", "u-test")
            try:
                self.assertTrue(waiting.wait(2))
                self.assertEqual(JOBS.get(job["id"])["state"], "running")
                status.assert_not_called()
            finally:
                drained.set()
            self.assertEqual(wait(job["id"])["state"], "done")
            status.assert_any_call("u-test", ticket=new_ticket)
            status.assert_any_call("u-test")
            self.assertEqual(status.call_count, 2)

    def test_rebuild_job(self):
        old_missing = list(LIB.missing_snapshot())
        LIB.reset_library_state(last_missing=["u-test"])
        try:
            with patch.object(LIB, "rebuild_library", return_value={"ok": True, "recovered": 1}):
                job = SJ.start("rebuild")
                done = wait(job["id"])
            self.assertEqual(done["result"]["recovered"], 1)
        finally:
            LIB.reset_library_state(last_missing=old_missing)

    def test_unknown_kind(self):
        with self.assertRaises(ValueError):
            SJ.start("nope", "u-test")


if __name__ == "__main__":
    unittest.main()


class TestVocalsBusy(unittest.TestCase):
    def test_vocals_over_limit_is_busy(self):
        from momo_player.core import jobs as J
        old = J._jobs.copy()
        old_cache = {idx: item for idx, item in LIB.snapshot()}
        old_missing = LIB.missing_snapshot()
        try:
            LIB.reset_library_state(cache={"0": {
                "uid": "u-test", "file": "/tmp/x.mp3", "title": "x",
                "artist": "a", "key": "k", "has_lyric": False,
            }})
            J._jobs.update({
                "a": {"id": "a", "kind": "vocals", "key": "a", "state": "queued"},
                "b": {"id": "b", "kind": "vocals", "key": "b", "state": "canceling"},
            })
            with patch.object(SJ, "MAX_ACTIVE_VOCALS", 2):
                with self.assertRaises(SJ.JobBusy):
                    SJ.start("vocals", "u-test")
        finally:
            J._jobs.clear(); J._jobs.update(old)
            LIB.reset_library_state(cache=old_cache, last_missing=old_missing)

class TestMatchBusy(unittest.TestCase):
    def test_match_over_limit_is_busy(self):
        from momo_player.core import jobs as J
        old = J._jobs.copy()
        old_cache = {idx: item for idx, item in LIB.snapshot()}
        old_missing = LIB.missing_snapshot()
        try:
            LIB.reset_library_state(cache={"0": {
                "uid": "u-test", "file": "/tmp/x.mp3", "title": "x",
                "artist": "a", "key": "k", "has_lyric": False,
            }})
            for i in range(4):
                J._jobs[f"m{i}"] = {"id": f"m{i}", "kind": "match",
                                    "key": f"k{i}", "state": "running"}
            with patch.object(SJ, "MAX_ACTIVE_MATCH", 4):
                with self.assertRaises(SJ.JobBusy):
                    SJ.start("match", "u-test")
        finally:
            J._jobs.clear(); J._jobs.update(old)
            LIB.reset_library_state(cache=old_cache, last_missing=old_missing)
