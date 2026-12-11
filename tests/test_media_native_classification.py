"""Fixed-fixture checks for conservative native AVFoundation error classes.

Run on macOS with Swift installed:
    python tests/test_media_native_classification.py

To use an already-built architecture-matched helper, set MOMO_MEDIA_TEST_HELPER.
No FFmpeg is needed: the checked-in media fixtures are passed directly to the
native helper.
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[1]
_FIXTURES = _ROOT / "tests" / "fixtures" / "media-native-classification"
_HELPER_TEMP = None
_HELPER = os.environ.get("MOMO_MEDIA_TEST_HELPER")
if _HELPER:
    _helper_path = Path(_HELPER).resolve(strict=True)
    if not _helper_path.is_file() or not os.access(_helper_path, os.X_OK):
        raise RuntimeError("MOMO_MEDIA_TEST_HELPER must name an executable helper")
    _lipo = subprocess.run(["/usr/bin/lipo", "-archs", str(_helper_path)],
                           capture_output=True, text=True)
    if _lipo.returncode and platform.machine() == "x86_64":
        # Apple Silicon's Command Line Tools may ship an arm64-only lipo.
        _lipo = subprocess.run(["/usr/bin/arch", "-arm64", "/usr/bin/lipo",
                                "-archs", str(_helper_path)],
                               capture_output=True, text=True)
    if _lipo.returncode:
        raise RuntimeError(f"cannot inspect helper architecture: {_lipo.stderr.strip()}")
    _archs = _lipo.stdout.split()
    if platform.machine() not in _archs:
        raise RuntimeError(f"test helper arch {_archs} does not match {platform.machine()}")
    _HELPER = str(_helper_path)
elif sys.platform == "darwin" and shutil.which("swiftc"):
    _HELPER_TEMP = tempfile.TemporaryDirectory(prefix="momo-media-classification-")
    _HELPER_ROOT = Path(_HELPER_TEMP.name)
    _build_env = dict(os.environ, MOMO_NATIVE_DIST_ROOT=str(_HELPER_ROOT),
                      MOMO_SWIFT_ARCH=platform.machine())
    subprocess.run([str(_ROOT / "native" / "momo-media" / "build.sh")],
                   cwd=_ROOT, env=_build_env, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    _HELPER = str(_HELPER_ROOT / "momo-media")


@unittest.skipUnless(_HELPER, "macOS with Swift or MOMO_MEDIA_TEST_HELPER is required")
class TestNativeMediaClassificationFixtures(unittest.TestCase):
    def assert_media_error(self, filename, expected_code):
        source = _FIXTURES / filename
        self.assertTrue(source.is_file(), source)
        proc = subprocess.run(
            [_HELPER, "pcm", "--input", str(source), "--rate", "16000",
             "--channels", "1", "--format", "s16le"],
            capture_output=True, timeout=15,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"")
        payload = json.loads(proc.stderr.decode("utf-8"))
        self.assertEqual(payload["error"], expected_code, payload)
        if expected_code == "no_audio_track":
            self.assertIsNone(payload.get("diagnostic"), payload)
        else:
            self.assertIsInstance(payload.get("diagnostic"), str)
            self.assertTrue(payload["diagnostic"], payload)

    def test_fixed_video_only_fixture_is_no_audio(self):
        self.assert_media_error("no-audio.mp4", "no_audio_track")

    def test_unknown_audio_sample_entry_is_decode_failed(self):
        self.assert_media_error("unknown-codec-tag.m4a", "decode_failed")

    def test_malformed_bytes_are_decode_failed(self):
        self.assert_media_error("malformed.bin", "decode_failed")

    def test_truncated_midstream_container_is_decode_failed(self):
        self.assert_media_error("midstream-truncated.m4a", "decode_failed")

    def test_nonfallback_native_errors_stay_nonfallback_in_auto_callers(self):
        from unittest.mock import patch
        from momo_player.core import media, vocals, waveform

        with tempfile.TemporaryDirectory(prefix="momo-media-no-fallback-") as tmp, \
             patch.dict(os.environ, {"MOMO_MEDIA": _HELPER, "MOMO_MEDIA_BACKEND": "auto"}), \
             patch.object(waveform.TOOLS, "external_ffmpeg",
                          side_effect=AssertionError("non-fallback error looked up FFmpeg")):
            root = Path(tmp)
            for filename, expected in (("no-audio.mp4", "no_audio_track"),
                                       ("malformed.bin", "decode_failed"),
                                       ("unknown-codec-tag.m4a", "decode_failed"),
                                       ("midstream-truncated.m4a", "decode_failed")):
                with self.subTest(filename=filename):
                    request = waveform.prepare(_FIXTURES / filename)
                    with self.assertRaises(waveform.WaveformError) as caught:
                        waveform._decode(request, lambda: 10.0)
                    self.assertEqual(caught.exception.code, expected)

            with patch.object(vocals, "TMP_ROOT", root / "vocals-tmp"), \
                 patch.object(vocals, "VOCALS", root / "vocals"), \
                 patch.object(vocals, "installed", return_value=True):
                with self.assertRaises(media.MediaError) as caught:
                    vocals._separate("no-audio-fixture", str(_FIXTURES / "no-audio.mp4"))
                self.assertEqual(caught.exception.code, "no_audio_track")
                self.assertEqual(list((root / "vocals-tmp").iterdir()), [])
                self.assertEqual(list((root / "vocals" / "no-audio-fixture").iterdir()), [])


    def test_bad_inputs_do_not_prevent_next_native_waveform_from_publishing(self):
        import time
        import wave
        from unittest.mock import patch
        from momo_player.core import waveform

        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"MOMO_MEDIA": _HELPER, "MOMO_MEDIA_BACKEND": "auto"}), \
             patch.object(waveform.TOOLS, "external_ffmpeg",
                          side_effect=AssertionError("unexpected fallback")), \
             patch.object(waveform, "WAVE_DIR", Path(tmp) / "cache"):
            good = Path(tmp) / "good.wav"
            with wave.open(str(good), "wb") as out:
                out.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
                out.writeframes(b"\0\0" * 8000)

            def generate(request):
                return waveform.generate(request, deadline=time.monotonic() + 10,
                                         cancel_requested=lambda: False, on_stage=lambda _: None)

            for name, code in (("no-audio.mp4", "no_audio_track"),
                               ("malformed.bin", "decode_failed"),
                               ("midstream-truncated.m4a", "decode_failed")):
                with self.subTest(filename=name):
                    bad = waveform.prepare(_FIXTURES / name)
                    with self.assertRaises(waveform.WaveformError) as caught:
                        generate(bad)
                    self.assertEqual(caught.exception.code, code)
                    self.assertIsNone(waveform.cached(bad))
                    # Each copy has a fresh cache key, so recovery really decodes again.
                    fresh = Path(tmp) / f"after-{name}.wav"
                    shutil.copyfile(good, fresh)
                    request = waveform.prepare(fresh)
                    self.assertEqual(generate(request)["duration"], 1.0)
                    self.assertIsNotNone(waveform.cached(request))


if __name__ == "__main__":
    unittest.main()
