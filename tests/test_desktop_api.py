"""DesktopApi：链接白名单、文件保存/选择与退出握手委派。"""
import tempfile
import unittest
from pathlib import Path

from webview import FileDialog

from momo_uta_app.api import DesktopApi


class FakeQuit:
    def __init__(self):
        self.calls = []

    def shutdown_ready(self, ok, attempt):
        self.calls.append((ok, attempt))
        return {"ok": True, "ok_arg": ok, "attempt": attempt}


class FakeWindow:
    def __init__(self, result=None):
        self.result = result
        self.calls = []

    def create_file_dialog(self, kind, **kwargs):
        self.calls.append((kind, kwargs))
        return self.result


class TestDesktopApi(unittest.TestCase):
    def make(self, result=None, open_external=None, state_data=None):
        window = FakeWindow(result)
        quit = FakeQuit()
        opened = []
        api = DesktopApi(
            lambda: window,
            quit,
            state_data=state_data,
            file_dialog=lambda kind, **kw: (window.calls.append((kind, kw)), window.result)[1],
            open_external=open_external or opened.append,
        )
        return api, window, quit, opened

    def test_open_url_only_allows_project_release_pages(self):
        api, _, _, opened = self.make()
        url = "https://github.com/KronosOceanus/momo_uta/releases/tag/v1.6.22"
        self.assertEqual(api.open_url(url), {"ok": True})
        self.assertEqual(opened, [url])
        for bad in (
            "http://github.com/KronosOceanus/momo_uta/releases/tag/v1.6.22",
            "https://evil.example/KronosOceanus/momo_uta/releases/tag/v1.6.22",
            "https://github.com/KronosOceanus/momo_uta/issues/1",
            "",
        ):
            with self.subTest(bad=bad):
                self.assertFalse(api.open_url(bad)["ok"])
        self.assertEqual(opened, [url])

    def test_save_text_uses_alt_text_only_for_lrc(self):
        with tempfile.TemporaryDirectory() as tmp:
            lrc = Path(tmp) / "song.lrc"
            nhlrc = Path(tmp) / "song.nhlrc"
            api, _, _, _ = self.make(result=str(lrc), open_external=None)
            api._file_dialog = lambda kind, **kw: str(lrc)
            self.assertEqual(api.save_text("song", "nhlrc-body", "lrc-body"), str(lrc))
            self.assertEqual(lrc.read_text(encoding="utf-8"), "lrc-body")
            api._file_dialog = lambda kind, **kw: str(nhlrc)
            self.assertEqual(api.save_text("song", "nhlrc-body", "lrc-body"), str(nhlrc))
            self.assertEqual(nhlrc.read_text(encoding="utf-8"), "nhlrc-body")

    def test_save_text_cancel_returns_empty(self):
        api, _, _, _ = self.make()
        api._file_dialog = lambda kind, **kw: None
        self.assertEqual(api.save_text("song", "body"), "")

    def test_pick_lrc_text_returns_name_and_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "歌词.lrc"
            path.write_text("[00:01.00]あ", encoding="utf-8")
            api, _, _, _ = self.make()
            api._file_dialog = lambda kind, **kw: str(path)
            self.assertEqual(api.pick_lrc_text(), {"name": "歌词.lrc", "text": "[00:01.00]あ"})
            api._file_dialog = lambda kind, **kw: None
            self.assertEqual(api.pick_lrc_text(), {})

    def test_pick_files_keeps_raw_dialog_result(self):
        result = ["/a.mp3", "/b.lrc"]
        api, window, _, _ = self.make(result=result)
        self.assertEqual(api.pick_files(), result)
        self.assertEqual(window.calls[0][0], FileDialog.OPEN)
        self.assertTrue(window.calls[0][1]["allow_multiple"])

    def test_open_data_dir_creates_and_opens_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            opened = []
            state = Path(tmp) / "new-state"
            api, _, _, _ = self.make(state_data=state, open_external=opened.append)
            result = api.open_data_dir()
            self.assertEqual(result, {"ok": True, "path": str(state)})
            self.assertTrue(state.is_dir())
            self.assertEqual(opened, [str(state)])

    def test_open_data_dir_reports_failure(self):
        api, _, _, _ = self.make(state_data=Path("/dev/null/nope"))
        result = api.open_data_dir()
        self.assertFalse(result["ok"])
        self.assertIn("error", result)

    def test_shutdown_ready_delegates_to_coordinator(self):
        api, _, quit, _ = self.make()
        self.assertEqual(api.shutdown_ready(True, 7),
                         {"ok": True, "ok_arg": True, "attempt": 7})
        self.assertEqual(quit.calls, [(True, 7)])


if __name__ == "__main__":
    unittest.main()
