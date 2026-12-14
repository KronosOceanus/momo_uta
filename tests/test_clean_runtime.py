import tempfile
import unittest
from pathlib import Path

from scripts import clean_runtime


class TestCleanRuntime(unittest.TestCase):
    def test_cache_cleaning_only_removes_allowlisted_state_cache(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state = root / "state" / "data"
            source = root / "repo"
            lyrics = state / "cache" / "lyrics"
            wave = state / "cache" / "wave"
            app_log = state / "cache" / "app.log"
            user_lyrics = state / "lyrics" / "song.nhlrc"
            curated = state / "curated" / "playlists.json"
            for path in (lyrics / "x", wave / "x"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("cache", encoding="utf-8")
            for path in (app_log, user_lyrics, curated):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("keep", encoding="utf-8")

            removed = clean_runtime.clean("cache", state_data=state, source_root=source)

            self.assertEqual(len(removed), 2)
            self.assertFalse(lyrics.exists())
            self.assertFalse(wave.exists())
            self.assertTrue(app_log.is_file())
            self.assertTrue(user_lyrics.is_file())
            self.assertTrue(curated.is_file())

    def test_cleanup_refuses_state_root_inside_source_tree(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "repo"
            state = source / "data"
            (state / "cache" / "lyrics").mkdir(parents=True)
            target = state / "cache" / "lyrics" / "keep"
            target.write_text("keep", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                clean_runtime.clean("cache", state_data=state, source_root=source)
            self.assertTrue(target.is_file())

    def test_cleanup_refuses_symlink_to_outside_state(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state = root / "state" / "data"
            source = root / "repo"
            outside = root / "outside"
            outside.mkdir()
            target = outside / "keep"
            target.write_text("keep", encoding="utf-8")
            link = state / "cache" / "lyrics"
            link.parent.mkdir(parents=True)
            link.symlink_to(outside, target_is_directory=True)
            with self.assertRaises(RuntimeError):
                clean_runtime.clean("cache", state_data=state, source_root=source)
            self.assertTrue(target.is_file())


if __name__ == "__main__":
    unittest.main()
