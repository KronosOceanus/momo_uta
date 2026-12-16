"""源码演示模式：按步骤驱动现有页面，不参与正常启动。"""
from __future__ import annotations

import threading
import time
from pathlib import Path


_REQUEST_READY = """
if (!window.__MOMO_DEMO_API__) {
    window.dispatchEvent(new Event('momo:request-demo-api'));
}
!!window.__MOMO_DEMO_API__?.isReady();
"""


def install(window, auto: bool = False) -> None:
    script = Path(__file__).with_name("demo_driver.js").read_text(encoding="utf-8")

    def boot():
        for _ in range(120):
            try:
                if window.evaluate_js(_REQUEST_READY):
                    window.evaluate_js(script)
                    if auto:
                        time.sleep(0.3)
                        window.evaluate_js("void document.getElementById('demo-start')?.click()")
                    return
            except Exception:
                # 页面尚未就绪或 evaluate_js 暂不可用；继续轮询。
                pass
            time.sleep(0.2)

    threading.Thread(target=boot, daemon=True).start()
