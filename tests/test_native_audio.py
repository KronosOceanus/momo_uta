import tempfile
import time
import unittest
from pathlib import Path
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


    def test_helper_stderr_is_drained_to_diag(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "helper"
            script.write_text(
                "#!/bin/sh\n"
                "while read line; do\n"
                "  echo native-diagnostic >&2\n"
                "  echo '{\"ok\":true,\"state\":\"paused\",\"current\":0,\"duration\":0,\"ended\":false}'\n"
                "done\n",
                encoding="utf-8")
            script.chmod(0o755)
            with mock.patch.object(AUDIO, "_helper_path", return_value=script), \
                 mock.patch.object(AUDIO.diag, "log") as log:
                AUDIO.action({"action": "status"})
                time.sleep(0.1)
        self.assertTrue(any("native-diagnostic" in str(c.args)
                            for c in log.call_args_list))


    def test_native_audio_rejects_arbitrary_local_paths(self):
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            with self.assertRaises(KeyError):
                AUDIO._resolve(f.name)


    def test_loop_forwards_lead_in_position(self):
        with mock.patch.object(AUDIO, "_cmd", return_value={"ok": True}) as cmd:
            AUDIO.action({"action": "loop", "start": 2, "end": 4, "from": 2.4})
        payload = cmd.call_args.args[0]
        self.assertEqual(payload["start"], 2)
        self.assertEqual(payload["end"], 4)
        self.assertEqual(payload["from"], 2.4)

    def test_unknown_action_does_not_start_helper(self):
        result = AUDIO.action({"action": "nope"})
        self.assertFalse(result["ok"])
        self.assertIn("未知", result["error"])


if __name__ == "__main__":
    unittest.main()
