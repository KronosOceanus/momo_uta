"""网易云歌曲搜索和歌词详情适配器。"""
from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from threading import Event

from momo_yomi.config import LY as CFG

from .. import http as HTTP
from ..document import lang_guess, valid_lrc
from ..http import LyricsNetworkError, ManualSearchNetworkError, check_search_budget
from ..types import Candidate

UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://music.163.com/"}
_SEARCH_URL = "https://music.163.com/api/search/get?"


def _get(url: str, timeout: float | None = None) -> str:
    timeout = float(CFG["http_timeout_s"]) if timeout is None else timeout
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read().decode("utf-8", "ignore")
    except Exception as e:
        raise LyricsNetworkError(str(e)) from e


def _get_lyrics(url: str, deadline: float | None, cancel_event: Event | None) -> str:
    if deadline is None and cancel_event is None:
        return _get(url)
    return HTTP.fetch_text(url, deadline=math.inf if deadline is None else deadline,
                           cancel_event=cancel_event, headers=UA, https_only=False)


def valid_id(value) -> bool:
    if type(value) is int:
        return 0 < value < 10**20
    return (isinstance(value, str) and 0 < len(value) <= 20
            and value.isascii() and value.isdecimal() and int(value) > 0)


def search_candidate_records(title: str, artist: str, limit: int | None = None, *,
                             deadline: float | None = None,
                             cancel_event: Event | None = None) -> list[Candidate]:
    """多路搜索；搜索结果本身已带歌手/时长，不再请求 detail。

    没有任何一个查询得到合法响应时抛 LyricsNetworkError，调用方不要把它
    当成“确实没有”。
    """
    bounded = deadline is not None or cancel_event is not None
    if bounded and deadline is None:
        deadline = math.inf

    def check():
        if deadline is not None:
            check_search_budget(deadline, cancel_event)

    limit = int(CFG["search_limit"]) if limit is None else limit
    found: dict[int, Candidate] = {}
    got_response = False
    for q in (f"{title} {artist}".strip(), title, f"{artist} {title}".strip()):
        check()
        try:
            r = _get_lyrics(_SEARCH_URL + urllib.parse.urlencode(
                {"s": q, "type": 1, "limit": limit}), deadline, cancel_event)
        except LyricsNetworkError:
            continue
        check()
        try:
            songs = json.loads(r)["result"]["songs"]
        except (ValueError, TypeError, KeyError, RecursionError):
            continue
        if not isinstance(songs, list):
            continue
        got_response = True
        for x in songs:
            check()
            try:
                song_id = int(x["id"])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if song_id in found:
                continue
            artists = x.get("artists")
            album = x.get("album")
            album_name = album.get("name") if isinstance(album, dict) else None
            name = x.get("name")
            try:
                duration = float(x.get("duration") or 0) / 1000
            except (TypeError, ValueError, OverflowError):
                duration = 0
            found[song_id] = Candidate(
                source="netease",
                id=song_id,
                name=name if isinstance(name, str) else "",
                artists=tuple(
                    a["name"] for a in artists
                    if isinstance(a, dict) and isinstance(a.get("name"), str) and a["name"]
                ) if isinstance(artists, list) else (),
                duration=round(duration, 1) if math.isfinite(duration) and duration > 0 else 0,
                album=album_name if isinstance(album_name, str) else "",
            )
        if len(found) >= limit * 2:
            break
    check()
    if not got_response:
        error = ManualSearchNetworkError if bounded else LyricsNetworkError
        raise error("网络请求失败")
    return list(found.values())[:int(CFG["max_ids"])]


def fetch_candidate(c: Candidate, *, deadline: float | None = None,
                    cancel_event: Event | None = None) -> dict | None:
    """为自动匹配抓取候选歌词并校验正文。"""
    if c.source != "netease":
        raise ValueError("网易云抓取只接受网易云候选")
    song_id, name, artist, duration, score = c.id, c.name, c.artist, c.duration, c.score
    url = f"https://music.163.com/api/song/lyric?id={song_id}&lv=-1&kv=-1&tv=-1"
    try:
        lr = _get_lyrics(url, deadline, cancel_event)
        try:
            j = json.loads(lr)
        except Exception as e:
            raise LyricsNetworkError("歌词详情响应无效") from e
        lyr = j.get("lrc", {}).get("lyric", "") or ""
        if not valid_lrc(lyr):
            return None
        lang, ratio = lang_guess(lyr)
        return {"source": "netease", "id": song_id, "name": name,
                "artist": artist, "duration": duration or 0,
                "score": score, "tlyric": j.get("tlyric", {}).get("lyric", "") or "",
                "lang": lang, "kana_ratio": ratio, "lrc": lyr}
    finally:
        if deadline is not None or cancel_event is not None:
            check_search_budget(math.inf if deadline is None else deadline, cancel_event)


def fetch_lyrics_by_id(song_id, *, deadline: float | None = None,
                       cancel_event: Event | None = None) -> dict:
    """按网易云歌曲 id 取原文与翻译，一次调用显式返回。"""
    out = {"lrc": "", "tlyric": ""}
    url = f"https://music.163.com/api/song/lyric?id={song_id}&lv=-1&kv=-1&tv=-1"
    try:
        lr = _get_lyrics(url, deadline, cancel_event)
        try:
            j = json.loads(lr)
            out["lrc"] = j.get("lrc", {}).get("lyric", "") or ""
            out["tlyric"] = j.get("tlyric", {}).get("lyric", "") or ""
        except (ValueError, AttributeError, RecursionError):
            out["network_error"] = True
    except LyricsNetworkError:
        out["network_error"] = True
    finally:
        if deadline is not None or cancel_event is not None:
            check_search_budget(math.inf if deadline is None else deadline, cancel_event)
    return out
