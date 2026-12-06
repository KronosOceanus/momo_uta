"""LRC 时间轴检查、内容行统计和语言判定。"""
from __future__ import annotations

import re

from momo_yomi.config import LY as CFG

JP = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
TIMED = re.compile(r"^\[(\d+):(\d+(?:\.\d+)?)(?:-\d+)?\](.*)$", re.MULTILINE)
KANA = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")
HAN = re.compile(r"[\u4e00-\u9fff]")
META = re.compile(r"^\s*(作词|作曲|编曲|制作|演唱|作詞|編曲|Lyricist|Composer|Arranger|Producer)")


def has_timed(lrc: str) -> bool:
    """整段里是否至少有一行带时间戳。"""
    return any(TIMED.match(line.strip()) for line in str(lrc or "").splitlines())


def content_lines(lrc: str) -> int:
    """真正有内容的歌词行数（排除只有作词/作曲的元数据行）。"""
    n = 0
    for ln in (lrc or "").splitlines():
        m = TIMED.match(ln.strip())
        if not m:
            continue
        body = m.group(3).strip()
        if body and not META.match(body):
            n += 1
    return n


def valid_lrc(text: str) -> bool:
    """歌词必须有时间轴并达到配置的内容行数。"""
    return bool(text) and has_timed(text) and content_lines(text) >= CFG["min_content_lines"]


def lang_guess(lrc: str) -> tuple[str, float]:
    """按歌词中的假名占比判断语言。"""
    body = "\n".join(ln.split("]", 1)[-1] for ln in (lrc or "").splitlines())
    k, h = len(KANA.findall(body)), len(HAN.findall(body))
    if k + h < CFG["lang_min_chars"]:
        return "unknown", 0.0
    r = k / (k + h)
    return ("ja" if r >= CFG["kana_ratio_min"] else "other"), round(r, 3)
