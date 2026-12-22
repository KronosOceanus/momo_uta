#!/usr/bin/env python3
"""人声分离：demucs 两轨模式跑一次，缓存 16k 单声道人声 + 元数据。

只做三件事：
  1. 队列化调用 demucs（串行，一条一条跑）
  2. 把 vocals.wav 转成 16k 单声道（波形与判定只用它）
  3. 算"有没有人声"的指标，写进 meta.json
"""
from __future__ import annotations

import array
import importlib.util
import math
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from queue import Queue

from momo_yomi.config import VC
from . import diag
from . import fsio as FS
from . import media as MEDIA
from . import tools as TOOLS
from momo_yomi.paths import VOCALS

TMP_ROOT = VOCALS.parent / "tmp" / "vocals"
MODEL = VC["model"]
MIN_RATIO = VC["ratio_min"]          # 有唱帧占比超过它 → 认为有人声
FRAME = VC["frame_sec"]              # VAD 帧长（秒）
SAMPLE_RATE = VC["sample_rate"]

_ACTIVE = frozenset({"queued", "running", "canceling"})
_lock = threading.RLock()
_worker: threading.Thread | None = None


class Cancelled(RuntimeError):
    """用户或任务编排主动取消，不是分离失败。"""


class SeparationTimeout(RuntimeError):
    """排队或子进程超出人声分离预算。"""

    code = "timeout"


class AudioChanged(RuntimeError):
    """The input no longer matches the file this execution started with."""

    code = "audio_changed"


class Ticket:
    """同一 uid 的一次执行；等待方持有它直到观察到该次终态。"""

    def __init__(self, uid: str, begin_commit=None):
        self._uid = uid
        self._begin_commit = begin_commit
        self._queued_at = time.monotonic()
        self._cancel = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._committed = False
        self._state = {"state": "queued", "since": time.time()}


_queue: Queue[tuple[Ticket, str]] = Queue()
_states: dict[str, Ticket] = {}

# Demucs 4.1 prefers the Hugging Face checkpoint repo and can fall back to the
# legacy torch hub cache. Prefetch only downloads cache files; it must not import
# torch or construct the separation model on the UI startup path.
_MODEL_REPO = "adefossez/HTDemucs"
_MODEL_FILES = ("htdemucs.yaml", "955717e8.safetensors")
_MODEL_TORCH_FILES = ("955717e8-8726e21a.th",)
_MODEL_LOCK = threading.RLock()
_MODEL_STATUS: dict[str, object] = {"state": "idle", "error": None, "updated": time.time()}
_MODEL_EVENT = threading.Event()
_MODEL_EVENT.set()
_MODEL_THREAD: threading.Thread | None = None


def _model_prefetch_supported() -> bool:
    if MODEL != "htdemucs":
        return False
    try:
        return importlib.util.find_spec("demucs") is not None
    except (ImportError, ValueError):
        return False


def _model_cached() -> bool:
    """Check known model caches without importing torch/demucs."""
    try:
        from huggingface_hub import try_to_load_from_cache
        hf_cached = all(
            isinstance(path, str) and Path(path).is_file()
            for filename in _MODEL_FILES
            for path in (try_to_load_from_cache(_MODEL_REPO, filename),)
        )
        if hf_cached:
            return True
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        # optional huggingface_hub lookup failure falls back to TORCH_HOME.
        pass
    torch_home = Path(os.environ.get("TORCH_HOME") or (Path.home() / ".cache" / "torch"))
    checkpoints = torch_home / "hub" / "checkpoints"
    return any((checkpoints / filename).is_file() for filename in _MODEL_TORCH_FILES)


def _set_hf_endpoint() -> None:
    endpoint = VC.get("hf_endpoint")
    if endpoint:
        os.environ.setdefault("HF_ENDPOINT", str(endpoint))


def _download_model() -> None:
    _set_hf_endpoint()
    from huggingface_hub import hf_hub_download
    for filename in _MODEL_FILES:
        hf_hub_download(repo_id=_MODEL_REPO, filename=filename)


def _model_set_state(state: str, *, error: str | None = None) -> None:
    with _MODEL_LOCK:
        _MODEL_STATUS.update(state=state, error=error[:300] if error else None,
                             updated=time.time())


def _model_mark_ready_after_use() -> None:
    """A successful Demucs run proves the model is usable after prefetch failed."""
    with _MODEL_LOCK:
        if _MODEL_STATUS.get("state") != "unavailable":
            _MODEL_STATUS.update(state="ready", error=None, updated=time.time())


def _run_model_prefetch() -> None:
    try:
        _set_hf_endpoint()
        if _model_cached():
            _model_set_state("ready")
            return
        _model_set_state("downloading")
        _download_model()
        _model_set_state("ready")
    except Exception as exc:
        diag.log("vocals.model", f"prefetch failed: {exc}")
        _model_set_state("failed", error=str(exc))
    finally:
        _MODEL_EVENT.set()


def model_prefetch_status() -> dict:
    """Return the model preparation state for the startup status chip."""
    with _MODEL_LOCK:
        status = dict(_MODEL_STATUS)
    available = installed()
    return {**status, "available": available,
            "reason": None if available else "no_demucs",
            "modelState": status.get("state", "idle")}


def start_model_prefetch() -> dict:
    """Start one background model download after startup; never block the UI."""
    global _MODEL_THREAD
    if not _model_prefetch_supported():
        _model_set_state("unavailable")
        _MODEL_EVENT.set()
        return model_prefetch_status()
    with _MODEL_LOCK:
        if _MODEL_STATUS.get("state") in ("checking", "downloading", "ready", "unavailable"):
            return dict(_MODEL_STATUS)
        if _MODEL_THREAD is not None and _MODEL_THREAD.is_alive():
            return dict(_MODEL_STATUS)
        _MODEL_STATUS.update(state="checking", error=None, updated=time.time())
        _MODEL_EVENT.clear()
        _MODEL_THREAD = threading.Thread(target=_run_model_prefetch, daemon=True,
                                         name="vocals-model-prefetch")
        _MODEL_THREAD.start()
        return dict(_MODEL_STATUS)


def wait_model_prefetch(*, cancel_requested=lambda: False,
                        timeout: float | None = None) -> None:
    """Wait for the shared prefetch, bounded by the vocals run budget."""
    event = _MODEL_EVENT
    deadline = time.monotonic() + (float(VC["run_timeout_s"]) if timeout is None else max(0, timeout))
    while not event.is_set():
        if cancel_requested():
            raise Cancelled()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SeparationTimeout("等待人声模型准备超时")
        event.wait(min(0.1, remaining))
    if cancel_requested():
        raise Cancelled()


def paths(uid: str) -> tuple[Path, Path, Path]:
    d = VOCALS / uid
    return d, d / "vocals.wav", d / "meta.json"


def _generation_name(value: object) -> bool:
    return (isinstance(value, str) and 16 <= len(value) <= 64
            and all(c in "0123456789abcdef" for c in value))


def cache_files(uid: str, metadata: dict | None = None) -> dict | None:
    """Return validated files from the sole readable schema-2 cache generation."""
    metadata = meta(uid) if metadata is None else metadata
    if not isinstance(metadata, dict) or metadata.get("schema") != 2:
        return None
    generation = metadata.get("cache_generation")
    files = metadata.get("files")
    if not _generation_name(generation) or not isinstance(files, dict):
        return None
    if metadata.get("has_vocals") is False:
        return {} if metadata.get("has_accompaniment") is False and not files else None
    if metadata.get("has_vocals") is not True or metadata.get("has_accompaniment") is not True:
        return None
    expected = {
        "vocals": f"vocals-{generation}.wav",
        "accompaniment": f"accompaniment-{generation}.wav",
    }
    if files != expected:
        return None
    if metadata.get("accompaniment") != {"format": "wav", "sample_rate": 44100, "channels": 2}:
        return None
    raw_directory = VOCALS / str(uid)
    try:
        if raw_directory.is_symlink():
            return None
        root = VOCALS.resolve()
        directory = raw_directory.resolve()
        if directory.parent != root:
            return None
    except (OSError, RuntimeError):
        return None
    out = {}
    for key, filename in expected.items():
        path = directory / filename
        try:
            st = path.lstat()
            if path.is_symlink() or not path.is_file() or st.st_size <= 0:
                return None
            if path.resolve().parent != directory:
                return None
        except OSError:
            return None
        out[key] = path
    return out


def cache_state(uid: str) -> str:
    """Return none, ready, pure or invalid for the cache currently on disk."""
    cached = meta(str(uid))
    if cached is None:
        return "none"
    files = cache_files(str(uid), cached)
    if files is None:
        return "invalid"
    return "pure" if not files else "ready"


def _touch(uid: str, m: dict) -> None:
    try:
        with _lock:
            _, _, mp = paths(uid)
            current = FS.read_json(mp, None)
            if (not isinstance(current, dict)
                    or current.get("cache_generation") != m.get("cache_generation")
                    or current.get("schema") != 2):
                return
            current["last_used"] = int(time.time())
            FS.atomic_write_json(mp, current, indent=1)
    except (OSError, TypeError, ValueError):
        pass


def meta(uid: str) -> dict | None:
    _, _, m = paths(uid)
    out = FS.read_json(m, None)
    return out if isinstance(out, dict) else None


def _snapshot(ticket: Ticket, uid: str, *, include_ticket: bool = False) -> dict:
    with _lock:
        st = dict(ticket._state)
    st["uid"] = uid
    if include_ticket:
        st["ticket"] = ticket
    return st


def status(uid: str, ticket: Ticket | None = None) -> dict:
    uid = str(uid)
    with _lock:
        current = _states.get(uid)
        if ticket is not None:
            return _snapshot(ticket, uid)
        if current and current._state["state"] in _ACTIVE:
            return _snapshot(current, uid)
        cached = meta(uid)
        if cached is not None and cache_files(uid, cached) is not None:
            return {"state": "done", **cached, "uid": uid}
        if cached is not None:
            return {"state": "none", "cache_state": "invalid", "uid": uid}
        return (_snapshot(current, uid) if current else {"state": "none", "uid": uid})


def ensure(uid: str, audio: str, *, begin_commit=None) -> dict:
    """Return cache or ensure one ticketed run.

    ``begin_commit`` is bound only when this call creates a new ticket; it is
    called by that worker under the VOC lock immediately before cache publish.
    Existing shared tickets retain their original callback. Cached completions
    do not invoke it. A canceling run returns status only: retry ensure() once
    the old run and its cleanup have finished, without joining its ticket.
    """
    uid = str(uid)
    with _lock:
        current = _states.get(uid)
        if current and current._state["state"] in _ACTIVE:
            return _snapshot(current, uid, include_ticket=current._state["state"] != "canceling")
        cached = meta(uid)
        if cached is not None and cache_files(uid, cached) is not None:
            _touch(uid, cached)
            return {"state": "done", **cached, "uid": uid}
        ticket = Ticket(uid, begin_commit=begin_commit)
        _states[uid] = ticket
        _queue.put((ticket, str(audio)))
        _start_worker()
        return _snapshot(ticket, uid, include_ticket=True)


def active() -> list[dict]:
    with _lock:
        return [_snapshot(ticket, uid) for uid, ticket in _states.items()
                if ticket._state["state"] in _ACTIVE]


def _is_canceled(uid: str | None, ticket: Ticket | None = None) -> bool:
    if ticket is None:
        return False
    return ticket._cancel.is_set()


def _kill_proc(ticket: Ticket | None, process: subprocess.Popen | None = None) -> None:
    p = process or (ticket._proc if ticket else None)
    if not p:
        return
    try:
        if os.name == "posix":
            os.killpg(p.pid, signal.SIGKILL)
        else:
            p.kill()
    except OSError:
        try:
            p.kill()
        except OSError:
            pass


def cancel(uid: str, include_running: bool = True,
           ticket: Ticket | None = None) -> dict:
    """Cancel one uid or the supplied execution ticket; never a later retry."""
    uid = str(uid)
    with _lock:
        current = _states.get(uid)
        selected = ticket or current
        if selected is None or selected._uid != uid:
            return {"ok": True, "uid": uid, "state": "none"}
        if ticket is None and selected is not current:
            return _snapshot(selected, uid)
        state = selected._state["state"]
        if state not in _ACTIVE or selected._committed:
            return {"ok": True, **_snapshot(selected, uid)}
        if state == "running" and not include_running:
            return {"ok": False, **_snapshot(selected, uid), "error": "任务正在执行"}
        selected._cancel.set()
        if state == "queued":
            selected._state = {"state": "canceled", "error": "已取消",
                               "error_code": "canceled", "since": time.time()}
            return {"ok": True, **_snapshot(selected, uid)}
        selected._state = {"state": "canceling", "since": time.time()}
        proc = selected._proc
    if proc:
        _kill_proc(selected)
    return {"ok": True, **_snapshot(selected, uid)}


def cancel_all(include_running: bool = True) -> list[dict]:
    with _lock:
        tickets = [(u, t) for u, t in _states.items()
                   if t._state["state"] in _ACTIVE]
    return [cancel(u, include_running=include_running, ticket=t)
            for u, t in tickets]


def _discard_outputs(uid: str) -> None:
    # Results are staged under TMP_ROOT and published as a new generation only
    # after the final cancellation checkpoint. Never remove a previously
    # committed generation while handling cancellation.
    return


def _start_worker() -> None:
    global _worker
    if _worker and _worker.is_alive():
        return
    _worker = threading.Thread(target=_run, daemon=True, name="vocals")
    _worker.start()


def _finish(ticket: Ticket, state: str, *, error: str | None = None,
            error_code: str | None = None) -> None:
    uid = ticket._uid
    with _lock:
        if ticket._cancel.is_set() and state == "done":
            _discard_outputs(uid)
            state, error, error_code = "canceled", "已取消", "canceled"
        snap = {"state": state, "since": time.time()}
        if error is not None:
            snap["error"] = error[:300]
        if error_code:
            snap["error_code"] = error_code
        ticket._state = snap
        if _states.get(uid) is ticket:
            _states[uid] = ticket


def _run() -> None:
    while True:
        ticket, audio = _queue.get()
        uid = ticket._uid
        with _lock:
            if _states.get(uid) is not ticket or ticket._state["state"] != "queued":
                _queue.task_done()
                continue
            canceled = ticket._cancel.is_set()
            expired = time.monotonic() - ticket._queued_at > float(VC["queue_timeout_s"])
            if not canceled and not expired:
                ticket._state = {"state": "running", "since": time.time()}
        if canceled or expired:
            if canceled:
                _discard_outputs(uid)
                _finish(ticket, "canceled", error="已取消", error_code="canceled")
            else:
                _finish(ticket, "failed", error="人声分离排队超时", error_code="timeout")
            _queue.task_done()
            continue
        try:
            _separate(uid, audio, ticket=ticket)
            final = ("done", None, None)
        except Cancelled as e:
            final = ("canceled", str(e) or "已取消", "canceled")
        except Exception as e:
            canceled = ticket._cancel.is_set() or getattr(e, "code", None) == "canceled"
            final = (("canceled", str(e) or "已取消", "canceled") if canceled
                     else ("failed", str(e), getattr(e, "code", None)))
        if ticket._cancel.is_set() or final[0] == "canceled":
            _discard_outputs(uid)
            final = ("canceled", final[1] or "已取消", "canceled")
        _finish(ticket, final[0], error=final[1], error_code=final[2])
        _queue.task_done()


def installed() -> bool:
    try:
        import importlib
        importlib.import_module("demucs")
        return True
    except (ImportError, OSError):
        return bool(TOOLS.find_tool("demucs", "MOMO_DEMUCS"))


def _demucs_cmd() -> list[str]:
    """打包后不能再用 python -m demucs；全量包走 app 子命令，薄壳走外部命令。"""
    diag.log("vocals", f"demucs resolve frozen={getattr(sys, 'frozen', False)} exe={sys.executable}")
    try:
        import importlib
        importlib.import_module("demucs")
        if getattr(sys, "frozen", False):
            return [sys.executable, "--momo-demucs"]
    except (ImportError, OSError):
        pass
    found = TOOLS.find_tool("demucs", "MOMO_DEMUCS")
    if found:
        return [found]
    return [sys.executable, "-m", "demucs"]


def _run_process(cmd: list[str], *, timeout: float, env: dict | None = None,
                 timeout_message: str = "人声分离执行超时", uid: str | None = None,
                 ticket: Ticket | None = None):
    """Run an isolated process group; always terminate and reap before return."""
    if _is_canceled(uid, ticket):
        raise Cancelled()
    with tempfile.TemporaryFile(mode="w+t") as out_file, tempfile.TemporaryFile(mode="w+t") as err_file:
        p = subprocess.Popen(cmd, stdout=out_file, stderr=err_file, text=True,
                             env=env, start_new_session=(os.name == "posix"))
        if ticket:
            ticket._proc = p
        try:
            if _is_canceled(uid, ticket):
                _kill_proc(ticket)
            try:
                p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                _kill_proc(ticket, p)
                p.wait()
                if _is_canceled(uid, ticket):
                    raise Cancelled()
                raise SeparationTimeout(timeout_message)
            if _is_canceled(uid, ticket):
                raise Cancelled()
            out_file.seek(0)
            err_file.seek(0)
            return subprocess.CompletedProcess(cmd, p.returncode, out_file.read(), err_file.read())
        finally:
            if p.poll() is None:
                _kill_proc(ticket, p)
                p.wait()
            if ticket and ticket._proc is p:
                ticket._proc = None


def _input_version(audio: str) -> tuple[int, ...]:
    st = os.stat(audio)
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _publish(directory: Path, meta_path: Path, staged: dict, metadata: dict) -> None:
    """Publish immutable generation files, then atomically switch meta.json."""
    generation = metadata["cache_generation"]
    destinations = {
        "vocals": directory / f"vocals-{generation}.wav",
        "accompaniment": directory / f"accompaniment-{generation}.wav",
    }
    published = []
    try:
        if metadata["has_vocals"]:
            for key in ("vocals", "accompaniment"):
                os.replace(staged[key], destinations[key])
                published.append(destinations[key])
        FS.atomic_write_json(meta_path, metadata, indent=1)
    except Exception:
        for path in published:
            try:
                path.unlink()
            except OSError:
                pass
        raise


def _separate(uid: str, audio: str, *, ticket: Ticket | None = None) -> dict:
    if not installed():
        raise RuntimeError("未安装 demucs（pip install demucs）")
    try:
        version = _input_version(audio)
    except FileNotFoundError as exc:
        raise MEDIA.MediaError("input_missing", "音频文件不存在") from exc

    def require_current():
        try:
            current = _input_version(audio)
        except OSError as exc:
            raise AudioChanged("音频文件已变更") from exc
        if current != version:
            raise AudioChanged("音频文件已变更")

    d, _legacy_wav, meta_path = paths(uid)
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="job-", dir=TMP_ROOT))
    try:
        d.mkdir(parents=True, exist_ok=True)
        backend = TOOLS.selected_media_backend()
        native_backend = backend in {"native", "auto"}
        timeout = float(VC["run_timeout_s"])

        def canceled():
            return _is_canceled(uid, ticket)

        def convert(native, external, src, dst, *, timeout_message, **kwargs):
            try:
                try:
                    native(src, dst, timeout=timeout, cancel_requested=canceled, **kwargs)
                except MEDIA.MediaError as error:
                    if canceled() or backend != "auto" or error.code != "unsupported_format":
                        raise
                    ffmpeg = TOOLS.external_ffmpeg()
                    if not ffmpeg:
                        raise MEDIA.MediaError(
                            "unsupported_format",
                            "该格式不受原生解码支持；请配置 bundle 外的 MOMO_FFMPEG 后重试",
                            error.diagnostic,
                        ) from error
                    if canceled():
                        raise Cancelled() from error
                    require_current()
                    external(ffmpeg, src, dst, timeout=timeout, cancel_requested=canceled, **kwargs)
            except MEDIA.MediaError as error:
                if error.code == "cancelled" or canceled():
                    raise Cancelled() from error
                if error.code == "timeout":
                    raise SeparationTimeout(timeout_message) from error
                raise

        demucs_input = audio
        if native_backend:
            staged_input = tmp / "input.wav"
            input_timeout_message = "人声分离输入转码超时"
            try:
                info = MEDIA.probe(audio, timeout=min(20.0, timeout), cancel_requested=canceled)
            except MEDIA.MediaError as error:
                if error.code == "cancelled" or canceled():
                    raise Cancelled() from error
                if error.code == "timeout":
                    raise SeparationTimeout(input_timeout_message) from error
                # `probe` is native-only. In auto mode, an unsupported native
                # container may still be readable by the explicitly configured
                # external FFmpeg. Skip the native duration preflight in that
                # case; the conversion below will validate the actual file.
                if (error.code == "unsupported_format" and backend == "auto"
                        and TOOLS.external_ffmpeg()):
                    info = None
                else:
                    raise
            if canceled():
                raise Cancelled()
            require_current()
            if info is not None:
                required = MEDIA.estimate_demucs_space(info["duration"])
                if shutil.disk_usage(tmp).free < required:
                    raise MEDIA.MediaError(
                        "insufficient_space",
                        f"人声分离空间不足（需要约 {required // (1024 * 1024)} MiB）",
                    )
            convert(MEDIA.to_wav, MEDIA.to_wav_external, audio, staged_input,
                    timeout_message=input_timeout_message, rate=44_100, channels=2)
            if canceled():
                raise Cancelled()
            if not staged_input.is_file():
                raise MEDIA.MediaError("output_failed", "媒体转码未生成标准输入 WAV")
            demucs_input = str(staged_input)

        require_current()
        wait_model_prefetch(cancel_requested=canceled)
        cmd = _demucs_cmd() + ["--two-stems=vocals",
                                "-n", MODEL, "-o", str(tmp), demucs_input]
        env = dict(os.environ)
        if native_backend:
            # Demucs/FFmpeg creates large f32le intermediates via tempfile; keep
            # them on the same volume whose free space was checked above.
            env["TMPDIR"] = str(tmp)
        env.setdefault("HF_ENDPOINT", VC["hf_endpoint"])   # 国内直连 HF 会卡住
        r = _run_process(cmd, env=env, timeout=float(VC["run_timeout_s"]),
                         timeout_message="人声分离执行超时", uid=uid, ticket=ticket)
        if _is_canceled(uid, ticket):
            raise Cancelled()
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout or "demucs 失败")[-400:])
        _model_mark_ready_after_use()

        src = next(tmp.rglob("vocals.wav"), None) or next(tmp.rglob("vocals.*"), None)
        if not src:
            raise RuntimeError("demucs 没有产出 vocals 文件")
        accompaniment_src = next(tmp.rglob("no_vocals.wav"), None)
        if not accompaniment_src:
            raise RuntimeError("demucs 没有产出 no_vocals.wav")

        if _is_canceled(uid, ticket):
            raise Cancelled()
        staged_wav = tmp / "vocals-16k.wav"
        if native_backend:
            try:
                convert(MEDIA.to_mono_16k, MEDIA.to_mono_16k_external, src, staged_wav,
                        timeout_message="人声分离转码超时")
            except MEDIA.MediaError as error:
                raise RuntimeError(f"媒体转码失败 [{error.code}]: {error}") from error
        else:
            ffmpeg = TOOLS.find_tool("ffmpeg", "MOMO_FFMPEG")
            if not ffmpeg:
                raise RuntimeError("未找到 ffmpeg，请安装或设置 MOMO_FFMPEG")
            r = _run_process([ffmpeg, "-y", "-v", "quiet", "-i", str(src),
                              "-ac", "1", "-ar", str(SAMPLE_RATE), str(staged_wav)],
                             timeout=float(VC["run_timeout_s"]),
                             timeout_message="人声分离转码超时", uid=uid, ticket=ticket)
            if _is_canceled(uid, ticket):
                raise Cancelled()
            if r.returncode != 0 or not staged_wav.is_file():
                raise RuntimeError("转 16k 单声道失败")

        if not staged_wav.is_file():
            raise RuntimeError("转 16k 单声道失败")

        # Demucs output is normally 44.1 kHz stereo, but the cache contract is
        # explicit. Probe first and convert only when required; duration is
        # intentionally not compared with the original per product decision.
        try:
            accompaniment_info = MEDIA.probe(
                str(accompaniment_src), timeout=min(20.0, timeout),
                cancel_requested=canceled)
        except MEDIA.MediaError as error:
            if error.code == "cancelled" or canceled():
                raise Cancelled() from error
            raise RuntimeError(f"伴奏 probe 失败 [{error.code}]: {error}") from error
        staged_accompaniment = tmp / "accompaniment-44k-stereo.wav"
        if (int(accompaniment_info["sampleRate"]) == 44_100
                and accompaniment_info["channels"] == 2):
            shutil.copyfile(accompaniment_src, staged_accompaniment)
        elif native_backend:
            try:
                convert(MEDIA.to_wav, MEDIA.to_wav_external,
                        accompaniment_src, staged_accompaniment,
                        timeout_message="伴奏转码超时", rate=44_100, channels=2)
            except MEDIA.MediaError as error:
                if error.code == "cancelled" or canceled():
                    raise Cancelled() from error
                raise RuntimeError(f"伴奏转码失败 [{error.code}]: {error}") from error
        else:
            ffmpeg = TOOLS.find_tool("ffmpeg", "MOMO_FFMPEG")
            if not ffmpeg:
                raise RuntimeError("未找到 ffmpeg，无法生成 44.1kHz 立体声伴奏")
            try:
                MEDIA.to_wav_external(ffmpeg, accompaniment_src, staged_accompaniment,
                                      rate=44_100, channels=2, timeout=timeout,
                                      cancel_requested=canceled)
            except MEDIA.MediaError as error:
                if error.code == "cancelled" or canceled():
                    raise Cancelled() from error
                raise RuntimeError(f"伴奏转码失败 [{error.code}]: {error}") from error
        if not staged_accompaniment.is_file() or staged_accompaniment.stat().st_size <= 44:
            raise RuntimeError("伴奏 WAV 输出无效")
        try:
            final_info = MEDIA.probe(str(staged_accompaniment), timeout=min(20.0, timeout),
                                     cancel_requested=canceled)
        except MEDIA.MediaError as error:
            if error.code == "cancelled" or canceled():
                raise Cancelled() from error
            raise RuntimeError(f"伴奏格式校验失败 [{error.code}]: {error}") from error
        if (int(final_info["sampleRate"]) != 44_100 or final_info["channels"] != 2):
            raise RuntimeError("伴奏格式校验失败：需要 44.1kHz 立体声 WAV")

        if _is_canceled(uid, ticket):
            raise Cancelled()
        stats = analyze(staged_wav)
        if _is_canceled(uid, ticket):
            raise Cancelled()
        now = int(time.time())
        generation = secrets.token_hex(12)
        has_vocals = stats["ratio"] >= MIN_RATIO
        m = {"schema": 2, "cache_generation": generation,
             "model": MODEL, "created": now, "last_used": now,
             "duration": stats["duration"], "ratio": stats["ratio"],
             "floor": stats["floor"], "threshold": stats["threshold"],
             "has_vocals": has_vocals,
             "has_accompaniment": has_vocals,
             "files": ({"vocals": f"vocals-{generation}.wav",
                        "accompaniment": f"accompaniment-{generation}.wav"}
                       if has_vocals else {}),
             "accompaniment": {"format": "wav", "sample_rate": 44_100, "channels": 2}}
        if not has_vocals:
            m.pop("accompaniment")
        # Cancellation and cache commit share the executor lock: whichever
        # wins defines the outcome, and an accepted cancel never leaves cache.
        with _lock:
            if ticket and ticket._cancel.is_set():
                raise Cancelled()
            require_current()
            if ticket and ticket._begin_commit and ticket._begin_commit() is False:
                raise Cancelled()
            if ticket and ticket._cancel.is_set():
                raise Cancelled()
            require_current()
            _publish(d, meta_path,
                     {"vocals": staged_wav, "accompaniment": staged_accompaniment}, m)
            if ticket:
                ticket._committed = True
        return m
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cleanup(protected=None, max_bytes=None) -> dict:
    """清理 vocals：孤儿、旧 tmp、超出容量时按 last_used 淘汰。"""
    protected = {str(x) for x in (protected or [])}
    max_bytes = int(max_bytes if max_bytes is not None else VC.get("max_bytes", 8 * 1024 ** 3))
    removed_uids: list[str] = []
    freed = 0

    # Holding the same RLock used by ensure()/publish() is the startup
    # maintenance gate: no new ticket can be enqueued while cache generations
    # are scanned or removed. Existing active UIDs are left untouched.
    with _lock:
        active = any(t._state["state"] in _ACTIVE for t in _states.values())
        active_uids = {u for u, t in _states.items()
                       if t._state["state"] in _ACTIVE}
        if TMP_ROOT.is_dir() and not active:
            for p in TMP_ROOT.iterdir():
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)

        rows: list[tuple[int, int, str, Path, bool]] = []
        if VOCALS.is_dir():
            for d in list(VOCALS.iterdir()):
                if not d.is_dir() or d.name in active_uids:
                    continue
                mp = d / "meta.json"
                if not mp.is_file():
                    shutil.rmtree(d, ignore_errors=True)
                    removed_uids.append(d.name)
                    continue
                m = FS.read_json(mp, None)
                if not isinstance(m, dict):
                    shutil.rmtree(d, ignore_errors=True)
                    removed_uids.append(d.name)
                    continue

                # Schema 2 generations are immutable. Remove only recognized
                # generation files not referenced by the current manifest;
                # fixed-name legacy vocals.wav is deliberately retained.
                if m.get("schema") == 2:
                    generation = m.get("cache_generation")
                    current_names = set()
                    if _generation_name(generation):
                        current_names = {f"vocals-{generation}.wav",
                                         f"accompaniment-{generation}.wav"}
                    for p in d.iterdir():
                        name = p.name
                        generated = ((name.startswith("vocals-")
                                      or name.startswith("accompaniment-"))
                                     and name.endswith(".wav"))
                        if generated and name not in current_names:
                            try:
                                if p.is_file() or p.is_symlink():
                                    p.unlink()
                            except OSError:
                                pass
                    files = cache_files(d.name, m)
                    if files is None and m.get("has_vocals") is True:
                        # Do not make malformed schema-2 data readable. Keep
                        # its directory for normal LRU accounting/manual repair.
                        pass
                else:
                    # Preserve existing legacy layout semantics.
                    wav = d / "vocals.wav"
                    if m.get("has_vocals", True) and not wav.is_file():
                        shutil.rmtree(d, ignore_errors=True)
                        removed_uids.append(d.name)
                        continue
                try:
                    used = int(m.get("last_used") or m.get("created") or 0)
                except (TypeError, ValueError):
                    used = 0
                size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
                rows.append((used, size, d.name, d, d.name in protected))

        total = sum(x[1] for x in rows)
        # 先淘汰未保护的旧缓存，再淘汰受保护的；总量仍受 max_bytes 约束。
        for used, size, uid, d, _is_protected in sorted(rows, key=lambda x: (x[4], x[0])):
            if total <= max_bytes:
                break
            shutil.rmtree(d, ignore_errors=True)
            total -= size
            removed_uids.append(uid)
            freed += size

    diag.log("vocals", f"cleanup removed={len(removed_uids)} freed={freed} total={total}")
    return {"ok": True, "removed": removed_uids, "freed": freed, "total": total}


def analyze(wav_path: Path) -> dict:
    """对 16k 单声道 PCM 做人声活动度统计。"""
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        raw = w.readframes(n)
    arr = array.array("h")
    arr.frombytes(raw[: len(raw) // 2 * 2])
    frame = max(1, int(sr * FRAME))
    rms: list[float] = []
    for i in range(0, len(arr) - frame + 1, frame):
        s = 0
        for j in range(i, i + frame):
            v = arr[j]
            s += v * v
        rms.append(math.sqrt(s / frame))
    if not rms:
        return {"duration": 0.0, "ratio": 0.0, "floor": 0.0, "threshold": 0.0}
    ordered = sorted(rms)
    floor = ordered[int(len(ordered) * 0.1)]
    threshold = max(floor * VC["floor_mult"], float(VC["abs_threshold"]))
    ratio = sum(1 for x in rms if x > threshold) / len(rms)
    return {"duration": round(len(arr) / sr, 2), "ratio": round(ratio, 3),
            "floor": round(floor, 1), "threshold": round(threshold, 1)}
