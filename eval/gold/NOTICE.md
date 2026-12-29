# Aozora Bunko-derived evaluation data — Attribution and License

The files `gold.jsonl`, `plain.txt`, and `manual.jsonl` in this directory are evaluation data for Japanese ruby/reading annotation.

## Aozora Bunko texts

`gold.jsonl` and `plain.txt` are derived from public-domain texts published by Aozora Bunko (青空文庫). The authors of the works used below died in 1967 or earlier, so the texts are in the public domain under Aozora Bunko's stated policy. The bibliographic metadata (work title, author, card URL) comes from Aozora Bunko book cards and is provided by Aozora Bunko under CC BY 4.0.

| Work | Author | Aozora card |
|---|---|---|
| 生まれいずる悩み | 有島武郎 | <https://www.aozora.gr.jp/cards/000025/card1111.html> |
| 怪塔王 | 海野十三 | <https://www.aozora.gr.jp/cards/000160/card3370.html> |
| 旧聞日本橋 | 長谷川時雨 | <https://www.aozora.gr.jp/cards/000726/card4981.html> |
| 源氏物語 | 紫式部 | <https://www.aozora.gr.jp/cards/000052/card5021.html> |
| 猿かに合戦 | 楠山正雄 | <https://www.aozora.gr.jp/cards/000329/card18334.html> |
| 電車と風呂 | 寺田寅彦 | <https://www.aozora.gr.jp/cards/000042/card42388.html> |
| レ・ミゼラブル | 豊島与志雄 | <https://www.aozora.gr.jp/cards/001094/card42600.html> |
| 姨捨山 | 楠山正雄 | <https://www.aozora.gr.jp/cards/000329/card43460.html> |
| 一の倉沢 | 久生十蘭 | <https://www.aozora.gr.jp/cards/001224/card46096.html> |
| 幕末維新懐古談 | 高村光雲 | <https://www.aozora.gr.jp/cards/000270/card46200.html> |
| 自作肖像漫談 | 高村光太郎 | <https://www.aozora.gr.jp/cards/001168/card46372.html> |
| 「太平洋漏水孔」漂流記 | 小栗虫太郎 | <https://www.aozora.gr.jp/cards/000125/card46636.html> |
| 幕末維新懐古談 | 高村光雲 | <https://www.aozora.gr.jp/cards/000270/card47003.html> |
| 神仙河野久 | 田中貢太郎 | <https://www.aozora.gr.jp/cards/000154/card52272.html> |
| 金魚売り | 小川未明 | <https://www.aozora.gr.jp/cards/001475/card53461.html> |
| 兵士の綱 | 今野大力 | <https://www.aozora.gr.jp/cards/001471/card55522.html> |
| 死んだ千鳥 | 吉川英治 | <https://www.aozora.gr.jp/cards/001562/card56065.html> |
| 百唇の譜 | 野村胡堂 | <https://www.aozora.gr.jp/cards/001670/card56100.html> |
| 心理試験 | 江戸川乱歩 | <https://www.aozora.gr.jp/cards/001779/card56646.html> |
| 大岡越前の独立 | 直木三十五 | <https://www.aozora.gr.jp/cards/000216/card57315.html> |
| 一人ならじ | 山本周五郎 | <https://www.aozora.gr.jp/cards/001869/card57546.html> |
| 科学ブームへの苦言 | 中谷宇吉郎 | <https://www.aozora.gr.jp/cards/001569/card59768.html> |

Source: <https://www.aozora.gr.jp/> · Aozora Bunko file usage standards: <https://www.aozora.gr.jp/guide/kijyunn.html>
License for bibliographic metadata: [LICENSE-CC-BY-4.0.txt](LICENSE-CC-BY-4.0.txt) (CC BY 4.0); the underlying literary texts are public domain.

Modifications: sentences were sampled and extracted from the Aozora texts; ruby spans and rule labels were added for evaluation; `plain.txt` contains a plain-text subset used for coverage checks. Aozora Bunko does not endorse this project.

## Other files

- `manual.jsonl`: manually constructed evaluation examples (project-owned).
- `lyrics.jsonl`, `lyrics_gen.jsonl`, `lyrics_test.jsonl`: **not tracked / not distributed**; these are local-only Uta-Net-derived evaluation data and are not part of the repository or release artifacts.
