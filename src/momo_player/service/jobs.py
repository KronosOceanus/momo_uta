#!/usr/bin/env python3
"""任务编排：把 vocals / match / rebuild 接到统一的 job 表。"""
from __future__ import annotations

import time

from momo_yomi.config import JOB
from ..core import jobs as JOBS
from ..core import library as LIB
from ..core import vocals as VOC
from . import song as SONGS

KINDS = {"vocals", "match", "rebuild"}
MAX_ACTIVE_VOCALS = int(JOB.get("max_active", 2))
MAX_ACTIVE_MATCH = int(JOB.get("max_active_match", 4))
CANCEL_GRACE_S = 5.0


JobBusy = JOBS.Busy


def start(kind: str, uid=None) -> dict:
    kind = str(kind or "")
    if kind not in KINDS:
        raise ValueError("未知任务类型：" + kind)

    if kind == "rebuild":
        key = "library"

        def run_rebuild():
            if not LIB.LAST_MISSING:
                return {"library": len(LIB.snapshot()), "missing": 0, "recovered": 0}
            return LIB.rebuild_library()

        return JOBS.start(kind, key, run_rebuild)

    item = LIB.resolve(uid) if uid is not None else None
    if not item:
        raise ValueError("没有这首歌")
    uid = item.get("uid")

    if kind == "vocals":
        uid = item["uid"]
        audio = item["file"]

        def run_vocals():
            VOC.ensure(uid, audio)
            # 超时由 vocals worker 负责：排队超时/子进程超时会写 failed。
            # 这里只等待真实终态，不再自己宣告超时却留下仍在跑的子进程。
            cancel_since = None
            while True:
                st = VOC.status(uid)
                state = st.get("state")
                if state in ("queued", "running", "canceling"):
                    JOBS.set_stage(state)       # state=运行中的 job，stage=真实队列阶段
                if state == "done":
                    return st
                if state in ("failed", "canceled"):
                    raise VOC.Cancelled(st.get("error") or "已取消")
                if JOBS.cancel_requested():
                    if cancel_since is None:
                        cancel_since = time.monotonic()
                    elif time.monotonic() - cancel_since >= CANCEL_GRACE_S:
                        # VOC 没有在宽限期内进入终态：结束 job，避免永久 canceling。
                        raise VOC.Cancelled("已取消")
                else:
                    cancel_since = None
                time.sleep(float(JOB["vocals_poll_ms"]) / 1000)

        return JOBS.start(kind, uid, run_vocals,
                          cancel=lambda: VOC.cancel(uid),
                          max_active=MAX_ACTIVE_VOCALS)

    def run_match():
        SONGS.lazy_match(item)
        return {"uid": str(uid)}

    return JOBS.start(kind, str(uid), run_match, max_active=MAX_ACTIVE_MATCH)


def active_vocals() -> list[dict]:
    return JOBS.active("vocals")


def cancel_job(job_id: str) -> dict | None:
    return JOBS.cancel(job_id)


def cancel_all_vocals() -> list[dict]:
    return JOBS.cancel_all("vocals")
