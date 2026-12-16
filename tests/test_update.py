"""更新检查只解析固定 GitHub Release 元数据，不下载安装。"""
import json
import unittest
from unittest.mock import patch

from momo_player.service import update
from momo_player.version import __version__


def _next_patch(version: str) -> str:
    parts = version.split(".")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts)


CURRENT = __version__
NEXT = _next_patch(CURRENT)


class Response:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def read(self, limit=-1):
        return self.payload[:limit] if limit >= 0 else self.payload


class TestUpdateCheck(unittest.TestCase):
    def setUp(self):
        update._CACHE.clear()
        update._CACHE.update({"at": 0.0, "data": None})

    def test_new_release_is_reported(self):
        payload = {
            "tag_name": f"v{NEXT}",
            "html_url": f"https://github.com/KronosOceanus/momo_uta/releases/tag/v{NEXT}",
            "body": "修复内容\n第二行",
            "published_at": "2026-12-07T00:00:00Z",
        }
        with patch.object(update.urllib.request, "urlopen", return_value=Response(payload)):
            result = update.check_update(force=True)
        self.assertTrue(result["ok"])
        self.assertTrue(result["has_update"])
        self.assertEqual((result["current"], result["latest"]), (CURRENT, NEXT))
        self.assertEqual(result["notes"], "修复内容\n第二行")

    def test_same_release_is_current(self):
        payload = {
            "tag_name": f"v{CURRENT}",
            "html_url": f"https://github.com/KronosOceanus/momo_uta/releases/tag/v{CURRENT}",
            "body": "",
        }
        with patch.object(update.urllib.request, "urlopen", return_value=Response(payload)):
            result = update.check_update(force=True)
        self.assertTrue(result["ok"])
        self.assertFalse(result["has_update"])

    def test_network_failure_is_reported(self):
        with patch.object(update.urllib.request, "urlopen", side_effect=OSError("offline")):
            result = update.check_update(force=True)
        self.assertFalse(result["ok"])
        self.assertIn("网络", result["error"])

    def test_cached_result_is_reused_without_force(self):
        payload = {
            "tag_name": f"v{NEXT}",
            "html_url": f"https://github.com/KronosOceanus/momo_uta/releases/tag/v{NEXT}",
            "body": "",
        }
        with patch.object(update.urllib.request, "urlopen", return_value=Response(payload)) as request:
            first = update.check_update(force=True)
            second = update.check_update()
        self.assertEqual(first, second)
        self.assertEqual(request.call_count, 1)


if __name__ == "__main__":
    unittest.main()
