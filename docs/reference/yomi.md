# Yomi 注音原理

> 说明 `momo_yomi` 如何生成振假名、罗马音、IME 键位，以及它们如何进入播放器。
> 本文只描述当前实现和规则，不复述修复历史。

## 0. 一句话

```text
Sudachi 分词
  → 读音切分
  → 档位判定
  → 假名单元转换
  → 统一显示组
  → 振假名 / 罗马音 / 键位 HTML
```

`momo_yomi` 只做读音和显示派生，不负责翻译、歌词匹配或播放时间轴。

## 1. 模块

```text
annotate.py
  Sudachi 分词、读音选择、档位、片段、显示组

romaji.py
  假名单元 → 罗马音 / IME 键位

render.py
  片段 → 振假名 HTML / 罗马音 HTML / 键位 HTML

counters.py
  数词、助数词读音

invariants.py
  片段不变量校验

config.py
  运行参数和表路径
```

## 2. 处理流水线

```text
原文
  → 按行切分
  → Sudachi 形态素
  → 每个 token 切成 base 片段
  → 查读音 / 对齐汉字与送假名
  → 判定 A / AB / B / K / C
  → 合并数词、候选、可选 LLM
  → 生成 ruby
  → 合并显示组
  → 生成 romaji / keys
```

逐行结果写入：

```text
line.segments[]
line.rm / line.ky       整行文本
line.rmH / line.kyH     高亮 HTML
```

## 3. 片段与读音

片段核心字段：

```text
base   原文片段
start  在行内的起点（UTF-16 code units）
end    在行内的终点
word   原始 Sudachi token 编号，用于编辑定位
ruby   平假名读音；无读音为 null
level  A / AB / B / K / C
source  dict / forced / counter / proper / llm / oov
basis   给人看的档位依据
```

`base` 和 `ruby` 的关系是：

```text
食(た)べる → [食|た] [べる|]
```

振假名只覆盖有读音的片段。  
纯假名片段不注音。

### 汉字与送假名对齐

`split_pieces()` 使用 DP，要求读音被**完整消耗**：

```text
食べる / たべる     → 食=た, べる=无
恋煩い / こいわずらい → 恋煩=こいわずら, い=无
お茶 / おちゃ       → お=无, 茶=ちゃ
```

不能贪心找第一个假名，否则会出现读音对、区间错。

## 4. 档位

档位不是“读音质量分数”，而是**证据等级**。

```text
A   单读音 / 人工词表 / 助数词表
AB  多读音但选中读音与语料主读一致；或熟字訓
B   多读音但无强证据；OOV、专名、数字等
K   纯假名，无可注内容
C   弃权：无读音、对齐失败、不变量失败
```

规则：

```text
B 可以带候选读音
A/AB 不进入普通候选选择
C 不显示读音
```

`CONFIG.emit` 只控制输出到哪一档，不改变判定：

```text
A → 只输出 A
AB → 输出 A/AB
B → 输出 A/AB/B
```

## 5. 振假名

生成顺序：

```text
Sudachi reading_form
  → 平假名
  → 与 base 对齐
  → 按档位决定是否保留 ruby
```

约束：

```text
ruby 只挂在汉字/数字等需要读音的片段
K 片段不挂
C 片段不挂
LLM 只在 B 档已有候选里选择，不生成新读音
候选读音必须通过 trusted/长度/假名校验
```

不变量失败时整片降为 `C`，不做局部修补。

## 6. 罗马音

罗马音按**假名单元**转换，不按 Unicode 字符逐个转。

```text
きょう → きょ + う → kyo + u → kyou
コーヒー → コ + ー + ヒ + ー → ko + - + hi + - → ko-hi-
```

当前规则：

```text
は/へ/を 作助詞 → wa/e/o
っ → 叠下一个辅音（まっちゃ → matcha）
ー → -
ん → n
未知单元 → ■
```

`ー` 统一保留为 `-`，不改成重复元音。  
`ん` 的罗马音不加撇号（`しんいち → shinichi`）。

## 7. IME 键位

键位是键入用，不是朗读用。

```text
は → ha
を → wo
ー → -
っ → 叠下一个辅音
ん + 元音/や行 → n'
```

因此同一个词可能出现：

```text
romaji: ko-hi- o nonda
keys:   ko-hi- wo nonda
```

这不是错误，`romaji` 和 `keys` 用途不同。

## 8. 显示组

罗马音整行和高亮 HTML 必须共用同一分组，否则会出现：

```text
整行 yokatta
HTML yokat ta
```

当前做法：

```text
add_reading_layers()
  → 按 word 建组
  → 助動詞贴前
  → 接頭辞贴后
  → 促音跨组合并
  → 生成 render_group
```

`render_group` 是**当前渲染用的瞬态字段**，不写入 nhlrc，也不跨请求保存。

`reading_text()` 和 `words_html()` 都消费同一组：

```text
reading_text → 整行 romaji/keys
words_html   → <span data-base data-words>
```

高亮使用原始 `word` 身份，不使用显示组编号。

## 9. 标点与空格

规则保持简单：

```text
标点保留歌词原文
不强制转 ASCII
```

空格只由显示组和标点类型决定：

```text
词之间：一个空格
连续句末标点：合并为一个标点串，只在其后加空格
开括号/引号：贴后词
闭括号/引号：贴前词
普通标点：不额外造空格
```

例如：

```text
本当！？ → hontou！？
「明日」と言った → 「asu」 to itta
```

标点本身不被翻译成英文。

## 10. 覆盖与未知单元

未在读音表中出现的假名单元输出 `■`，同时记录：

```text
stats.romaji_oov.count
stats.romaji_oov.units
```

这是诊断信息，不是正常显示字符。

## 11. 读音编辑

编辑器按：

```text
w:<wordbase>   同一词的所有出现
o:<line>-<word>  指定行、指定词
```

覆盖读音后：

```text
重新 split_pieces
重新生成 ruby
重新生成 romaji / keys
重新生成显示组
```

编辑位置使用原始 `start/end/word`，不使用 `render_group`。

## 12. 边界

```text
yomi 不负责翻译
yomi 不负责歌词匹配
yomi 不负责播放时间轴
yomi 不承诺 LLM 一定正确
```

LLM 只作为 B 档候选消歧，不参与 A/AB 判定。

## 13. 验证

必须覆盖：

```text
汉字/送假名对齐
K/A/AB/B/C 档位
助詞 は/へ/を
促音、长音、拗音
接頭辞、助動詞
整行 romaji 与 HTML 一致
标点空格
未知单元诊断
读音覆盖重算
```

当前测试入口：

```bash
make test
```

相关实现：

```text
src/momo_yomi/annotate.py
src/momo_yomi/romaji.py
src/momo_yomi/render.py
tests/test_romaji.py
tests/test_annotation.py
```
