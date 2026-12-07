"""GitHub Release 正文来自 CHANGELOG 对应版本段。"""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_script():
    spec = importlib.util.spec_from_file_location("release_notes", ROOT / "scripts" / "release_notes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestReleaseNotes(unittest.TestCase):
    def test_extracts_only_the_requested_version(self):
        text = "# Changelog\n\n## [1.6.11] - 2026-12-07\n\n- 新更新\n\n## [1.6.10] - 2026-12-06\n\n- 旧更新\n"
        script = load_script()
        self.assertEqual(script.extract(text, "v1.6.11"), "- 新更新\n")

    def test_missing_version_is_an_error(self):
        script = load_script()
        with self.assertRaises(script.MissingSection):
            script.extract("# Changelog\n\n## [1.6.10]\n\n- 旧更新\n", "1.6.11")
