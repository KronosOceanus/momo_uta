import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_yomi import llm


class TestLLMKeyPaths(unittest.TestCase):
    def test_environment_key_takes_precedence_over_development_env_file(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(llm, "SOURCE_ROOT", Path(td)), \
                 patch.dict(os.environ, {"DEEPSEEK_API_KEY": "from-process"}, clear=True):
                (Path(td) / ".env").write_text("DEEPSEEK_API_KEY=from-file\n", encoding="utf-8")
                self.assertEqual(llm.api_key(), "from-process")

    def test_development_reads_env_file_from_source_root(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(llm, "SOURCE_ROOT", Path(td)), \
                 patch.dict(os.environ, {}, clear=True), \
                 patch.object(llm.sys, "frozen", False, create=True):
                (Path(td) / ".env").write_text("DEEPSEEK_API_KEY=dev-secret\n", encoding="utf-8")
                self.assertEqual(llm.api_key(), "dev-secret")

    def test_frozen_mode_does_not_read_bundle_or_state_env_file(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(llm, "SOURCE_ROOT", Path(td)), \
                 patch.dict(os.environ, {}, clear=True), \
                 patch.object(llm.sys, "frozen", True, create=True):
                (Path(td) / ".env").write_text("DEEPSEEK_API_KEY=must-not-read\n", encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "没有 DEEPSEEK_API_KEY"):
                    llm.api_key()


if __name__ == "__main__":
    unittest.main()
