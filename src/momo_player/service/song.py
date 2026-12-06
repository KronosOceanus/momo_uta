#!/usr/bin/env python3
"""单曲载荷装配、读音编辑和歌词持久化。"""
from __future__ import annotations

from ..core import annotation_cache as ANN_CACHE
from ..core import library as LIB
from ..core import lrc_files as LRC
from ..core import diag
from ..core import song_meta as META
from ..core import vocals as VOC
from ..core.annotation import annotate_line_with_notes, segs_of
from ..core.lrc_doc import new_token_ids, tokens_with_spans, METADATA
from ..core.lyrics import audio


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
        "duration": audio.audio_duration(item["file"]),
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
