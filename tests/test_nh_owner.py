"""NH owner 边界：编辑保存状态只能由 20-editor.js 写入。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "momo_player" / "static"
OWNER = "20-editor.js"
STATES = ("EDIRTY", "SAVE_PENDING", "LRC_LOCKED", "LRC_REPLACING",
          "LRC_FLUSHING", "LRC_CONFLICT")


class TestNhOwner(unittest.TestCase):
    def test_editor_save_state_has_one_writer(self):
        bad = []
        for path in ROOT.glob("*.js"):
            if path.name == OWNER:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for state in STATES:
                for m in re.finditer(rf"NH\.{state}\s*=", text):
                    bad.append(f"{path.name}:{text[:m.start()].count(chr(10)) + 1}:{state}")
        self.assertEqual(bad, [])
