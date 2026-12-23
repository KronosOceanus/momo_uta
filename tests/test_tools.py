import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import tools


class TestTools(unittest.TestCase):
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
    def test_native_backend_needs_native_helper(self):
        with patch.dict(os.environ, {"MOMO_MEDIA_BACKEND": "native"}), \
             patch.object(tools, "media_path", return_value=None) as helper, \
             patch.object(tools, "find_tool") as find_tool, \
             patch.object(tools, "demucs_available", return_value=True):
            self.assertEqual(tools.missing_tools(), ["momo-media"])
            helper.return_value = "/some/momo-media"
            self.assertEqual(tools.missing_tools(), [])
            find_tool.assert_not_called()

    def test_only_native_backend_is_supported(self):
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(tools, "media_path", return_value="/some/momo-media"), \
             patch.object(tools, "demucs_available", return_value=True), \
             patch.object(tools, "find_tool", side_effect=AssertionError("FFmpeg lookup forbidden")):
            self.assertEqual(tools.selected_media_backend(), "native")
            self.assertEqual(tools.missing_tools(), [])
        for backend in ("auto", "ffmpeg", "invalid"):
            with self.subTest(backend=backend), patch.dict(os.environ, {"MOMO_MEDIA_BACKEND": backend}, clear=True):
                with self.assertRaisesRegex(ValueError, "only supports native"):
                    tools.selected_media_backend()


if __name__ == "__main__":
    unittest.main()
