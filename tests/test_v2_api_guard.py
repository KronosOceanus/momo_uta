"""防止 V2 删除后的旧 API / 旧行空间回流。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "momo_player"
FORBIDDEN = (
    re.compile(r"\bsave_lyrics\b"),
    re.compile(r"\bLRC\.save\b"),
    re.compile(r"\bLRC\.load\b"),
    re.compile(r"\bbody_rows\b"),
    re.compile(r"\brows_from_legacy\b"),
    re.compile(r"\bdoc_from_rows\b"),
    re.compile(r"\bROWS_MODE\b"),
)


class TestV2ApiGuard(unittest.TestCase):
    def test_no_legacy_api_in_src(self):
        bad = []
        for path in ROOT.rglob("*.py"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pat in FORBIDDEN:
                for m in pat.finditer(text):
                    bad.append(f"{path.relative_to(ROOT)}:{text[:m.start()].count(chr(10)) + 1}:{m.group(0)}")
        self.assertEqual(bad, [])
