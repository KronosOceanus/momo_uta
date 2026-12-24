import sys
import unittest
from unittest.mock import patch

from momo_player.core import vocals


class FrozenDemucsCommandTests(unittest.TestCase):
    def test_frozen_import_failure_uses_external_tool_when_available(self):
        with patch.object(sys, "frozen", True, create=True), \
             patch.object(vocals.importlib, "import_module", side_effect=ImportError), \
             patch.object(vocals.TOOLS, "find_tool", return_value="/opt/bin/demucs"):
            self.assertEqual(vocals._demucs_cmd(), ["/opt/bin/demucs"])

    def test_frozen_import_failure_without_external_tool_fails_explicitly(self):
        with patch.object(sys, "frozen", True, create=True), \
             patch.object(vocals.importlib, "import_module", side_effect=ImportError), \
             patch.object(vocals.TOOLS, "find_tool", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "冻结包未找到可用的 Demucs 入口"):
                vocals._demucs_cmd()

    def test_frozen_import_success_uses_app_demucs_subcommand(self):
        with patch.object(sys, "frozen", True, create=True), \
             patch.object(vocals.importlib, "import_module", return_value=object()):
            self.assertEqual(vocals._demucs_cmd(), [sys.executable, "--momo-demucs"])


if __name__ == "__main__":
    unittest.main()
