"""clean-dist keeps the current app and work dirs while removing old packages."""
import plistlib
import tempfile
import unittest
from pathlib import Path

from scripts import clean_dist


def make_app(path: Path, version: str) -> None:
    contents = path / "Contents"
    contents.mkdir(parents=True, exist_ok=True)
    with (contents / "Info.plist").open("wb") as fh:
        plistlib.dump({"CFBundleShortVersionString": version}, fh)


class TestCleanDist(unittest.TestCase):
    def test_keeps_current_full_and_removes_thin_stale_and_test_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            removed_thin = root / "arm64" / "thin" / "桃歌.app"
            current = root / "arm64" / "full" / "桃歌.app"
            old = root / "x86_64" / "full" / "桃歌.app"
            make_app(removed_thin, "1.6.21")
            make_app(current, "1.6.21")
            make_app(old, "1.6.10")
            (root / "build").mkdir()
            (root / "build" / "keep").write_text("x")
            (root / "native").mkdir()
            (root / "native" / "keep").write_text("x")
            (root / "test").mkdir()
            (root / "tools").mkdir()
            thin_zip = root / "arm64" / "桃歌-1.6.21-thin-arm64.zip"
            current_zip = root / "arm64" / "桃歌-1.6.21-full-arm64.zip"
            old_zip = root / "arm64" / "桃歌-1.6.10-full-arm64.zip"
            thin_zip.write_bytes(b"thin")
            current_zip.write_bytes(b"current")
            old_zip.write_bytes(b"old")

            result = clean_dist.clean(root, "1.6.21")

            self.assertTrue(current.is_dir())
            self.assertFalse(removed_thin.exists())
            self.assertFalse(old.exists())
            self.assertTrue((root / "build" / "keep").is_file())
            self.assertTrue((root / "native" / "keep").is_file())
            self.assertFalse((root / "test").exists())
            self.assertFalse((root / "tools").exists())
            self.assertFalse(current_zip.exists())
            self.assertFalse(thin_zip.exists())
            self.assertFalse(old_zip.exists())
            self.assertIn(str(current), result["kept"])
            self.assertIn(str(current_zip), result["removed"])

    def test_removes_malformed_app_and_empty_arch_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            app = root / "x86_64" / "full" / "桃歌.app"
            app.mkdir(parents=True)
            result = clean_dist.clean(root, "1.6.21")
            self.assertFalse(app.exists())
            self.assertFalse((root / "x86_64").exists())
            self.assertIn(str(app), result["removed"])


if __name__ == "__main__":
    unittest.main()
