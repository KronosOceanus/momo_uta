import hashlib
import plistlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts.check_release import (
    check_no_ffmpeg_paths, ffmpeg_artifact, inspect_zip, matrix, verify_version_manifest,
)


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

    def test_release_matrix_rejects_empty_matrix_and_empty_variants(self):
        for raw, message in (("", "release matrix is empty"),
                             (" ; ; ", "release matrix is empty"),
                             ("arm64:", "empty variants for arch: arm64"),
                             ("arm64: ;x86_64:full", "empty variants for arch: arm64")):
            with self.subTest(raw=raw), patch.dict(
                    "os.environ", {"MOMO_RELEASE_MATRIX": raw}, clear=True):
                with self.assertRaisesRegex(SystemExit, message):
                    matrix()

    def test_version_manifest_matches_only_the_corresponding_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dmg = root / "桃歌-1.7.0-full-arm64.dmg"
            dmg.write_bytes(b"arm64-payload")
            digest = hashlib.sha256(b"arm64-payload").hexdigest()
            manifest = root / "VERSIONS.txt"
            manifest.write_text(
                "桃歌 — 打包版本\n"
                "version: 1.7.0\n\n"
                f"arm64/full  {dmg}  sha256={digest}\n"
                f"x86_64/full  {root / '桃歌-1.7.0-full-x86_64.dmg'}  sha256={'a' * 64}\n",
                encoding="utf-8",
            )
            self.assertTrue(verify_version_manifest(manifest, "arm64", "full", dmg))
            self.assertFalse(verify_version_manifest(manifest, "arm64", "full",
                                                     root / "桃歌-1.7.0-full-x86_64.dmg"))
            dmg.write_bytes(b"tampered-payload")
            self.assertFalse(verify_version_manifest(manifest, "arm64", "full", dmg))

    def test_zip_inspection_checks_plist_helpers_arch_and_demucs_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = root / "good.zip"
            prefix = "桃歌.app/"
            info = {"CFBundleShortVersionString": "1.7.0",
                    "CFBundleDisplayName": "桃歌", "CFBundleName": "桃歌"}
            with zipfile.ZipFile(good, "w") as zf:
                zf.writestr(prefix + "Contents/Info.plist", plistlib.dumps(info))
                zf.writestr(prefix + "Contents/MacOS/momo-uta-full", b"exe")
                zf.writestr(prefix + "Contents/Helpers/momo-audio", b"audio")
                zf.writestr(prefix + "Contents/Helpers/momo-media", b"media")
                zf.writestr(prefix + "Contents/Resources/demucs-4.1.0.dist-info/METADATA", b"Name: demucs")
                zf.writestr(prefix + "Contents/Resources/momo_uta_app/demo_driver.js", b"// demo")
            with patch("scripts.check_release.archs", return_value={"arm64"}):
                self.assertTrue(inspect_zip(good, "arm64", "full", "1.7.0", "test zip"))
            bad = root / "bad.zip"
            with zipfile.ZipFile(bad, "w") as zf:
                zf.writestr(prefix + "Contents/Info.plist", plistlib.dumps({**info,
                                                                             "CFBundleShortVersionString": "1.6.30"}))
                zf.writestr(prefix + "Contents/MacOS/momo-uta-full", b"exe")
                zf.writestr(prefix + "Contents/Helpers/momo-audio", b"audio")
                zf.writestr(prefix + "Contents/Helpers/momo-media", b"media")
            with patch("scripts.check_release.archs", return_value={"arm64"}):
                self.assertFalse(inspect_zip(bad, "arm64", "full", "1.7.0", "bad zip"))

            no_demo = root / "no-demo.zip"
            with zipfile.ZipFile(no_demo, "w") as zf:
                zf.writestr(prefix + "Contents/Info.plist", plistlib.dumps(info))
                zf.writestr(prefix + "Contents/MacOS/momo-uta-full", b"exe")
                zf.writestr(prefix + "Contents/Helpers/momo-audio", b"audio")
                zf.writestr(prefix + "Contents/Helpers/momo-media", b"media")
                zf.writestr(prefix + "Contents/Resources/demucs-4.1.0.dist-info/METADATA", b"Name: demucs")
            with patch("scripts.check_release.archs", return_value={"arm64"}):
                self.assertFalse(inspect_zip(no_demo, "arm64", "full", "1.7.0", "no-demo zip"))


if __name__ == "__main__":
    unittest.main()
