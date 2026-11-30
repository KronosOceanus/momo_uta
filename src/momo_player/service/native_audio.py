"""原生音频 helper 的最小 Python 桥。

Swift helper 通过 stdin/stdout JSON 通信；音频解码和输出不经过 WKWebView。
"""
from __future__ import annotations

import atexit
import json
import math
import os
import select
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from ..core import diag
from ..core import library as LIB

_LOCK = threading.RLock()
_PROC: subprocess.Popen | None = None
_SEQ = 0
_TIMEOUT = 2.0

# Commands (including legacy) take _LOCK. The reader and pollers only use
# _EVENT_LOCK, which is never held across pipe I/O, waits or process cleanup.
_EVENT_LOCK = threading.Lock()
_EVENT_CAPACITY = 128
_MAX_FRAME = 64 * 1024
_EVENT_NAMES = frozenset(("state", "current", "engine", "ended", "error"))
_STATE_FIELDS = {
    "state": str, "current": float, "duration": float, "volume": float,
    "rate": float, "pitch": float, "loop": bool, "loop_start": float,
    "loop_end": float, "ended": bool, "engine": bool,
}
# Only forward known static messages. Framework errors can include local paths.
_PUBLIC_ERRORS = frozenset((
    "not loaded", "loop too short", "loop buffer failed", "loop lead-in failed",
    "load failed", "missing path", "audio engine stopped", "native audio operation failed",
))


class NativeAudioError(RuntimeError):
    """带错误类别的原生音频错误；前端据此决定是否恢复。"""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass
class _Pending:
    request_id: int
    command: str
    done: threading.Event = field(default_factory=threading.Event)
    reply: dict | None = None


@dataclass
class _EventProcess:
    proc: subprocess.Popen
    stdin_lock: threading.Lock = field(default_factory=threading.Lock)
    epoch: str = field(default_factory=lambda: uuid.uuid4().hex)
    events: deque = field(default_factory=lambda: deque(maxlen=_EVENT_CAPACITY))
    high_water: int = 0
    dropped_through: int = 0
    load_id: int | None = None
    first_request: int | None = None
    last_request: int | None = None
    pending: _Pending | None = None
    error: NativeAudioError | None = None


_EVENT_PROC: _EventProcess | None = None


def _helper_path() -> Path | None:
    if getattr(sys, "frozen", False):
        p = Path(sys.executable).resolve().parent.parent / "Helpers" / "momo-audio"
        if p.is_file():
            return p
    root = Path(__file__).resolve().parents[3]
    p = root / "dist" / "native" / "momo-audio"
    return p if p.is_file() else None


def _drain_stderr(p: subprocess.Popen) -> None:
    try:
        if not p.stderr:
            return
        for line in iter(p.stderr.readline, ""):
            line = line.rstrip()
            if line:
                diag.log("native", line[:2000])
    except (OSError, ValueError):
        pass
    finally:
        try:
            if p.stderr:
                p.stderr.close()
        except OSError:
            pass


def _start() -> subprocess.Popen:
    global _PROC
    if _PROC and _PROC.poll() is None:
        return _PROC
    helper = _helper_path()
    if not helper:
        raise NativeAudioError("helper_missing", "原生音频 helper 未构建")
    try:
        _PROC = subprocess.Popen(
            [str(helper)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1, close_fds=True)
    except OSError as e:
        raise NativeAudioError("helper_missing", "无法启动原生音频 helper") from e
    threading.Thread(target=_drain_stderr, args=(_PROC,), daemon=True).start()
    return _PROC


def _stop_legacy() -> None:
    global _PROC
    p, _PROC = _PROC, None
    if not p:
        return
    try:
        if p.stdin:
            p.stdin.write('{"cmd":"quit"}\n')
            p.stdin.flush()
    except (OSError, ValueError):
        pass
    try:
        p.wait(timeout=1)
    except subprocess.TimeoutExpired:
        p.terminate()
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    for stream in (p.stdin, p.stdout, p.stderr):
        try:
            if stream:
                stream.close()
        except (OSError, ValueError):
            pass


def _events_enabled() -> bool:
    return os.environ.get("MOMO_AUDIO_EVENTS", "1") == "1"


def _invalidate_events(generation: _EventProcess, error: NativeAudioError) -> bool:
    global _EVENT_PROC
    with _EVENT_LOCK:
        if _EVENT_PROC is not generation:
            return False
        _EVENT_PROC = None
        generation.error = error
        if generation.pending:
            generation.pending.done.set()
        return True


def _reap_events(generation: _EventProcess) -> None:
    # The invalidator alone reaps this process. Only the reader closes stdout.
    p = generation.proc
    try:
        p.kill()
    except ProcessLookupError:
        pass
    p.wait()
    with generation.stdin_lock:
        if p.stdin:
            p.stdin.close()


def _fail_events(generation: _EventProcess, error: NativeAudioError) -> None:
    if _invalidate_events(generation, error):
        _reap_events(generation)


def _stop_events() -> None:
    with _EVENT_LOCK:
        generation = _EVENT_PROC
    if generation is not None:
        _fail_events(generation, NativeAudioError("helper_dead", "原生音频 helper 已停止"))


def _stop() -> None:
    with _LOCK:
        _stop_events()
        _stop_legacy()


atexit.register(_stop)


def _bad_frame() -> None:
    raise NativeAudioError("helper_bad_response", "原生音频 helper 返回非法事件协议数据")


def _request_id(value) -> bool:
    return type(value) is int and value > 0


def _public_error(value) -> str:
    if isinstance(value, str) and value in _PUBLIC_ERRORS:
        return value
    return "原生音频操作失败"


def _public_state(frame: dict) -> dict:
    state = {}
    for key, expected in _STATE_FIELDS.items():
        if key not in frame:
            continue
        value = frame[key]
        if expected is float:
            if type(value) not in (int, float) or not math.isfinite(value):
                _bad_frame()
        elif type(value) is not expected:
            _bad_frame()
        if key == "state" and value not in ("playing", "paused", "ended"):
            _bad_frame()
        state[key] = value
    return state


def _accept_frame(generation: _EventProcess, frame: dict) -> None:
    if not isinstance(frame, dict) or type(frame.get("v")) is not int or frame["v"] != 1:
        _bad_frame()
    seq = frame.get("seq")
    if not _request_id(seq) or "load_id" not in frame:
        _bad_frame()
    load_id = frame["load_id"]
    if load_id is not None and not _request_id(load_id):
        _bad_frame()
    public = _public_state(frame)

    with _EVENT_LOCK:
        if _EVENT_PROC is not generation:
            return
        if seq != generation.high_water + 1:
            _bad_frame()
        kind = frame.get("type")
        pending = generation.pending
        if kind == "reply":
            request_id = frame.get("id")
            ok = frame.get("ok")
            if (pending is None or pending.reply is not None or not _request_id(request_id)
                    or request_id != pending.request_id or type(ok) is not bool):
                _bad_frame()
            if pending.command == "load":
                allowed = (request_id,) if ok else (None, generation.load_id)
            else:
                allowed = (generation.load_id,)
            if load_id not in allowed:
                _bad_frame()
            generation.load_id = load_id
            generation.high_water = seq
            pending.reply = {"id": request_id, "ok": ok, **public,
                             "ipc": {"v": 1, "epoch": generation.epoch,
                                     "seq": seq, "load_id": load_id}}
            if not ok:
                pending.reply["error"] = _public_error(frame.get("error"))
            pending.done.set()
        elif kind == "event":
            event = frame.get("event")
            if not isinstance(event, str) or event not in _EVENT_NAMES:
                _bad_frame()
            cause_id = frame.get("cause_id")
            if "cause_id" in frame and (not _request_id(cause_id)
                    or generation.first_request is None
                    or not generation.first_request <= cause_id <= generation.last_request):
                _bad_frame()
            # A load may emit its first state before replying. All other commands
            # retain the active load, including stop.
            allowed = (generation.load_id,)
            if pending and pending.command == "load" and pending.reply is None:
                allowed += (pending.request_id, None)
            if load_id not in allowed:
                _bad_frame()
            record = {"v": 1, "type": "event", "seq": seq, "event": event,
                      "load_id": load_id, **public}
            if cause_id is not None:
                record["cause_id"] = cause_id
            if event == "error":
                record["error"] = _public_error(frame.get("error"))
                if frame.get("code") == "native_engine_stopped":
                    record["code"] = "native_engine_stopped"
            if event == "engine" and type(frame.get("running")) is bool:
                record["running"] = frame["running"]
            if len(generation.events) == generation.events.maxlen:
                generation.dropped_through = generation.events[0]["seq"]
            generation.events.append(record)
            generation.high_water = seq
        else:
            _bad_frame()


def _read_events(generation: _EventProcess) -> None:
    stdout = generation.proc.stdout
    try:
        with stdout:
            while True:
                line = stdout.readline(_MAX_FRAME + 1)
                if not line:
                    raise NativeAudioError("helper_dead", "原生音频 helper 已退出")
                if len(line) > _MAX_FRAME or not line.endswith("\n"):
                    _bad_frame()
                _accept_frame(generation, json.loads(line))
    except NativeAudioError as error:
        _fail_events(generation, error)
    except (ValueError, OverflowError, RecursionError):
        _fail_events(generation, NativeAudioError("helper_bad_response",
                                                 "原生音频 helper 返回非法 JSON"))
    except OSError:
        _fail_events(generation, NativeAudioError("helper_dead", "原生音频 helper 管道已关闭"))


def _start_events() -> _EventProcess:
    global _EVENT_PROC
    with _EVENT_LOCK:
        if _EVENT_PROC is not None:
            return _EVENT_PROC
    helper = _helper_path()
    if not helper:
        raise NativeAudioError("helper_missing", "原生音频 helper 未构建")
    try:
        p = subprocess.Popen(
            [str(helper), "--events-v1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, encoding="utf-8", bufsize=1, close_fds=True)
    except OSError as e:
        raise NativeAudioError("helper_missing", "无法启动原生音频 helper") from e
    generation = _EventProcess(p)
    try:
        os.set_blocking(p.stdin.fileno(), False)
    except OSError as e:
        _reap_events(generation)
        p.stdout.close()
        p.stderr.close()
        raise NativeAudioError("helper_missing", "原生音频 helper 管道不可用") from e
    with _EVENT_LOCK:
        _EVENT_PROC = generation
    threading.Thread(target=_drain_stderr, args=(p,), daemon=True).start()
    threading.Thread(target=_read_events, args=(generation,), daemon=True).start()
    return generation


def _write_event_request(generation: _EventProcess, request: bytes, deadline: float) -> bool:
    remaining = memoryview(request)
    with generation.stdin_lock:
        fd = generation.proc.stdin.fileno()
        while remaining:
            wait = deadline - time.monotonic()
            if wait <= 0 or not select.select([], [fd], [], wait)[1]:
                return False
            try:
                size = os.write(fd, remaining)
            except BlockingIOError:
                continue
            remaining = remaining[size:]
    return True


def _cmd_events(payload: dict) -> dict:
    global _SEQ
    request_id = _SEQ + 1
    req = (json.dumps({**payload, "id": request_id}, allow_nan=False) + "\n").encode("ascii")
    if len(req) > _MAX_FRAME:
        raise ValueError("原生音频请求过大")
    generation = _start_events()
    with _EVENT_LOCK:
        if generation.error:
            raise generation.error
        _SEQ = request_id
        pending = _Pending(request_id, payload["cmd"])
        if generation.first_request is None:
            generation.first_request = request_id
        generation.last_request = request_id
        generation.pending = pending
    deadline = time.monotonic() + _TIMEOUT
    try:
        sent = _write_event_request(generation, req, deadline)
    except (OSError, ValueError) as e:
        with _EVENT_LOCK:
            error = generation.error
        if error is None:
            error = NativeAudioError("helper_dead", "原生音频 helper 管道已关闭")
            _fail_events(generation, error)
        raise error from e

    if not sent or not pending.done.wait(max(0, deadline - time.monotonic())):
        error = NativeAudioError("helper_timeout", "原生音频 helper 超时")
        _fail_events(generation, error)
        raise error
    with _EVENT_LOCK:
        generation.pending = None
        reply = pending.reply
        error = generation.error
    if reply is None:
        assert error is not None
        raise error
    if not reply["ok"]:
        raise NativeAudioError("native_error", reply["error"])
    return reply


def _poll_events(req: dict) -> dict:
    epoch, after = req.get("epoch"), req.get("after")
    if not isinstance(epoch, str) or type(after) is not int or after < 0:
        raise NativeAudioError("invalid_cursor", "原生音频事件游标无效")
    if not _events_enabled():
        raise NativeAudioError("events_disabled", "原生音频事件未启用")
    with _EVENT_LOCK:
        generation = _EVENT_PROC
        if generation is None:
            return {"ok": True, "epoch": None, "reset": True, "events": [], "cursor": 0}
        cursor = generation.high_water
        reset = epoch != generation.epoch or not generation.dropped_through <= after <= cursor
        # Send the whole bounded window, so advancing to the high water never
        # skips an event. Replies count towards the cursor and occupy no slots.
        events = [] if reset else [dict(event) for event in generation.events
                                   if event["seq"] > after]
        return {"ok": True, "epoch": generation.epoch, "reset": reset,
                "events": events, "cursor": cursor}


def _cmd_legacy(payload: dict) -> dict:
    global _SEQ
    with _LOCK:
        p = _start()
        if not p.stdin or not p.stdout:
            raise NativeAudioError("helper_missing", "原生音频 helper 管道不可用")
        _SEQ += 1
        req = dict(payload)
        req["id"] = _SEQ
        p.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        p.stdin.flush()
        ready, _, _ = select.select([p.stdout], [], [], _TIMEOUT)
        if not ready:
            _stop()
            raise NativeAudioError("helper_timeout", "原生音频 helper 超时")
        line = p.stdout.readline()
        if not line:
            _stop()
            raise NativeAudioError("helper_dead", "原生音频 helper 已退出")
        try:
            out = json.loads(line)
        except json.JSONDecodeError as e:
            _stop()
            raise NativeAudioError("helper_bad_response",
                                   "原生音频 helper 返回非法 JSON") from e
        if "id" in out and out.get("id") != req["id"]:
            _stop()
            raise NativeAudioError("helper_bad_response", "原生音频响应 id 不匹配")
        if not out.get("ok"):
            raise NativeAudioError("native_error", _public_error(out.get("error")))
        out.pop("path", None)
        return out


def _cmd(payload: dict) -> dict:
    with _LOCK:
        if _events_enabled():
            _stop_legacy()
            return _cmd_events(payload)
        _stop_events()
        return _cmd_legacy(payload)


def _resolve(src: str) -> str:
    """只接受 /audio/<uid>；不把任意路径暴露给前端。"""
    src = str(src or "")
    if src.startswith("/audio/"):
        u = urlsplit(src)
        uid = unquote(u.path[len("/audio/"):])
        item = LIB.resolve(uid)
        if not item:
            raise KeyError("歌曲已不可用")
        return str(item["file"])
    raise KeyError("原生音频只接受 /audio/<uid> 地址")


def action(req: dict) -> dict:
    act = str(req.get("action") or "status")
    if act == "events":
        return _poll_events(req)
    if act == "load":
        out = _cmd({"cmd": "load", "path": _resolve(req.get("src"))})
    elif act == "play":
        out = _cmd({"cmd": "play"})
    elif act == "pause":
        out = _cmd({"cmd": "pause"})
    elif act == "seek":
        out = _cmd({"cmd": "seek", "seconds": float(req.get("seconds") or 0)})
    elif act == "volume":
        out = _cmd({"cmd": "volume", "value": float(req.get("value") or 0)})
    elif act == "transform":
        out = _cmd({"cmd": "transform",
                    "rate": float(req.get("rate") or 1),
                    "key": int(req.get("key") or 0)})
    elif act == "loop":
        payload = {"cmd": "loop",
                   "start": float(req.get("start") or 0),
                   "end": float(req.get("end") or 0)}
        if req.get("from") is not None:
            payload["from"] = float(req.get("from") or 0)
        out = _cmd(payload)
    elif act == "clear_loop":
        out = _cmd({"cmd": "clear_loop"})
    elif act == "status":
        out = _cmd({"cmd": "status"})
    elif act == "stop":
        out = _cmd({"cmd": "stop"})
    else:
        return {"ok": False, "error": "未知原生音频动作"}
    return {"ok": True, **out}


