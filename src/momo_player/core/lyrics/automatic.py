"""自动歌词匹配以及匹配结果的缓存编排。"""
from __future__ import annotations

from momo_yomi.config import LY as CFG

from . import cache as CACHE
from .matching import accept_candidate
from .text import is_excluded
from .cache import cache_path
from .http import LyricsNetworkError, check_search_budget
from .matching import score_candidate as _score_candidate
from .sources import netease
from .types import Candidate

MATCH_OK = "ok"
MATCH_NO_MATCH = "no_match"
MATCH_NO_LYRICS = "no_lyrics"
MATCH_NETWORK = "network_error"


def score_candidate(c: Candidate, title: str, artist: str, duration: float) -> float:
    return _score_candidate(c, title, artist, duration, min_length=CFG["name_min_len"],
                            weights=CFG["weights"], delta_tiers=CFG["delta_tiers"])


def auto_match_status(title: str, artist: str, duration: float, *,
                      deadline=None, cancel_event=None, on_stage=None) -> tuple[dict | None, str]:
    """自动匹配；返回 (hit, status)，status 区分无候选/无可用歌词/网络错误。"""
    controls = {} if deadline is None else dict(deadline=deadline, cancel_event=cancel_event)
    if on_stage:
        on_stage("searching")
    try:
        records = netease.search_candidate_records(title, artist, **controls)
    except LyricsNetworkError:
        return None, MATCH_NETWORK
    if not records:
        return None, MATCH_NO_MATCH
    if on_stage:
        on_stage("fetching")
    ranked = sorted((row.with_score(score_candidate(row, title, artist, duration))
                     for row in records), key=lambda row: -(row.score or 0))
    for record in ranked[:int(CFG["auto_try"])]:
        if deadline is not None:
            check_search_budget(deadline, cancel_event)
        if not accept_candidate(record, title, duration, min_length=CFG["name_min_len"],
                                max_delta=CFG["fallback_max_delta"], is_excluded=is_excluded):
            continue
        try:
            hit = netease.fetch_candidate(record, **controls)
        except LyricsNetworkError:
            return None, MATCH_NETWORK
        if hit:
            return hit, MATCH_OK
    return None, MATCH_NO_LYRICS


def get_lrc_status(title: str, artist: str, use_cache: bool = True,
                   duration: float = 0.0, force: bool = False,
                   network: bool = True, *, deadline=None, cancel_event=None,
                   on_stage=None, begin_commit=None) -> tuple[dict | None, str]:
    p = cache_path(title, artist)
    if use_cache and not force:
        old = CACHE.read_match(p, duration)
        if old is not None:
            return old, (MATCH_OK if old.get("lrc") else (old.get("reason") or MATCH_NO_MATCH))
    if not network:
        return None, "offline"
    controls = ({} if deadline is None else
                dict(deadline=deadline, cancel_event=cancel_event, on_stage=on_stage))
    hit, status = auto_match_status(title, artist, duration, **controls)
    if status == MATCH_NETWORK:
        return None, status            # 网络失败不写负缓存
    if begin_commit:
        begin_commit()
    CACHE.write_match(p, title, artist, hit, status)
    return hit, status


def get_lrc(title: str, artist: str, use_cache: bool = True, duration: float = 0.0,
            force: bool = False, network: bool = True) -> dict | None:
    return get_lrc_status(title, artist, use_cache, duration, force, network)[0]
