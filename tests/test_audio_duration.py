"""时长读取：tinytag 主路径 + WAV 兜底。"""
import tempfile
import unittest
import wave
from pathlib import Path

from momo_player.core.fingerprint import _duration
from momo_player.core.lyrics.audio import audio_duration


def write_wav(path: Path, seconds: float = 0.5, rate: int = 8000) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\0\0" * int(rate * seconds))


class AudioDurationTests(unittest.TestCase):
    def test_reads_wav_duration_with_tinytag(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "tone.wav"
            write_wav(wav)
            self.assertAlmostEqual(audio_duration(wav), 0.5, places=2)
            self.assertAlmostEqual(_duration(wav), 0.5, places=2)

    def test_unreadable_file_degrades_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.wav"
            bad.write_bytes(b"not-a-wave")
            self.assertEqual(audio_duration(bad), 0.0)
            self.assertIsNone(_duration(bad))
            self.assertEqual(audio_duration(Path(tmp) / "missing.wav"), 0.0)
            self.assertIsNone(_duration(Path(tmp) / "missing.wav"))


if __name__ == "__main__":
    unittest.main()
