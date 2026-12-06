"""QQ Music metadata and timed lyrics for manual matching."""
from __future__ import annotations

import html
import json
import math
import re
import unicodedata
from dataclasses import dataclass, replace
from functools import lru_cache
from time import monotonic, sleep
from urllib.parse import urlencode

from momo_yomi.config import LY as CFG
from momo_yomi.paths import BUNDLE

from .. import http as HTTP
from ...lrc_doc import METADATA
from ..matching import accept_candidate
from ..normalize import normalize_name as _norm
from ..text import is_excluded
from ..types import Candidate

_BASE = "https://c.y.qq.com"
_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://y.qq.com/"}
_ID = re.compile(r"[A-Za-z0-9]{1,32}")
_OFFSET = re.compile(r"\[offset:([+-]?[0-9]{1,9})\]", re.IGNORECASE)
_TAG = re.compile(r"\[([0-9]{1,4}):([0-5]?[0-9])(?:\.([0-9]{1,3}))?\]")
_ALIAS_FILE = BUNDLE / "data" / "curated" / "qq_lyrics_aliases.json"
_MAX_CUES = 10_000
_MAX_LRC_CHARS = 2 * 1024 * 1024
_SEARCH_TIMEOUT_S = 12.0
_SEARCH_REQUEST_TIMEOUT_S = 10.0


class BadResponse(HTTP.LyricsNetworkError):
    """QQ returned a response outside the supported schema."""


def valid_id(value) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _names(values):
    return {key: value for value in values if isinstance(value, str) and (key := _norm(value))}


@lru_cache(maxsize=1)
def _alias_rules():
    try:
        payload = json.loads(_ALIAS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return ()
    entries = payload.get("aliases") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return ()
    rules = []
    for row in entries:
        if not isinstance(row, dict):
            continue
        canonical, artist = row.get("canonical"), row.get("artist")
        aliases, artist_aliases = row.get("titles"), row.get("artist_aliases", [])
        if not (isinstance(canonical, str) and _norm(canonical) and
                isinstance(artist, str) and _norm(artist) and
                isinstance(aliases, list) and isinstance(artist_aliases, list)):
            continue
        rules.append((_names([canonical, *aliases]), frozenset(_names([artist, *artist_aliases]))))
    return tuple(rules)


def _applicable_aliases(title, artist):
    title_key, artist_key = _norm(title), _norm(artist)
    return [(titles, artists) for titles, artists in _alias_rules()
            if title_key in titles and artist_key in artists]


def matching_title(title: str, artist: str, candidate: Candidate) -> str:
    """Compare verified aliases by track and artist while preserving display metadata."""
    if candidate.source != "qq":
        raise ValueError("QQ matcher requires a QQ candidate")
    candidate_artists = _names(candidate.artists).keys()
    if any(_norm(candidate.name) in titles and candidate_artists & artists
           for titles, artists in _applicable_aliases(title, artist)):
        return title
    return candidate.name


def comparison_candidate(title: str, artist: str, duration: float,
                         candidate: Candidate) -> Candidate | None:
    """Apply title and duration checks without altering a candidate's display title."""
    if candidate.source != "qq":
        raise ValueError("QQ matcher requires a QQ candidate")
    if is_excluded(candidate.name):
        return None
    name = matching_title(title, artist, candidate)
    comparison = candidate if name == candidate.name else replace(candidate, name=name)
    return comparison if accept_candidate(
        comparison, title, duration, min_length=CFG["name_min_len"],
        max_delta=CFG["fallback_max_delta"], is_excluded=is_excluded) else None


def _title_queries(title, artist):
    title_key = _norm(title)
    queries = [f"{title} {artist}".strip(), title,
               f"{unicodedata.normalize('NFKC', title)} {artist}".strip()]
    queries.extend(f"{text} {artist}".strip() for aliases, _ in _applicable_aliases(title, artist)
                   for key, text in aliases.items() if key != title_key)
    return list(dict.fromkeys(query for query in queries if query))


def _request(path, params, *, deadline, cancel_event, timeout_s=math.inf) -> dict:
    raw = HTTP.fetch_text(_BASE + path + "?" + urlencode(params), deadline=deadline,
                          cancel_event=cancel_event, headers=_HEADERS, https_only=True,
                          timeout_s=timeout_s)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise BadResponse("QQ 响应不是有效 JSON") from exc
    if not isinstance(data, dict):
        raise BadResponse("QQ 响应不是 JSON 对象")
    return data


def _search_query(query, *, deadline, cancel_event) -> list[Candidate]:
    data = _request("/soso/fcgi-bin/client_search_cp",
                    {"p": 1, "n": int(CFG["search_limit"]), "w": query, "format": "json"},
                    deadline=deadline, cancel_event=cancel_event, timeout_s=_SEARCH_REQUEST_TIMEOUT_S)
    try:
        songs = data["data"]["song"]["list"]
    except (KeyError, TypeError):
        songs = None
    if type(data.get("code")) is not int or data["code"] != 0 or not isinstance(songs, list):
        raise BadResponse("QQ 搜索响应结构异常")
    rows = []
    for song in songs[:int(CFG["max_ids"])]:
        HTTP.check_search_budget(deadline, cancel_event)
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
        rows.append(Candidate(source="qq", id=song["songmid"], name=html.unescape(title),
                              artists=tuple(artists), duration=duration))
    if songs and not rows:
        raise BadResponse("QQ 搜索结果缺少有效曲目字段")
    return rows


@dataclass(frozen=True, slots=True)
class SearchResult:
    candidates: tuple[Candidate, ...]
    status: str
    got_response: bool


_FAILURES = (
    (HTTP.LyricsRateLimited, "rate_limited"),
    ((HTTP.ManualSearchTimeout, HTTP.LyricsRequestTimeout), "timeout"),
    (BadResponse, "bad_response"),
    (HTTP.LyricsNetworkError, "network_error"),
)


def search_candidate_records(title, artist, *, duration=0, deadline, cancel_event) -> SearchResult:
    deadline = min(deadline, monotonic() + _SEARCH_TIMEOUT_S)
    artist_keys = set(_names(part.strip() for part in artist.split(",")))
    for _, aliases in _applicable_aliases(title, artist):
        artist_keys.update(aliases)
    title_key = _norm(title)
    queries = _title_queries(title, artist)
    found = {}
    failures = set()
    got_response = False
    all_title_pages_empty = True

    def run(query):
        try:
            HTTP.check_search_budget(deadline, cancel_event)
            return _search_query(query, deadline=deadline, cancel_event=cancel_event)
        except (HTTP.ManualSearchTimeout, HTTP.LyricsNetworkError) as exc:
            return exc

    def collect(outcome, *, artist_only=False):
        nonlocal got_response, all_title_pages_empty
        if isinstance(outcome, Exception):
            failures.add(next(status for error, status in _FAILURES if isinstance(outcome, error)))
            all_title_pages_empty = False
            return
        got_response = True
        if outcome:
            all_title_pages_empty = False
        page = []
        for row in outcome:
            comparison = comparison_candidate(title, artist, duration, row)
            if comparison is None:
                continue
            same_artist = bool(artist_keys.intersection(_names(row.artists)))
            exact_title = _norm(comparison.name) == title_key
            if artist_only and not (same_artist and exact_title and row.duration):
                continue
            delta = abs(row.duration - duration) if duration and row.duration else math.inf
            rank = (not exact_title, not same_artist, delta, _norm(row.name), _norm(row.artist),
                    row.id, row.name, row.artists, row.duration)
            page.append((rank, row))
        # Earlier queries take precedence for a repeated songmid. Sort within each page
        # as well, so duplicate metadata never depends on QQ's row order.
        for rank, row in sorted(page, key=lambda hit: hit[0]):
            found.setdefault(row.id, (rank, row))

    outcomes = {}
    for query in queries:
        outcome = run(query)
        outcomes[query] = outcome
        if isinstance(outcome, (HTTP.LyricsRateLimited, HTTP.ManualSearchTimeout)):
            break

    # Recover once if every title query failed and one failure was transient.
    if outcomes and all(isinstance(outcome, Exception) for outcome in outcomes.values()):
        limited = any(isinstance(outcome, HTTP.LyricsRateLimited) for outcome in outcomes.values())
        retry_query = next((query for query, outcome in outcomes.items()
                            if isinstance(outcome, HTTP.LyricsTransientError)), None)
        if retry_query is not None and not limited and deadline - monotonic() > 1:
            if cancel_event is None:
                sleep(0.2)
            else:
                cancel_event.wait(0.2)
            outcomes[retry_query] = run(retry_query)

    for outcome in outcomes.values():
        collect(outcome)
    if queries and all_title_pages_empty and artist and duration > 0 and artist not in queries:
        collect(run(artist), artist_only=True)

    if cancel_event is not None and cancel_event.is_set():
        raise HTTP.ManualSearchCanceled("歌词搜索已取消")
    candidates = tuple(row for _, row in sorted(found.values(), key=lambda hit: hit[0]))
    # A successful page can be empty; it still means this was not a total failure.
    if failures and got_response:
        status = "partial"
    else:
        status = next((status for _, status in _FAILURES if status in failures),
                      "ok" if candidates else "no_match")
    return SearchResult(candidates, status, got_response)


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
    HTTP.check_search_budget(deadline, cancel_event)
    return {"lrc": lrc, "tlyric": ""}
