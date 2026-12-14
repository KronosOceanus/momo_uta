import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestPathRoots(unittest.TestCase):
    def _run(self, source: Path, home: Path, state: Path | None, code: str,
             *, frozen: bool = False, extra_env: dict | None = None):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "src")
        env["HOME"] = str(home)
        env.pop("MOMO_STATE_HOME", None)
        env.pop("MOMO_HOME", None)
        env.pop("NIHONCO_HOME", None)
        if state is not None:
            env["MOMO_STATE_HOME"] = str(state)
        if extra_env:
            env.update(extra_env)
        prelude = (
            "import sys; "
            f"sys._MEIPASS = {str(source)!r}; "
            + ("sys.frozen = True; " if frozen else "")
        )
        return subprocess.run(
            [sys.executable, "-c", prelude + code], cwd=ROOT, env=env,
            text=True, capture_output=True, timeout=15,
        )

    def test_development_default_state_root_is_application_support_sibling(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source, home = base / "repo", base / "home"
            expected = home / "Library" / "Application Support" / "momo uta dev"
            code = (
                "from pathlib import Path; from momo_yomi import paths; "
                "expected = Path.home() / 'Library' / 'Application Support' / 'momo uta dev'; "
                "assert paths.STATE_ROOT == expected; "
                "assert paths.ROOT == paths.STATE_ROOT; "
                "assert paths.DATA == paths.STATE_DATA; "
                "assert paths.APP_LOCK == paths.STATE_DATA / 'app.lock'; "
                "assert not expected.exists()"
            )
            result = self._run(source, home, None, code)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(expected.exists())

    def test_development_roots_and_bootstrap_do_not_migrate_old_state(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source, home, state = base / "repo", base / "home", base / "new-state"
            (source / "config").mkdir(parents=True)
            (source / "data" / "curated").mkdir(parents=True)
            (source / "data" / "lyrics").mkdir(parents=True)
            (source / "config" / "defaults.json").write_text("{}", encoding="utf-8")
            (source / "data" / "curated" / "counters.json").write_text('{"seed": 1}', encoding="utf-8")
            (source / "data" / "curated" / "glossary_lyrics.json").write_text('{}', encoding="utf-8")
            (source / "data" / "curated" / "lyrics_exclude.json").write_text('{"patterns": []}', encoding="utf-8")
            old_lyric = source / "data" / "lyrics" / "old.nhlrc"
            old_lyric.write_text("old user lyric", encoding="utf-8")
            (source / "data" / "config.json").write_text('{"old": true}', encoding="utf-8")
            (source / "data" / "curated" / "playlists.json").write_text('{"old": true}', encoding="utf-8")
            code = (
                "import json; from momo_yomi import paths; "
                "assert paths.SOURCE_ROOT == paths.BUNDLE; "
                "assert paths.STATE_ROOT.name == 'new-state'; "
                "assert paths.TABLES == paths.SOURCE_ROOT / 'data' / 'tables'; "
                "assert paths.CORPUS == paths.SOURCE_ROOT / 'data' / 'corpus'; "
                "assert paths.CURATED == paths.STATE_DATA / 'curated'; "
                "assert not paths.STATE_ROOT.exists(); "
                "paths.bootstrap(); "
                "assert (paths.CURATED / 'counters.json').is_file(); "
                "assert not (paths.STATE_DATA / 'config.json').exists(); "
                "assert not (paths.CURATED / 'playlists.json').exists(); "
                "assert not (paths.LYRICS / 'old.nhlrc').exists(); "
                "assert (paths.SOURCE_ROOT / 'data' / 'lyrics' / 'old.nhlrc').read_text() == 'old user lyric'; "
            )
            result = self._run(source, home, state, code, frozen=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_bootstrap_preserves_existing_state_default_copy(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source, home, state = base / "repo", base / "home", base / "new-state"
            source_curated = source / "data" / "curated"
            source_curated.mkdir(parents=True)
            source_seed = source_curated / "counters.json"
            source_seed.write_text('{"source": true}', encoding="utf-8")
            state_copy = state / "data" / "curated" / "counters.json"
            state_copy.parent.mkdir(parents=True)
            state_copy.write_text('{"user": true}', encoding="utf-8")
            result = self._run(
                source, home, state,
                "from momo_yomi import paths; paths.bootstrap(); "
                "assert (paths.CURATED / 'counters.json').read_text() == '{\\\"user\\\": true}'",
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_state_override_precedence_does_not_move_resource_root(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source, home = base / "repo", base / "home"
            code = (
                "from momo_yomi import paths; "
                "assert paths.STATE_ROOT == paths.Path('chosen').expanduser(); "
                "assert paths.SOURCE_ROOT == paths.BUNDLE; "
                "assert paths.EVAL == paths.SOURCE_ROOT / 'eval'; "
            )
            result = self._run(
                source, home, None, code,
                extra_env={"MOMO_STATE_HOME": "chosen", "MOMO_HOME": "ignored",
                           "NIHONCO_HOME": "also-ignored"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_runtime_consumers_resolve_under_state_root_without_import_writes(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source, home, state = base / "repo", base / "home", base / "state"
            code = (
                "from momo_yomi import paths, config; "
                "from momo_player.core import library, playlists, song_meta, user_config, lrc_files; "
                "from momo_player.core.lyrics import cache; "
                "root = paths.STATE_DATA; "
                "assert config.LOCAL == root / 'config.json'; "
                "assert library.IMPORTS == root / 'curated' / 'imports.json'; "
                "assert playlists.FILE == root / 'curated' / 'playlists.json'; "
                "assert song_meta.FILE == root / 'curated' / 'song_meta.json'; "
                "assert user_config.FILE == root / 'config.json'; "
                "assert lrc_files.LYRICS == root / 'lyrics'; "
                "assert cache.CACHE == root / 'cache' / 'lyrics'; "
                "assert not paths.STATE_ROOT.exists()"
            )
            result = self._run(source, home, state, code)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(state.exists())

    def test_tool_paths_remain_source_rooted_under_state_override(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source, home, state = base / "repo", base / "home", base / "state"
            code = (
                "from momo_yomi import common, paths; "
                "assert common.ROOT == paths.SOURCE_ROOT; "
                "assert common.DATA == paths.SOURCE_DATA; "
                "assert common.CORPUS == paths.SOURCE_DATA / 'corpus'; "
                "assert common.CURATED == paths.SOURCE_CURATED; "
                "assert common.GOLD == paths.SOURCE_ROOT / 'eval' / 'gold'; "
                "assert common.REPORTS == paths.SOURCE_ROOT / 'eval' / 'reports'"
            )
            result = self._run(source, home, state, code)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_frozen_paths_keep_bundle_resources_and_existing_legacy_transition(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            bundle, home = base / "bundle", base / "home"
            old = home / "Library" / "Application Support" / "nihonco uta"
            old.mkdir(parents=True)
            (old / "data").mkdir()
            (old / "data" / "config.json").write_text("{}", encoding="utf-8")
            code = (
                "from momo_yomi import paths; "
                "assert paths.SOURCE_ROOT == paths.BUNDLE; "
                "assert paths.STATE_ROOT.name == 'momo uta'; "
                "assert paths.TABLES == paths.SOURCE_ROOT / 'data' / 'tables'; "
                "assert paths.STATE_ROOT.exists(); "
            )
            result = self._run(bundle, home, None, code, frozen=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((home / "Library" / "Application Support" / "momo uta" / "data" / "config.json").is_file())
            self.assertFalse(old.exists())

    def test_override_preserves_existing_frozen_legacy_transition(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            bundle, home, state = base / "bundle", base / "home", base / "override"
            old = home / "Library" / "Application Support" / "nihonco uta"
            old.mkdir(parents=True)
            result = self._run(
                bundle, home, state,
                "from momo_yomi import paths; assert paths.STATE_ROOT == paths.Path(" + repr(str(state)) + ")",
                frozen=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(old.exists())
            self.assertTrue((home / "Library" / "Application Support" / "momo uta").is_dir())


if __name__ == "__main__":
    unittest.main()
