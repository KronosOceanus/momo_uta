"""公开仓库不得包含 Uta-Net 歌词数据/抓取工具；它们只保留在本机并被忽略。"""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_ONLY = (
    "eval/gold/lyrics.jsonl",
    "eval/gold/lyrics_gen.jsonl",
    "eval/gold/lyrics_test.jsonl",
    "tools/fetch/fetch_jpop.py",
)


def git(*args):
    if not shutil.which("git"):
        return None
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


class DataProvenanceTests(unittest.TestCase):
    def test_uta_net_files_are_not_tracked(self):
        if git("rev-parse", "--is-inside-work-tree") is None:
            self.skipTest("not a git checkout")
        tracked = set(git("ls-files", "--", *LOCAL_ONLY).splitlines())
        self.assertEqual(tracked, set())

    def test_gitignore_covers_local_only_paths(self):
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for rel in LOCAL_ONLY:
            self.assertIn(rel, text)

    def test_no_tracked_uta_net_gold_rows(self):
        if git("rev-parse", "--is-inside-work-tree") is None:
            self.skipTest("not a git checkout")
        tracked = [p for p in git("ls-files", "--", "eval/gold").splitlines() if p.endswith(".jsonl")]
        for rel in tracked:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn('"source": "utaten"', text, rel)


if __name__ == "__main__":
    unittest.main()
