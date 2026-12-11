import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import tools


class TestTools(unittest.TestCase):
    def test_env_tool_has_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ffmpeg"
            p.write_text("#!/bin/sh\n", encoding="utf-8")
            p.chmod(p.stat().st_mode | stat.S_IXUSR)
            with patch.dict(os.environ, {"MOMO_FFMPEG": str(p)}), \
                 patch.object(tools, "BUNDLE", Path(tmp) / "bundle"), \
                 patch.object(tools.shutil, "which", return_value=None):
                self.assertEqual(tools.find_tool("ffmpeg", "MOMO_FFMPEG"), str(p))

    def test_bundle_bin_is_searched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bundle"
            b = root / "bin"
            b.mkdir(parents=True)
            p = b / "ffmpeg"
            p.write_text("#!/bin/sh\n", encoding="utf-8")
            p.chmod(p.stat().st_mode | stat.S_IXUSR)
            with patch.object(tools, "BUNDLE", root), \
                 patch.object(tools.shutil, "which", return_value=None):
                self.assertEqual(tools.find_tool("ffmpeg"), str(p))
    def test_external_ffmpeg_requires_explicit_absolute_path_and_ignores_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            executable = root / "ffmpeg"
            executable.write_text("#!/bin/sh\n", encoding="utf-8")
            executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
            with patch.object(tools, "BUNDLE", root / "resources"), \
                 patch.dict(os.environ, {"MOMO_FFMPEG": str(executable)}, clear=True):
                self.assertEqual(tools.external_ffmpeg(), str(executable.resolve()))
            with patch.object(tools, "BUNDLE", root / "resources"), \
                 patch.dict(os.environ, {}, clear=True), \
                 patch.object(tools.shutil, "which", return_value=str(executable)):
                self.assertIsNone(tools.external_ffmpeg())
            with patch.object(tools, "BUNDLE", root / "resources"), \
                 patch.dict(os.environ, {"MOMO_FFMPEG": "ffmpeg"}, clear=True):
                self.assertIsNone(tools.external_ffmpeg())

    def test_external_ffmpeg_rejects_bundle_paths_and_symlink_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "bundle"
            resources = bundle / "Contents" / "Resources"
            resources.mkdir(parents=True)
            bundled = resources / "ffmpeg"
            bundled.write_text("#!/bin/sh\n", encoding="utf-8")
            bundled.chmod(bundled.stat().st_mode | stat.S_IXUSR)
            alias = root / "external-ffmpeg"
            alias.symlink_to(bundled)
            with patch.object(tools, "BUNDLE", resources), \
                 patch.dict(os.environ, {"MOMO_FFMPEG": str(bundled)}, clear=True):
                self.assertIsNone(tools.external_ffmpeg())
            with patch.object(tools, "BUNDLE", resources), \
                 patch.dict(os.environ, {"MOMO_FFMPEG": str(alias)}, clear=True):
                self.assertIsNone(tools.external_ffmpeg())

    def test_external_ffmpeg_rejects_unusable_paths_and_app_alias_pointing_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plain = root / "non-executable"
            plain.touch(mode=0o600)
            executable = root / "ffmpeg"
            executable.touch(mode=0o700)
            resources = root / "Example.app" / "Contents" / "Resources"
            resources.mkdir(parents=True)
            alias = resources / "ffmpeg"
            alias.symlink_to(executable)
            for rejected in (plain, root / "absent", root, alias):
                with self.subTest(path=rejected), patch.dict(os.environ, {"MOMO_FFMPEG": str(rejected)}):
                    self.assertIsNone(tools.external_ffmpeg())

    def test_auto_needs_native_helper_but_not_optional_ffmpeg(self):
        with patch.dict(os.environ, {"MOMO_MEDIA_BACKEND": "auto"}), \
             patch.object(tools, "media_path", return_value=None) as helper, \
             patch.object(tools, "find_tool") as find_tool, \
             patch.object(tools, "demucs_available", return_value=True):
            self.assertEqual(tools.missing_tools(), ["momo-media"])
            helper.return_value = "/some/momo-media"
            self.assertEqual(tools.missing_tools(), [])
            find_tool.assert_not_called()

    def test_auto_backend_is_opt_in_and_native_default_does_not_require_ffmpeg(self):
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(tools, "media_path", return_value="/some/momo-media"), \
             patch.object(tools, "demucs_available", return_value=True), \
             patch.object(tools, "find_tool", side_effect=AssertionError("FFmpeg lookup forbidden")):
            self.assertEqual(tools.selected_media_backend(), "native")
            self.assertEqual(tools.missing_tools(), [])
        with patch.dict(os.environ, {"MOMO_MEDIA_BACKEND": "auto"}, clear=True):
            self.assertEqual(tools.selected_media_backend(), "auto")


if __name__ == "__main__":
    unittest.main()
