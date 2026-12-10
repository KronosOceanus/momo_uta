"""Python facade tests for helper lookup, argv construction and error mapping."""
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from momo_player.core import media, tools


class TestMediaFacade(unittest.TestCase):
    def test_media_path_uses_explicit_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = Path(tmp) / "momo-media"
            helper.write_text("#!/bin/sh\n", encoding="utf-8")
            helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
            with patch.dict(os.environ, {"MOMO_MEDIA": str(helper)}), \
                 patch.object(tools.sys, "frozen", False, create=True):
                self.assertEqual(media.media_path(), str(helper.resolve()))

    def test_bundle_helper_available_when_ffmpeg_path_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            contents = Path(tmp) / "桃歌.app" / "Contents"
            root = contents / "Frameworks"
            helper = contents / "Helpers" / "momo-media"
            helper.parent.mkdir(parents=True)
            helper.write_text("#!/bin/sh\n", encoding="utf-8")
            helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
            env = {"MOMO_MEDIA_TEST_SKIP_BUNDLE_PATH": "1"}
            with patch.dict(os.environ, env, clear=True), \
                 patch.object(tools, "BUNDLE", root), \
                 patch.object(tools.sys, "executable", str(contents / "MacOS" / "momo-uta")), \
                 patch.object(tools.sys, "frozen", True, create=True):
                self.assertEqual(media.media_path(), str(helper.resolve()))

    def test_backend_selection_keeps_legacy_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(tools.selected_media_backend(), "ffmpeg")
        with patch.dict(os.environ, {"MOMO_MEDIA_BACKEND": "native"}):
            self.assertEqual(tools.selected_media_backend(), "native")
        with patch.dict(os.environ, {"MOMO_MEDIA_BACKEND": "auto"}):
            with self.assertRaises(ValueError):
                tools.selected_media_backend()

    def test_stderr_json_maps_stable_error_and_sanitized_diagnostic(self):
        error = media.decode_error(
            b'{"error":"unsupported_format","message":"Unsupported","diagnostic":"AVFoundationErrorDomain:-11833"}\n'
        )
        self.assertEqual(error.code, "unsupported_format")
        self.assertEqual(error.diagnostic, "AVFoundationErrorDomain:-11833")
        malformed = media.decode_error(b"not json")
        self.assertEqual(malformed.code, "decode_failed")
        unknown = media.decode_error(b'{"error":"/private/path","message":"oops"}')
        self.assertEqual(unknown.code, "decode_failed")

    def test_start_pcm_uses_array_args_and_pipe_protocol(self):
        proc = MagicMock()
        with patch.object(media, "media_path", return_value="/tmp/helper path/momo-media"), \
             patch.object(media.subprocess, "Popen", return_value=proc) as popen:
            self.assertIs(media.start_pcm("/tmp/input file.wav", 44_100), proc)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], ["/tmp/helper path/momo-media", "pcm", "--input",
                                   "/tmp/input file.wav", "--rate", "44100", "--channels", "1",
                                   "--format", "s16le"])
        self.assertEqual(kwargs["stdout"], media.subprocess.PIPE)
        self.assertEqual(kwargs["stderr"], media.subprocess.PIPE)
        self.assertTrue(kwargs["start_new_session"])

    def test_probe_and_demucs_space_estimate(self):
        self.assertEqual(media.estimate_demucs_space(2.0, reserve_bytes=0),
                         2 * 44_100 * 2 * 2 * 3 + 2 * 44_100 * 2 * 4 + 2 * 16_000 * 2)
        with self.assertRaises(media.MediaError):
            media.estimate_demucs_space(float("inf"))
        from contextlib import ExitStack
        with ExitStack() as stack:
            stack.enter_context(patch.object(media, "media_path", return_value="/tmp/momo-media"))
            popen = stack.enter_context(patch.object(media.subprocess, "Popen"))
            proc = MagicMock(returncode=0)
            proc.poll.return_value = 0
            def fake_popen(*_args, **kwargs):
                kwargs["stdout"].write(b'{"duration":2,"sampleRate":48000,"channels":2}\n')
                return proc
            popen.return_value = proc
            popen.side_effect = fake_popen
            info = media.probe("input.wav")
        self.assertEqual(info, {"duration": 2.0, "sampleRate": 48_000.0, "channels": 2})

    def test_probe_timeout_kills_helper_process_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            helper = root / "probe-wrapper"
            child_pid = root / "child.pid"
            helper.write_text(
                f"#!{sys.executable}\n"
                "import signal, subprocess, sys, time\n"
                f"child = subprocess.Popen([sys.executable, '-c', "
                f"'import os,signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                f"open({str(child_pid)!r}, 'w').write(str(os.getpid())); time.sleep(30)'])\n"
                "time.sleep(30)\n", encoding="utf-8")
            helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
            with patch.dict(os.environ, {"MOMO_MEDIA": str(helper)}):
                started = time.monotonic()
                with self.assertRaises(media.MediaError) as caught:
                    media.probe("ignored.wav", timeout=0.15)
                elapsed = time.monotonic() - started
            self.assertEqual(caught.exception.code, "timeout")
            self.assertLess(elapsed, 1.5)

    def test_nonfinite_timeouts_are_rejected(self):
        for timeout in (float("nan"), float("inf"), float("-inf"), True):
            with self.subTest(timeout=timeout):
                with self.assertRaises(media.MediaError) as probe_error:
                    media.probe("input.wav", timeout=timeout)
                self.assertEqual(probe_error.exception.code, "invalid_args")
                with self.assertRaises(media.MediaError) as wav_error:
                    media.to_wav("input.wav", "output.wav", timeout=timeout)
                self.assertEqual(wav_error.exception.code, "invalid_args")

    def test_to_wav_uses_array_args_and_maps_json_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "src.m4a", Path(tmp) / "out.wav"
            src.write_bytes(b"input")
            proc = MagicMock(returncode=1)
            proc.poll.return_value = 1
            proc.wait.return_value = 1
            with patch.object(media, "media_path", return_value="/tmp/momo-media"), \
                 patch.object(media.subprocess, "Popen", side_effect=lambda *a, **kw: (
                     kw["stderr"].write(b'{"error":"unsupported_format","message":"unsupported"}\n'),
                     proc)[1]) as popen:
                with self.assertRaises(media.MediaError) as caught:
                    media.to_wav(src, dst, rate=44_100, channels=2)
            self.assertEqual(caught.exception.code, "unsupported_format")
            self.assertEqual(popen.call_args.args[0], [
                "/tmp/momo-media", "wav", "--input", str(src), "--output", str(dst),
                "--rate", "44100", "--channels", "2", "--bits", "16",
            ])

    def test_to_wav_timeout_and_cancel_reap_process_group(self):
        proc = MagicMock(returncode=None)
        proc.poll.side_effect = [None, 0]
        with patch.object(media, "media_path", return_value="/tmp/momo-media"), \
             patch.object(media.subprocess, "Popen", return_value=proc), \
             patch.object(media, "_terminate") as terminate:
            with self.assertRaises(media.MediaError) as caught:
                media.to_wav("in.wav", "out.wav", cancel_requested=lambda: True)
        self.assertEqual(caught.exception.code, "cancelled")
        terminate.assert_called_once_with(proc)


if __name__ == "__main__":
    unittest.main()
