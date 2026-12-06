"""Lyrics package dependency boundaries."""
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts import check_arch


class TestLyricsPackage(unittest.TestCase):
    def test_architecture_check_enforces_lyrics_dependency_direction(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(check_arch, "ROOT", Path(tmp)):
            pkg = Path(tmp) / "src/momo_player/core/lyrics"
            sources = pkg / "sources"
            sources.mkdir(parents=True)
            modules = {
                "__init__.py": "from .automatic import auto_match\n",
                "automatic.py": "from .sources import netease\n",
                "cache.py": "",
                "matching.py": "from .normalize import normalize_name\n",
                "normalize.py": "",
                "sources/__init__.py": "",
                "sources/netease.py": "",
                "../../service/lyrics.py": "from ..core.lyrics.sources import netease\n",
            }
            for name, source in modules.items():
                path = (pkg / name).resolve()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
            with redirect_stdout(StringIO()):
                self.assertEqual(check_arch.main(), 0)

            for name, statement, target in (
                ("matching.py", "from . import auto_match", "momo_player.core.lyrics"),
                ("matching.py", "from .sources import netease", "momo_player.core.lyrics.sources.netease"),
                ("sources/netease.py", "from .. import automatic", "momo_player.core.lyrics.automatic"),
                ("cache.py", "from .sources import netease", "momo_player.core.lyrics.sources.netease"),
                ("normalize.py", "from ..library import resolve", "momo_player.core.library"),
                ("../../service/lyrics.py", "from ..core import lyrics", "momo_player.core.lyrics"),
            ):
                with self.subTest(module=name, statement=statement):
                    path = pkg / name
                    path.write_text(statement + "\n", encoding="utf-8")
                    with redirect_stdout(StringIO()) as output:
                        self.assertEqual(check_arch.main(), 1)
                    self.assertIn(f"import {target}（", output.getvalue())
                    path.write_text(modules[name], encoding="utf-8")
