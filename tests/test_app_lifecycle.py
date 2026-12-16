"""应用生命周期：部分初始化清理、幂等 stop 与启动失败保护。"""
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from momo_uta_app import lifecycle
from momo_uta_app import hotkeys as HK


class FakeLock:
    def __init__(self, events):
        self.events = events
        self.closed = 0

    def close(self):
        self.closed += 1
        self.events.append("lock.close")


class FakeServer:
    def __init__(self, events, *, shutdown_error=None):
        self.events = events
        self.shutdowns = 0
        self.closes = 0
        self.shutdown_error = shutdown_error
        self.server_address = ("127.0.0.1", 12345)

    def shutdown(self):
        self.shutdowns += 1
        self.events.append("server.shutdown")
        if self.shutdown_error:
            raise self.shutdown_error

    def server_close(self):
        self.closes += 1
        self.events.append("server.server_close")

    def serve_forever(self):
        pass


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
            lock=lock, server=server, server_started=True,
            hotkeys=hotkeys, indexes_ready=True)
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

    def test_stop_without_started_server_only_closes(self):
        events = []
        server = FakeServer(events)
        resources = lifecycle.RuntimeResources(server=server, server_started=False)
        with patch.object(lifecycle.JOBS, "shutdown", return_value=[]), \
             patch.object(lifecycle.LIB, "flush_indexes") as flush:
            lifecycle.stop_runtime(resources)
        self.assertEqual(server.shutdowns, 0)
        self.assertEqual(server.closes, 1)
        self.assertEqual(flush.call_count, 0)

    def test_stop_still_closes_server_when_shutdown_raises(self):
        events = []
        server = FakeServer(events, shutdown_error=RuntimeError("shutdown failed"))
        resources = lifecycle.RuntimeResources(server=server, server_started=True)
        with patch.object(lifecycle.JOBS, "shutdown", return_value=[]):
            lifecycle.stop_runtime(resources)
        self.assertEqual(server.shutdowns, 1)
        self.assertEqual(server.closes, 1)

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
            resources.server_started = True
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

    def test_window_creation_failure_cleans_server_and_lock(self):
        events = []
        lock = FakeLock(events)
        server = FakeServer(events)

        def started(resources):
            resources.server = server
            resources.server_started = True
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

    def test_hotkey_partial_install_is_uninstalled_on_stop(self):
        events = []
        resources = lifecycle.RuntimeResources(lock=FakeLock(events))
        with patch.object(HK, "install",
                          return_value={"registered": ["prev"],
                                        "failed": ["next", "toggle"]}) as install, \
             patch.object(HK, "uninstall",
                          side_effect=lambda: events.append("hotkeys.uninstall")) as uninstall, \
             patch.object(lifecycle, "diag") as diag, \
             patch.object(lifecycle.JOBS, "shutdown", return_value=[]):
            lifecycle.install_hotkeys(object(), resources)
            self.assertIs(resources.hotkeys, HK)
            lifecycle.stop_runtime(resources)
        self.assertEqual(install.call_count, 1)
        self.assertEqual(uninstall.call_count, 1)
        self.assertIn("hotkeys.uninstall", events)
        self.assertIn("lock.close", events)
        self.assertTrue(diag.log.called)

    def test_server_thread_start_failure_closes_without_deadlock(self):
        events = []
        lock = FakeLock(events)
        server = FakeServer(events)
        resources = lifecycle.RuntimeResources(lock=lock)

        class FailingThread:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                raise RuntimeError("thread start failed")

        with ExitStack() as stack:
            stack.enter_context(patch.object(lifecycle, "bootstrap"))
            stack.enter_context(patch.object(
                lifecycle.logsetup, "setup", return_value=Path("/tmp/momo-lifecycle-test.log")))
            stack.enter_context(patch.object(lifecycle.diag, "log"))
            stack.enter_context(patch.object(lifecycle.TOOLS, "missing_tools", return_value=[]))
            stack.enter_context(patch.object(lifecycle.LIB, "load_cache_for_playlists"))
            stack.enter_context(patch.object(lifecycle.LIB, "snapshot", return_value=[]))
            stack.enter_context(patch.object(lifecycle.LIB, "flush_indexes"))
            stack.enter_context(patch.object(lifecycle.VOC, "cleanup"))
            stack.enter_context(patch.object(lifecycle.CACHE_CLEAN, "cleanup_startup"))
            stack.enter_context(patch.object(lifecycle, "make_server", return_value=server))
            stack.enter_context(patch.object(lifecycle.threading, "Thread", FailingThread))
            stack.enter_context(patch.object(lifecycle.VOC, "start_model_prefetch"))
            stack.enter_context(patch.object(lifecycle.JOBS, "shutdown", return_value=[]))
            with self.assertRaises(RuntimeError):
                lifecycle.start_runtime(resources)
            self.assertFalse(resources.server_started)
            lifecycle.stop_runtime(resources)
        self.assertEqual(server.shutdowns, 0)
        self.assertEqual(server.closes, 1)
        self.assertEqual(lock.closed, 1)

    def test_prefetch_failure_cleans_started_server_and_lock(self):
        events = []
        lock = FakeLock(events)
        server = FakeServer(events)
        resources = lifecycle.RuntimeResources(lock=lock)

        class StartedThread:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                pass

        with ExitStack() as stack:
            stack.enter_context(patch.object(lifecycle, "bootstrap"))
            stack.enter_context(patch.object(
                lifecycle.logsetup, "setup", return_value=Path("/tmp/momo-lifecycle-test.log")))
            stack.enter_context(patch.object(lifecycle.diag, "log"))
            stack.enter_context(patch.object(lifecycle.TOOLS, "missing_tools", return_value=[]))
            stack.enter_context(patch.object(lifecycle.LIB, "load_cache_for_playlists"))
            stack.enter_context(patch.object(lifecycle.LIB, "snapshot", return_value=[]))
            stack.enter_context(patch.object(lifecycle.LIB, "flush_indexes"))
            stack.enter_context(patch.object(lifecycle.VOC, "cleanup"))
            stack.enter_context(patch.object(lifecycle.CACHE_CLEAN, "cleanup_startup"))
            stack.enter_context(patch.object(lifecycle, "make_server", return_value=server))
            stack.enter_context(patch.object(lifecycle.threading, "Thread", StartedThread))
            stack.enter_context(patch.object(
                lifecycle.VOC, "start_model_prefetch",
                side_effect=RuntimeError("prefetch failed")))
            stack.enter_context(patch.object(lifecycle.JOBS, "shutdown", return_value=[]))
            with self.assertRaises(RuntimeError):
                lifecycle.start_runtime(resources)
            self.assertTrue(resources.server_started)
            lifecycle.stop_runtime(resources)
        self.assertEqual(server.shutdowns, 1)
        self.assertEqual(server.closes, 1)
        self.assertEqual(lock.closed, 1)


if __name__ == "__main__":
    unittest.main()
