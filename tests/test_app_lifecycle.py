"""应用生命周期：部分初始化清理、幂等 stop 与启动失败保护。"""
import unittest
from unittest.mock import patch

from momo_uta_app import lifecycle


class FakeLock:
    def __init__(self, events):
        self.events = events
        self.closed = 0

    def close(self):
        self.closed += 1
        self.events.append("lock.close")


class FakeServer:
    def __init__(self, events):
        self.events = events
        self.shutdowns = 0
        self.closes = 0

    def shutdown(self):
        self.shutdowns += 1
        self.events.append("server.shutdown")

    def server_close(self):
        self.closes += 1
        self.events.append("server.server_close")


class FakeHotkeys:
    def __init__(self, events):
        self.events = events
        self.uninstalls = 0

    def uninstall(self):
        self.uninstalls += 1
        self.events.append("hotkeys.uninstall")


class TestStopRuntime(unittest.TestCase):
    def test_stop_is_idempotent_and_preserves_order(self):
        events = []
        lock = FakeLock(events)
        server = FakeServer(events)
        hotkeys = FakeHotkeys(events)
        resources = lifecycle.RuntimeResources(
            lock=lock, server=server, hotkeys=hotkeys, indexes_ready=True)
        with patch.object(lifecycle.JOBS, "shutdown",
                          side_effect=lambda: (events.append("jobs.shutdown"), [])[1]) as jobs, \
             patch.object(lifecycle.LIB, "flush_indexes",
                          side_effect=lambda: events.append("library.flush")) as flush:
            lifecycle.stop_runtime(resources)
            lifecycle.stop_runtime(resources)

        self.assertEqual(
            events,
            ["hotkeys.uninstall", "server.shutdown", "server.server_close",
             "jobs.shutdown", "library.flush", "lock.close"],
        )
        self.assertEqual((jobs.call_count, flush.call_count), (1, 1))
        self.assertEqual((lock.closed, server.shutdowns, server.closes, hotkeys.uninstalls),
                         (1, 1, 1, 1))

    def test_stop_without_initialized_resources(self):
        resources = lifecycle.RuntimeResources()
        with patch.object(lifecycle.JOBS, "shutdown", return_value=[]) as jobs, \
             patch.object(lifecycle.LIB, "flush_indexes") as flush:
            lifecycle.stop_runtime(resources)
        self.assertEqual(jobs.call_count, 1)
        self.assertEqual(flush.call_count, 0)


class TestRunAppCleanup(unittest.TestCase):
    def test_startup_failure_before_server_releases_lock(self):
        events = []
        lock = FakeLock(events)

        def fail(resources):
            raise RuntimeError("bootstrap failed")

        with patch.object(lifecycle, "_acquire_instance_lock", return_value=lock), \
             patch.object(lifecycle, "start_runtime", side_effect=fail), \
             patch.object(lifecycle.JOBS, "shutdown", return_value=[]), \
             patch.object(lifecycle.LIB, "flush_indexes") as flush:
            with self.assertRaises(RuntimeError):
                lifecycle.run_app()
        self.assertEqual(lock.closed, 1)
        self.assertEqual(flush.call_count, 0)

    def test_startup_failure_after_server_cleans_server_and_lock(self):
        events = []
        lock = FakeLock(events)

        def fail(resources):
            resources.server = FakeServer(events)
            resources.indexes_ready = True
            raise RuntimeError("server started, later step failed")

        with patch.object(lifecycle, "_acquire_instance_lock", return_value=lock), \
             patch.object(lifecycle, "start_runtime", side_effect=fail), \
             patch.object(lifecycle.JOBS, "shutdown", return_value=[]), \
             patch.object(lifecycle.LIB, "flush_indexes") as flush:
            with self.assertRaises(RuntimeError):
                lifecycle.run_app()
        self.assertEqual(lock.closed, 1)
        self.assertEqual(flush.call_count, 1)
        self.assertIn("server.shutdown", events)
        self.assertIn("lock.close", events)

    def test_window_creation_failure_cleans_hotkeys_server_and_lock(self):
        events = []
        lock = FakeLock(events)
        server = FakeServer(events)
        hotkeys = FakeHotkeys(events)

        def started(resources):
            resources.server = server
            resources.port = 12345
            resources.indexes_ready = True

        with patch.object(lifecycle, "_acquire_instance_lock", return_value=lock), \
             patch.object(lifecycle, "start_runtime", side_effect=started), \
             patch.object(lifecycle, "create_main_window", side_effect=RuntimeError("window failed")), \
             patch.object(lifecycle.JOBS, "shutdown", return_value=[]), \
             patch.object(lifecycle.LIB, "flush_indexes"):
            with self.assertRaises(RuntimeError):
                lifecycle.run_app()
        self.assertEqual(lock.closed, 1)
        self.assertEqual(server.shutdowns, 1)
        self.assertEqual(server.closes, 1)
        self.assertIn("server.shutdown", events)
        self.assertIn("lock.close", events)
        self.assertEqual(hotkeys.uninstalls, 0)


if __name__ == "__main__":
    unittest.main()
