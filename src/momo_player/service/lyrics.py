"""手动歌词搜索、候选选用和按需自动匹配。"""
from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from threading import Event
from time import monotonic

from momo_yomi.config import JOB, LY as CFG

from ..core import jobs as JOBS
from ..core import library as LIB
from ..core import lrc_doc as DOC
from ..core import lrc_files as LRC
from ..core.lyrics import audio, automatic, document, http as transport, matching, normalize, text
from ..core.lyrics.sources import netease, qq as QQ
from ..core.lyrics.types import Candidate


_SOURCE_FAILURES = frozenset(("timeout", "network_error", "bad_response", "rate_limited"))


def _all_failed_status(statuses):
    if all(status == "timeout" for status in statuses):
        return "timeout"
    if all(status == "bad_response" for status in statuses):
        return "bad_response"
    return "network_error"


def serialize_manual_candidate(candidate: Candidate, duration: float, score: float) -> dict:
    """Serialize an internal candidate to the stable rematch API DTO."""
    delta = (round(candidate.duration - duration, 1)
             if candidate.duration and duration else None)
    return {"id": candidate.id, "name": candidate.name, "artist": candidate.artist,
            "duration": candidate.duration or 0, "delta": delta, "source": candidate.source,
            "score": score}


def _manual_rows(cands: list[Candidate], source, title, artist, duration, *, deadline, cancel_event):
    seen, rows = set(), []
    for candidate in cands:
        transport.check_search_budget(deadline, cancel_event)
        if candidate.source != source or not candidate.id or candidate.id in seen:
            continue
        comparison = candidate
        if source == "qq":
            comparison = QQ.comparison_candidate(title, artist, duration, candidate)
            if comparison is None:
                continue
        elif not matching.accept_candidate(
                comparison, title, duration, min_length=CFG["name_min_len"],
                max_delta=CFG["fallback_max_delta"], is_excluded=text.is_excluded):
            continue
        seen.add(candidate.id)
        rows.append(serialize_manual_candidate(
            candidate, duration, automatic.score_candidate(comparison, title, artist, duration)))
    # QQ already ranks the merged pages before this display limit is applied.
    if source != "qq":
        rows.sort(key=lambda r: -r["score"])
    return rows[:int(CFG["manual_limit"])]


def _search_source(source, search, title, artist, duration, *, deadline, cancel_event):
    try:
        result = search(title, artist, deadline=deadline, cancel_event=cancel_event)
        if source == "qq":
            rows = _manual_rows(result.candidates, source, title, artist, duration,
                                deadline=float("inf"), cancel_event=cancel_event)
            return rows, result.status, result.got_response
        rows = _manual_rows(result, source, title, artist, duration,
                            deadline=deadline, cancel_event=cancel_event)
        return rows, "ok" if rows else "no_match", True
    except (transport.ManualSearchTimeout, transport.LyricsRequestTimeout):
        return [], "timeout", False
    except transport.LyricsRateLimited:
        return [], "rate_limited", False
    except QQ.BadResponse:
        return [], "bad_response", False
    except transport.LyricsNetworkError:
        return [], "network_error", False


def search_manual_candidates(item: dict, duration: float | None, *, deadline: float,
                             cancel_event: Event | None, multi_source: bool = False,
                             on_stage: Callable[[str], None] | None = None) -> dict:
    """搜索并筛选元数据。歌词正文由 pick 抓取和校验。"""
    def check():
        transport.check_search_budget(deadline, cancel_event)

    def stage(name: str):
        check()
        if on_stage is not None:
            on_stage(name)
        check()

    check()
    artist, title = normalize.split_name(item["stem"])
    duration = float(duration or 0)
    if not duration:
        check()
        duration = audio.audio_duration(item["file"])
        check()

    stage("searching")
    if not multi_source:
        cands = netease.search_candidate_records(
            title, artist, deadline=deadline, cancel_event=cancel_event,
        )
        stage("filtering")
        rows = _manual_rows(cands, "netease", title, artist, duration,
                            deadline=deadline, cancel_event=cancel_event)
        status = automatic.MATCH_OK if rows else (automatic.MATCH_NO_LYRICS if cands else automatic.MATCH_NO_MATCH)
        check()
        return {"stem": item["stem"], "candidates": rows, "status": status}

    providers = (("netease", netease.search_candidate_records),
                 ("qq", partial(QQ.search_candidate_records, duration=duration)))
    # Both providers share cancellation and use the job deadline as an upper bound.
    # Join both workers before releasing the parent job's active slot.
    with ThreadPoolExecutor(max_workers=len(providers), thread_name_prefix="lyric-search") as pool:
        futures = [pool.submit(_search_source, name, search, title, artist, duration,
                               deadline=deadline, cancel_event=cancel_event)
                   for name, search in providers]
        outcomes = [future.result() for future in futures]
    if cancel_event is not None and cancel_event.is_set():
        raise transport.ManualSearchCanceled("歌词搜索已取消")

    sources = [{"name": name, "status": status}
               for (name, _), (_, status, _) in zip(providers, outcomes)]
    rows = [row for batch, _, _ in outcomes for row in batch]
    statuses = [source["status"] for source in sources]
    has_incomplete_source = any(status == "partial" or status in _SOURCE_FAILURES
                                for status in statuses)
    has_success_response = any(got_response for _, _, got_response in outcomes)
    result = {"stem": item["stem"], "candidates": rows, "sources": sources}
    if not has_success_response:
        code = _all_failed_status(statuses)
        raise JOBS.JobError(code, "歌词搜索超时" if code == "timeout" else "歌词来源请求失败",
                            result=result | {"status": code})
    if has_incomplete_source:
        result["status"] = "partial"
    else:
        result["status"] = automatic.MATCH_OK if rows else automatic.MATCH_NO_MATCH
    return result


def rematch(ref, duration):
    """旧同步入口保留原有返回结构。"""
    deadline = monotonic() + float(JOB["rematch_timeout_s"])
    item = LIB.resolve(ref)
    if not item:
        return {"stem": "", "candidates": []}
    try:
        return search_manual_candidates(item, duration, deadline=deadline, cancel_event=None)
    except (transport.ManualSearchNetworkError, transport.ManualSearchTimeout):
        return {"stem": item["stem"], "candidates": [], "status": automatic.MATCH_NETWORK}



def pick(uid, song_id, expected_version=None, *, source="netease", deadline=None, cancel_event=None,
         on_stage=None, begin_commit=None, song_payload: Callable[[None, dict], dict]) -> dict:
    """用户选定候选：用网络歌词替换当前歌词（重写 data/lyrics，读音全部重来）。"""
    item = LIB.resolve(uid)
    valid_id = QQ.valid_id if source == "qq" else netease.valid_id
    if not item or source not in ("netease", "qq") or not valid_id(song_id):
        return {"ok": False, "error": "缺少歌曲或无效的候选 id"}
    if deadline is None:
        deadline = monotonic() + JOB["pick_timeout_s"]
    if on_stage:
        on_stage("fetching")
    try:
        fetch = QQ.fetch if source == "qq" else netease.fetch_lyrics_by_id
        hit = fetch(song_id, deadline=deadline, cancel_event=cancel_event)
    except QQ.BadResponse:
        return {"ok": False, "error": "QQ 歌词响应异常，请稍后重试", "error_code": "bad_response"}
    except transport.LyricsRequestTimeout:
        return {"ok": False, "error": "获取歌词超时", "error_code": "timeout"}
    except transport.LyricsNetworkError:
        return {"ok": False, "error": "网络请求失败，请稍后重试", "error_code": "network_error"}
    except transport.ManualSearchTimeout:
        if begin_commit is not None:
            raise
        return {"ok": False, "error": "获取歌词超时"}
    if hit.get("network_error"):
        return {"ok": False, "error": "网络请求失败，请稍后重试", "error_code": "network_error"}
    if on_stage:
        on_stage("validating")
    lrc = hit.get("lrc") or ""
    if not document.valid_lrc(lrc):
        return {"ok": False, "error": "这个候选没有带时间轴的可用歌词", "error_code": "invalid_lyrics"}
    lrc_rows = LRC.plain_lrc_rows(lrc, annotate=False)
    lyric_rows = [r for r in lrc_rows
                  if r.get("kind") == "lyric" and (r.get("text") or "").strip()]
    trans = DOC.translations_from_lrc(
        hit.get("tlyric") or "",
        [{"t": r.get("t"), "text": r.get("text") or ""} for r in lyric_rows])
    # 重写当前歌曲的 nhlrc 正文（备份旧文件），旧读音不保留
    try:
        res = LRC.import_text(item["file"], lrc, item.get("uid"),
                              item["title"], item.get("artist", ""),
                              expected_version=expected_version,
                              translations=trans, begin_commit=begin_commit)
        if res.get("ok"):
            try:
                LIB.refresh(item.get("uid"), flush=False)
                res["refresh_ok"] = True
            except Exception as e:
                res["refresh_ok"] = False
                res["refresh_error"] = str(e)
    except JOBS.JobError:
        raise
    except Exception as e:
        return {"ok": False, "error": "写歌词失败：" + str(e)}
    if not res.get("ok"):
        if res.get("conflict"):
            return res
        return {"ok": False, "error": res.get("error") or "写歌词失败"}
    d = song_payload(None, item)   # 用同一份曲库条目回读刚保存的歌词
    return {"ok": True, "uid": item.get("uid"), "idx": d.get("idx"),
            "lines": len(d.get("lines") or []), "source": source, "source_id": song_id}


def lazy_match(item: dict, *, deadline=None, cancel_event=None, checkpoint=None,
               on_stage=None, begin_commit=None) -> str:
    """按需抓歌词；返回 ok/no_match/no_lyrics/network_error。"""
    if checkpoint:
        checkpoint()
    if LRC.load_rows(item["file"], item.get("uid"), item.get("title"), item.get("artist", "")).get("disabled"):
        if begin_commit:
            begin_commit()
        LIB.set_match_status(item.get("uid"), "disabled")
        return "disabled"
    artist, title = normalize.split_name(item["stem"])
    duration = audio.audio_duration(item["file"])
    if checkpoint:
        checkpoint()
    controls = ({} if deadline is None else dict(deadline=deadline, cancel_event=cancel_event,
                                                on_stage=on_stage, begin_commit=begin_commit))
    _hit, status = automatic.get_lrc_status(title, artist, duration=duration, force=True, **controls)
    if status == automatic.MATCH_NETWORK:
        if begin_commit:
            raise JOBS.JobError("network_error", "网络请求失败，请稍后重试")
    LIB.refresh(item.get("uid"), flush=False)
    LIB.set_match_status(item.get("uid"), status)
    return status
