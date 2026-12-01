#!/usr/bin/env python3
"""对外接口：一个类 + 一个函数。

    from api import Annotator
    an = Annotator()                       # 载表一次，之后复用
    r = an.annotate("今日は雨が降る")
    r["romaji"]["text"]                    # kyoo wa ame ga furu

也可以直接：annotate("今日は") → dict
"""
from __future__ import annotations

import sys

def _engine():
    # 注意：包内有个同名函数 annotate(text)，`from . import annotate` 会拿到函数，
    # 所以这里必须用 importlib 取模块
    import importlib
    return importlib.import_module(__name__ + ".annotate")


DEFAULT_LAYERS = ["ruby", "romaji", "keys"]


class Annotator:
    """一个进程内复用的标注器。载表一次，之后每次 annotate 只做计算。"""

    def __init__(self, layers: list[str] | None = None, llm: bool = False,
                 emit: str = "B") -> None:
        self.layers = list(layers or DEFAULT_LAYERS)
        _engine().CONFIG.llm = llm
        _engine().CONFIG.emit = emit
        _engine().load_tables()

    def annotate(self, text: str, overrides: dict | None = None) -> dict:
        """标一段文本。overrides 可改读音，罗马音/键位会跟着重算。

        overrides 的键：  "w:床" → 这个词的所有出现
                         "o:0-3" → 第 0 行第 3 个词
        值：平假名读音。
        """
        req = {"text": text, "layers": self.layers}
        if overrides:
            return _engine().annotate(req, apply_overrides=lambda lines: self._apply_overrides(lines, overrides))
        return _engine().annotate(req)

    def _apply_overrides(self, lines: list[dict], overrides: dict) -> None:
        by_word = {k[2:]: v for k, v in overrides.items() if k.startswith("w:")}
        by_occ = {k[2:]: v for k, v in overrides.items() if k.startswith("o:")}
        for li, line in enumerate(lines):
            words = {}
            for seg in line["segments"]:
                if seg.get("ruby"):
                    words.setdefault(seg.get("word"), []).append(seg)
            for word, members in words.items():
                first = members[0]
                occurrence = f"{li}-{word}"
                base = first.get("wordbase") or first["base"]
                want = by_occ.get(occurrence, by_word.get(first.get("wordbase")))
                if not want:
                    continue
                # 把整词的读音按片段切开（赤ん坊 → あか / ぼう）
                parts = _engine().split_pieces(base, want)
                rubies = [p[1] for p in parts if p and p[1]] if parts else [want]
                for i, member in enumerate(members):
                    member["ruby"] = rubies[i] if i < len(rubies) else ""

    def annotate_lines(self, text: str) -> list[dict]:
        """只取逐行结果，方便直接遍历。"""
        return self.annotate(text)["lines"]

    def reading(self, text: str) -> str:
        """整段的假名读音（用 ruby 拼，K 段用原假名）。"""
        out = []
        for line in self.annotate(text)["lines"]:
            out.append("".join(s.get("ruby") or s["base"] for s in line["segments"]))
        return "\n".join(out)


def annotate(text: str, layers: list[str] | None = None) -> dict:
    """模块级便捷函数：每次调用创建一个 Annotator。"""
    return Annotator(layers=layers).annotate(text)


if __name__ == "__main__":
    an = Annotator()
    sample = sys.argv[1] if len(sys.argv) > 1 else "今日は雨が降る"
    r = an.annotate(sample)
    print("ruby  ", "".join(s.get("ruby") or s["base"] for s in r["lines"][0]["segments"]))
    print("romaji", r["romaji"]["text"])
    print("keys  ", r["keys"]["text"])
