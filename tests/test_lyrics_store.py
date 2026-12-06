"""歌词存储：data/lyrics、旧文件迁移、手改读音并入 nhlrc、按内容对齐。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from momo_player.core import library as LIB
from momo_player.core import lrc_files as LRF
from momo_player.core.lyrics import audio as AUDIO
from momo_player.core.lyrics import cache as LC
from momo_player.core.library import CACHE
from momo_player.service import song as SONG
from tests import _rows as H


def rows():
    return [{"t": 5.0, "text": "君の名前"}, {"t": 9.0, "text": "呼んでくれた"},
            {"t": 13.0, "text": "また会おう"}]


class TestStoreLocation(unittest.TestCase):
    def test_save_goes_to_data_lyrics_not_next_to_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            ann = {0: [["君", "きみ", "A"], ["の名前", None, None]]}
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), ann)
                self.assertTrue(LRF.store_path(audio).is_file())
                doc = H.load(LRF, audio)
            self.assertEqual(doc["kind"], "nhlrc")
            self.assertEqual("".join(x[0] for x in doc["annotations"][0]), "君の名前")

class TestNaming(unittest.TestCase):
    def test_readable_name(self):
        n = LRF.store_name("Love Forever", "清水翔太", "766afe81d2df")
        self.assertEqual(n, "Love Forever - 清水翔太.766afe81d2df.nhlrc")

    def test_sanitize_and_fallback(self):
        self.assertEqual(LRF.store_name("A/B: C?", "X*Y", "abc123def456"),
                         "A_B_ C_ - X_Y.abc123def456.nhlrc")
        self.assertEqual(LRF.store_name("", "", "abc123def456"),
                         "untitled.abc123def456.nhlrc")

    def test_truncate_keeps_uid(self):
        n = LRF.store_name("あ" * 200, "A", "abc123def456")
        self.assertTrue(n.endswith(".abc123def456.nhlrc"))
        self.assertLessEqual(len(n.encode("utf-8")), 140)

    def test_find_by_uid_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            uid = LRF.uid_of(audio)
            with patch.object(LRF, "LYRICS", root / "lyrics"):
                (root / "lyrics").mkdir()
                f = root / "lyrics" / f"别的名字.{uid}.nhlrc"
                f.write_text("", encoding="utf-8")
                self.assertEqual(LRF.store_path(audio, uid), f)




class TestManualReading(unittest.TestCase):
    def _env(self, root):
        audio = root / "歌手 - 曲.mp3"
        audio.touch()
        CACHE.clear()
        it = {"key": "k1", "uid": LRF.uid_of(audio), "file": str(audio),
              "stem": audio.stem, "orig": "曲", "title": "曲",
              "artist": "歌手", "has_lyric": True, "group": ""}
        CACHE["0"] = it
        LIB.BY_UID[it["uid"]] = it
        return audio

    def test_edit_reading_writes_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), {})                # 先有正文
                SONG.song_payload(LRF.uid_of(audio))                       # 自动注音并落盘
                res = SONG.edit_line_action({"uid": LRF.uid_of(audio), "line": 0,
                                             "start": 0, "reading": "きみだ"})
                self.assertIn("きみだ", res["ruby"])
                raw = LRF.store_path(audio).read_text(encoding="utf-8")
                self.assertIn("きみだ", raw)
                doc = H.load(LRF, audio)
                self.assertEqual("".join(x[0] for x in doc["annotations"][0]), "君の名前")

    def test_lrc_load_exposes_lid_and_token_spans(self):
        from momo_player.service import lrc as SVC_LRC
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), {})
                uid = LRF.uid_of(audio)
                SONG.song_payload(uid)
                SONG.edit_line_action({"uid": uid, "line": 0, "start": 0,
                                       "reading": "きみだ"})
                doc = SVC_LRC.lrc_action({"action": "load", "uid": uid})
                row = doc["rows"][0]
                self.assertTrue(row["lid"].startswith("l_"))
                self.assertEqual([t["base"] for t in row["tokens"]][0], "君")
                self.assertEqual(row["tokens"][0]["ruby"], "きみだ")
                self.assertEqual(row["tokens"][0]["level"], "A")
                self.assertEqual(row["tokens"][-1]["end"], len(row["text"]))

    def test_blank_line_keeps_following_annotation_index(self):
        from momo_player.service import lrc as SVC_LRC
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), {})
                uid = LRF.uid_of(audio)
                SONG.song_payload(uid)
                H.save_lyrics(SONG, LRF, CACHE["0"], rows(), "align")
                before = H.load(LRF, audio, uid)
                lines = [{"t": 5.0, "text": "君の名前", "trans": "",
                          "lid": before["line_ids"][0],
                          "tokens": [{"tid": before["token_ids"][0][i],
                                      "start": sum(len(x[0]) for x in before["annotations"][0][:i]),
                                      "end": sum(len(x[0]) for x in before["annotations"][0][:i]) + len(before["annotations"][0][i][0]),
                                      "base": before["annotations"][0][i][0]}
                                     for i in range(len(before["annotations"][0]))]},
                         {"t": None, "text": "", "trans": ""},
                         {"t": 9.0, "text": "呼んでくれた", "trans": ""},
                         {"t": 13.0, "text": "また会おう", "trans": ""}]
                res = H.save_lyrics(SONG, LRF, CACHE["0"], lines, "align")
                self.assertTrue(res.get("ok"), res)
                doc = SVC_LRC.lrc_action({"action": "load", "uid": uid})
                self.assertEqual([x["text"] for x in doc["rows"]],
                                 ["君の名前", "", "呼んでくれた", "また会おう"])
                # 空行不占 lyric 下标：下面三行仍能读出自己的读音
                lyric_rows = [x for x in doc["rows"]
                              if x.get("kind") == "lyric" and x.get("text")]
                self.assertEqual(len(lyric_rows), 3)
                self.assertTrue(all(x.get("tokens") for x in lyric_rows))
                self.assertEqual("".join(t.get("base", "") for t in lyric_rows[1]["tokens"]),
                                 "呼んでくれた")

    def test_rows_save_reload_keeps_token_identity(self):
        from momo_player.service import lrc as SVC_LRC
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), {})
                uid = LRF.uid_of(audio)
                SONG.song_payload(uid)
                H.save_lyrics(SONG, LRF, CACHE["0"], rows(), "align")
                SONG.edit_line_action({"uid": uid, "line": 0, "start": 0,
                                       "reading": "きみだ"})
                before = LRF.load_rows(audio, uid)
                rows_before = before["rows"]
                saved = SVC_LRC.lrc_action({
                    "action": "save_rows", "uid": uid,
                    "version": before["version"], "rows": rows_before})
                self.assertTrue(saved.get("ok"), saved)
                loaded = LRF.load_rows(audio, uid)
                self.assertEqual(loaded["rows"][0]["text"], "君の名前")
                self.assertIn("きみだ", loaded["rows"][0]["tokens"][0]["ruby"])
                self.assertEqual(loaded["rows"][0]["tokens"][0]["tid"],
                                 rows_before[0]["tokens"][0]["tid"])
    def test_translation_body_keyed_survives_first_save_and_insert(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                first = [{"t": 5.0, "text": "君", "trans": "you"},
                         {"t": 9.0, "text": "花", "trans": "flower"}]
                self.assertTrue(H.save_lyrics(SONG, LRF, CACHE["0"], first, "align")["ok"])
                uid = LRF.uid_of(audio)
                self.assertEqual(H.load(LRF, audio, uid)["translations"],
                                 {0: "you", 1: "flower"})
                second = [{"t": 4.0, "text": "空", "trans": "sky"},
                          {"t": 4.5, "text": "空", "trans": ""},
                          {"t": 5.0, "text": "君", "trans": "you"},
                          {"t": 9.0, "text": "花", "trans": "flower"}]
                self.assertTrue(H.save_lyrics(SONG, LRF, CACHE["0"], second, "align")["ok"])
                self.assertEqual(H.load(LRF, audio, uid)["translations"],
                                 {0: "sky", 2: "you", 3: "flower"})

    def test_timed_empty_line_translation_does_not_shift(self):
        from momo_player.service import lrc as SVC_LRC
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                lines = [{"t": 1.0, "text": "君", "trans": "you"},
                         {"t": 2.0, "text": "", "trans": ""},
                         {"t": 3.0, "text": "花", "trans": "flower"}]
                self.assertTrue(H.save_lyrics(SONG, LRF, CACHE["0"], lines, "align")["ok"])
                uid = LRF.uid_of(audio)
                doc = SVC_LRC.lrc_action({"action": "load", "uid": uid})
                self.assertEqual([(x["text"], x.get("trans", "")) for x in doc["rows"]],
                                 [("君", "you"), ("", ""), ("花", "flower")])

    def test_save_rows_translation_snapshot(self):
        from momo_player.service import lrc as SVC_LRC
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                rows_with = [{"kind": "lyric", "t": 5.0, "text": "君",
                              "lid": "l_a", "tokens": [], "trans": "you"}]
                self.assertTrue(LRF.save_rows(audio, rows_with, uid=LRF.uid_of(audio))["ok"])
                uid = LRF.uid_of(audio)
                rows = LRF.load_rows(audio, uid)["rows"]
                self.assertEqual(rows[0]["trans"], "you")
                rows[0]["trans"] = ""
                saved = SVC_LRC.lrc_action({
                    "action": "save_rows", "uid": uid,
                    "version": LRF.load_rows(audio, uid)["version"], "rows": rows})
                self.assertTrue(saved.get("ok"), saved)
                self.assertEqual(LRF.load_rows(audio, uid)["rows"][0]["trans"], "")
    def test_edit_reading_preserves_translation_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                lines = [{"t": 5.0, "text": "君", "trans": "you"}]
                self.assertTrue(H.save_lyrics(SONG, LRF, CACHE["0"], lines, "align",
                                                 trans_lang="en")["ok"])
                uid = LRF.uid_of(audio)
                self.assertEqual(H.load(LRF, audio, uid)["trans_lang"], "en")
                SONG.edit_line_action({"uid": uid, "line": 0, "start": 0,
                                       "reading": "きみ"})
                doc = H.load(LRF, audio, uid)
                self.assertEqual(doc["trans_lang"], "en")
                self.assertEqual(doc["translations"], {0: "you"})

    def test_save_deduplicates_same_metadata_at_same_body_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            lines = [
                {"kind": "metadata", "text": "[ar:X]"},
                {"kind": "lyric", "text": "君", "t": 1.0},
            ]
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                self.assertTrue(H.save(LRF, 
                    audio, lines, {},
                    metadata=[{"before": 0, "text": "[ar:X]"}])["ok"])
                text = LRF.store_path(audio).read_text(encoding="utf-8")
            self.assertEqual(text.count("[ar:X]"), 1)
            self.assertLess(text.find("[ar:X]"), text.find("[00:01.00]君"))

    def test_edit_clear_resets_to_engine_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = self._env(root)
            from momo_player.core import playlists as PL
            from momo_player.service import playlist as SVC_PL
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(PL, "FILE", root / "playlists.json"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), {})
                SONG.song_payload(LRF.uid_of(audio))
                SONG.edit_line_action({"uid": LRF.uid_of(audio), "line": 0,
                                       "start": 0, "reading": "きみだ"})
                self.assertIn("きみだ", LRF.store_path(audio).read_text(encoding="utf-8"))
                SVC_PL.playlists_action({"action": "edit_clear", "uid": LRF.uid_of(audio)})
                self.assertTrue(LRF.snapshot_candidates(audio))
                SONG.song_payload(LRF.uid_of(audio))                     # 重新注音并落盘
                raw = LRF.store_path(audio).read_text(encoding="utf-8")
                self.assertNotIn("きみだ", raw)


class TestSaveAlignment(unittest.TestCase):
    def test_insert_line_keeps_other_annotations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            CACHE.clear()
            it = {"key": "k2", "uid": LRF.uid_of(audio), "file": str(audio),
              "stem": audio.stem, "orig": "曲", "title": "曲",
              "artist": "歌手", "has_lyric": True, "group": ""}
            CACHE["0"] = it
            LIB.BY_UID[it["uid"]] = it
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                seed = {0: [["君", "きみ", "A"], ["の名前", None, None]],
                        1: [["呼んで", None, None], ["くれた", None, None]]}
                H.save(LRF, audio, rows()[:2], seed)
                from momo_player.service import lrc as SVC
                rows_now = LRF.load_rows(audio)["rows"]
                rows_now.insert(0, {"kind": "lyric", "t": 1.0,
                                    "text": "新しい行", "lid": "l_new",
                                    "tokens": [], "trans": ""})
                rows_now[1]["text"] = "君の名前"
                res = SVC.lrc_action({"action": "save_rows", "uid": LRF.uid_of(audio),
                    "version": LRF.load_rows(audio)["version"],
                    "rows": rows_now})
                self.assertTrue(res["ok"])
                after = LRF.load_rows(audio)["rows"]
            self.assertTrue(after[0].get("tokens"))       # 新行已注音
            self.assertEqual("".join(t["base"] for t in after[0]["tokens"]), "新しい行")
            self.assertTrue(after[1].get("tokens"))       # 原行 token 保留
            self.assertEqual("".join(t["base"] for t in after[1]["tokens"]), "君の名前")
            self.assertTrue(after[2].get("tokens"))
            self.assertEqual("".join(t["base"] for t in after[2]["tokens"]), "呼んでくれた")


class TestDeleteStore(unittest.TestCase):
    def test_delete_writes_disabled_and_keeps_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), {})
                H.save(LRF, audio, rows()[:2], {})       # 第二次保存生成 .bak
                store = LRF.store_path(audio)
                bak = LRF.store_backup(audio)
                self.assertTrue(store.is_file() and bak.is_file())
                res = LRF.delete_store(audio)
                self.assertTrue(res["ok"])
                self.assertTrue(store.is_file())       # disabled 文档仍在
                self.assertTrue(bak.is_file())         # 备份保留，可恢复
                doc = H.load(LRF, audio)
                self.assertTrue(doc["disabled"])
                self.assertEqual(doc["lines"], [])


class TestSharedLyricsSource(unittest.TestCase):
    def test_store_only_is_not_pending_and_lrc_sees_same(self):
        from momo_player.service import lrc as SVC_LRC
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            CACHE.clear()
            it = {"key": "k", "uid": LRF.uid_of(audio), "file": str(audio),
                  "stem": audio.stem, "orig": "曲", "title": "曲",
                  "artist": "歌手", "has_lyric": False, "group": ""}
            CACHE["0"] = it
            LIB.BY_UID[it["uid"]] = it
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), {})
                payload = SONG.song_payload(LRF.uid_of(audio))
                lrc = SVC_LRC.lrc_action({"action": "load", "uid": LRF.uid_of(audio)})
            self.assertFalse(payload.get("pending"))
            self.assertEqual(len(payload["lines"]), 3)
            # The fixture writes the document directly, without a library refresh.
            # A song read projects those rows without updating the published index.
            self.assertFalse(CACHE["0"]["has_lyric"])
            self.assertFalse(lrc["pending"])
            self.assertEqual([x["text"] for x in lrc["rows"] if x.get("kind") == "lyric"],
                             [x["text"] for x in rows()])

class TestBackupLineCount(unittest.TestCase):
    def test_backup_status_counts_lyric_rows_not_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                H.save(LRF, audio, rows(), {})
                H.save(LRF, audio, rows()[:2], {})
                st = LRF.backup_status(audio)
            self.assertTrue(st["exists"])
            self.assertEqual(st["lines"], 3)

class TestEmptyNhlrc(unittest.TestCase):
    def test_empty_nhlrc_does_not_block_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"), \
                 patch.object(LC, "CACHE", root / "cache"), \
                 patch.object(AUDIO, "audio_duration", return_value=60):
                sp = LRF.store_path(audio)
                sp.parent.mkdir(parents=True, exist_ok=True)
                sp.write_text("", encoding="utf-8")
                self.assertFalse(LRF.load_rows(audio)["exists"])
                v2 = [{"kind": "lyric", "text": f"line{i}", "t": t, "lid": f"l_{i}",
                       "tokens": [], "trans": ""}
                      for i, t in enumerate((1.0, 2.0, 3.0))]
                res = LRF.save_rows(audio, v2)
                saved = sp.read_text(encoding="utf-8")
            self.assertTrue(res["ok"], res)
            self.assertTrue(saved.strip())
class TestImportVersions(unittest.TestCase):
    def test_audio_versions_reads_current_nhlrc(self):
        from momo_player.core import importing as IMP
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "歌手 - 曲.mp3"
            audio.touch()
            with patch.object(LRF, "LYRICS", root / "lyrics"):
                LRF.import_text(audio, "[00:01.00]君\n[00:02.00]花\n[00:03.00]空\n")
                got = IMP.audio_versions([str(audio)])
                ver = LRF.current_version(audio)
            self.assertEqual(got, {str(audio): ver})


if __name__ == "__main__":
    unittest.main()
