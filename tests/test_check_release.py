import unittest
from unittest.mock import patch

from scripts.check_release import check_no_ffmpeg_paths, ffmpeg_artifact, matrix


class ReleaseFFmpegChecks(unittest.TestCase):
    def test_detects_ffmpeg_executables_and_libraries(self):
        for path in (
            "桃歌.app/Contents/Frameworks/bin/ffmpeg",
            "桃歌.app/Contents/Frameworks/libavcodec.60.dylib",
            "桃歌.app/Contents/Frameworks/libswresample.4.dylib",
            "桃歌.app/Contents/Frameworks/ffprobe",
            "桃歌.app/Contents/Frameworks/libavdevice.58.dylib",
            "桃歌.app/Contents/Frameworks/torchaudio/lib/libtorchaudio_ffmpeg.so",
            "桃歌.app/Contents/Frameworks/_torchaudio_ffmpeg.so",
        ):
            with self.subTest(path=path):
                self.assertTrue(ffmpeg_artifact(path))

    def test_allows_torchaudio_python_ffmpeg_compatibility_module(self):
        self.assertFalse(ffmpeg_artifact(
            "桃歌.app/Contents/Resources/torchaudio/utils/ffmpeg_utils.py"))

    def test_does_not_match_unrelated_paths(self):
        for path in (
            "桃歌.app/Contents/MacOS/momo-uta-full",
            "桃歌.app/Contents/Frameworks/libswiftCore.dylib",
            "桃歌.app/Contents/Helpers/momo-audio",
        ):
            with self.subTest(path=path):
                self.assertFalse(ffmpeg_artifact(path))

    def test_absence_check_accepts_clean_package_and_rejects_ffmpeg(self):
        self.assertTrue(check_no_ffmpeg_paths(["桃歌.app/Contents/Helpers/momo-media"], "test"))
        self.assertFalse(check_no_ffmpeg_paths(["桃歌.app/Contents/Frameworks/bin/ffmpeg"], "test"))

    def test_release_matrix_contains_full_only(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(matrix(), [("arm64", ["full"]), ("x86_64", ["full"])])
        with patch.dict("os.environ", {"MOMO_RELEASE_MATRIX": "arm64:thin"}, clear=True):
            with self.assertRaisesRegex(SystemExit, "unsupported variant: thin"):
                matrix()


if __name__ == "__main__":
    unittest.main()
