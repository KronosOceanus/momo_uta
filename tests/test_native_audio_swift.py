"""Protocol smoke tests against the built macOS Swift helper."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "dist/native/momo-audio"
STATE_NUMBERS = ("current", "duration", "volume", "rate", "pitch", "loop_start", "loop_end")
STATE_FLAGS = ("loop", "ended", "engine")
STATE_KEYS = ("state", *STATE_NUMBERS, *STATE_FLAGS)


@unittest.skipUnless(sys.platform == "darwin" and os.access(HELPER, os.X_OK),
                     "Build the macOS helper with sh native/momo-audio/build.sh")
class NativeAudioSwiftProtocolTest(unittest.TestCase):
    def run_helper(self, commands):
        result = subprocess.run(
            [str(HELPER)],
            input="".join(json.dumps(command) + "\n" for command in commands),
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.endswith("\n"))
        return [json.loads(line) for line in result.stdout.splitlines()], result.stdout

    def test_loop_after_switching_audio_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            commands = []
            for sample_rate, channels in ((48000, 1), (44100, 1), (44100, 2), (48000, 1)):
                wav = Path(tmp) / f"{sample_rate}-{channels}.wav"
                with wave.open(str(wav), "wb") as output:
                    output.setparams((channels, 2, sample_rate, 0, "NONE", "not compressed"))
                    output.writeframes(b"\0\0" * sample_rate * channels)
                commands.extend([
                    {"cmd": "load", "path": str(wav)},
                    {"cmd": "play"},
                    {"cmd": "loop", "start": 0.2, "end": 0.7, "from": 0.2},
                    {"cmd": "transform", "rate": 0.75, "key": 3},
                    {"cmd": "clear_loop"},
                    {"cmd": "loop", "start": 0.2, "end": 0.7, "from": 0.2},
                ])
            commands.append({"cmd": "quit"})
            frames, _ = self.run_helper([
                {**command, "id": i} for i, command in enumerate(commands, 1)
            ])

        replies = {frame["id"]: frame for frame in frames if frame["type"] == "reply"}
        for i, command in enumerate(commands[:-1], 1):
            with self.subTest(id=i, command=command["cmd"]):
                frame = replies[i]
                self.assertTrue(frame["ok"], frame)
                step = (i - 1) % 6
                self.assertEqual(frame["load_id"], i - step)
                self.assertEqual(frame["state"], "paused" if step == 0 else "playing")
                self.assertEqual(frame["loop"], step in (2, 3, 5))
                self.assertEqual(frame["rate"], 1 if step < 3 else 0.75)
                self.assertEqual(frame["pitch"], 0 if step < 3 else 300)

    def test_resume_clock_stays_at_or_after_paused_seek_target(self):
        target = 1.123
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "seek fixture.wav"
            with wave.open(str(wav), "wb") as output:
                output.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
                output.writeframes(b"\0\0" * 44100 * 4)
            frames, _ = self.run_helper([
                {"id": 1, "cmd": "load", "path": str(wav)},
                {"id": 2, "cmd": "play"},
                {"id": 3, "cmd": "pause"},
                {"id": 4, "cmd": "seek", "seconds": target},
                {"id": 5, "cmd": "play"},
                {"id": 6, "cmd": "pause"},
                {"id": 7, "cmd": "loop", "start": 1, "end": 3, "from": target},
                {"id": 8, "cmd": "play"},
                {"id": 9, "cmd": "quit"},
            ])
        replies = {frame["id"]: frame for frame in frames if frame["type"] == "reply"}
        self.assertTrue(all(frame["ok"] for frame in replies.values()), replies)
        for position_id, play_id, looping in ((4, 5, False), (7, 8, True)):
            with self.subTest(loop=looping):
                self.assertEqual(replies[position_id]["state"], "paused")
                self.assertEqual(replies[position_id]["current"], target)
                self.assertEqual(replies[play_id]["state"], "playing")
                self.assertEqual(replies[play_id]["loop"], looping)
                self.assertGreaterEqual(replies[play_id]["current"], target)

    def test_v1_frame_order_and_load_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "private fixture.wav"
            missing = Path(tmp) / "private missing.wav"
            with wave.open(str(wav), "wb") as output:
                output.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
                output.writeframes(b"\0\0" * 44100)
            frames, stdout = self.run_helper([
                {"id": 1, "cmd": "status"},
                {"id": 2, "cmd": "load", "path": str(wav)},
                {"id": 3, "cmd": "seek", "seconds": 1},
                {"id": 4, "cmd": "stop"},
                {"id": 5, "cmd": "load", "path": str(wav)},
                {"id": 6, "cmd": "load", "path": str(missing)},
                {"id": 7, "cmd": "status"},
                {"id": 8, "cmd": "load", "path": str(wav)},
                {"id": 9, "cmd": "load"},
                {"id": 10, "cmd": "play"},
                {"id": 11, "cmd": "quit"},
            ])
            for path in (wav, missing):
                self.assertNotIn(path.name, stdout)

        self.assertEqual([frame["seq"] for frame in frames], list(range(1, len(frames) + 1)))
        self.assertTrue(all(type(frame["v"]) is int and frame["v"] == 1 for frame in frames))
        self.assertTrue(all("path" not in frame for frame in frames))
        replies = {frame["id"]: frame for frame in frames if frame["type"] == "reply"}
        events = [frame for frame in frames if frame["type"] == "event"]
        self.assertEqual(len(frames), len(replies) + len(events))
        self.assertEqual(list(replies), list(range(1, 12)))
        self.assertEqual([reply["load_id"] for reply in replies.values()],
                         [None, 2, 2, 2, 5, None, None, 8, None, None, None])
        self.assertEqual([reply["ok"] for reply in replies.values()],
                         [True, True, True, True, True, False, True, True, False, False, True])
        self.assertEqual(replies[6]["error"], "load failed")
        self.assertEqual(replies[9]["error"], "missing path")
        self.assertEqual(replies[10]["error"], "not loaded")
        self.assertEqual(replies[7]["duration"], 0)
        self.assertEqual(replies[4]["state"], "paused")
        self.assertFalse(replies[4]["ended"])
        self.assertEqual([(event["event"], event["cause_id"]) for event in events],
                         [("state", cause) for cause in (2, 3, 4, 5, 8, 11)])
        for event in events:
            reply = replies[event["cause_id"]]
            self.assertEqual(reply["seq"], event["seq"] + 1)
            self.assertEqual(reply["load_id"], event["load_id"])
            self.assertEqual({key: event[key] for key in STATE_KEYS},
                             {key: reply[key] for key in STATE_KEYS})
            for key in STATE_NUMBERS:
                self.assertIn(type(event[key]), (int, float), key)
            for key in STATE_FLAGS:
                self.assertIs(type(event[key]), bool, key)


if __name__ == "__main__":
    unittest.main()
