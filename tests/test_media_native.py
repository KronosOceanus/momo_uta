"""macOS-only behavioral checks for the built momo-media helper."""
import math
import os
import platform
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from momo_player.core import media, tools, vocals, waveform


_HELPER_TEMP = None
_TEST_HELPER = os.environ.get("MOMO_MEDIA_TEST_HELPER")
if _TEST_HELPER:
    _helper_path = Path(_TEST_HELPER).resolve(strict=True)
    if not _helper_path.is_file() or not os.access(_helper_path, os.X_OK):
        raise RuntimeError("MOMO_MEDIA_TEST_HELPER must name an executable helper")
    _lipo = subprocess.run(["/usr/bin/lipo", "-archs", str(_helper_path)],
                           capture_output=True, text=True)
    if _lipo.returncode and platform.machine() == "x86_64":
        # Apple Silicon's Command Line Tools may ship an arm64-only lipo;
        # use it natively when this Python process is running under Rosetta.
        _lipo = subprocess.run(["/usr/bin/arch", "-arm64", "/usr/bin/lipo",
                                "-archs", str(_helper_path)],
                               capture_output=True, text=True)
    if _lipo.returncode:
        raise RuntimeError(f"cannot inspect test helper architecture: {_lipo.stderr.strip()}")
    _archs = _lipo.stdout.split()
    if platform.machine() not in _archs:
        raise RuntimeError(f"test helper arch {_archs} does not match {platform.machine()}")
    HELPER = str(_helper_path)
elif sys.platform == "darwin" and shutil.which("swiftc"):
    _REPO_ROOT = Path(__file__).resolve().parents[1]
    _HELPER_TEMP = tempfile.TemporaryDirectory(prefix="momo-media-tests-")
    _HELPER_ROOT = Path(_HELPER_TEMP.name)
    _build_env = dict(os.environ, MOMO_NATIVE_DIST_ROOT=str(_HELPER_ROOT),
                      MOMO_SWIFT_ARCH=platform.machine())
    subprocess.run([str(_REPO_ROOT / "native" / "momo-media" / "build.sh")],
                   cwd=_REPO_ROOT, env=_build_env, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    HELPER = str(_HELPER_ROOT / "momo-media")
else:
    HELPER = None
FFMPEG = tools.find_tool("ffmpeg", "MOMO_FFMPEG")


def make_stereo_wav(path: Path, seconds: float = 2.0) -> None:
    rate = 48_000
    frames = int(rate * seconds)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        payload = bytearray()
        for i in range(frames):
            left = int(18_000 * math.sin(2 * math.pi * 440 * i / rate))
            right = int(9_000 * math.sin(2 * math.pi * 660 * i / rate))
            payload.extend(struct.pack("<hh", left, right))
        out.writeframes(payload)


@unittest.skipUnless(HELPER, "macOS with Swift is required to build the native helper")
class TestNativeMediaIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._helper_env = patch.dict(os.environ, {"MOMO_MEDIA": HELPER})
        cls._helper_env.start()
        cls.addClassCleanup(cls._helper_env.stop)

    def test_stereo_downmix_waveform_peaks_match_ffmpeg_baseline(self):
        if not FFMPEG:
            self.skipTest("FFmpeg baseline is unavailable")
        with tempfile.TemporaryDirectory(prefix="momo-media-baseline-") as tmp:
            root = Path(tmp)
            source = root / "中文 synthetic.wav"
            make_stereo_wav(source)
            native = root / "native.raw"
            reference = root / "ffmpeg.raw"
            proc = media.start_pcm(source, 16_000)
            stdout, stderr = proc.communicate(timeout=20)
            self.assertEqual(proc.returncode, 0, stderr.decode("utf-8", "replace"))
            native.write_bytes(stdout)
            subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-xerror", "-i", str(source),
                            "-ac", "1", "-ar", "16000", "-f", "s16le", str(reference)],
                           check=True, timeout=20)

            n_samples = len(native.read_bytes()) // 2
            ref_samples = len(reference.read_bytes()) // 2
            self.assertLessEqual(abs(n_samples - ref_samples) / 16_000, 0.01)
            step_samples = 320  # 20 ms, same as the current waveform cache.

            def peaks(data: bytes) -> list[tuple[float, float]]:
                values = struct.unpack("<%dh" % (len(data) // 2), data)
                return [(min(frame) / 32768, max(frame) / 32768)
                        for start in range(0, len(values), step_samples)
                        if (frame := values[start:start + step_samples])]

            native_peaks = peaks(native.read_bytes())
            reference_peaks = peaks(reference.read_bytes())
            self.assertEqual(len(native_peaks), len(reference_peaks))
            deltas = [max(abs(a[0] - b[0]), abs(a[1] - b[1]))
                      for a, b in zip(native_peaks, reference_peaks)]
            # AVFoundation and FFmpeg resamplers differ in sample phase, but fixed
            # channel averaging keeps cached 20-ms extrema effectively equivalent.
            self.assertLessEqual(max(deltas), 0.02)

    def test_common_audio_format_matrix_probe_and_pcm(self):
        if not FFMPEG:
            self.skipTest("FFmpeg is required to generate codec fixtures and baselines")
        formats = (
            ("mp3", ["-c:a", "libmp3lame", "-b:a", "192k"]),
            ("m4a", ["-c:a", "aac", "-b:a", "192k"]),
            ("aiff", ["-c:a", "pcm_s16be"]),
            ("flac", ["-c:a", "flac"]),
            ("ogg", ["-c:a", "libvorbis", "-q:a", "4"]),
            ("opus", ["-c:a", "libopus", "-b:a", "96k"]),
        )
        with tempfile.TemporaryDirectory(prefix="momo-media-matrix-") as tmp:
            root = Path(tmp)
            for extension, codec in formats:
                with self.subTest(format=extension):
                    source = root / f"fixture.{extension}"
                    subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                                    "sine=frequency=440:sample_rate=48000:duration=2.0",
                                    "-y", *codec, str(source)], check=True, timeout=30)
                    info = media.probe(source, timeout=15)
                    self.assertEqual(info["channels"], 1)
                    proc = media.start_pcm(source, 16_000)
                    output, stderr = proc.communicate(timeout=30)
                    self.assertEqual(proc.returncode, 0, stderr.decode("utf-8", "replace"))
                    reference = root / f"{extension}.raw"
                    subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-i", str(source),
                                    "-map", "0:a:0", "-ac", "1", "-ar", "16000",
                                    "-f", "s16le", "-y", str(reference)], check=True, timeout=30)
                    native_frames = len(output) // 2
                    ffmpeg_frames = reference.stat().st_size // 2
                    self.assertGreater(native_frames, 0)
                    # Priming/padding metadata differs by decoder for lossy/lossless formats.
                    self.assertLessEqual(abs(native_frames - ffmpeg_frames) / 16_000, 0.06)

    def test_six_channel_audio_probe_and_pcm(self):
        if not FFMPEG:
            self.skipTest("FFmpeg is required to generate a 5.1 fixture")
        with tempfile.TemporaryDirectory(prefix="momo-media-5point1-") as tmp:
            source = Path(tmp) / "surround.wav"
            subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "anullsrc=r=48000:cl=5.1:d=1.0", "-y", str(source)],
                           check=True, timeout=30)
            info = media.probe(source, timeout=15)
            self.assertEqual(info["channels"], 6)
            proc = media.start_pcm(source, 16_000)
            output, stderr = proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, 0, stderr.decode("utf-8", "replace"))
            self.assertGreater(len(output), 0)
            self.assertEqual(len(output) % 2, 0)

    def test_96khz_and_multitrack_inputs(self):
        if not FFMPEG:
            self.skipTest("FFmpeg is required to generate sample-rate/track fixtures")
        with tempfile.TemporaryDirectory(prefix="momo-media-tracks-") as tmp:
            root = Path(tmp)
            high_rate = root / "96k.wav"
            subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:sample_rate=96000:duration=1.0",
                            "-y", str(high_rate)], check=True, timeout=30)
            info = media.probe(high_rate, timeout=15)
            self.assertEqual(info["sampleRate"], 96_000)
            multi = root / "two-tracks.m4a"
            subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:sample_rate=48000:duration=1.0",
                            "-f", "lavfi", "-i",
                            "sine=frequency=880:sample_rate=48000:duration=1.0",
                            "-map", "0:a", "-map", "1:a", "-c:a", "aac", "-y", str(multi)],
                           check=True, timeout=30)
            track_info = media.probe(multi, timeout=15)
            self.assertEqual(track_info["channels"], 1)
            proc = media.start_pcm(multi, 16_000)
            output, stderr = proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, 0, stderr.decode("utf-8", "replace"))
            self.assertGreater(len(output), 0)

    def test_51_downmix_peaks_match_ffmpeg_baseline(self):
        if not FFMPEG:
            self.skipTest("FFmpeg is required to create a 5.1 fixture and reference")
        expression = (
            "0.5*sin(2*PI*440*t)|0.3*sin(2*PI*440*t)|"
            "0.4*sin(2*PI*440*t)|0|0.2*sin(2*PI*440*t)|"
            "0.1*sin(2*PI*440*t):s=48000:c=5.1:d=2"
        )
        with tempfile.TemporaryDirectory(prefix="momo-media-5point1-mix-") as tmp:
            root = Path(tmp)
            source = root / "surround.wav"
            subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "aevalsrc=" + expression, "-c:a", "pcm_s16le", "-y", str(source)],
                           check=True, timeout=30)
            native = media.start_pcm(source, 16_000)
            native_bytes, stderr = native.communicate(timeout=30)
            self.assertEqual(native.returncode, 0, stderr.decode("utf-8", "replace"))
            reference = root / "reference.raw"
            subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-i", str(source),
                            "-ac", "1", "-ar", "16000", "-f", "s16le", "-y", str(reference)],
                           check=True, timeout=30)

            def peaks(data):
                samples = struct.unpack("<%dh" % (len(data) // 2), data)
                return [(min(frame) / 32768, max(frame) / 32768)
                        for start in range(0, len(samples), 320)
                        if (frame := samples[start:start + 320])]

            actual, expected = peaks(native_bytes), peaks(reference.read_bytes())
            self.assertEqual(len(actual), len(expected))
            self.assertLessEqual(max(max(abs(a[0] - b[0]), abs(a[1] - b[1]))
                                     for a, b in zip(actual, expected)), 0.02)

            native_stereo = root / "native-stereo.wav"
            reference_stereo = root / "reference-stereo.wav"
            media.to_wav(source, native_stereo, rate=48_000, channels=2)
            subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-i", str(source),
                            "-ac", "2", "-ar", "48000", "-y", str(reference_stereo)],
                           check=True, timeout=30)
            with (wave.open(str(native_stereo), "rb") as actual_wav,
                  wave.open(str(reference_stereo), "rb") as expected_wav):
                self.assertEqual((actual_wav.getframerate(), actual_wav.getnchannels()),
                                 (48_000, 2))
                actual_frame_count = actual_wav.getnframes()
                expected_frame_count = expected_wav.getnframes()
                actual_samples = struct.unpack("<%dh" % (actual_frame_count * 2),
                                                actual_wav.readframes(actual_frame_count))
                expected_samples = struct.unpack("<%dh" % (expected_frame_count * 2),
                                                  expected_wav.readframes(expected_frame_count))
            actual_stereo_peaks = [(min(actual_samples[i:i + 640]), max(actual_samples[i:i + 640]))
                                   for i in range(0, len(actual_samples), 640)]
            expected_stereo_peaks = [(min(expected_samples[i:i + 640]), max(expected_samples[i:i + 640]))
                                     for i in range(0, len(expected_samples), 640)]
            self.assertEqual(len(actual_stereo_peaks), len(expected_stereo_peaks))
            stereo_delta = max(max(abs(a[0] - b[0]), abs(a[1] - b[1])) / 32768
                                 for a, b in zip(actual_stereo_peaks, expected_stereo_peaks))
            self.assertLessEqual(stereo_delta, 0.02)

    def test_wav_is_atomic_valid_and_never_replaces_existing_target(self):
        with tempfile.TemporaryDirectory(prefix="momo-media-wav-") as tmp:
            root = Path(tmp)
            source = root / "mono.wav"
            make_stereo_wav(source, seconds=0.5)
            output = root / "out.wav"
            media.to_wav(source, output, rate=44_100, channels=2, timeout=20)
            with wave.open(str(output), "rb") as decoded:
                self.assertEqual((decoded.getframerate(), decoded.getnchannels(), decoded.getsampwidth()),
                                 (44_100, 2, 2))
                self.assertLess(abs(decoded.getnframes() / decoded.getframerate() - 0.5), 0.01)

            output.write_bytes(b"keep me")
            with self.assertRaises(media.MediaError) as caught:
                media.to_wav(source, output, rate=44_100, channels=2, timeout=20)
            self.assertEqual(caught.exception.code, "output_failed")
            self.assertEqual(output.read_bytes(), b"keep me")

    def test_corrupt_data_is_decode_failed_not_unsupported(self):
        with tempfile.TemporaryDirectory(prefix="momo-media-corrupt-") as tmp:
            source = Path(tmp) / "bad.bin"
            source.write_bytes(b"not a media file\x00\x01\x02")
            proc = media.start_pcm(source, 16_000)
            stdout, stderr = proc.communicate(timeout=10)
            self.assertEqual(stdout, b"")
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(media.decode_error(stderr).code, "decode_failed")

    def test_closed_consumer_returns_consumer_closed(self):
        with tempfile.TemporaryDirectory(prefix="momo-media-epipe-") as tmp:
            source = Path(tmp) / "input.wav"
            make_stereo_wav(source, seconds=0.5)
            proc = media.start_pcm(source, 16_000)
            assert proc.stdout is not None and proc.stderr is not None
            proc.stdout.close()
            self.assertNotEqual(proc.wait(timeout=10), 0)
            error = media.decode_error(proc.stderr.read())
            proc.stderr.close()
            self.assertEqual(error.code, "consumer_closed")

    def test_sigterm_cancels_while_stdout_pipe_is_backpressured(self):
        with tempfile.TemporaryDirectory(prefix="momo-media-sigterm-") as tmp:
            source = Path(tmp) / "long.wav"
            make_stereo_wav(source, seconds=8.0)
            proc = media.start_pcm(source, 16_000)
            time.sleep(0.1)  # do not read: the helper should reach pipe back-pressure
            proc.send_signal(signal.SIGTERM)
            stdout, stderr = proc.communicate(timeout=10)
            self.assertLess(len(stdout), 8 * 16_000 * 2)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(media.decode_error(stderr).code, "cancelled")

    def test_default_waveform_does_not_resolve_or_spawn_ffmpeg(self):
        with tempfile.TemporaryDirectory(prefix="momo-media-waveform-") as tmp:
            root = Path(tmp)
            source = root / "input.wav"
            make_stereo_wav(source, seconds=0.5)
            env = {"MOMO_MEDIA": str(HELPER), "PATH": ""}
            with patch.dict(os.environ, env, clear=True), patch.object(waveform, "WAVE_DIR", root / "cache"), \
                 patch.object(tools, "find_tool", side_effect=AssertionError("FFmpeg lookup forbidden")):
                out = waveform.peaks(source, force=True)
            self.assertNotIn("error", out)
            self.assertEqual(out["step"], waveform.STEP)
            self.assertGreater(len(out["peaks"]), 0)

    def test_native_vocals_input_and_output_are_standard_wavs(self):
        with tempfile.TemporaryDirectory(prefix="momo-media-vocals-") as tmp:
            root = Path(tmp)
            source = root / "source.wav"
            make_stereo_wav(source, seconds=2.0)

            def fake_demucs(command, **kwargs):
                demucs_input = Path(command[-1])
                self.assertEqual(Path(kwargs["env"]["TMPDIR"]), demucs_input.parent)
                self.assertTrue(Path(kwargs["env"]["TMPDIR"]).is_dir())
                self.assertEqual(demucs_input.name, "input.wav")
                with wave.open(str(demucs_input), "rb") as decoded:
                    self.assertEqual((decoded.getframerate(), decoded.getnchannels(),
                                      decoded.getsampwidth()), (44_100, 2, 2))
                output_dir = Path(command[command.index("-o") + 1]) / "demucs" / "fixture"
                output_dir.mkdir(parents=True)
                vocals_path = output_dir / "vocals.wav"
                with wave.open(str(vocals_path), "wb") as out:
                    out.setnchannels(2)
                    out.setsampwidth(2)
                    out.setframerate(44_100)
                    frames = bytearray()
                    for i in range(44_100 * 2):
                        value = (0 if i < 44_100 else
                                 int(20_000 * math.sin(2 * math.pi * 220 * i / 44_100)))
                        frames.extend(struct.pack("<hh", value, value))
                    out.writeframes(frames)
                # Schema 2 requires the Demucs two-stem result, not just the
                # vocal stem; use the standard 44.1 kHz stereo input as the
                # synthetic accompaniment fixture.
                shutil.copyfile(demucs_input, output_dir / "no_vocals.wav")
                return subprocess.CompletedProcess(command, 0, "", "")

            env = {"MOMO_MEDIA": str(HELPER), "PATH": ""}
            with patch.dict(os.environ, env, clear=True), \
                 patch.object(vocals, "VOCALS", root / "vocals"), \
                 patch.object(vocals, "TMP_ROOT", root / "tmp"), \
                 patch.object(vocals, "installed", return_value=True), \
                 patch.object(vocals, "_demucs_cmd", return_value=["demucs"]), \
                 patch.object(vocals, "_run_process", side_effect=fake_demucs), \
                 patch.object(tools, "find_tool", side_effect=AssertionError("FFmpeg lookup forbidden")):
                result = vocals._separate("native-vocals", str(source))

            output = root / "vocals" / "native-vocals" / result["files"]["vocals"]
            self.assertTrue(result["has_vocals"])
            with wave.open(str(output), "rb") as decoded:
                self.assertEqual((decoded.getframerate(), decoded.getnchannels(),
                                  decoded.getsampwidth()), (16_000, 1, 2))

    @unittest.skipUnless(os.environ.get("MOMO_TEST_REAL_DEMUCS") == "1",
                         "set MOMO_TEST_REAL_DEMUCS=1 to run real-model integration")
    def test_real_demucs_standard_wav_succeeds_without_ffmpeg(self):
        # This is deliberately an opt-in model test: it requires the cached
        # htdemucs checkpoint and takes materially longer than unit coverage.
        # Empty PATH proves neither packaged nor system ffmpeg/ffprobe is
        # available to Demucs; the Python executable and native helper are
        # passed as absolute paths by the application.
        with tempfile.TemporaryDirectory(prefix="momo-native-demucs-") as tmp:
            root = Path(tmp)
            source = root / "synthetic-input.wav"
            make_stereo_wav(source, seconds=8.0)
            env = dict(os.environ)
            env.update({
                "MOMO_MEDIA": HELPER,
                "PATH": "",
            })
            env.pop("MOMO_FFMPEG", None)
            env.pop("MOMO_MEDIA_BACKEND", None)
            with patch.dict(os.environ, env, clear=True), \
                 patch.object(vocals, "VOCALS", root / "vocals"), \
                 patch.object(vocals, "TMP_ROOT", root / "tmp"):
                result = vocals._separate("real-demucs-no-ffmpeg", str(source))

            self.assertIn("has_vocals", result)
            self.assertIn("ratio", result)
            self.assertGreater(result["duration"], 0)
            self.assertTrue((root / "vocals" / "real-demucs-no-ffmpeg" / "meta.json").is_file())

    def test_no_audio_track_is_reported_separately(self):
        if not FFMPEG:
            self.skipTest("FFmpeg is required to create a video-only fixture")
        with tempfile.TemporaryDirectory(prefix="momo-media-no-audio-") as tmp:
            source = Path(tmp) / "video.mp4"
            subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "color=c=black:s=32x32:d=0.2", "-an", "-c:v", "mpeg4", str(source)],
                           check=True, timeout=20)
            proc = media.start_pcm(source, 16_000)
            stdout, stderr = proc.communicate(timeout=10)
            self.assertEqual(stdout, b"")
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(media.decode_error(stderr).code, "no_audio_track")


if __name__ == "__main__":
    unittest.main()
