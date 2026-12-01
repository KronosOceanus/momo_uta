"""前端冒烟测试：真开一个 pywebview 窗口，验证页面能渲染、点歌能出歌词。

需要图形环境（macOS 桌面）。没有 GUI 或没装 pywebview 时自动跳过。
"""
import json
import sys
import threading
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    import webview
    HAVE_WEBVIEW = True
except Exception:                     # pragma: no cover
    HAVE_WEBVIEW = False

from momo_uta_app.desktop_bridge import momo_app_call
from momo_player.core import library as LIB
from momo_player.core import lrc_files as LRF
from momo_player.core import vocals as VOC
from momo_player.core.library import CACHE
from momo_player.http.server import make_server
from momo_player.http.routes import TOKEN


@unittest.skipUnless(HAVE_WEBVIEW, "没有 pywebview")
class TestUiSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._lyr_tmp = tempfile.TemporaryDirectory()
        cls._lyr_patch = patch.object(LRF, "LYRICS", Path(cls._lyr_tmp.name) / "lyrics")
        cls._lyr_patch.start()
        cls._voc_patch = patch.object(VOC, "VOCALS", Path(cls._lyr_tmp.name) / "vocals")
        cls._voc_patch.start()
        lib = LIB.scan_library()
        LIB._publish(lib)
        if not lib:
            raise unittest.SkipTest("库里没有歌，跳过界面测试")
        cls.uid = next((v.get("uid") for v in CACHE.values() if v.get("has_lyric")), None)
        if cls.uid is None:
            raise unittest.SkipTest("库里没有带歌词的歌")
        cls.srv = make_server(0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.srv.shutdown()
        except Exception:
            pass
        cls._lyr_patch.stop()
        cls._voc_patch.stop()
        cls._lyr_tmp.cleanup()

    def _run_window(self, actions):
        """开窗口 → 等页面就绪 → 依次执行 actions(window) → 关闭。"""
        out = {}

        class DesktopBridge:
            def shutdown_ready(self, ok, attempt):
                out["shutdown_ready"] = (ok, attempt)
                return {"ok": True}

        def worker(window):
            window.evaluate_js("window.__err=[];"
                               "addEventListener('error',e=>__err.push(e.message));"
                               "addEventListener('unhandledrejection',e=>__err.push('rej:'+e.reason))")
            self._wait_js(window, "typeof window.MomoApp?.prepareShutdown === 'function'")
            self._wait_js(window, "typeof window.pywebview?.api?.shutdown_ready === 'function'")
            for fn in actions:
                fn(window)
            eval_done = threading.Event()
            window.evaluate_js(
                momo_app_call("prepareShutdown", 1),
                callback=lambda value: (out.update(prepare_result=value), eval_done.set()),
            )
            self._wait_js(window, "true", ready=lambda: "shutdown_ready" in out)
            if not eval_done.wait(5):
                raise AssertionError("prepareShutdown Promise callback did not return")
            out["err"] = window.evaluate_js("(__err||[]).join(' | ')")

        window = webview.create_window(
            "ui-smoke", f"http://127.0.0.1:{self.port}/#token={TOKEN}",
            js_api=DesktopBridge(), width=1000, height=700)

        def safe_worker(w):
            try:
                worker(w)
            except Exception as e:            # 任何异常都要关窗，不能让测试挂住
                out["fatal"] = str(e)
            finally:
                try:
                    w.destroy()
                except Exception:
                    pass

        deadline = threading.Timer(40, window.destroy)
        deadline.daemon = True
        deadline.start()
        try:
            webview.start(safe_worker, window)
        finally:
            deadline.cancel()
        return out

    def _wait_js(self, window, expression, ready=lambda: True):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if ready() and window.evaluate_js(expression):
                return
            time.sleep(0.05)
        raise AssertionError(f"页面未就绪：{expression}")

    def test_playlists_render_and_song_opens(self):
        results = {}

        def check_playlists(w):
            self._wait_js(w, "document.querySelectorAll('.pl').length > 0")
            results["pl"] = w.evaluate_js("document.querySelectorAll('.pl').length")
            results["it"] = w.evaluate_js("document.querySelectorAll('.it').length")

        def click_song(w):
            row = f"document.querySelector('.it[data-u=' + CSS.escape({json.dumps(self.uid)}) + ']')"
            self._wait_js(w, f"!!{row}")
            w.evaluate_js(f"void {row}?.click()")
            self._wait_js(w, "document.querySelector('#lyr .ln') !== null")
            results["lines"] = w.evaluate_js("document.querySelectorAll('#lyr .ln').length")
            results["side"] = w.evaluate_js("document.querySelectorAll('#rmcol .ln2').length")

        out = self._run_window([check_playlists, click_song])
        self.assertGreater(results.get("pl", 0), 0, "歌单没渲染出来")
        self.assertGreaterEqual(results.get("it", 0), 0)
        self.assertGreater(results.get("lines", 0), 0, "点歌后没有歌词行")
        self.assertGreater(results.get("side", 0), 0, "右侧罗马音没出来")
        self.assertNotIn("fatal", out, f"测试线程异常：{out.get('fatal')}")
        self.assertEqual(out.get("err", ""), "", f"页面有 JS 错误：{out.get('err')}")
        self.assertEqual(out.get("shutdown_ready"), (True, 1))


if __name__ == "__main__":
    unittest.main()
