"""统一任务表：状态、幂等、失败与结果。"""
import threading
import time
import unittest
from unittest.mock import Mock

from momo_player.core import jobs as JOBS


def wait(job_id, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        job = JOBS.get(job_id)
        if job and job["state"] in ("done", "failed", "canceled"):
            return job
        time.sleep(0.01)
    raise AssertionError("job timeout: " + str(JOBS.get(job_id)))


class TestJobs(unittest.TestCase):
    def test_success_result(self):
        job = JOBS.start("test", "ok", lambda: {"value": 1})
        self.assertEqual(job["state"], "queued")
        self.assertEqual(set(job), {"id", "kind", "key", "state", "stage", "error",
                                    "error_code", "result", "since", "updated", "committing"})
        self.assertFalse(any(key.startswith("_") for key in job))
        done = wait(job["id"])
        self.assertEqual(done["state"], "done")
        self.assertEqual(done["result"], {"value": 1})

    def test_same_active_job_is_reused(self):
        def slow():
            time.sleep(0.2)
            return True
        a = JOBS.start("test", "same", slow)
        b = JOBS.start("test", "same", slow)
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(wait(a["id"])["state"], "done")

    def test_concurrent_same_job_starts_once(self):
        import threading
        barrier = threading.Barrier(3)
        calls = []

        def runner():
            calls.append(1)
            time.sleep(0.05)
            return True

        results = []
        def submit():
            barrier.wait()
            results.append(JOBS.start("test", "concurrent", runner))

        threads = [threading.Thread(target=submit) for _ in range(2)]
        for t in threads:
            t.start()
        barrier.wait()
        for t in threads:
            t.join()
        self.assertEqual(len({x["id"] for x in results}), 1)
        self.assertEqual(wait(results[0]["id"])["state"], "done")
        self.assertEqual(len(calls), 1)

    def test_failure_records_error(self):
        def boom():
            raise RuntimeError("nope")
        job = JOBS.start("test", "fail", boom)
        done = wait(job["id"])
        self.assertEqual(done["state"], "failed")
        self.assertIn("nope", done["error"])

    def test_stage_tracks_executor_phase(self):
        import threading
        started = threading.Event()
        release = threading.Event()

        def runner():
            JOBS.set_stage("working")
            started.set()
            release.wait(2)
            return True

        job = JOBS.start("test", "stage", runner)
        self.assertTrue(started.wait(2))
        self.assertEqual(JOBS.get(job["id"])["stage"], "working")
        release.set()
        done = wait(job["id"])
        self.assertEqual(done["stage"], "done")

    def test_cancel_running_job(self):
        import threading
        started = threading.Event()
        release = threading.Event()

        def slow():
            started.set()
            release.wait(2)
            return True

        job = JOBS.start("test", "cancel", slow)
        self.assertTrue(started.wait(2))
        out = JOBS.cancel(job["id"])
        self.assertEqual(out["state"], "canceling")
        release.set()
        done = wait(job["id"])
        self.assertEqual(done["state"], "canceled")

    def test_coded_failure_and_terminal_snapshot(self):
        def runner():
            raise JOBS.JobError("timeout", "任务执行超时")

        job = JOBS.start("test", "coded-failure", runner)
        self.assertIsNone(job["error_code"])
        finished = wait(job["id"])
        self.assertEqual((finished["state"], finished["error_code"]), ("failed", "timeout"))
        self.assertEqual(JOBS.cancel(job["id"]), finished)

    def test_canceling_keeps_slot_and_stage_until_runner_exits(self):
        started = threading.Event()
        publish_stage = threading.Event()
        published = threading.Event()
        release = threading.Event()
        callback = Mock()

        def runner():
            started.set()
            publish_stage.wait(3)
            JOBS.set_stage("filtering")
            published.set()
            release.wait(3)
            return {"ignored": True}

        job = JOBS.start("test-rematch", "same-uid", runner, cancel=callback,
                         max_active=1, dedupe=False)
        try:
            self.assertTrue(started.wait(2))
            self.assertEqual(JOBS.cancel(job["id"])["state"], "canceling")
            JOBS.cancel(job["id"])
            callback.assert_called_once_with()
            publish_stage.set()
            self.assertTrue(published.wait(2))
            snapshot = JOBS.get(job["id"])
            self.assertEqual((snapshot["state"], snapshot["stage"]), ("canceling", "canceling"))
            for key in ("same-uid", "other-uid"):
                with self.assertRaises(JOBS.Busy):
                    JOBS.start("test-rematch", key, lambda: None, max_active=1, dedupe=False)
        finally:
            publish_stage.set()
            release.set()
        finished = wait(job["id"])
        self.assertEqual((finished["state"], finished["error_code"]), ("canceled", "canceled"))
        self.assertIsNone(finished["result"])
        successor = JOBS.start("test-rematch", "same-uid", lambda: 42, max_active=1, dedupe=False)
        done = wait(successor["id"])
        self.assertEqual(done["result"], 42)
        self.assertEqual(JOBS.cancel(successor["id"]), done)

    def test_legacy_wait_returns_at_commit_boundary_without_finishing_job(self):
        started = threading.Event()
        release = threading.Event()

        def runner():
            started.set()
            JOBS.begin_commit(time.monotonic() + 5, "saving")
            release.wait(3)
            return {"written": True}

        job = JOBS.start("test", "legacy-wait-commit", runner)
        try:
            self.assertTrue(started.wait(2))
            snapshot = JOBS.wait(job["id"], 2, committing_ok=True)
            self.assertEqual((snapshot["state"], snapshot["stage"], snapshot["committing"]),
                             ("running", "saving", True))
            self.assertIsNone(JOBS.wait(job["id"], 0.01))
            self.assertEqual(JOBS.get(job["id"])["state"], "running")
        finally:
            release.set()
        self.assertEqual(wait(job["id"])["state"], "done")

    def test_begin_commit_with_explicit_job_id_observes_cancellation(self):
        started = threading.Event()
        release = threading.Event()

        def runner():
            started.set()
            release.wait(3)

        job = JOBS.start("test", "external-commit", runner)
        try:
            self.assertTrue(started.wait(2))
            self.assertEqual(JOBS.cancel(job["id"])["state"], "canceling")
            with self.assertRaises(JOBS.JobError) as raised:
                JOBS.begin_commit(time.monotonic() + 5, job_id=job["id"])
            self.assertEqual(raised.exception.code, "canceled")
            self.assertFalse(JOBS.get(job["id"])["committing"])
        finally:
            release.set()
        self.assertEqual(wait(job["id"])["state"], "canceled")

    def test_unknown_id(self):
        self.assertIsNone(JOBS.get("missing"))

    def test_cancel_requested_is_read_only(self):
        import threading
        started = threading.Event()
        release = threading.Event()

        def runner():
            started.set()
            release.wait(2)
            return True

        job = JOBS.start("test", "cancel-query", runner)
        self.assertTrue(started.wait(2))
        self.assertFalse(JOBS.cancel_requested(job["id"]))
        JOBS.cancel(job["id"])
        self.assertTrue(JOBS.cancel_requested(job["id"]))
        release.set()
        wait(job["id"])


if __name__ == "__main__":
    unittest.main()
