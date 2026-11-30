#!/usr/bin/env python3
"""LRC 读写业务：加载 / 保存 / 备份 / 恢复 / 导入文本。只依赖 core。"""
from __future__ import annotations


from ..core import library as LIB
from ..core import lrc_files as LRC
from . import lyric_document as LD
from .song import load_lyrics, persist_cache, save_lyrics

WRITE_ACTIONS = frozenset({"save", "save_rows", "import_lrc", "restore", "delete"})


def lrc_action(req):
    act = req.get("action") or "load"
    item = LIB.resolve(req.get("uid"))
    if not item:
        return {"ok": False, "error": "没有这首歌"}
    uid, title, artist = item.get("uid"), item["title"], item.get("artist", "")
    if act == "load":
        doc, has_lines = load_lyrics(item)
        if not doc.get("ok"):
            return doc
        rows = doc.get("rows") or []
        # 编辑器只认 rows；lines/body_rows 仅作为旧调用方的别名。
        out = {**doc, "rows": rows, "model": 2, "lines": rows,
               "body_rows": rows, "pending": not has_lines and not doc.get("disabled")}
        return out
    if act in WRITE_ACTIONS and not req.get("version"):
        current = LRC.current_version(item["file"], uid, title, artist)
        if current is not None:
            return {"ok": False, "conflict": True,
                    "error": "缺少歌词版本，请重新加载", "version": current}
    if act == "persist":
        return persist_cache(item, expected_version=req.get("version"))
    if act == "backup":
        return LRC.backup_status(item["file"], uid, title, artist,
                                 snapshots_only=True)
    if act == "snapshot":
        return LRC.snapshot_current(item["file"], uid, title, artist,
                                    reason=str(req.get("reason") or "manual"))
    if act == "restore":
        res = LRC.restore_backup(item["file"], uid, title, artist,
                                 expected_version=req.get("version"),
                                 snapshots_only=True)
        if res.get("ok"):
            try:
                LIB.refresh(item.get("uid"), flush=False)
                res["refresh_ok"] = True
            except Exception as e:
                res["refresh_ok"] = False
                res["refresh_error"] = str(e)
        return res
    if act == "delete":
        res = LRC.delete_store(item["file"], uid, title, artist,
                               expected_version=req.get("version"))
        if res.get("ok"):
            try:
                LIB.refresh(item.get("uid"), flush=False)
                res["refresh_ok"] = True
            except Exception as e:
                res["refresh_ok"] = False
                res["refresh_error"] = str(e)
        return res
    if act == "load_rows":
        return LD.load_rows(uid)
    if act == "playback":
        return LD.playback(uid)
    if act == "save_rows":
        return LD.save_rows(uid, req.get("rows") or [],
                            expected_version=req.get("version"),
                            trans_lang=req.get("trans_lang"))
    if act == "edit_reading":
        return LD.edit_reading(uid, req.get("lid"), req.get("tid"),
                               req.get("reading"), expected_version=req.get("version"))
    if act == "export":
        doc = LRC.load(item["file"], uid, title, artist)
        rows = LRC.export_rows(doc, lines=req.get("lines"), rows=req.get("rows"))
        from ..core.lyric_rows import body_text, render_rows
        return {"ok": True, "nhlrc": render_rows(
                    rows, req.get("trans_lang") or doc.get("trans_lang") or "zh"),
                "lrc": body_text(rows)}
    if act == "import_lrc":
        text = str(req.get("text") or "")
        if not text.strip():
            return {"ok": False, "error": "文件是空的"}
        res = LRC.import_text(item["file"], text, uid, title, artist,
                              expected_version=req.get("version"))
        if res.get("ok"):
            try:
                LIB.refresh(item.get("uid"), flush=False)
                res["refresh_ok"] = True
            except Exception as e:
                res["refresh_ok"] = False
                res["refresh_error"] = str(e)
        return res
    if act == "save":
        lines = req.get("lines") or []
        if not lines:
            return {"ok": False, "error": "没有歌词行"}
        trans = req.get("translations")
        if trans is None and any("trans" in ln for ln in lines):
            trans = {i: ln.get("trans") or "" for i, ln in enumerate(lines)}
        return save_lyrics(item, lines, "align", expected_version=req.get("version"),
                           translations=trans)
    return {"ok": False, "error": "未知动作"}

