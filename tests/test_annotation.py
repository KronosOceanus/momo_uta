"""注音装配：括号注音、手改读音、nhlrc 标注对齐。"""
import html
import json
import re
import unittest

from momo_player.core import annotation as A
from momo_yomi.annotate import add_reading_layers
from momo_yomi.render import words_html


class TestAnnotation(unittest.TestCase):
    def assert_readings(self, result, romaji, keys):
        for key, expected in (("romaji", romaji), ("keys", keys)):
            self.assertEqual(result[key]["text"], expected)
            markup = A.words_html_of(result, key)
            self.assertEqual(html.unescape(re.sub(r"<[^>]+>", "", markup)), expected)

    def test_shared_display_groups_retain_original_word_ids(self):
        for text, expected, base in (
            ("君に出会えてよかった", "kimi ni de aete yokatta", "よかった"),
            ("世界に立った", "sekai ni tatta", "立った"),
            ("お願いします", "onegai shimasu", "お願い"),
            ("ご無沙汰", "gobusata", "ご無沙汰"),
            ("まっちゃ", "matcha", "まっちゃ"),
            ("一緒", "issho", "一緒"),
        ):
            with self.subTest(text=text):
                result = A.AN.annotate(text)
                self.assert_readings(result, expected, expected)
                segments = result["lines"][0]["segments"]
                start = text.index(base)
                ids = list(dict.fromkeys(seg["word"] for seg in segments
                                        if start <= seg["start"] < start + len(base)))
                for key in ("romaji", "keys"):
                    match = re.search(rf'data-base="{base}" data-words="([^"]+)"',
                                      A.words_html_of(result, key))
                    self.assertIsNotNone(match)
                    self.assertEqual(json.loads(html.unescape(match[1])), ids)

    def test_punctuation_and_quotes_share_exact_separators(self):
        for text, expected in (
            ("本当！？", "hontou！？"), ("本当!?明日", "hontou!? asu"),
            ("「明日」と言った", "「asu」 to itta"), ("A「明日」B", "A 「asu」 B"),
            ("！？本当。", "！？ hontou。"), ("「『明日』！？」", "「『asu』！？」"),
            ("「明日", "「 asu"), ("明日」", "asu 」"), ("「明日』", "「 asu 』"),
            ("本当 、 明日", "hontou 、 asu"), ("お 願い", "o negai"),
            ("『 明日 』", "『 asu 』"),
        ):
            with self.subTest(text=text):
                self.assert_readings(A.AN.annotate(text), expected, expected)

    def test_sokuon_requires_confirmed_adjacent_readings(self):
        for texts, expected in (
            (("たっ", "か"), ("takka", "takka")),
            (("た", "ッ", "ちゃ"), ("tatcha", "tatcha")),
            (("たっ", "。", "か"), ("ta。 ka", "taxtsu。 ka")),
            (("たっ", " ", "か"), ("ta ka", "taxtsu ka")),
            (("たっ", "字", "か"), ("ta 字 ka", "taxtsu 字 ka")),
            (("たっ", "ヷ", "か"), ("ta ■ ka", "taxtsu ■ ka")),
            (("たっ", "あ"), ("ta a", "taxtsu a")),
            (("たっ",), ("ta", "taxtsu")),
        ):
            with self.subTest(texts=texts):
                line = "".join(texts)
                segments = []
                start = 0
                for word, base in enumerate(texts):
                    end = start + len(base)
                    segments.append(dict(base=base, start=start, end=end, word=word,
                                         level="C" if base == "字" else "K"))
                    start = end
                _, romaji, keys = add_reading_layers(line, segments)
                self.assertEqual((romaji, keys), expected)
                self.assertEqual(len({seg["render_group"] for seg in segments}),
                                 1 if " " not in romaji else len(segments))

    def test_interjection_does_not_geminate_following_word(self):
        self.assert_readings(A.AN.annotate("あっそう"), "a sou", "axtsu sou")

    def test_mora_split_across_segments_keeps_later_reading_aligned(self):
        segments = [dict(base=base, start=i, end=i + 1, word=0, level="K")
                    for i, base in enumerate("きゃく")]
        _, romaji, keys = add_reading_layers("きゃく", segments)
        self.assertEqual((romaji, keys), ("kyaku", "kyaku"))
        self.assertEqual([seg["romaji"] for seg in segments], ["kya", "", "ku"])

    def test_oov_uses_actual_kana_units_after_reading_override(self):
        result = A.AN.annotate("明日　■\nコーヒー", {"o:0-0": "あヷヸ"})
        self.assertEqual(result["romaji"]["text"], "a■■ ■\nko-hi-")
        self.assertEqual(result["stats"]["romaji_oov"], {"count": 2, "units": ["ヷ", "ヸ"]})
        self.assertEqual(A.AN.annotate("コーヒー")["stats"]["romaji_oov"], {"count": 0, "units": []})

    def test_override_recomputes_display_with_original_edit_positions(self):
        original = A.AN.annotate("お願い")
        edited = A.annotate_line_with_notes("お願い", extra_start=1, extra_reading="ヷ")
        self.assert_readings(original, "onegai", "onegai")
        self.assert_readings(edited, "o ■i", "o ■i")
        fields = ("word", "start", "end", "base")
        self.assertEqual([tuple(seg[k] for k in fields) for seg in original["lines"][0]["segments"]],
                         [tuple(seg[k] for k in fields) for seg in edited["lines"][0]["segments"]])
        self.assertEqual(A.segs_of(edited), [["お", None, "K"], ["願", "ヷ", "A"], ["い", None, "K"]])

    def test_old_segments_use_only_contiguous_known_word_ids(self):
        segments = [{"word": 1, "base": "<", "romaji": "a"},
                    {"word": 1, "base": "&", "romaji": "b"},
                    {"base": "甲", "romaji": "c"}, {"base": "乙", "romaji": "d"},
                    {"word": 1, "base": "丙", "romaji": "e"}]
        markup = words_html(segments)
        self.assertIn('data-base="&lt;&amp;" data-words="[1]"', markup)
        self.assertEqual(re.findall(r'data-words="([^"]+)"', markup), ["[1]", "[]", "[]", "[1]"])
        self.assertEqual(re.sub(r"<[^>]+>", "", markup), "ab c d e")

    def test_strip_paren_ruby(self):
        clean, notes = A.strip_paren_ruby("笑顔(かお)で")
        self.assertEqual(clean, "笑顔で")
        self.assertEqual(notes, {0: "かお"})

    def test_manual_reading_overrides_engine(self):
        r = A.annotate_line_with_notes("君の名前", extra_start=0, extra_reading="きみだ")
        self.assertIn("きみだ", A.ruby_html(r))
        self.assertIn("kimi", A.words_html_of(r, "romaji"))

    def test_changed_line_keeps_unmodified_token_reading(self):
        old = A.segs_of(A.annotate_line_with_notes(
            "君の名前", extra_start=0, extra_reading="きみだ"))
        r = A.annotate_line_preserving_notes("君の名", "君の名前", old)
        self.assertIn("きみだ", A.ruby_html(r))

    def test_changed_token_drops_old_reading(self):
        old = A.segs_of(A.annotate_line_with_notes(
            "君の名前", extra_start=0, extra_reading="きみだ"))
        r = A.annotate_line_preserving_notes("僕の名前", "君の名前", old)
        self.assertNotIn("きみだ", A.ruby_html(r))

    def test_line_fields_shape(self):
        f = A.line_fields("君の名前")
        self.assertEqual(set(f), {"ruby", "rm", "ky", "rmH", "kyH"})
        self.assertIn("kimi", f["rm"])
        self.assertIn("<ruby", f["ruby"])

    def test_manual_reading_overrides_stored_segments(self):
        stored = A.segs_of(A.annotate_line_with_notes("君の名前"))
        r = A.annotate_line_with_notes("君の名前", stored=stored,
                                       extra_start=0, extra_reading="きみだ")
        self.assertIn("きみだ", A.ruby_html(r))
        self.assertIn("kimi", A.words_html_of(r, "romaji"))

    def test_stored_segments_match_engine(self):
        clean, _ = A.strip_paren_ruby("君の名前")
        segs = A.AN.annotate(clean)["lines"][0]["segments"]
        stored = A.segs_of(A.annotate_line_with_notes("君の名前"))
        self.assertIsNotNone(A._stored_overrides(clean, segs, stored))
        r = A.annotate_line_with_notes("君の名前", stored=stored)
        self.assertIn("きみ", A.ruby_html(r))

    def test_stored_segments_mismatch_returns_none(self):
        clean, _ = A.strip_paren_ruby("君の名前")
        segs = A.AN.annotate(clean)["lines"][0]["segments"]
        self.assertIsNone(A._stored_overrides(clean, segs, [["别人", "べつ", "A"]]))


    def test_token_after_non_bmp_keeps_override(self):
        text = "😀君"
        tokens = [{"tid": "t1", "start": 2, "end": 3, "base": "君"}]
        r = A.annotate_line_with_token_overrides(
            text, tokens, {"t1": ["君", "きみ", "A"]})
        self.assertIn("きみ", A.ruby_html(r))


if __name__ == "__main__":
    unittest.main()