import tempfile
import unittest
from pathlib import Path

from scripts.strip_torchaudio_ffmpeg import strip_torchaudio_ffmpeg


class StripTorchaudioFFmpegTests(unittest.TestCase):
    def test_removes_only_torchaudio_ffmpeg_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "桃歌.app"
            contents = app / "Contents"
            (contents / "Resources" / "torchaudio" / "utils").mkdir(parents=True)
            (contents / "Frameworks" / "torchaudio" / "lib").mkdir(parents=True)
            (contents / "Frameworks").mkdir(exist_ok=True)
            (contents / "Info.plist").write_text("plist", encoding="utf-8")
            targets = [
                contents / "Frameworks" / "torchaudio" / "lib" / "_torchaudio_ffmpeg.so",
                contents / "Frameworks" / "libtorchaudio_ffmpeg.so",
                contents / "Resources" / "torchaudio" / "utils" / "ffmpeg_utils.py",
            ]
            for path in targets:
                path.write_bytes(b"unused")
            retained = contents / "Frameworks" / "torchaudio" / "lib" / "libtorchaudio.so"
            retained.write_bytes(b"needed")

            removed = strip_torchaudio_ffmpeg(app)

            self.assertEqual({path.resolve() for path in removed},
                             {path.resolve() for path in targets[:2]})
            self.assertTrue(targets[2].is_file())
            self.assertTrue(retained.is_file())

    def test_refuses_non_app_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "not a built macOS app"):
                strip_torchaudio_ffmpeg(Path(tmp) / "not-app")


if __name__ == "__main__":
    unittest.main()
