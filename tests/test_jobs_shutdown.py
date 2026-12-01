"""Application shutdown admission and commit-drain contracts."""
import threading
import time
import unittest
from unittest.mock import patch

from momo_player.core import jobs as JOBS


class TestJobsShutdown(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(JOBS, _jobs={}, _accepting=True))

    def test_shutdown_rejects_new_work_and_drains_irreversible_commit(self):
        at_commit = threading.Event()
        release_commit = threading.Event()
        at_work = threading.Event()
        release_work = threading.Event()
        cancellation = threading.Event()
        finished = []

        def commit():
            JOBS.begin_commit(time.monotonic() + 5)
            at_commit.set()
            if not release_commit.wait(5):
                raise AssertionError("commit not released")
            return "written"

        def work():
            at_work.set()
            if not release_work.wait(5):
                raise AssertionError("work not released")
            JOBS.begin_commit(time.monotonic() + 5)
            raise AssertionError("canceled work must not write")

        a = JOBS.start("test", "commit", commit)
        b = JOBS.start("test", "work", work, cancel=cancellation.set)
        shutdown = threading.Thread(target=lambda: finished.append(JOBS.shutdown(grace_s=0)),
                                    daemon=True)
        try:
            self.assertTrue(at_commit.wait(2))
            self.assertTrue(at_work.wait(2))
            shutdown.start()
            self.assertTrue(cancellation.wait(2))
            self.assertEqual(JOBS.get(a["id"])["state"], "running")
            self.assertEqual(JOBS.get(b["id"])["state"], "canceling")
            self.assertTrue(shutdown.is_alive(), "a commit cannot be cut off by the grace deadline")
            for key in ("commit", "new"):
                with self.assertRaises(JOBS.Busy):
                    JOBS.start("test", key, lambda: None)
            release_commit.set()
            shutdown.join(2)
            self.assertFalse(shutdown.is_alive())
            self.assertEqual([job["id"] for job in finished[0]], [b["id"]])
            self.assertEqual(JOBS.get(a["id"])["result"], "written")
        finally:
            release_commit.set()
            release_work.set()
            if shutdown.ident is not None:
                shutdown.join(2)
            JOBS.wait(a["id"], 2)
            JOBS.wait(b["id"], 2)
        self.assertEqual(JOBS.get(b["id"])["state"], "canceled")
