import json
import threading
import unittest

from momo_uta_app.desktop_bridge import momo_app_call
from momo_uta_app.__main__ import _wait_for_shutdown


class TestMomoAppCall(unittest.TestCase):
    def test_calls_only_allowlisted_methods(self):
        self.assertEqual(momo_app_call("mediaPrev"), "void window.MomoApp?.mediaPrev?.()")
        for name in ("__proto__", "load", "app.done", "constructor"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                momo_app_call(name)

    def test_enforces_command_arguments(self):
        for args in (("done",), ("done", False), ("mediaPrev", 1), ("prepareShutdown", True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                momo_app_call(*args)

    def test_message_round_trips_as_json(self):
        message = "桃歌\n'\"\\); update() //\u2028"
        call = momo_app_call("done", message)
        argument = call.removeprefix("void window.MomoApp?.done?.(").removesuffix(")")
        self.assertEqual(json.loads(argument), message)
        self.assertNotIn("\n", call)
        self.assertNotIn("\u2028", call)

    def test_shutdown_returns_only_after_correlated_callback(self):
        call = momo_app_call("prepareShutdown", 42)
        self.assertTrue(call.startswith("(async function ()"))
        self.assertIn("await window.MomoApp.prepareShutdown()", call)
        self.assertIn("await api.shutdown_ready(ok,42)", call)
        self.assertIn("return ok && ready", call)

    def test_waits_for_evaluate_js_promise_callback_before_allowing_destroy(self):
        callbacks = {}
        calls = []

        class Window:
            def evaluate_js(self, script, callback=None):
                calls.append((script, callback))
                callbacks["callback"] = callback

        result = {}
        worker = threading.Thread(
            target=lambda: result.setdefault("ok", _wait_for_shutdown(Window(), 42, 1)))
        worker.start()
        self.assertTrue(calls)
        self.assertTrue(worker.is_alive())
        callbacks["callback"](True)
        worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, {"ok": True})

    def test_shutdown_timeout_is_not_success(self):
        class Window:
            def evaluate_js(self, script, callback=None):
                pass

        self.assertIsNone(_wait_for_shutdown(Window(), 42, 0.001))
