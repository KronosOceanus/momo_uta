#!/usr/bin/env python3
"""单曲业务：载荷装配、改读音、重新匹配、选候选、懒匹配。

只依赖 core 与引擎；不碰 HTTP。
"""
from __future__ import annotations

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from threading import Event
from time import monotonic

from momo_yomi.config import JOB

from ..core import annotation_cache as ANN_CACHE
from ..core import jobs as JOBS
from ..core import library as LIB
from ..core import lrc_files as LRC
from ..core import lrc_doc as DOC
from ..core import diag
from ..core import lyrics as LY
from ..core import lyrics_qq as QQ
from ..core import song_meta as META
from ..core import vocals as VOC
from ..core.annotation import annotate_line_with_notes, segs_of
from ..core.lrc_doc import new_token_ids, tokens_with_spans, METADATA

KANA_RE = re.compile(r"[\u3040-\u30ff]")
HAN_RE = re.compile(r"[\u4e00-\u9fff]")
LAT_RE = re.compile(r"[A-Za-z]")




def load_lyrics(item: dict) -> tuple[dict, bool]:
    """普通页与 LRC 编辑共用的唯一歌词入口。"""
    doc = LRC.load_rows(item["file"], item.get("uid"),
                        item["title"], item.get("artist", ""))
    has_lyric = any(row.get("kind") == "lyric" and (row.get("text") or "").strip()
                    for row in (doc.get("rows") or []))
    return doc, has_lyric


def persist_cache(item: dict, expected_version: str | None = None) -> dict:
    """把当前缓存歌词落成 nhlrc；已有 nhlrc 时只返回状态，不重写。"""
    doc, _usable = load_lyrics(item)
    if not doc.get("ok"):
        return {"ok": False,
                "error": doc.get("error") or "无法读取歌词",
                "uid": item.get("uid")}
    if doc.get("disabled"):
        return {"ok": False, "error": "歌词已禁用", "uid": item.get("uid")}
    if doc.get("kind") == "nhlrc":
        return {"ok": True, "already": True, "version": doc.get("version"),
                "uid": item.get("uid")}
    rows = doc.get("rows") or []
    if not any((ln.get("text") or "").strip() for ln in rows):
        return {"ok": False, "error": "没有可保存的歌词", "uid": item.get("uid")}
    if expected_version is None:
        expected_version = doc.get("version")
    res = LRC.save_rows(item["file"], rows, uid=item.get("uid"),
                        title=item["title"], artist=item.get("artist", ""),
                        expected_version=expected_version,
                        trans_lang=doc.get("trans_lang") or "zh")
    if res.get("ok"):
        try:
            LIB.refresh(item.get("uid"), flush=False)
            res["refresh_ok"] = True
        except Exception as e:
            diag.log("library", f"缓存落盘后刷新失败 uid={item.get('uid')}: {e}")
            res["refresh_ok"] = False
            res["refresh_error"] = str(e)
        res["already"] = False
        res["uid"] = item.get("uid")
    return res


def _reset_v2(item: dict, expected_version=None) -> dict | None:
    """v2 重置读音：保留 rows 顺序/metadata/空行/译文，只重建 token。"""
    doc, _has_lines = load_lyrics(item)
    if not doc.get("ok") or doc.get("disabled"):
        return None
    rows = doc.get("rows") or []
    for row in rows:
        if row.get("kind") != "lyric" or not (row.get("text") or "").strip():
            continue
        try:
            r = annotate_line_with_notes(row.get("text") or "")
            segs = segs_of(r)
            tids = new_token_ids(len(segs))
            row["tokens"] = tokens_with_spans(segs, tids, row.get("text") or "")
        except Exception as e:
            diag.log("annotate", f"重置读音失败：{e}")
            return {"ok": False, "error": "重置读音失败"}
    snap = LRC.snapshot_current(item["file"], item.get("uid"),
                                item["title"], item.get("artist", ""),
                                reason="reset_readings")
    if not snap.get("ok") and LRC.exists(item["file"], item.get("uid")):
        return {"ok": False, "error": "无法创建快照，已取消重置读音"}
    res = LRC.save_rows(item["file"], rows, uid=item.get("uid"),
                        title=item["title"], artist=item.get("artist", ""),
                        expected_version=expected_version,
                        trans_lang=doc.get("trans_lang") or "zh")
    if res.get("ok"):
        try:
            res["library"] = LIB.refresh(item.get("uid"), flush=False)
            res["refresh_ok"] = True
        except Exception as e:
            res["refresh_ok"] = False
            res["refresh_error"] = str(e)
    return res


def reset_readings(item: dict, expected_version=None) -> dict | None:
    """重置全部读音：body/metadata/translation 不动，只重建 token。"""
    return _reset_v2(item, expected_version=expected_version)


def _payload_base(item: dict, idx, uid, doc: dict) -> dict:
    """所有分支共用的载荷字段；idx 只做展示，统一为字符串或 None。"""
    return {
        "uid": uid,
        "idx": None if idx is None else str(idx),
        "key": item["key"],
        "title": item["title"],
        "artist": item.get("artist", ""),
        "version": doc.get("version"),
        "duration": LY.audio_duration(item["file"]),
        "audio": f"/audio/{uid}",
        "offset": float(META.get(uid, "offset", 0.0) or 0.0),
        "vocals": VOC.status(uid),
    }


def _credit_lines(rows: list[dict]) -> list[dict]:
    """歌词页顶部的制作信息；标签行本身不作为歌词显示。"""
    out = []
    for row in rows:
        if row.get("kind") != "metadata":
            continue
        text = row.get("text") or ""
        if METADATA.fullmatch(text.strip()):
            continue
        out.append({"text": text, "t": row.get("t")})
    return out


def _rows_payload(item: dict, idx, uid, doc: dict, base: dict | None = None) -> dict:
    """唯一载荷投影：所有本地文档都先成为 rows。"""
    from .lyric_document import playable_rows
    rows = doc.get("rows") or []
    if base is None:
        base = _payload_base(item, idx, uid, {"version": doc.get("version")})
    lines = []
    for row in playable_rows(rows):
        text = row.get("text") or ""
        stored = [[tok.get("base", ""), tok.get("ruby"), tok.get("level")]
                  for tok in (row.get("tokens") or [])]
        fields = ANN_CACHE.line_fields(text, stored or None)
        fields.update({"t": row.get("t"), "text": text, "raw": text,
                       "lid": row.get("lid"), "trans": row.get("trans") or ""})
        lines.append(fields)
    # V2 文档即使只有 metadata/blank 也算“明确无歌词”，不再懒匹配；
    # plain/cache 没有可播放行时仍应 pending。
    has_doc = bool(doc.get("exists")) and doc.get("kind") == "nhlrc"
    return {**base, "pending": (not lines) and not has_doc, "lines": lines,
            "credits": _credit_lines(rows), "nhlrc": doc.get("kind") == "nhlrc",
            "disabled": False}


def song_payload(ref, _item=None) -> dict:
    item = _item or LIB.resolve(ref)
    if not item:
        raise KeyError("没有这首歌")
    uid = item.get("uid")
    idx = LIB.idx_for(uid or ref)
    doc, _has_lines = load_lyrics(item)
    if not doc.get("ok"):
        raise KeyError(doc.get("error") or "没有歌词")
    base = _payload_base(item, idx, uid, doc)
    if doc.get("disabled"):
        return {**base, "pending": False, "disabled": True,
                "lines": [], "nhlrc": False}
    payload = _rows_payload(item, idx, uid, doc, base)
    if not payload.get("lines"):
        payload["match_status"] = item.get("match_status") or ""
    return payload


def edit_line(uid, li, start, reading, lid=None, expected_version=None):
    """改一处的读音：所有文档先加载成 rows，再写回 V2。"""
    item = LIB.resolve(uid)
    if not item or not reading:
        return None
    from ..core.lyric_rows import playable as playable_rows
    doc, _has_lines = load_lyrics(item)
    if not doc.get("ok") or doc.get("disabled"):
        return None
    rows = doc.get("rows") or []
    if lid:
        row = next((r for r in rows
                    if r.get("kind") == "lyric" and r.get("lid") == lid), None)
    else:
        items = playable_rows(rows)
        row = items[li] if 0 <= li < len(items) else None
    if not row:
        if lid:
            return {"ok": False, "error": "歌词行已变化，请重新加载"}
        return None
    text = row.get("text") or ""
    if not text.strip():
        return None
    token = next((t for t in (row.get("tokens") or [])
                  if int(t.get("start", -1)) == int(start)), None)
    if token:
        token["ruby"] = reading
        token["level"] = "A"
    else:
        # 新导入/未注音的 rows 还没有 token：按 start 现算一次并落 token。
        from ..core.lrc_doc import utf16_to_cp
        r = annotate_line_with_notes(text, extra_start=utf16_to_cp(text, start),
                                     extra_reading=reading)
        segs = segs_of(r)
        tids = new_token_ids(len(segs))
        row["tokens"] = tokens_with_spans(segs, tids, text)
        # 按 start 找回刚才新增的 token，返回给前端。
        token = next((t for t in row["tokens"]
                      if int(t.get("start", -1)) == int(start)), None)
    saved = LRC.save_rows(item["file"], rows, uid=item.get("uid"),
                          title=item["title"], artist=item.get("artist", ""),
                          expected_version=(expected_version
                                            if expected_version is not None
                                            else doc.get("version")),
                          trans_lang=doc.get("trans_lang") or "zh")
    if not saved.get("ok"):
        return saved
    try:
        LIB.refresh(item.get("uid"), flush=False)
    except Exception as e:
        diag.log("library", f"v2 改读音后刷新失败 uid={item.get('uid')}: {e}")
    segs = [[t.get("base", ""), t.get("ruby"), t.get("level")]
            for t in (row.get("tokens") or [])]
    fields = ANN_CACHE.line_fields(text, segs or None)
    return {"line": li, "lid": row.get("lid"),
            "tid": token.get("tid") if token else None,
            "ruby": fields.get("ruby", ""),
            "rm": fields.get("rm", ""), "ky": fields.get("ky", ""),
            "rmH": fields.get("rmH", ""), "kyH": fields.get("kyH", ""),
            "version": saved.get("version")}


ManualSearchCanceled = LY.ManualSearchCanceled
ManualSearchNetworkError = LY.ManualSearchNetworkError
ManualSearchTimeout = LY.ManualSearchTimeout


def _manual_rows(cands, source, title, artist, duration, *, deadline, cancel_event):
    seen, rows = set(), []
    for c in cands:
        LY.check_search_budget(deadline, cancel_event)
        if not c or not c.get("id") or c["id"] in seen:
            continue
        comparison = c
        if source == "qq":
            comparison = QQ.comparison_candidate(title, artist, duration, c)
            if comparison is None:
                continue
        elif not LY.accept_candidate(comparison, title, artist, duration):
            continue
        delta = (round(c["duration"] - duration, 1)
                 if c.get("duration") and duration else None)
        seen.add(c["id"])
        rows.append({"id": c["id"], "name": c.get("name", ""), "artist": c.get("artist", ""),
                     "duration": c.get("duration") or 0, "delta": delta, "source": source,
                     "score": LY.score_candidate(comparison, title, artist, duration)})
    rows.sort(key=lambda r: -r["score"])
    return rows[:int(LY.CFG["manual_limit"])]


def _search_source(source, search, title, artist, duration, *, deadline, cancel_event):
    try:
        cands = search(title, artist, deadline=deadline, cancel_event=cancel_event)
        rows = _manual_rows(cands, source, title, artist, duration,
                            deadline=deadline, cancel_event=cancel_event)
        return rows, "ok" if rows else "no_match"
    except (LY.ManualSearchTimeout, LY.LyricsRequestTimeout):
        return [], "timeout"
    except QQ.BadResponse:
        return [], "bad_response"
    except LY.LyricsNetworkError:
        return [], "network_error"


def search_manual_candidates(item: dict, duration: float | None, *, deadline: float,
                             cancel_event: Event | None, multi_source: bool = False,
                             on_stage: Callable[[str], None] | None = None) -> dict:
    """搜索并筛选元数据。歌词正文由 pick 抓取和校验。"""
    def check():
        LY.check_search_budget(deadline, cancel_event)

    def stage(name: str):
        check()
        if on_stage is not None:
            on_stage(name)
        check()

    check()
    artist, title = LY.split_name(item["stem"])
    duration = float(duration or 0)
    if not duration:
        check()
        duration = LY.audio_duration(item["file"])
        check()

    stage("searching")
    if not multi_source:
        cands = LY.search_candidates(title, artist, deadline=deadline, cancel_event=cancel_event)
        stage("filtering")
        rows = _manual_rows(cands, "netease", title, artist, duration,
                            deadline=deadline, cancel_event=cancel_event)
        status = LY.MATCH_OK if rows else (LY.MATCH_NO_LYRICS if cands else LY.MATCH_NO_MATCH)
        check()
        return {"stem": item["stem"], "candidates": rows, "status": status}

    providers = (("netease", LY.search_candidates),
                 ("qq", partial(QQ.search, duration=duration)))
    # Each transfer shares the cancellation signal and absolute deadline. Join
    # both workers before releasing the parent job's active slot.
    with ThreadPoolExecutor(max_workers=len(providers), thread_name_prefix="lyric-search") as pool:
        futures = [pool.submit(_search_source, name, search, title, artist, duration,
                               deadline=deadline, cancel_event=cancel_event)
                   for name, search in providers]
        outcomes = [future.result() for future in futures]
    if cancel_event is not None and cancel_event.is_set():
        raise ManualSearchCanceled("歌词搜索已取消")

    sources = [{"name": name, "status": status}
               for (name, _), (_, status) in zip(providers, outcomes)]
    rows = [row for batch, _ in outcomes for row in batch]
    statuses = [source["status"] for source in sources]
    result = {"stem": item["stem"], "candidates": rows, "sources": sources}
    if rows:
        result["status"] = LY.MATCH_OK
    elif all(status == LY.MATCH_NO_MATCH for status in statuses):
        result["status"] = LY.MATCH_NO_MATCH
    elif LY.MATCH_NO_MATCH in statuses:
        result["status"] = "partial"
    elif all(status == "timeout" for status in statuses):
        raise JOBS.JobError("timeout", "歌词搜索超时", result=result)
    else:
        raise JOBS.JobError("network_error", "歌词来源请求失败", result=result)
    return result


def rematch(ref, duration):
    """旧同步入口保留原有返回结构。"""
    deadline = monotonic() + float(JOB["rematch_timeout_s"])
    item = LIB.resolve(ref)
    if not item:
        return {"stem": "", "candidates": []}
    try:
        return search_manual_candidates(item, duration, deadline=deadline, cancel_event=None)
    except (ManualSearchNetworkError, ManualSearchTimeout):
        return {"stem": item["stem"], "candidates": [], "status": LY.MATCH_NETWORK}


def valid_candidate_id(source, candidate_id) -> bool:
    if source == "qq":
        return QQ.valid_id(candidate_id)
    return source == "netease" and (
        (type(candidate_id) is int and 0 < candidate_id < 10**20) or
        (isinstance(candidate_id, str) and 0 < len(candidate_id) <= 20
         and candidate_id.isascii() and candidate_id.isdecimal() and int(candidate_id) > 0))


def pick(uid, song_id, expected_version=None, *, source="netease", deadline=None, cancel_event=None,
         on_stage=None, begin_commit=None) -> dict:
    """用户选定候选：用网络歌词替换当前歌词（重写 data/lyrics，读音全部重来）。"""
    item = LIB.resolve(uid)
    if not item or not valid_candidate_id(source, song_id):
        return {"ok": False, "error": "缺少歌曲或无效的候选 id"}
    if deadline is None:
        deadline = monotonic() + JOB["pick_timeout_s"]
    if on_stage:
        on_stage("fetching")
    try:
        fetch = QQ.fetch if source == "qq" else LY.fetch_lyrics_by_id
        hit = fetch(song_id, deadline=deadline, cancel_event=cancel_event)
    except QQ.BadResponse:
        return {"ok": False, "error": "QQ 歌词响应异常，请稍后重试", "error_code": "bad_response"}
    except LY.LyricsRequestTimeout:
        return {"ok": False, "error": "获取歌词超时", "error_code": "timeout"}
    except LY.LyricsNetworkError:
        return {"ok": False, "error": "网络请求失败，请稍后重试", "error_code": "network_error"}
    except ManualSearchTimeout:
        if begin_commit is not None:
            raise
        return {"ok": False, "error": "获取歌词超时"}
    if hit.get("network_error"):
        return {"ok": False, "error": "网络请求失败，请稍后重试", "error_code": "network_error"}
    if on_stage:
        on_stage("validating")
    lrc = hit.get("lrc") or ""
    if not LY.valid_lrc(lrc):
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
    d = song_payload(None, item)   # 用刚保存的同一份条目回读，不再回查 idx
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
    artist, title = LY.split_name(item["stem"])
    duration = LY.audio_duration(item["file"])
    if checkpoint:
        checkpoint()
    controls = ({} if deadline is None else dict(deadline=deadline, cancel_event=cancel_event,
                                                on_stage=on_stage, begin_commit=begin_commit))
    _hit, status = LY.get_lrc_status(title, artist, duration=duration, force=True, **controls)
    if status == LY.MATCH_NETWORK:
        if begin_commit:
            raise JOBS.JobError("network_error", "网络请求失败，请稍后重试")
    LIB.refresh(item.get("uid"), flush=False)
    LIB.set_match_status(item.get("uid"), status)
    return status


# ── HTTP 用得着的两个封装 ─────────────────────────────
def edit_line_action(req) -> dict:
    """改一处读音（HTTP 用）：优先用 lid 重新定位，避免旧 line 顺序。"""
    line = int(req.get("line", -1))
    start = int(req.get("start", -1))
    reading = str(req.get("reading") or "")
    uid = req.get("uid")
    lid = req.get("lid")
    r = edit_line(uid, line, start, reading, lid=lid,
                  expected_version=req.get("version"))
    if not r:
        return {"ok": False, "error": "读音保存失败"}
    r["uid"] = uid
    return r
