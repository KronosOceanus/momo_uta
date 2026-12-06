"""版本常量和 pyproject 必须保持一致，并出现在页面标题中。"""
import tomllib
import unittest
from pathlib import Path

from momo_player.version import __version__
from momo_player.web import page

ROOT = Path(__file__).resolve().parent.parent


class TestVersion(unittest.TestCase):
    def test_version_matches_pyproject(self):
        with (ROOT / "pyproject.toml").open("rb") as stream:
            project = tomllib.load(stream)["project"]
        self.assertEqual(__version__, project["version"])

    def test_page_title_contains_version(self):
        self.assertIn(f"<title>桃歌 v{__version__}</title>", page())
