"""QQ Music metadata and timed lyrics for manual matching."""
from __future__ import annotations

import html
import json
import math
import re
from urllib.parse import urlencode

from . import lyrics_fetch as FETCH
from .lrc_doc import METADATA
from .lyrics_text import _match, _norm

_BASE = "https://c.y.qq.com"
_HEADERS = {**FETCH.UA, "Referer": "https://y.qq.com/"}
_ID = re.compile(r"[A-Za-z0-9]{1,32}")
_OFFSET = re.compile(r"\[offset:([+-]?[0-9]{1,9})\]", re.IGNORECASE)
_TAG = re.compile(r"\[([0-9]{1,4}):([0-5]?[0-9])(?:\.([0-9]{1,3}))?\]")
_ALIAS_TITLES = ("らぶじゅてーむ", "LoveJetaime")
_ALIAS_ARTISTS = {_norm(name) for name in ("甲田まひる", "甲田まひる (Mappy)")}
_ALIAS_KEYS = {_norm(title) for title in _ALIAS_TITLES}
_MAX_CUES = 10_000
_MAX_LRC_CHARS = 2 * 1024 * 1024


class BadResponse(FETCH.LyricsNetworkError):
    """QQ returned a response outside the supported schema."""


def valid_id(value) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _alias_artist(name: str) -> bool:
    return _norm(name) in _ALIAS_ARTISTS


def matching_title(title: str, artist: str, candidate: dict) -> str:
    """Return the comparison title, leaving the displayed title intact."""
    name = candidate["name"]
    if (_alias_artist(artist) and any(_alias_artist(a) for a in candidate.get("artists", []))
            and {_norm(title), _norm(name)} <= _ALIAS_KEYS):
        return title
    return name


def _request(path, params, *, deadline, cancel_event) -> dict:
    raw = FETCH._get_bounded(_BASE + path + "?" + urlencode(params), deadline=deadline,
                             cancel_event=cancel_event, headers=_HEADERS, https_only=True)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise BadResponse("QQ 响应不是有效 JSON") from exc
    if not isinstance(data, dict):
        raise BadResponse("QQ 响应不是 JSON 对象")
    return data


def _search_query(query, *, deadline, cancel_event) -> list[dict]:
    data = _request("/soso/fcgi-bin/client_search_cp",
                    {"p": 1, "n": int(FETCH.CFG["search_limit"]), "w": query, "format": "json"},
                    deadline=deadline, cancel_event=cancel_event)
    try:
        songs = data["data"]["song"]["list"]
    except (KeyError, TypeError):
        songs = None
    if type(data.get("code")) is not int or data["code"] != 0 or not isinstance(songs, list):
        raise BadResponse("QQ 搜索响应结构异常")
    rows = []
    for song in songs[:int(FETCH.CFG["max_ids"])]:
        FETCH.check_search_budget(deadline, cancel_event)
        if not isinstance(song, dict) or not valid_id(song.get("songmid")):
            continue
        title, singers = song.get("songname"), song.get("singer")
        if not isinstance(title, str) or not title.strip() or not isinstance(singers, list):
            continue
        artists = [html.unescape(s["name"]) for s in singers
                   if isinstance(s, dict) and isinstance(s.get("name"), str) and s["name"].strip()]
        interval = song.get("interval")
        duration = (float(interval) if type(interval) in (int, float)
                    and 0 < interval < 86400 and math.isfinite(interval) else 0)
        rows.append({"id": song["songmid"], "name": html.unescape(title),
                     "artists": artists, "artist": ", ".join(artists), "duration": duration})
    if songs and not rows:
        raise BadResponse("QQ 搜索结果缺少有效曲目字段")
    return rows


def search(title, artist, *, deadline, cancel_event) -> list[dict]:
    terms = [title]
    key = _norm(title)
    if _alias_artist(artist) and key in _ALIAS_KEYS:
        terms += [a for a in _ALIAS_TITLES if _norm(a) != key]
    rows, last_error = [], None
    for term in terms:
        try:
            batch = _search_query(f"{term} {artist}".strip(), deadline=deadline, cancel_event=cancel_event)
        except FETCH.ManualSearchTimeout:
            if rows:
                return rows
            raise
        except FETCH.LyricsNetworkError as exc:
            last_error = exc
            continue
        rows.extend(batch)
        if any(_match(title, matching_title(title, artist, c)) and
               any(_alias_artist(a) for a in c["artists"]) for c in batch):
            break
    if last_error is not None and not any(
            _match(title, matching_title(title, artist, c)) for c in rows):
        raise last_error
    return rows


def _normalize_lrc(text: str) -> str:
    lines = text.lstrip("\ufeff").splitlines()
    offset = 0
    for line in lines:
        if match := _OFFSET.fullmatch(line.strip()):
            offset = int(match[1])
    metadata, cues = [], []
    size = 0
    for line in lines:
        line = line.strip()
        if not line or line.lower().startswith("[offset:"):
            continue
        tags, pos = [], 0
        while match := _TAG.match(line, pos):
            tags.append(int(match[1]) * 60_000 + int(match[2]) * 1_000
                        + int((match[3] or "").ljust(3, "0")))
            if len(tags) + len(cues) > _MAX_CUES:
                raise BadResponse("QQ 歌词时间戳过多")
            pos = match.end()
        if not tags:
            if METADATA.fullmatch(line):
                metadata.append(line)
            continue
        line = line[pos:]
        size += len(tags) * (len(line) + 16)
        if size > _MAX_LRC_CHARS:
            raise BadResponse("QQ 歌词展开后过大")
        cues.extend((max(0, ms - offset), line) for ms in tags)
    cues.sort(key=lambda cue: cue[0])
    for ms, line in cues:
        minute, rem = divmod(ms, 60_000)
        second, milli = divmod(rem, 1000)
        metadata.append(f"[{minute:02}:{second:02}.{milli:03}]{line}")
    return "\n".join(metadata)


def fetch(songmid: str, *, deadline, cancel_event) -> dict:
    if not valid_id(songmid):
        raise ValueError("无效的 QQ 候选 id")
    data = _request("/lyric/fcgi-bin/fcg_query_lyric_new.fcg",
                    {"songmid": songmid, "format": "json", "nobase64": 1},
                    deadline=deadline, cancel_event=cancel_event)
    code = data.get("retcode")
    if type(code) is int and code == -1901:
        return {"lrc": "", "tlyric": ""}
    if type(code) is not int or code != 0 or not isinstance(data.get("lyric"), str):
        raise BadResponse("QQ 歌词响应结构或状态异常")
    lrc = _normalize_lrc(data["lyric"])
    FETCH.check_search_budget(deadline, cancel_event)
    return {"lrc": lrc, "tlyric": ""}
