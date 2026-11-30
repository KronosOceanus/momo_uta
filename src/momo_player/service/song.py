#!/usr/bin/env python3
"""单曲业务：载荷装配、改读音、重新匹配、选候选、懒匹配。

只依赖 core 与引擎；不碰 HTTP。
"""
from __future__ import annotations

import re

from ..core import annotation_cache as ANN_CACHE
from ..core import library as LIB
from ..core import lrc_files as LRC
from ..core import lrc_doc as DOC
from ..core import diag
from ..core import fsio as FS
from ..core import lyrics as LY
from ..core import song_meta as META
from ..core import vocals as VOC
from ..core.annotation import (annotate_line_with_notes,
                               annotate_line_with_token_overrides,
                               segs_of)
from ..core.lrc_doc import (new_line_id, new_token_ids, tokens_with_spans,
                            METADATA, is_metadata_text)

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


def _annotate_lines(lines, stored=None, reuse=None, old_texts=None,
                    tokens=None, old_token_values=None):
    """按行生成读音；行内正文变化时按 token id 保留读音。"""
    ann = {}
    stored = stored or {}
    reuse = reuse or set()
    old_texts = old_texts or {}
    tokens = tokens or {}
    old_token_values = old_token_values or {}
    for i, ln in enumerate(lines):
        text = (ln.get("text") or "").strip()
        if not text:
            continue
        st = stored.get(i)
        if i in reuse and st and "".join(x[0] for x in st) == text:
            ann[i] = st
            continue
        try:
            line_tokens = tokens.get(i) or []
            if line_tokens and old_token_values:
                ann[i] = segs_of(annotate_line_with_token_overrides(
                    text, line_tokens, old_token_values))
            elif st and old_texts.get(i) not in (None, text):
                from ..core.annotation import annotate_line_preserving_notes
                ann[i] = segs_of(annotate_line_preserving_notes(text, old_texts[i], st))
            else:
                ann[i] = segs_of(annotate_line_with_notes(text, stored=st))
        except Exception as e:
            diag.log("annotate", f"第 {i} 行注音失败：{e}")
    return ann


def _saved_identities(body_rows, ann, line_ids, token_ids):
    """保存响应：把后端新生成的 lid/tid 回传给编辑器。"""
    out = []
    for bi, seg in sorted((ann or {}).items()):
        if bi >= len(body_rows) or not seg:
            continue
        lid = (line_ids or {}).get(bi)
        tids = (token_ids or {}).get(bi) or []
        if not lid or len(tids) != len(seg):
            continue
        payload = body_rows[bi].get("text") or ""
        tokens = tokens_with_spans(seg, tids, payload)
        if tokens:
            out.append({"i": bi, "text": payload,
                        "lid": lid, "tokens": tokens})
    return out


def _body_layout(rows):
    """把编辑器行拆成非空歌词行与 body → lyric 映射。"""
    lyric_rows = []
    body_to_lyric = {}
    for bi, ln in enumerate(rows or []):
        text = (ln.get("text") or "").strip()
        if not text:
            continue
        # metadata 不参与 compact 歌词下标；否则缓存翻译会整体错位。
        if ln.get("kind") == "metadata" or is_metadata_text(text):
            continue
        body_to_lyric[bi] = len(lyric_rows)
        lyric_rows.append(ln)
    return lyric_rows, body_to_lyric


def _old_save_layout(doc):
    """收集旧文档的 compact/body 标注、身份和 token 值。"""
    old_body_rows = doc.get("body_rows") or doc.get("lines") or []
    _old_lyric_rows, old_body_to_lyric = _body_layout(old_body_rows)
    old_ann = {bi: (doc.get("annotations") or {}).get(li)
               for bi, li in old_body_to_lyric.items()
               if (doc.get("annotations") or {}).get(li)}
    old_lids = {bi: (doc.get("line_ids") or {}).get(li)
                for bi, li in old_body_to_lyric.items()}
    old_tids = {bi: (doc.get("token_ids") or {}).get(li)
                for bi, li in old_body_to_lyric.items()}
    old_texts = {bi: (ln.get("text") or "").strip()
                 for bi, ln in enumerate(old_body_rows)}
    old_token_values = {}
    compact_tids = doc.get("token_ids") or {}
    for i, segs in (doc.get("annotations") or {}).items():
        ids = compact_tids.get(i) or []
        for ti, seg in enumerate(segs):
            if ti < len(ids):
                old_token_values[ids[ti]] = seg
    return {"body_rows": old_body_rows, "body_to_lyric": old_body_to_lyric,
            "ann": old_ann, "lids": old_lids, "tids": old_tids,
            "texts": old_texts, "token_values": old_token_values}


def _map_new_to_old(body_rows, old):
    """新 body 行 → 旧 body 行：lid 优先，文本匹配，最后位置兜底。"""
    used = set()
    mapped = {}
    old_body = old.get("body_rows") or []
    old_by_lid = {lid: bi for bi, lid in (old.get("lids") or {}).items() if lid}

    # 第一轮：能对上的 lid。
    for bi, ln in enumerate(body_rows):
        lid = ln.get("lid")
        old_bi = old_by_lid.get(lid) if lid else None
        if old_bi is not None and old_bi not in used:
            mapped[bi] = old_bi
            used.add(old_bi)

    # 第二轮：没有 lid 的行先按文本匹配，交换/重排也能找回读音。
    for bi, ln in enumerate(body_rows):
        if bi in mapped or ln.get("lid"):
            continue
        text = ln.get("text") or ""
        for old_bi, old_ln in enumerate(old_body):
            if old_bi not in used and (old_ln.get("text") or "") == text:
                mapped[bi] = old_bi
                used.add(old_bi)
                break

    # 第三轮：剩下的、行数不变的无 lid 编辑行才按位置兜底。
    if len(body_rows) == len(old_body):
        for bi, ln in enumerate(body_rows):
            if bi in mapped or ln.get("lid") or bi in used:
                continue
            mapped[bi] = bi
            used.add(bi)
    return mapped


def _tokens_match_old(line, old_bi, old):
    """整行 token 序列与旧 tid/span/base 完全一致时才允许整行快路径。"""
    tokens = line.get("tokens") or []
    old_segs = (old.get("ann") or {}).get(old_bi) or []
    old_ids = (old.get("tids") or {}).get(old_bi) or []
    text = line.get("text") or ""
    if not tokens or len(tokens) != len(old_segs) or len(old_ids) != len(old_segs):
        return False
    pos = 0
    for i, seg in enumerate(old_segs):
        base = str(seg[0] or "")
        end = pos + len(base)
        tok = tokens[i] if i < len(tokens) else None
        if not tok or tok.get("tid") != old_ids[i]:
            return False
        try:
            tok_start = DOC.utf16_to_cp(text, int(tok.get("start")))
            tok_end = DOC.utf16_to_cp(text, int(tok.get("end")))
        except (TypeError, ValueError):
            return False
        if tok_start != pos or tok_end != end or tok.get("base") != base:
            return False
        if text[pos:end] != base:
            return False
        pos = end
    return pos == len(text)


def _line_reuse(line, old_bi, old):
    """整行复用的唯一判定：注音和 ID 必须共用。"""
    if old_bi is None:
        return False
    st = (old.get("ann") or {}).get(old_bi)
    if not st:
        return False
    if (line.get("text") or "") != (old.get("texts") or {}).get(old_bi, ""):
        return False
    tokens = line.get("tokens") or []
    if not tokens:
        return True
    return _tokens_match_old(line, old_bi, old)


def _build_reuse(body_rows, mapped, old):
    return {bi for bi, ln in enumerate(body_rows)
            if _line_reuse(ln, mapped.get(bi), old)}


def _annotate_for_save(mode, body_rows, lyric_rows, body_to_lyric,
                       doc, old, annotations):
    """按保存模式生成 body-keyed annotation，并返回共用身份映射。"""
    mapped = _map_new_to_old(body_rows, old)
    reuse = _build_reuse(body_rows, mapped, old)
    if mode == "align":
        old_ann = {bi: old["ann"][old_bi] for bi, old_bi in mapped.items()
                   if old.get("ann", {}).get(old_bi)}
        old_texts = {bi: old["texts"].get(old_bi, "")
                     for bi, old_bi in mapped.items()}
        tokens = {bi: (ln.get("tokens") or [])
                  for bi, ln in enumerate(body_rows)}
        ann = _annotate_lines(body_rows, old_ann, reuse=reuse,
                              old_texts=old_texts, tokens=tokens,
                              old_token_values=old["token_values"])
        return ann, mapped, reuse
    if mode == "annotated":
        return ({bi: annotations[li] for bi, li in body_to_lyric.items()
                 if annotations and li in annotations}, mapped, reuse)
    if mode == "reset":
        return _annotate_lines(body_rows), mapped, reuse
    if mode == "replace":
        return annotations or {}, mapped, reuse
    raise ValueError("未知歌词保存模式：" + str(mode))


def _save_translations(body_rows, body_to_lyric, doc, old, translations):
    """translations 缺省时从显式行/旧文档回退；否则是 body-keyed 快照。"""
    if translations is None:
        if any("trans" in x for x in body_rows):
            translations = {bi: x.get("trans") or ""
                            for bi, x in enumerate(body_rows)}
        else:
            old_body_trans = {}
            for bi, li in old["body_to_lyric"].items():
                text = (doc.get("translations") or {}).get(li, "")
                if str(text or "").strip():
                    old_body_trans[bi] = text
            return DOC.align_translations(body_rows, old["body_rows"], old_body_trans)
    # 显式快照：{} 表示清空全部；只接受非空歌词 body 行。
    return {int(k): str(v or "").strip()
            for k, v in (translations or {}).items()
            if str(v or "").strip() and int(k) in body_to_lyric}


def _resolve_save_ids(body_rows, ann, old, old_map, reuse, line_ids, token_ids):
    """保留未改行的身份；改行只保留能按 tid/span 对上的 token。"""
    out_lids = dict(line_ids or {})
    for bi, ln in enumerate(body_rows):
        if ln.get("lid"):
            out_lids.setdefault(bi, ln["lid"])
    out_tids = dict(token_ids or {})
    for bi, ln in enumerate(body_rows):
        old_bi = old_map.get(bi)
        if bi not in out_lids:
            out_lids[bi] = (old["lids"].get(old_bi) if old_bi is not None else None) or new_line_id()
        seg = (ann or {}).get(bi)
        if not seg or bi in out_tids:
            continue
        old_ids = old["tids"].get(old_bi) if old_bi is not None else None
        if bi in reuse and isinstance(old_ids, list) and len(old_ids) == len(seg):
            out_tids[bi] = old_ids
            continue
        fresh = new_token_ids(len(seg))
        used = set()
        pos = 0
        text = ln.get("text") or ""
        for ti, new_seg in enumerate(seg):
            base = new_seg[0] if new_seg else ""
            start, end = pos, pos + len(base)
            pos = end
            for tok in (ln.get("tokens") or []):
                tid = tok.get("tid")
                if not tid or tid in used:
                    continue
                try:
                    tok_start = DOC.utf16_to_cp(text, int(tok.get("start")))
                    tok_end = DOC.utf16_to_cp(text, int(tok.get("end")))
                except (TypeError, ValueError):
                    continue
                old_seg = old["token_values"].get(tid)
                if tok_start == start and \
                   tok_end == end and \
                   tok.get("base") == base and \
                   old_seg and old_seg[0] == base:
                    fresh[ti] = tid
                    used.add(tid)
                    break
        out_tids[bi] = fresh
    return out_lids, out_tids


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


def save_lyrics(item: dict, lines=None, mode="align", annotations=None,
                text=None, expected_version=None, translations=None,
                trans_lang=None, line_ids=None, token_ids=None,
                compact_translations=None) -> dict:
    """唯一的歌词权威写入口：锁内读改写 + 版本校验 + 原子替换。

    mode:
      align      正文没变的行保留旧读音，改字/新行重新注音
      annotated  调用方已经算好 annotations
      replace    换正文（text 或 lines+annotations），旧读音不保留
      reset      正文不变，全部按默认引擎重新注音
    """
    uid = item.get("uid")
    title = item.get("title", "")
    artist = item.get("artist", "")
    saved_ids = []
    if mode == "reset" and lines is None:
        v2 = _reset_v2(item, expected_version=expected_version)
        if v2 is not None:
            return v2
    with LRC.LOCK, FS.locked(LRC.lock_path()):
        if mode == "replace" and text is not None:
            compact = compact_translations if compact_translations is not None else translations
            res = LRC.import_text(item["file"], text, uid, title, artist,
                                  expected_version=expected_version,
                                  translations=compact,
                                  trans_lang=trans_lang)
        else:
            doc = LRC.load(item["file"], uid, title, artist)
            if trans_lang is None:
                trans_lang = doc.get("trans_lang") or "zh"
            if mode == "reset" and lines is None:
                lines = doc.get("body_rows") or doc.get("lines") or []
            body_rows = lines or []
            lyric_rows, body_to_lyric = _body_layout(body_rows)
            old = _old_save_layout(doc)
            ann, old_map, reuse = _annotate_for_save(mode, body_rows, lyric_rows,
                                                     body_to_lyric, doc, old, annotations)
            trans = _save_translations(body_rows, body_to_lyric, doc, old,
                                       translations)
            out_lids, out_tids = _resolve_save_ids(body_rows, ann, old, old_map,
                                                   reuse, line_ids, token_ids)
            res = LRC.save(item["file"], body_rows, ann, uid=uid, title=title,
                           artist=artist, expected_version=expected_version,
                           translations=trans, trans_lang=trans_lang,
                           line_ids=out_lids, token_ids=out_tids,
                           metadata=doc.get("metadata"))
            if res.get("ok"):
                saved_ids = _saved_identities(body_rows, ann, out_lids, out_tids)
    if res.get("ok") and saved_ids:
        res["ids"] = saved_ids
    if uid and res.get("ok") and not res.get("skipped"):
        try:
            res["library"] = LIB.refresh(uid, flush=False)
            for _, v in LIB.snapshot():
                if v.get("uid") == uid:
                    v["has_lyric"] = True
                    break
            res["refresh_ok"] = True
        except Exception as e:
            # 写入已经成功；刷新失败不能伪装成"歌词没保存"
            diag.log("library", f"保存后刷新失败 uid={uid}: {e}")
            res["refresh_ok"] = False
            res["refresh_error"] = str(e)
    return res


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


def _rows_payload(item: dict, idx, uid, doc: dict) -> dict:
    """唯一载荷投影：所有本地文档都先成为 rows。"""
    from .lyric_document import playable_rows
    rows = doc.get("rows") or []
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
    item["has_lyric"] = bool(lines)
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
        item["has_lyric"] = False
        return {**base, "pending": False, "disabled": True,
                "lines": [], "nhlrc": False}
    payload = _rows_payload(item, idx, uid, doc)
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
        return None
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


def rematch(ref, duration):
    """重新匹配：候选只来自网络（网易云），不掺本地缓存。

    搜索接口只返回元数据；候选正文在用户 pick 时才抓取。
    列表里可能出现没有时间轴的候选，pick 阶段会再次校验并报错。
    """
    item = LIB.resolve(ref)
    if not item:
        return {"stem": "", "candidates": []}
    artist, title = LY.split_name(item["stem"])
    duration = float(duration or 0) or LY.audio_duration(item["file"])

    seen, rows = set(), []

    def add(c, src):
        if not c or not c.get("id") or c["id"] in seen:
            return
        if not LY.accept_candidate(c, title, artist, duration):
            return
        delta = (round(c["duration"] - duration, 1)
                 if c.get("duration") and duration else None)
        seen.add(c["id"])
        rows.append({"id": c["id"], "name": c.get("name", ""), "artist": c.get("artist", ""),
                     "duration": c.get("duration") or 0, "delta": delta, "source": src,
                     "score": LY.score_candidate(c, title, artist, duration)})

    cands, status = LY.search_candidates_status(title, artist)
    for c in cands:
        add(c, "netease")

    rows.sort(key=lambda r: -r["score"])
    if status == LY.MATCH_OK and not rows:
        status = LY.MATCH_NO_LYRICS
    return {"stem": item["stem"], "candidates": rows[:int(LY.CFG["manual_limit"])],
            "status": status}

def pick(uid, song_id, expected_version=None) -> dict:
    """用户选定候选：用网络歌词替换当前歌词（重写 data/lyrics，读音全部重来）。"""
    item = LIB.resolve(uid)
    if not item or not song_id:
        return {"ok": False, "error": "缺少歌曲或候选 id"}
    artist, title = LY.split_name(item["stem"])
    hit = LY.fetch_lyrics_by_id(song_id)
    if hit.get("network_error"):
        return {"ok": False, "error": "网络请求失败，请稍后重试"}
    lrc = hit.get("lrc") or ""
    if not LY.valid_lrc(lrc):
        return {"ok": False, "error": "这个候选没有带时间轴的可用歌词"}
    trans = DOC.translations_from_lrc(hit.get("tlyric") or "", DOC.parse(lrc))
    # 重写当前歌曲的 nhlrc 正文（备份旧文件），旧读音不保留
    try:
        res = LRC.import_text(item["file"], lrc, item.get("uid"),
                              item["title"], item.get("artist", ""),
                              expected_version=expected_version,
                              translations=trans)
        if res.get("ok"):
            try:
                LIB.refresh(item.get("uid"), flush=False)
                res["refresh_ok"] = True
            except Exception as e:
                res["refresh_ok"] = False
                res["refresh_error"] = str(e)
    except Exception as e:
        return {"ok": False, "error": "写歌词失败：" + str(e)}
    if not res.get("ok"):
        if res.get("conflict"):
            return res
        return {"ok": False, "error": res.get("error") or "写歌词失败"}
    d = song_payload(None, item)   # 用刚保存的同一份条目回读，不再回查 idx
    return {"ok": True, "uid": item.get("uid"), "idx": d.get("idx"),
            "lines": len(d.get("lines") or [])}

def lazy_match(item: dict) -> str:
    """按需抓歌词；返回 ok/no_match/no_lyrics/network_error。"""
    if LRC.load_rows(item["file"], item.get("uid"), item.get("title"), item.get("artist", "")).get("disabled"):
        item["match_status"] = "disabled"
        return "disabled"
    artist, title = LY.split_name(item["stem"])
    _hit, status = LY.get_lrc_status(
        title, artist, duration=LY.audio_duration(item["file"]), force=True)
    LIB.refresh(item.get("uid"), flush=False)
    fresh = LIB.resolve(item.get("uid"))
    if fresh:
        fresh["match_status"] = status
    item["match_status"] = status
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
