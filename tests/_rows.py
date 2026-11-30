"""测试侧的旧 lines 视图适配器；只用于迁移测试，不属于运行时。"""
from __future__ import annotations

import uuid

from momo_player.core.lrc_doc import (METADATA, is_metadata_text,
                                       new_token_ids, tokens_with_spans)


def new_line_id() -> str:
    return "l_" + uuid.uuid4().hex[:8]


def _rows_from_lines(lines, annotations=None, translations=None,
                     line_ids=None, token_ids=None):
    rows = []
    ann = annotations or {}
    tr = translations or {}
    lids = line_ids or {}
    tids = token_ids or {}
    for i, ln in enumerate(lines or []):
        text = str(ln.get("text") or "")
        t = ln.get("t")
        if not text.strip():
            rows.append({"kind": "blank", "text": "", "t": t})
            continue
        if is_metadata_text(text) and not METADATA.fullmatch(text.strip()):
            rows.append({"kind": "metadata", "text": text, "t": t})
            continue
        seg = ann.get(i) or []
        ids = tids.get(i) or new_token_ids(len(seg))
        rows.append({
            "kind": "lyric", "text": text, "t": t,
            "lid": lids.get(i) or new_line_id(),
            "tokens": tokens_with_spans(seg, ids, text) if seg else [],
            "trans": str(ln.get("trans") or tr.get(i) or ""),
        })
    return rows


def save(module, audio, lines, annotations=None, translations=None,
         uid=None, title=None, artist=None, expected_version=None,
         trans_lang=None, line_ids=None, token_ids=None, metadata=None, **kw):
    rows = _rows_from_lines(lines, annotations, translations, line_ids, token_ids)
    return module.save_rows(audio, rows, uid=uid, title=title, artist=artist,
                            expected_version=expected_version,
                            trans_lang=trans_lang)


def save_lyrics(module, core, item, lines=None, mode="align", annotations=None,
                text=None, expected_version=None, translations=None,
                trans_lang=None, line_ids=None, token_ids=None,
                compact_translations=None, **kw):
    if text is not None:
        trans = compact_translations if compact_translations is not None else translations
        return core.import_text(item["file"], text, item.get("uid"),
                                item.get("title", ""), item.get("artist", ""),
                                expected_version=expected_version,
                                translations=trans, trans_lang=trans_lang)
    if mode == "reset" and lines is None:
        return module.reset_readings(item, expected_version=expected_version)
    rows = _rows_from_lines(lines or [], annotations, translations,
                            line_ids, token_ids)
    return core.save_rows(item["file"], rows, uid=item.get("uid"),
                          title=item.get("title", ""), artist=item.get("artist", ""),
                          expected_version=expected_version, trans_lang=trans_lang)


def load(module, audio, uid=None, title=None, artist=None):
    doc = module.load_rows(audio, uid, title, artist)
    rows = doc.get("rows") or []
    body_rows, lines, metadata = [], [], []
    annotations, line_ids, token_ids, translations = {}, {}, {}, {}
    for row in rows:
        if row.get("kind") == "metadata":
            metadata.append({"before": len(lines), "text": row.get("text") or "",
                             "t": row.get("t")})
            continue
        body_rows.append({"t": row.get("t"), "text": row.get("text") or ""})
        if row.get("kind") != "lyric" or not str(row.get("text") or "").strip():
            continue
        li = len(lines)
        lines.append({"t": row.get("t"), "text": row.get("text") or ""})
        if row.get("lid"):
            line_ids[li] = row["lid"]
        toks = row.get("tokens") or []
        if toks:
            annotations[li] = [[t.get("base", ""), t.get("ruby"), t.get("level")]
                               for t in toks]
            token_ids[li] = [t.get("tid") for t in toks]
        if row.get("trans"):
            translations[li] = row["trans"]
    return {**doc, "lines": lines, "body_rows": body_rows, "metadata": metadata,
            "annotations": annotations, "line_ids": line_ids,
            "token_ids": token_ids, "translations": translations}
