"""Process facade for the one-shot native media helper."""
from __future__ import annotations

import json
import math
import os
import signal
import subprocess
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path
from typing import TypedDict

from . import tools

_MAX_ERROR_BYTES = 64 * 1024


class ProbeResult(TypedDict):
    """Validated metadata returned by the native media probe."""

    duration: float
    sampleRate: float
    channels: int


_ALLOWED_ERRORS = {
    "input_missing", "unsupported_format", "no_audio_track", "decode_failed",
    "output_failed", "invalid_args", "cancelled", "consumer_closed", "media_missing", "timeout",
    "insufficient_space",
}


class MediaError(RuntimeError):
    """Stable media-layer error with a machine-readable code."""

    def __init__(self, code: str, message: str | None = None, diagnostic: str | None = None):
        self.code = code if code in _ALLOWED_ERRORS else "decode_failed"
        self.diagnostic = diagnostic
        super().__init__(message or self.code.replace("_", " "))


def media_path() -> str | None:
    return tools.media_path()


def _command(*args: str) -> list[str]:
    path = media_path()
    if not path:
        raise MediaError("media_missing", "未找到 momo-media helper")
    return [path, *args]


def start_pcm(path: str | os.PathLike[str], rate: int) -> subprocess.Popen:
    """Start bounded native PCM output; caller owns cancellation, drain and reap."""
    if type(rate) is not int or not 8_000 <= rate <= 192_000:
        raise MediaError("invalid_args", "波形采样率无效")
    command = _command("pcm", "--input", str(Path(path)), "--rate", str(rate),
                       "--channels", "1", "--format", "s16le")
    try:
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, bufsize=0, start_new_session=True)
    except FileNotFoundError as exc:
        raise MediaError("media_missing", "无法启动 momo-media helper") from exc
    except OSError as exc:
        raise MediaError("decode_failed", "无法启动原生媒体解码") from exc


def decode_error(stderr: bytes) -> MediaError:
    truncated = stderr[-_MAX_ERROR_BYTES:]
    try:
        payload = json.loads(truncated.decode("utf-8", "replace").strip().splitlines()[-1])
    except (ValueError, IndexError, TypeError):
        return MediaError("decode_failed", "原生媒体解码失败")
    if not isinstance(payload, dict):
        return MediaError("decode_failed", "原生媒体解码失败")
    code = payload.get("error")
    message = payload.get("message")
    diagnostic = payload.get("diagnostic")
    return MediaError(code if isinstance(code, str) else "decode_failed",
                      message if isinstance(message, str) else None,
                      diagnostic if isinstance(diagnostic, str) else None)


def probe(src: str | os.PathLike[str], *, timeout: float = 10,
          cancel_requested=lambda: False) -> ProbeResult:
    if (type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0):
        raise MediaError("invalid_args", "probe 超时时间无效")
    command = _command("probe", "--input", str(Path(src).absolute()))

    # Redirect to temporary files so a wrapper/descendant cannot hold a pipe open
    # after the helper exits. The helper's protocol is one small JSON line.
    with tempfile.TemporaryFile() as out_file, tempfile.TemporaryFile() as err_file:
        try:
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out_file,
                                    stderr=err_file, bufsize=0, start_new_session=True)
        except FileNotFoundError as exc:
            raise MediaError("media_missing", "无法启动 momo-media helper") from exc
        except OSError as exc:
            raise MediaError("decode_failed", "无法启动原生媒体 probe") from exc

        deadline = time.monotonic() + timeout
        try:
            while proc.poll() is None:
                if cancel_requested():
                    _terminate(proc)
                    raise MediaError("cancelled", "媒体 probe 已取消")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    _terminate(proc)
                    raise MediaError("timeout", "媒体 probe 超时")
                try:
                    proc.wait(timeout=min(0.05, remaining))
                except subprocess.TimeoutExpired:
                    continue
            if cancel_requested():
                raise MediaError("cancelled", "媒体 probe 已取消")
            out_file.seek(0, os.SEEK_END)
            if out_file.tell() > 16 * 1024:
                raise MediaError("decode_failed", "probe 元数据超限")
            out_file.seek(0)
            stdout = out_file.read(16 * 1024 + 1)
            if proc.returncode:
                err_file.seek(0, os.SEEK_END)
                err_file.seek(max(0, err_file.tell() - _MAX_ERROR_BYTES))
                raise decode_error(err_file.read(_MAX_ERROR_BYTES))
            payload = json.loads(stdout.decode("utf-8"))
            duration = payload.get("duration") if isinstance(payload, dict) else None
            sample_rate = payload.get("sampleRate") if isinstance(payload, dict) else None
            channels = payload.get("channels") if isinstance(payload, dict) else None
            if (type(duration) not in (int, float) or not 0 < duration < float("inf")
                    or type(sample_rate) not in (int, float) or not 0 < sample_rate < float("inf")
                    or type(channels) is not int or channels < 1):
                raise MediaError("decode_failed", "probe 元数据格式无效")
            return {"duration": float(duration), "sampleRate": float(sample_rate),
                    "channels": channels}
        except (UnicodeError, ValueError, TypeError) as exc:
            raise MediaError("decode_failed", "probe 元数据格式无效") from exc
        finally:
            if proc.poll() is None:
                _terminate(proc)
            if proc.poll() is None:
                proc.kill()
            proc.wait()


def _terminate(proc: subprocess.Popen) -> None:
    # Signal the process group even if its leader exited; descendants can still
    # hold inherited resources. Escalate after a bounded grace period.
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    deadline = time.monotonic() + 0.5
    while proc.poll() is None and time.monotonic() < deadline:
        try:
            proc.wait(timeout=min(0.05, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    if proc.poll() is None:
        proc.wait()


def _run_wav(command: list[str], *, timeout: float,
             cancel_requested=lambda: False, external: bool = False) -> None:
    if (type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0):
        raise MediaError("invalid_args", "转码超时时间无效")
    deadline = time.monotonic() + timeout
    # Only native stderr follows the helper protocol. Discard FFmpeg diagnostics.
    stderr = nullcontext(subprocess.DEVNULL) if external else tempfile.TemporaryFile()
    with stderr as err_file:
        try:
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=err_file, bufsize=0, start_new_session=True)
        except FileNotFoundError as exc:
            if external:
                raise MediaError("decode_failed", "无法启动外部 FFmpeg") from exc
            raise MediaError("media_missing", "无法启动 momo-media helper") from exc
        except OSError as exc:
            raise MediaError("decode_failed", "无法启动外部 FFmpeg" if external else "无法启动原生媒体转码") from exc
        try:
            while proc.poll() is None:
                if cancel_requested():
                    _terminate(proc)
                    raise MediaError("cancelled", "媒体转码已取消")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    _terminate(proc)
                    raise MediaError("timeout", "媒体转码超时")
                try:
                    proc.wait(timeout=min(0.05, remaining))
                except subprocess.TimeoutExpired:
                    continue
            if cancel_requested():
                raise MediaError("cancelled", "媒体转码已取消")
            if proc.returncode:
                if external:
                    raise MediaError("decode_failed", "外部 FFmpeg 转码失败")
                err_file.seek(max(0, err_file.tell() - _MAX_ERROR_BYTES))
                raise decode_error(err_file.read(_MAX_ERROR_BYTES))
        finally:
            if proc.poll() is None:
                _terminate(proc)
            proc.wait()


def estimate_demucs_space(duration: float, *, rate: int = 44_100,
                          channels: int = 2, stems: int = 2,
                          reserve_bytes: int = 64 * 1024 * 1024) -> int:
    if (type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0
            or type(rate) is not int or rate <= 0 or type(channels) is not int or channels <= 0
            or type(stems) is not int or stems < 1 or type(reserve_bytes) is not int
            or reserve_bytes < 0):
        raise MediaError("invalid_args", "磁盘空间估算参数无效")
    input_wav = math.ceil(duration * rate * channels * 2)
    # Demucs' AudioFile.read materializes f32le audio through FFmpeg in TMPDIR.
    # The native pathway places TMPDIR on its checked workspace volume.
    demucs_float_temp = math.ceil(duration * rate * channels * 4)
    staged_output = math.ceil(duration * 16_000 * 2)
    return input_wav * (1 + stems) + demucs_float_temp + staged_output + reserve_bytes


def to_wav(src: str | os.PathLike[str], dst: str | os.PathLike[str], *,
           rate: int = 44_100, channels: int = 2, timeout: float = 60,
           cancel_requested=lambda: False) -> None:
    if (type(rate) is not int or not 8_000 <= rate <= 192_000
            or type(channels) is not int or channels not in (1, 2)):
        raise MediaError("invalid_args", "WAV 输出参数无效")
    if (type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0):
        raise MediaError("invalid_args", "转码超时时间无效")
    command = _command("wav", "--input", str(Path(src).absolute()),
                       "--output", str(Path(dst).absolute()),
                       "--rate", str(rate), "--channels", str(channels), "--bits", "16")
    _run_wav(command, timeout=timeout, cancel_requested=cancel_requested)


def to_wav_external(ffmpeg: str, src: str | os.PathLike[str], dst: str | os.PathLike[str], *,
                    rate: int = 44_100, channels: int = 2, timeout: float = 60,
                    cancel_requested=lambda: False) -> None:
    """Convert with a caller-validated explicit external FFmpeg executable."""
    if (type(rate) is not int or not 8_000 <= rate <= 192_000
            or type(channels) is not int or channels not in (1, 2)):
        raise MediaError("invalid_args", "WAV 输出参数无效")
    if (type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0):
        raise MediaError("invalid_args", "转码超时时间无效")
    destination = Path(dst).absolute()
    staged = None
    try:
        fd, temp_name = tempfile.mkstemp(prefix=f".{destination.stem}.ffmpeg-",
                                         suffix=".wav", dir=destination.parent)
        staged = Path(temp_name)
        os.close(fd)
        command = [ffmpeg, "-nostdin", "-v", "error", "-xerror",
                   "-protocol_whitelist", "file,pipe", "-i", str(Path(src).absolute()),
                   "-map", "0:a:0", "-vn", "-ac", str(channels), "-ar", str(rate),
                   "-c:a", "pcm_s16le", "-f", "wav", "-y", str(staged)]
        _run_wav(command, timeout=timeout, cancel_requested=cancel_requested, external=True)
        if cancel_requested():
            raise MediaError("cancelled", "媒体转码已取消")
        if not staged.is_file() or staged.stat().st_size <= 44:
            raise MediaError("decode_failed", "外部 FFmpeg 未生成有效 WAV")
        # Publish atomically without replacing pre-existing output (native contract).
        os.link(staged, destination)
    except OSError as exc:
        raise MediaError("output_failed", "无法发布外部 FFmpeg WAV") from exc
    finally:
        try:
            if staged is not None:
                staged.unlink()
        except FileNotFoundError:
            pass


def to_mono_16k_external(ffmpeg: str, src: str | os.PathLike[str],
                         dst: str | os.PathLike[str], *, timeout: float = 60,
                         cancel_requested=lambda: False) -> None:
    to_wav_external(ffmpeg, src, dst, rate=16_000, channels=1, timeout=timeout,
                    cancel_requested=cancel_requested)


def to_mono_16k(src: str | os.PathLike[str], dst: str | os.PathLike[str], *,
                timeout: float = 60, cancel_requested=lambda: False) -> None:
    to_wav(src, dst, rate=16_000, channels=1, timeout=timeout,
           cancel_requested=cancel_requested)
