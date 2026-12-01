#!/usr/bin/env python3
"""歌词模块的对外门面。

实现按职责拆分：
  lyrics_text.py    解析 / 候选过滤 / 名字匹配 / 语言判定
  lyrics_cache.py   键、路径、命中、写入
  lyrics_fetch.py   网易云候选 / 抓取 / 编排
  lyrics_http.py    共用的限时 HTTP 传输

外部（server / importing / library / tests）继续 from . import lyrics as LY。
"""
from __future__ import annotations

__all__ = [
    'CFG',
    '_cached',
    'cache_path',
    'set_cache_dir',
    'MATCH_NETWORK',
    'MATCH_NO_LYRICS',
    'MATCH_NO_MATCH',
    'MATCH_OK',
    'LyricsNetworkError',
    'LyricsRequestTimeout',
    'ManualSearchCanceled',
    'ManualSearchNetworkError',
    'ManualSearchTimeout',
    'check_search_budget',
    'audio_duration',
    'auto_match',
    'auto_match_status',
    'accept_candidate',
    'fetch_candidate',
    'fetch_lyrics_by_id',
    'get_lrc',
    'get_lrc_status',
    'score_candidate',
    'search_candidates',
    'search_candidates_status',
    'valid_lrc',
    'JP',
    'KANA_RE',
    'HAN_RE',
    'LAT_RE',
    'LRC',
    'clean_artist',
    'format_artist',
    'content_lines',
    'has_timed',
    'is_excluded',
    'is_likely_song',
    'kind',
    'lang_guess',
    'split_name',
    '_match',
    '_norm',
    '_key',
]

from momo_yomi.config import LY as CFG  # noqa: F401

from .lyrics_cache import _cached, cache_path, set_cache_dir  # noqa: F401
from .lyrics_fetch import (MATCH_NETWORK, MATCH_NO_LYRICS, MATCH_NO_MATCH,  # noqa: F401
                           MATCH_OK, audio_duration, auto_match, auto_match_status,
                           fetch_candidate, fetch_lyrics_by_id, get_lrc, get_lrc_status,
                           score_candidate, search_candidates, search_candidates_status,
                           valid_lrc)
from .lyrics_http import (LyricsNetworkError, LyricsRequestTimeout, ManualSearchCanceled,
                          ManualSearchNetworkError, ManualSearchTimeout, check_search_budget)
from .lyrics_text import (JP, KANA_RE, HAN_RE, LAT_RE, LRC,  # noqa: F401
                          accept_candidate, clean_artist, content_lines, has_timed, is_excluded,
                          is_likely_song, kind, lang_guess, split_name)
from .lyrics_text import _match, _norm, format_artist  # noqa: F401
from .lyrics_cache import _key  # noqa: F401
