import unittest
from unittest.mock import Mock, call, patch

from momo_uta_app import demo


class TestDemoBootstrap(unittest.TestCase):
    def test_manual_demo_injects_driver_only_after_library_readiness(self):
        window = Mock()
        window.evaluate_js.side_effect = [False, True, None]
        with patch.object(demo.threading, "Thread") as thread, patch.object(demo.time, "sleep") as sleep:
            demo.install(window)
            window.evaluate_js.assert_not_called()
            thread.assert_called_once()
            self.assertIs(thread.call_args.kwargs["daemon"], True)
            thread.return_value.start.assert_called_once_with()
            thread.call_args.kwargs["target"]()

        requests = [args[0] for args, _ in window.evaluate_js.call_args_list]
        self.assertEqual(requests[:2], [demo._REQUEST_READY] * 2)
        self.assertIn("momo:request-demo-api", requests[0])
        self.assertIn("window.__MOMO_DEMO_API__?.isReady()", requests[0])
        self.assertEqual(len(requests), 3)
        self.assertIn("const api = window.__MOMO_DEMO_API__", requests[2])
        sleep.assert_called_once_with(0.2)

    def test_auto_demo_starts_the_injected_panel_button(self):
        window = Mock()
        window.evaluate_js.side_effect = [True, None, None]
        with patch.object(demo.threading, "Thread") as thread, patch.object(demo.time, "sleep") as sleep:
            demo.install(window, auto=True)
            thread.call_args.kwargs["target"]()

        self.assertEqual(window.evaluate_js.call_count, 3)
        self.assertEqual(window.evaluate_js.call_args,
                         call("void document.getElementById('demo-start')?.click()"))
        sleep.assert_called_once_with(0.3)
