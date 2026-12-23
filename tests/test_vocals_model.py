"""Background model preparation must stay non-blocking and single-flight."""
import threading
import unittest
from unittest.mock import patch

from momo_player.core import vocals


class TestVocalModelPrefetch(unittest.TestCase):
    def setUp(self):
        with vocals._MODEL_LOCK:
            vocals._MODEL_STATUS.update(state="idle", error=None, updated=0)
            vocals._MODEL_THREAD = None
            vocals._MODEL_EVENT.set()

    def test_status_exposes_capability_separately_from_model_state(self):
        vocals._model_set_state("failed", error="offline")
        with patch.object(vocals, "installed", return_value=True):
            available = vocals.model_prefetch_status()
        self.assertTrue(available["available"])
        self.assertIsNone(available["reason"])
        self.assertEqual(available["modelState"], "failed")

        vocals._model_set_state("ready")
        with patch.object(vocals, "installed", return_value=False):
            unavailable = vocals.model_prefetch_status()
        self.assertFalse(unavailable["available"])
        self.assertEqual(unavailable["reason"], "no_demucs")
        self.assertEqual(unavailable["modelState"], "ready")

    def test_unavailable_backend_is_a_noop(self):
        with patch.object(vocals, "_model_prefetch_supported", return_value=False):
            result = vocals.start_model_prefetch()
        self.assertEqual(result["state"], "unavailable")
        self.assertTrue(vocals._MODEL_EVENT.is_set())

    def test_legacy_demucs_does_not_claim_hf_prefetch_support(self):
        with patch.object(vocals, "package_version", return_value="4.0.1"), \
             patch.object(vocals.importlib.util, "find_spec", return_value=object()):
            self.assertFalse(vocals._model_prefetch_supported())

    def test_demucs_41_with_huggingface_hub_supports_prefetch(self):
        with patch.object(vocals, "package_version", return_value="4.1.0"), \
             patch.object(vocals.importlib.util, "find_spec", return_value=object()):
            self.assertTrue(vocals._model_prefetch_supported())

    def test_demucs_41_without_huggingface_hub_skips_prefetch(self):
        with patch.object(vocals, "package_version", return_value="4.1.0"), \
             patch.object(vocals.importlib.util, "find_spec", return_value=None):
            self.assertFalse(vocals._model_prefetch_supported())

    def test_cached_model_becomes_ready_without_download(self):
        with patch.object(vocals, "_model_prefetch_supported", return_value=True), \
             patch.object(vocals, "_model_cached", return_value=True), \
             patch.object(vocals, "_download_model") as download:
            vocals.start_model_prefetch()
            self.assertTrue(vocals._MODEL_EVENT.wait(2))
            result = vocals.model_prefetch_status()
        self.assertEqual(result["state"], "ready")
        download.assert_not_called()

    def test_download_state_and_failure_are_reported(self):
        entered, release = threading.Event(), threading.Event()
        def download():
            entered.set()
            release.wait(2)
        with patch.object(vocals, "_model_prefetch_supported", return_value=True), \
             patch.object(vocals, "_model_cached", return_value=False), \
             patch.object(vocals, "_download_model", side_effect=download):
            vocals.start_model_prefetch()
            self.assertTrue(entered.wait(2))
            self.assertEqual(vocals.model_prefetch_status()["state"], "downloading")
            release.set()
            self.assertTrue(vocals._MODEL_EVENT.wait(2))
        self.assertEqual(vocals.model_prefetch_status()["state"], "ready")

        with vocals._MODEL_LOCK:
            vocals._MODEL_STATUS.update(state="idle", error=None, updated=0)
            vocals._MODEL_THREAD = None
            vocals._MODEL_EVENT.set()
        with patch.object(vocals, "_model_prefetch_supported", return_value=True), \
             patch.object(vocals, "_model_cached", return_value=False), \
             patch.object(vocals, "_download_model", side_effect=RuntimeError("offline")):
            vocals.start_model_prefetch()
            self.assertTrue(vocals._MODEL_EVENT.wait(2))
        result = vocals.model_prefetch_status()
        self.assertEqual(result["state"], "failed")
        self.assertIn("offline", result["error"])

    def test_wait_has_timeout(self):
        vocals._MODEL_EVENT.clear()
        try:
            with self.assertRaises(vocals.SeparationTimeout):
                vocals.wait_model_prefetch(timeout=0.01)
        finally:
            vocals._MODEL_EVENT.set()

    def test_successful_use_clears_stale_prefetch_failure(self):
        vocals._model_set_state("failed", error="offline")
        vocals._model_mark_ready_after_use()
        result = vocals.model_prefetch_status()
        self.assertEqual(result["state"], "ready")
        self.assertIsNone(result["error"])

    def test_successful_use_does_not_change_unavailable(self):
        vocals._model_set_state("unavailable")
        vocals._model_mark_ready_after_use()
        self.assertEqual(vocals.model_prefetch_status()["state"], "unavailable")

    def test_wait_is_cancelable_while_downloading(self):
        entered, release = threading.Event(), threading.Event()
        def download():
            entered.set()
            release.wait(2)
        with patch.object(vocals, "_model_prefetch_supported", return_value=True), \
             patch.object(vocals, "_model_cached", return_value=False), \
             patch.object(vocals, "_download_model", side_effect=download):
            try:
                vocals.start_model_prefetch()
                self.assertTrue(entered.wait(2))
                with self.assertRaises(vocals.Cancelled):
                    vocals.wait_model_prefetch(cancel_requested=lambda: True)
            finally:
                release.set()
                vocals._MODEL_EVENT.wait(2)


if __name__ == "__main__":
    unittest.main()
