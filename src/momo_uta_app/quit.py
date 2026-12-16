#!/usr/bin/env python3
"""退出保存握手与强制退出状态机。"""
from __future__ import annotations

import threading
from typing import Callable

from momo_player.core import diag

from momo_uta_app.desktop_bridge import momo_app_call

QUIT_WAIT_TIMEOUT = 5.0


def _wait_for_shutdown(window, attempt: int, timeout: float = QUIT_WAIT_TIMEOUT) -> bool | None:
    """等完整的 JS Promise 回调返回后再允许销毁窗口。"""
    completed = threading.Event()
    result = {"ok": False}

    def callback(value):
        result["ok"] = value is True
        completed.set()

    try:
        window.evaluate_js(momo_app_call("prepareShutdown", attempt), callback=callback)
    except Exception:
        return None
    if not completed.wait(timeout):
        return None
    return result["ok"]


class QuitCoordinator:
    """管理关闭窗口时的保存握手、失败重试与强制退出。

    所有状态都集中在这个对象里；回调可能来自 pywebview 线程，状态转换由
    同一把锁保护。``on_closing`` 返回 ``False`` 表示阻止本次关闭，等后台
    保存握手结束后再决定是否 destroy 窗口。
    """

    def __init__(self, window=None, *, show_window: Callable[[], None] | None = None,
                 js_call: Callable[..., str] = momo_app_call,
                 log: Callable[..., None] | None = None,
                 wait_for_shutdown: Callable[..., bool | None] = _wait_for_shutdown):
        self._window = window
        self._show_window = show_window or (lambda: None)
        self._js_call = js_call
        self._log = log or diag.log
        self._wait_for_shutdown = wait_for_shutdown
        self._lock = threading.Lock()
        self._allow_quit = False
        self._quitting = False
        self._failures = 0
        self._attempt = 0
        self._pending = False
        self._ok = False
        self._forced = False

    def attach_window(self, window) -> None:
        with self._lock:
            self._window = window

    @property
    def allow_quit(self) -> bool:
        with self._lock:
            return self._allow_quit

    @property
    def closing(self) -> bool:
        with self._lock:
            return self._quitting

    @property
    def failures(self) -> int:
        with self._lock:
            return self._failures

    def shutdown_ready(self, ok, attempt):
        with self._lock:
            if not self._pending or attempt != self._attempt:
                return {"ok": False}
            self._ok = ok is True
            return {"ok": True}

    def on_closing(self):
        """pywebview closing 回调；返回 True 才允许直接关闭窗口。"""
        with self._lock:
            if self._allow_quit:
                return True
            if self._quitting:
                return False
            self._quitting = True
            self._attempt += 1
            attempt = self._attempt
            self._pending = True
            self._ok = False
            window = self._window

        def run():
            ok = self._wait_for_shutdown(window, attempt)
            with self._lock:
                self._pending = False
                self._ok = ok is True
            if ok is None:
                self.quit_failed("退出握手超时，已取消退出")
            elif not ok:
                self.quit_failed("保存失败，已取消退出")
            else:
                with self._lock:
                    self._failures = 0
                self.force_quit()

        threading.Thread(target=run, daemon=True, name="quit-save").start()
        return False

    def quit_failed(self, message: str) -> None:
        """保存失败时把隐藏的窗口拉回来；连续失败 3 次才强制退出。"""
        with self._lock:
            self._failures += 1
            failures = self._failures
            window = self._window
        try:
            self._show_window()
        except Exception as e:
            self._log("app", f"restore window failed: {e}")
        try:
            if window is not None:
                window.evaluate_js(self._js_call("done", message))
        except Exception as e:
            self._log("app", f"quit notice failed: {e}")
        if failures >= 3:
            try:
                if window is not None:
                    window.evaluate_js(self._js_call("done", "连续保存失败，强制退出"))
            except Exception as e:
                self._log("app", f"force quit notice failed: {e}")
            self.force_quit()
            return
        with self._lock:
            self._quitting = False

    def force_quit(self) -> None:
        with self._lock:
            if self._forced:
                return
            self._forced = True
            self._allow_quit = True
            window = self._window
        if window is None:
            return
        try:
            window.destroy()
        except Exception as e:
            self._log("app", f"window destruction failed: {e}")
