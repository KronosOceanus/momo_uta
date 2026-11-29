import unittest
from unittest import mock

from momo_player.service import native_audio as AUDIO


class NativeAudioBridgeTest(unittest.TestCase):
    def setUp(self):
        AUDIO._stop()

    def tearDown(self):
        AUDIO._stop()

    def test_missing_helper_is_classified(self):
        with mock.patch.object(AUDIO, "_helper_path", return_value=None):
            with self.assertRaises(AUDIO.NativeAudioError) as cm:
                AUDIO.action({"action": "status"})
        self.assertEqual(cm.exception.kind, "helper_missing")

    def test_unknown_action_does_not_start_helper(self):
        result = AUDIO.action({"action": "nope"})
        self.assertFalse(result["ok"])
        self.assertIn("未知", result["error"])


if __name__ == "__main__":
    unittest.main()
