#!/usr/bin/env python3
"""桌面应用运行时生命周期：启动、资源持有、退出与主循环编排。"""
from __future__ import annotations

import queue
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import webview
from webview.menu import Menu, MenuAction

from momo_yomi.config import APP
from momo_yomi.paths import BUNDLE, bootstrap

from momo_player.core import cache_cleanup as CACHE_CLEAN
from momo_player.core import diag
from momo_player.core import jobs as JOBS
from momo_player.core import library as LIB
from momo_player.core import tools as TOOLS
from momo_player.core import vocals as VOC
from momo_player.http.server import make_server

from momo_uta_app import logsetup
from momo_uta_app.api import DesktopApi
from momo_uta_app.desktop_bridge import momo_app_call
from momo_uta_app.quit import QuitCoordinator
from momo_uta_app.window import (
    create_main_window,
    install_macos_window_behavior,
    show_window,
)


@dataclass
class RuntimeResources:
    """已成功创建的运行时句柄；由 stop_runtime() 幂等清理。"""
    lock: object | None = None
    server: object | None = None
    server_started: bool = False
    port: int | None = None
    hotkeys: object | None = None
    indexes_ready: bool = False
    prefetch_started: bool = False
    stopped: bool = False


def _acquire_instance_lock(path: str | Path | None = None):
    """拿 data/app.lock 的非阻塞排他锁；失败说明已有实例。"""
    try:
        import fcntl
    except ImportError:                       # pragma: no cover - macOS target
        return None
    from momo_yomi.paths import APP_LOCK
    p = Path(path) if path is not None else APP_LOCK
    p.parent.mkdir(parents=True, exist_ok=True)
    fh = open(p, "a+", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        return None
    return fh


def _already_running() -> None:
    """短暂提示后自动消失，不要求用户点确认。"""
    try:
        from AppKit import NSAlert, NSApplication, NSModalPanelRunLoopMode
        from Foundation import NSRunLoop, NSTimer
        app = NSApplication.sharedApplication()
        alert = NSAlert.alloc().init()
        alert.setMessageText_("桃歌已经在运行")
        alert.setInformativeText_("请切换到已打开的窗口。")
        alert.addButtonWithTitle_("好")
        timer = NSTimer.timerWithTimeInterval_repeats_block_(
            1.5, False, lambda _t: app.abortModal())
        NSRunLoop.currentRunLoop().addTimer_forMode_(timer, NSModalPanelRunLoopMode)
        app.activateIgnoringOtherApps_(True)
        alert.runModal()
    except Exception:
        print("桃歌已经在运行", file=sys.stderr)


def start_runtime(resources: RuntimeResources) -> None:
    """启动服务与后台预热；失败时由 run_app 的统一 finally 调 stop_runtime。"""
    bootstrap()
    try:
        log_path = logsetup.setup()
    except Exception as e:
        log_path = None
        print(f"日志初始化失败：{e}", file=sys.stderr)
    sys.excepthook = logsetup.log_exception
    if log_path:
        print(f"日志：{log_path}")
    diag.log("app", f"frozen={getattr(sys, 'frozen', False)} exe={sys.executable} bundle={BUNDLE}")
    missing = TOOLS.missing_tools()
    if missing:
        diag.log("tools", "missing: " + ", ".join(missing))
    LIB.load_cache_for_playlists()
    resources.indexes_ready = True
    VOC.cleanup(protected={v.get("uid") for _, v in LIB.snapshot()})
    CACHE_CLEAN.cleanup_startup()

    srv = make_server(0)                     # 随机端口，不占 8766
    resources.server = srv
    resources.port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    # shutdown() 只能在线程实际启动后调用；Thread.start() 失败时留在 False，
    # 让 stop_runtime() 只做 server_close()，避免 BaseServer.shutdown() 死锁。
    resources.server_started = True
    resources.prefetch_started = True
    VOC.start_model_prefetch()               # full 包启动后预热模型文件，不加载推理模型


def stop_runtime(resources: RuntimeResources) -> None:
    """幂等收尾：按既有顺序卸载 hotkey、关服务、停任务、flush 索引、关锁。"""
    if resources.stopped:
        return
    resources.stopped = True

    hotkeys = resources.hotkeys
    resources.hotkeys = None
    if hotkeys is not None:
        try:
            hotkeys.uninstall()
        except Exception as e:
            diag.log("hotkeys", f"uninstall failed: {e}")

    srv = resources.server
    resources.server = None
    if srv is not None:
        if resources.server_started:
            try:
                srv.shutdown()
            except Exception as e:
                diag.log("http", f"shutdown failed: {e}")
        try:
            srv.server_close()
        except Exception as e:
            diag.log("http", f"server close failed: {e}")
    resources.server_started = False

    try:
        pending = JOBS.shutdown()
        if pending:
            diag.log("job", f"shutdown: {len(pending)} canceling worker(s) did not drain")
    except Exception as e:
        diag.log("job", f"shutdown failed: {e}")

    if resources.indexes_ready:
        try:
            LIB.flush_indexes()
        except Exception as e:
            diag.log("library", f"shutdown flush failed: {e}")

    lock = resources.lock
    resources.lock = None
    if lock is not None:
        try:
            lock.close()
        except Exception as e:
            diag.log("app", f"instance lock close failed: {e}")


def install_hotkeys(window, resources: RuntimeResources) -> None:
    """启动热键转发 worker 并安装全局热键；失败不阻塞应用启动。"""
    hotkey_q: "queue.Queue[str]" = queue.Queue()
    hotkey_js = {name: momo_app_call(method) for name, method in
                 (("prev", "mediaPrev"), ("next", "mediaNext"), ("toggle", "mediaToggle"))}

    def hotkey_worker():
        while True:
            name = hotkey_q.get()
            js = hotkey_js.get(name)
            if js:
                try:
                    window.evaluate_js(js)
                except Exception as e:
                    diag.log("hotkeys", f"forward failed: {e}")

    threading.Thread(target=hotkey_worker, daemon=True, name="hotkeys").start()

    def on_hotkey(name):
        # Carbon 回调在主线程；evaluate_js 不能在主线程等自己。排队给单个 worker。
        hotkey_q.put(name)

    try:
        from momo_uta_app import hotkeys as GLOBAL_KEYS
        resources.hotkeys = GLOBAL_KEYS
        hk = GLOBAL_KEYS.install(on_hotkey)
        if hk.get("failed"):
            diag.log("hotkeys", f"registered={hk.get('registered')} failed={hk.get('failed')}")
    except Exception as e:
        diag.log("hotkeys", f"install failed: {e}")


def run_app(demo: bool = False, demo_auto: bool = False, *, zoom: float = 1.0,
            window_size: tuple[int, int] | None = None) -> None:
    lock = _acquire_instance_lock()
    if lock is None:
        _already_running()
        return

    resources = RuntimeResources(lock=lock)
    try:
        start_runtime(resources)

        window_ref: dict = {"window": None}
        quit_coordinator = QuitCoordinator(
            show_window=lambda: show_window(window_ref))
        api = DesktopApi(lambda: window_ref.get("window"), quit_coordinator)
        width, height = window_size or (APP["window_width"], APP["window_height"])
        window = create_main_window(
            api, resources.port, width=width, height=height, zoom=zoom)
        window_ref["window"] = window
        quit_coordinator.attach_window(window)
        install_macos_window_behavior(window_ref, lambda: show_window(window_ref))

        if demo:
            from momo_uta_app import demo as DEMO
            DEMO.install(window, auto=demo_auto)

        install_hotkeys(window, resources)
        window.events.closing += quit_coordinator.on_closing

        def check_update_menu():
            try:
                window.evaluate_js(
                    "window.MomoApp && window.MomoApp.checkUpdate && window.MomoApp.checkUpdate()")
            except Exception as e:
                diag.log("update", f"菜单检查更新失败: {e}")

        webview.start(menu=[
            Menu("__app__", [MenuAction("检查更新…", check_update_menu)]),
            Menu("窗口", [MenuAction("显示窗口", lambda: show_window(window_ref))]),
        ])
    finally:
        stop_runtime(resources)
