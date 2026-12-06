"""Pure normalization helpers for lyrics metadata."""
from __future__ import annotations

import re
import unicodedata

PUNCT = re.compile(r"[\s\-–—~〜!！?？\.。、,，()（）\[\]【】「」『』:：/／'\"’”·・]")


def normalize_name(s: str) -> str:
    """NFKC and punctuation normalization shared by matching and aliases."""
    return PUNCT.sub("", unicodedata.normalize("NFKC", s or "").lower())


def format_artist(artist: str) -> str:
    """统一歌手分隔逗号，保留名字内部的空格。"""
    return re.sub(r"\s*[,，]\s*", ",", artist or "")


def clean_artist(a: str) -> str:
    """将重复拼接的歌手名（如甲,乙,甲乙）压成甲,乙。"""
    parts = [x.strip() for x in re.split(r"[,、/&]", format_artist(a)) if x.strip()]
    out: list[str] = []
    for x in parts:
        if x in out:
            continue
        if len(out) >= 2 and x == "".join(out):
            continue
        out.append(x)
    return ",".join(out)


def split_name(stem: str) -> tuple[str, str]:
    parts = re.split(r"\s+-\s+", stem, maxsplit=1)
    if len(parts) == 2:
        return clean_artist(parts[0].strip()), parts[1].strip()
    return "", stem.strip()
