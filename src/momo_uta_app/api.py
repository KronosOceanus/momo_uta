#!/usr/bin/env python3
"""桌面桥 API：前端只通过这些方法访问本机文件、链接和退出握手。"""
from __future__ import annotations

import subprocess
import threading
from pathlib import Path
from typing import Callable

from webview import FileDialog


def _default_open_external(target: str) -> None:
    subprocess.run(["open", target], check=False)


def _window_dialog(getter: Callable[[], object]):
    def dialog(kind, **kwargs):
        window = getter()
        if window is None:
            raise RuntimeError("窗口尚未创建")
        return window.create_file_dialog(kind, **kwargs)
    return dialog


class DesktopApi:
    """暴露给前端的桌面能力。

    窗口通过 getter 注入；shutdown 状态由 QuitCoordinator 持有。文件对话框
    和外部打开也可以通过构造参数替换，便于无 GUI 测试。
    """

    def __init__(self, window_getter: Callable[[], object],
                 quit_coordinator,
                 *, state_data=None,
                 file_dialog: Callable[..., object] | None = None,
                 open_external: Callable[[str], None] | None = None):
        self._window_getter = window_getter
        self._quit = quit_coordinator
        self._state_data = state_data
        self._file_dialog = file_dialog or _window_dialog(window_getter)
        self._open_external = open_external or _default_open_external

    def shutdown_ready(self, ok, attempt):
        return self._quit.shutdown_ready(ok, attempt)

    def open_data_dir(self):
        """用 Finder 打开当前用户数据目录；路径由后端决定，前端不硬编码。"""
        try:
            from momo_yomi.paths import STATE_DATA
            state = self._state_data or STATE_DATA
            state.mkdir(parents=True, exist_ok=True)
            self._open_external(str(state))
            return {"ok": True, "path": str(state)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def pick_any(self):
        """一个对话框，文件和文件夹都能选（NSOpenPanel 两个开关都打开）。"""
        try:
            from AppKit import NSOpenPanel
            from PyObjCTools import AppHelper

            out: dict = {}
            done = threading.Event()

            def show():                    # NSOpenPanel 必须在主线程
                try:
                    panel = NSOpenPanel.openPanel()
                    panel.setCanChooseFiles_(True)
                    panel.setCanChooseDirectories_(True)
                    panel.setAllowsMultipleSelection_(True)
                    panel.setPrompt_("导入")
                    panel.setMessage_("文件夹、音频或歌词都可以选")
                    out["paths"] = [u.path() for u in panel.URLs()] if panel.runModal() else []
                except Exception:
                    out["paths"] = []
                finally:
                    done.set()

            AppHelper.callAfter(show)
            done.wait(300)
            return out.get("paths", [])
        except Exception:
            try:
                r = self._file_dialog(FileDialog.FOLDER)
                return list(r) if r else []
            except Exception:
                return []

    def open_url(self, url):
        """只允许打开本项目的 GitHub Release 页面。"""
        try:
            from urllib.parse import urlparse
            parsed = urlparse(str(url or ""))
            if (parsed.scheme != "https" or parsed.netloc != "github.com"
                    or not parsed.path.startswith("/KronosOceanus/momo_uta/releases/")):
                return {"ok": False, "error": "不允许的链接"}
            self._open_external(parsed.geturl())
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_text(self, default_name: str, text: str, alt_text: str = ""):
        """保存文本；.lrc 扩展名写 alt_text（纯 LRC），其余写 text（.nhlrc）。"""
        try:
            r = self._file_dialog(FileDialog.SAVE, save_filename=default_name)
            if not r:
                return ""
            path = r if isinstance(r, str) else r[0]
            body = alt_text if (alt_text and path.lower().endswith(".lrc")) else text
            Path(path).write_text(body, encoding="utf-8")
            return path
        except Exception:
            return ""

    def pick_lrc_text(self):
        """选一个 .lrc / .nhlrc，返回 {"name","text"}；取消返回空。"""
        try:
            r = self._file_dialog(
                FileDialog.OPEN, allow_multiple=False,
                file_types=("歌词 (*.lrc;*.nhlrc)", "全部文件 (*.*)"))
            if not r:
                return {}
            path = r if isinstance(r, str) else r[0]
            return {"name": Path(path).name,
                    "text": Path(path).read_text(encoding="utf-8", errors="ignore")}
        except Exception:
            return {}

    def pick_files(self):
        return self._file_dialog(
            FileDialog.OPEN, allow_multiple=True,
            file_types=("音频 (*.mp3;*.flac;*.wav;*.m4a)", "歌词 (*.lrc)"))
