#!/usr/bin/env python3
"""主窗口创建、页面缩放和 macOS 关闭/重开行为。"""
from __future__ import annotations

import sys
import threading
from typing import Callable

import webview

from momo_yomi.config import APP
from momo_player.core import diag
from momo_player.http.routes import TOKEN
from momo_player.version import __version__

from momo_uta_app.desktop_bridge import momo_app_call


def show_window(window_ref: dict) -> None:
    try:
        w = window_ref.get("window")
        if w:
            w.show()
    except Exception as e:
        diag.log("app", f"show window failed: {e}")


def apply_page_zoom(window, zoom: float) -> None:
    """在页面加载后对 macOS WKWebView 设置页面缩放。"""
    if zoom == 1:
        return

    def apply_zoom():
        try:
            from PyObjCTools import AppHelper

            def set_zoom():
                view = window.native.contentView()
                if hasattr(view, "setPageZoom_"):
                    view.setPageZoom_(float(zoom))
                else:
                    raise RuntimeError("当前 WebView 不支持页面缩放")

            AppHelper.callAfter(set_zoom)
            diag.log("app", f"zoom={zoom}")
        except Exception as e:
            diag.log("app", f"zoom failed: {e}")

    window.events.loaded += apply_zoom


def create_main_window(api, port: int, *, width: int, height: int, zoom: float = 1.0):
    window = webview.create_window(
        f"桃歌 v{__version__}", f"http://127.0.0.1:{port}/#token={TOKEN}",
        width=width, height=height,
        min_size=tuple(APP["window_min"]), js_api=api,
    )
    apply_page_zoom(window, zoom)
    return window


def install_macos_window_behavior(window_ref: dict, show: Callable[[], None]) -> None:
    """关闭窗口只隐藏，继续播放；Dock 点击重新显示。仅 macOS。"""
    if sys.platform != "darwin":
        return
    try:
        from webview.platforms import cocoa

        class HideOnClose(cocoa.BrowserView.WindowDelegate):
            def windowShouldClose_(self, window):
                i = cocoa.BrowserView.get_instance("window", window)
                if i:
                    w = i.pywebview_window

                    def flush():
                        try:
                            w.evaluate_js(momo_app_call("prepareBackgroundFlush"))
                        except Exception as e:
                            diag.log("app", f"background flush failed: {e}")

                    threading.Thread(target=flush, daemon=True,
                                     name="hide-flush").start()
                    w.hide()
                return False

        class ReopenOnDock(cocoa.BrowserView.AppDelegate):
            def applicationShouldHandleReopen_hasVisibleWindows_(self, app, has_visible):
                show()
                return True

        cocoa.BrowserView.WindowDelegate = HideOnClose
        cocoa.BrowserView.AppDelegate = ReopenOnDock
    except Exception as e:
        diag.log("app", f"macOS window behavior install failed: {e}")
