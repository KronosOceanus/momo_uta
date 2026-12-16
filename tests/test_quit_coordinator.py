"""QuitCoordinator：关闭保存握手、失败重试与强制退出。"""
import threading
import time
import unittest

from momo_uta_app.quit import QuitCoordinator


class FakeWindow:
    def __init__(self):
        self.events = []
        self.destroyed = 0
        self.destroyed_event = threading.Event()

    def evaluate_js(self, script, callback=None):
        self.events.append(script)
        if callback is not None:
            callback(True)

    def destroy(self):
        self.destroyed += 1
        self.destroyed_event.set()


def wait_for(predicate, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class TestQuitCoordinator(unittest.TestCase):
    def make(self, waiter, window=None):
        window = window or FakeWindow()
        shown = []
        logs = []
        coordinator = QuitCoordinator(
            window,
            show_window=lambda: shown.append(True),
            js_call=lambda name, message="": f"js:{name}:{message}",
            log=lambda scope, text: logs.append((scope, text)),
            wait_for_shutdown=waiter,
        )
        return coordinator, window, shown, logs

    def test_success_quits_once_and_allows_close(self):
        coordinator, window, shown, _ = self.make(lambda w, attempt: True)
        self.assertFalse(coordinator.on_closing())
        self.assertTrue(window.destroyed_event.wait(1))
        self.assertEqual(window.destroyed, 1)
        self.assertTrue(coordinator.allow_quit)
        self.assertTrue(coordinator.on_closing())
        self.assertEqual(window.destroyed, 1)
        self.assertEqual(shown, [])

    def test_repeated_closing_does_not_start_second_handshake(self):
        entered = threading.Event()
        release = threading.Event()
        calls = []

        def waiter(w, attempt):
            calls.append(attempt)
            entered.set()
            release.wait(1)
            return True

        coordinator, window, _, _ = self.make(waiter)
        self.assertFalse(coordinator.on_closing())
        self.assertTrue(entered.wait(1))
        self.assertFalse(coordinator.on_closing())
        self.assertEqual(calls, [1])
        release.set()
        self.assertTrue(window.destroyed_event.wait(1))
        self.assertEqual(calls, [1])

    def test_timeout_keeps_window_and_can_retry(self):
        calls = []

        def waiter(w, attempt):
            calls.append(attempt)
            return None

        coordinator, window, shown, _ = self.make(waiter)
        self.assertFalse(coordinator.on_closing())
        self.assertTrue(wait_for(lambda: coordinator.failures == 1))
        self.assertEqual(window.destroyed, 0)
        self.assertTrue(shown)
        self.assertTrue(any("prepareShutdown" not in e for e in window.events))
        self.assertFalse(coordinator.allow_quit)
        self.assertFalse(coordinator.closing)

        # 第二次成功，失败计数归零。
        coordinator._wait_for_shutdown = lambda w, attempt: True
        self.assertFalse(coordinator.on_closing())
        self.assertTrue(window.destroyed_event.wait(1))
        self.assertEqual(window.destroyed, 1)
        self.assertEqual(calls, [1])

    def test_three_failures_force_quit(self):
        coordinator, window, shown, _ = self.make(lambda w, attempt: False)
        for n in range(1, 4):
            self.assertFalse(coordinator.on_closing())
            if n < 3:
                self.assertTrue(wait_for(lambda: coordinator.failures == n and not coordinator.closing))
            else:
                self.assertTrue(window.destroyed_event.wait(1))
        self.assertTrue(window.destroyed_event.wait(1))
        self.assertEqual(window.destroyed, 1)
        self.assertTrue(coordinator.allow_quit)
        self.assertEqual(coordinator.failures, 3)
        self.assertTrue(any("连续保存失败" in e for e in window.events))
        self.assertTrue(shown)

    def test_stale_shutdown_callback_is_ignored(self):
        release = threading.Event()

        def waiter(w, attempt):
            release.wait(1)
            return None

        coordinator, window, _, _ = self.make(waiter)
        self.assertFalse(coordinator.on_closing())
        self.assertFalse(coordinator.shutdown_ready(True, 99)["ok"])
        self.assertEqual(window.destroyed, 0)
        release.set()
        self.assertTrue(wait_for(lambda: coordinator.failures == 1))
        self.assertFalse(coordinator.shutdown_ready(True, 1)["ok"])
        self.assertEqual(window.destroyed, 0)

    def test_force_quit_is_idempotent(self):
        coordinator, window, _, _ = self.make(lambda w, attempt: True)
        coordinator.force_quit()
        coordinator.force_quit()
        self.assertEqual(window.destroyed, 1)
        self.assertTrue(coordinator.allow_quit)


if __name__ == "__main__":
    unittest.main()
