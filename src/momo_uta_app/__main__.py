#!/usr/bin/env python3
"""桌面应用入口：CLI、启动错误弹窗和 demucs 子进程入口。"""
from __future__ import annotations

import sys

from momo_uta_app.lifecycle import (
    _acquire_instance_lock,
    _already_running,
    run_app,
)
from momo_uta_app.quit import _wait_for_shutdown

__all__ = [
    "_acquire_instance_lock", "_already_running", "_wait_for_shutdown",
    "_run_app", "_run_demucs", "_show_startup_error", "main",
]


def _run_demucs() -> None:
    """full 包内 demucs 子进程入口，不启动窗口。"""
    import importlib
    demucs_main = importlib.import_module("demucs.separate").main
    sys.argv = ["demucs", *sys.argv[2:]]
    demucs_main()


def _show_startup_error(exc: Exception) -> None:
    """启动失败时给用户一个可见出口；日志仍保留完整 traceback。"""
    import traceback
    print(traceback.format_exc(), file=sys.stderr)
    detail = f"{type(exc).__name__}: {exc}"
    try:
        from AppKit import NSAlert, NSApplication
        from momo_yomi.paths import CACHE
        alert = NSAlert.alloc().init()
        alert.setMessageText_("桃歌启动失败")
        alert.setInformativeText_(detail[:1200] + "\n\n日志：" + str(CACHE / "app.log"))
        alert.addButtonWithTitle_("退出")
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        alert.runModal()
    except Exception:
        # 没有 AppKit / 弹窗失败时，上面的 traceback 已输出到 stderr。
        pass


def _run_app(demo: bool = False, demo_auto: bool = False, *, zoom: float = 1.0,
             window_size: tuple[int, int] | None = None) -> None:
    """兼容旧导入路径；实际生命周期在 momo_uta_app.lifecycle。"""
    run_app(demo=demo, demo_auto=demo_auto, zoom=zoom, window_size=window_size)


def main(demo: bool = False, demo_auto: bool = False) -> None:
    try:
        _run_app(demo=demo, demo_auto=demo_auto)
    except Exception as e:
        _show_startup_error(e)
        raise


if __name__ == "__main__":
    # PyInstaller + torch/demucs: 子进程会重新执行本可执行文件。
    # 不先 freeze_support，它们会进入 main()，再开一个窗口。
    import multiprocessing
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == "--momo-demucs":
        _run_demucs()
    else:
        main(demo=("--demo" in sys.argv or "--demo-auto" in sys.argv),
             demo_auto="--demo-auto" in sys.argv)
