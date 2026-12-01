#!/usr/bin/env python3
"""段 → HTML 的唯一实现（播放器共用）。

不依赖数据源，只吃 Annotator 的 segments 列表。
"""
from __future__ import annotations

import html
import json
from itertools import groupby
from unicodedata import category

CLASS = {"A": "ra", "AB": "rab", "B": "rb"}


def segments_html(segments: list[dict], *, candidates: bool = False,
                  editable_ab: bool = False, occ: int | None = None) -> str:
    """把片段列表渲染成 HTML。

    candidates   B 档有候选时包成可点的 .bc（带 data-cands / data-parts）
    editable_ab  A/AB 包成 .ew（编辑模式可点，带 data-start）
    occ          传入行号时，.bc 额外带 data-occ（"{行}-{词序}"），供按"位置"改读音
    """
    parts = []
    for seg in segments:
        base = html.escape(seg["base"])
        lvl = seg.get("level", "K")
        if not seg.get("ruby"):
            parts.append(base if lvl != "C" else f'<span class="cc">{base}</span>')
            continue
        ruby = f'<ruby class="{CLASS.get(lvl, "")}">{base}<rt>{html.escape(seg["ruby"])}</rt></ruby>'
        word = seg.get("word")
        word_attr = f' data-word="{html.escape(str(word))}"' if word is not None else ""
        cands = seg.get("cands") or []
        if lvl == "B" and candidates and len(cands) >= 2:
            parts_attr = ""
            if seg.get("cand_parts"):
                parts_attr = f' data-parts="{html.escape(json.dumps(seg["cand_parts"], ensure_ascii=False))}"'
            occ_attr = f' data-occ="{occ}-{seg.get("word")}"' if occ is not None else ""
            ruby = (f'<span class="bc" data-start="{seg["start"]}"'
                    f'{word_attr}'
                    f' data-cands="{"|".join(cands)}"'
                    f' data-base="{html.escape(seg.get("wordbase") or seg["base"])}"'
                    f'{parts_attr}{occ_attr}>{ruby}</span>')
        elif editable_ab and (lvl in ("A", "AB") or lvl == "B"):
            # A/AB 恒可编辑；B 走到这里说明没有候选，编辑模式下也能手输
            ruby = (f'<span class="ew" data-start="{seg["start"]}"'
                    f'{word_attr}'
                    f' data-base="{html.escape(seg["base"])}">{ruby}</span>')
        parts.append(ruby)
    return "".join(parts)


DELIMITERS = dict(zip("「『（(［[【〈《“‘", "」』）)］]】〉》”’"))
CLOSERS = set(DELIMITERS.values())
SENTENCE_END = set("。！？!?．.")


def original_groups(segments: list[dict]) -> list[list[dict]]:
    return _groups(segments, lambda seg: seg.get("word"))


def _groups(segments, identity):
    groups = []
    for group, members in groupby(segments, key=identity):
        if group is None:
            groups.extend([seg] for seg in members)
        else:
            groups.append(list(members))
    return groups


def _display_tokens(segments: list[dict], key: str):
    def identity(seg):
        group = seg.get("render_group")
        word = seg.get("word")
        if group is not None:
            return ("display", group)
        return ("word", word) if word is not None else None

    tokens = []
    for group in _groups(segments, identity):
        base = "".join(seg["base"] for seg in group)
        text = "".join(seg.get(key) or "" for seg in group)
        if base.isspace():
            tokens.append(("space", "", []))
        elif not text:
            continue
        elif text == base and all(category(char).startswith("P") for char in base):
            def punct_kind(char):
                if char in DELIMITERS:
                    return "open"
                if char in CLOSERS:
                    return "close"
                if char in SENTENCE_END:
                    return "sentence"
                return "punct"

            for kind, chars in groupby(base, key=punct_kind):
                if kind in ("open", "close"):
                    tokens.extend((kind, char, []) for char in chars)
                else:
                    tokens.append((kind, "".join(chars), []))
        else:
            tokens.append(("word", text, group))
    return tokens


def _reading_parts(segments: list[dict], key: str):
    tokens = _display_tokens(segments, key)
    stack = []
    paired = set()
    for index, (kind, text, _) in enumerate(tokens):
        if kind == "open":
            stack.append((index, DELIMITERS[text]))
        elif kind == "close":
            if stack and stack[-1][1] == text:
                start, _ = stack.pop()
                paired.update((start, index))
            else:
                stack.clear()

    previous = None
    gap = False
    for index, (kind, text, members) in enumerate(tokens):
        if kind == "space":
            gap = True
            continue
        if previous is not None:
            prev_kind = tokens[previous][0]
            attach = (kind == "sentence" or kind == "close" and index in paired
                      or prev_kind == "open" and previous in paired)
            if gap or not attach:
                yield " ", []
        yield text, members
        previous = index
        gap = False


def reading_text(segments: list[dict], key: str) -> str:
    return "".join(text for text, _ in _reading_parts(segments, key))


def words_html(segments: list[dict], key: str = "romaji") -> str:
    """按显示组渲染读音，span 保留原始 word 身份供精确联动。"""
    parts = []
    for text, members in _reading_parts(segments, key):
        escaped = html.escape(text)
        if not members:
            parts.append(escaped)
            continue
        base = html.escape("".join(seg["base"] for seg in members))
        identities = list(dict.fromkeys(seg["word"] for seg in members if seg.get("word") is not None))
        words = html.escape(json.dumps(identities, ensure_ascii=False))
        parts.append(f'<span class="w" data-base="{base}" data-words="{words}">{escaped}</span>')
    return "".join(parts)
