# 缓存与持久化

> 本文回答：哪些数据能删、删了要重算什么、什么时候失效、删除/重建的代价。
> 分层与模块职责见 [架构文档](../architecture.md)。
> 2026-12-23：`data/vocals` 双轨布局、8GB 上限和旧缓存策略已实施；见[只播伴奏实施方案](../historical/features/只播伴奏实施方案-2026-12-23.md)。

```text
本文路径相对数据根 STATE_DATA：
  开发：~/Library/Application Support/momo uta dev/data
  打包：~/Library/Application Support/momo uta/data
```

## 0. 一句话分类

```text
权威数据：删了会丢用户资产
可重建缓存：删了能重算
昂贵缓存：能重算，但不想随便删
临时文件：随时可删
```

```text
data/curated、data/lyrics、data/config.json 是权威。
data/cache、data/tmp 是缓存/临时。
data/vocals 是“可重建但昂贵”，不是权威。
```

## 1. 权威数据边界

```text
权威数据的完整表在 architecture §2。
本文不重复身份键和删除行为。
```

```text
data/curated、data/lyrics、data/config.json
  → 不是缓存，不能靠清缓存处理
```

## 2. 缓存总表

| 路径 | 键 | 写入者 | 失效方式 | 删除后 |
|---|---|---|---|---|
| `data/cache/lyrics/*.json` | title\|artist | `lyrics.cache` | force / re-match / 7 天负缓存 / 180 天正缓存 / 删 | 重新联网 |
| `data/cache/annotations/*.json` | version + text + stored | `annotation_cache` | 源码变化 / 90 天 / 删 | 重新注音 |
| `data/cache/wave/*.json` | path + source + rate + step | `waveform` | size/mtime / 参数 / 30 天 / 删 | 重新原生解码 |
| `data/cache/library_index.json` | 文件路径 | `library_index` | size/mtime / 删 | 重新扫库 |
| `data/cache/fingerprints.json` | 文件路径 | `fingerprint` | size/mtime / 删 | 重新算指纹 |
| `data/vocals/<uid>/` | uid | `vocals` | 启动清理新格式孤儿 / 完整性清理 / 8GB LRU；legacy 不主动删 | 重新 demucs（很贵） |
| `data/tmp/` | 进程/任务 | 各任务 | 任务结束 / 启动清理 | 无 |

## 3. 歌词缓存

```text
data/cache/lyrics/<md5(title|artist)>.json
```

```text
键输入：查询用的歌名和歌手，先做 NFKC 和小写转换。
歌手分隔逗号两侧不带空格，姓名内部空格保留。
将歌名和歌手用 | 拼接，取 MD5 的前 16 位。
内容：source / lrc / tlyric / lang / kana_ratio
失败：{miss:true, reason}
```

```text
它是抓取结果，不是权威歌词。
有 .nhlrc 时，歌词缓存不参与歌词读取。
没有 .nhlrc 时，lrc 用于显示，tlyric 可配对翻译。
歌词缓存只作为普通 LRC 显示来源；读取歌词时只接受 nhlrc 文档。
```

```text
删除 → 重新联网匹配。
负缓存带 checked_at，默认 7 天后过期；启动清理会删除过期负缓存。
正缓存默认 180 天后清理。
```

## 4. 注音缓存

```text
data/cache/annotations/<sha1(version|text|stored)>.json
```

```text
键：VERSION + 原始行文本 + stored 读音
值：ruby / rm / ky / rmH / kyH
```

```text
只缓存显示字段，不碰 nhlrc。
nhlrc 的 token/lid/trans 不来自这里。
文本或 stored 改变 → 新键。
VERSION 改变 → 全部失效。
```

```text
引擎、词典、渲染规则或源码变化时，VERSION 自动变化。
启动清理删除旧 VERSION 和超过 90 天的注音缓存。
```

## 5. 波形缓存

```text
data/cache/wave/<key>.<rate>.<step>.json
```

`key` 由缓存格式版本、实际音源（`mix` 或 `vocals`）、规范化路径、文件身份与版本（含纳秒级修改时间），以及采样率和步长生成。缓存文件包含 `key` 和波形数据 `duration`、`step`、`audio_size`、`audio_mtime`、`peaks`。读取时校验键、源文件版本和峰值结构。生成时先写临时文件，提交阶段原子替换缓存。

删除后，下次 GET 探测返回 `pending:true`，由 `waveform` job 重新解码。启动清理删除旧参数的缓存和超过 30 天的波形缓存。 [波形接口](http-api.md#15-apiwaveuid)

前端 waveform 以当前播放音频 source（`mix` / `vocals`）作为读取归属：source 变化或缓存就绪时重载并丢弃旧请求；offset 调整/重置由 waveform offset owner 保存并触发播放 timeline 刷新。缓存 key/接口本身不区分前端显示策略。

## 6. 曲库索引

```text
data/cache/library_index.json
```

```text
键：文件路径
校验：size + mtime
版本：_v = 源码 hash
```

```text
只缓存可重建信息：uid / 标题 / 歌手 / 大小 / mtime 等。
不存 idx、播放状态、歌词。
删除 → 重新扫描/指纹。
```

## 7. 指纹索引

```text
data/cache/fingerprints.json
```

```text
只缓存路径 → (size, mtime, fp)。
算法、失效、读失败回退见 fingerprint.md。
```

## 8. 昂贵缓存：人声

```text
data/vocals/<uid>/
```

```text
人声 + 伴奏缓存，可重建，但需要重新 demucs，不是普通 cache。

新格式（schema=2）：
  vocals-<cache_generation>.wav         16kHz 单声道，波形 / has_vocals
  accompaniment-<cache_generation>.wav  44.1kHz 立体声 WAV，只播伴奏
  meta.json                       唯一提交点，指向当前 cache_generation 与文件清单

纯音乐只写 meta.json，不保存 WAV。
旧格式缓存不读取、不迁移、不主动删除，作为惰性遗留数据等 LRU / 手动清理。
新格式中不被 meta 当前指向的孤儿 cache_generation：启动清理时删除（即使 uid 在曲库中）；当前 meta 指向的 cache_generation 保留；不做提交后/播放中删除。
新格式目录内遗留的固定名文件（如 vocals.wav）：按 legacy 保留，不读取、不参与孤儿清理、不主动删除，计入容量，等 LRU / 手动清理。

布局、纯音乐、LRU、清理见 vocals-jobs.md。
```

```text
Demucs 模型权重不在 data/cache，是工具级外部缓存：
  arm64 demucs 4.1 → ~/.cache/huggingface/hub（adefossez/HTDemucs）
  x86_64 demucs 4.0.1 → ~/.cache/torch/hub/checkpoints
CI 发布缓存/seed 同时覆盖 ~/.cache/torch 与 ~/.cache/huggingface，key 含 Demucs 版本；见 packaging.md。
```

## 9. 临时文件

```text
data/tmp/vocals/job-<random>/
```

```text
任务 finally 删除。
启动清理孤儿目录。
```

```text
可随时删。
```

## 10. 写入与并发

```text
缓存文件用 fsio.atomic_write。
缓存读取失败 = miss，不阻断主流程。
缓存写入失败不应伪装成权威写入成功。
```

```text
lyrics / annotations / wave 是单文件缓存。
library_index / fingerprints 是进程内聚合，flush 时原子写。
```

```text
缓存之间没有事务关系。
删除缓存不影响权威数据。
```

## 11. 清理命令

```text
make clean-cache
  → data/cache/lyrics
  → data/cache/wave
  → data/cache/annotations
  → 保留 app.log

make clean-index
  → data/cache/library_index.json
  → data/cache/fingerprints.json

make clean-vocals
  → data/vocals
  → data/tmp/vocals

make clean-tmp
  → data/tmp
```

```text
clean-cache 不清理索引/指纹，避免启动突然变慢。
需要清索引时用 clean-index。
```

## 12. 版本与失效规则

| 项 | 规则 |
|---|---|
| annotation `VERSION` | 自动取引擎/词典/渲染源码 + 语料档位统计 hash |
| library_index `_v` | 自动取索引源码 hash |
| fingerprint `_v` | 自动取指纹源码 hash |
| wave `rate/step` | 自动进缓存路径 |
| wave `size/mtime` | 自动进缓存内容并校验 |
| lyrics cache | 无版本，按标题/歌手；force/re-match 更新 |

```text
不要用“删全部 cache”代替版本设计。
```

## 13. 负缓存

```text
歌词缓存可以保存 {miss:true, reason}
```

```text
命中未过期负缓存 → 不自动联网。
默认 7 天后过期；过期后自动重试。
也可用 re-match / force 立即重试。
```

```text
这是行为选择，不是 bug。
```

## 14. 已知问题

```text
1. clean-cache 和 clean-index 分开，用户需要知道区别。
2. 缓存写入失败有的地方静默，有的地方可能冒泡。
```

```text
waveform 的 size/mtime 失效已经补齐。
```

## 15. 不做

```text
不做缓存迁移。
不做运行时多版本缓存共存：
  同一 uid 新缓存发布成功后，新格式缓存是唯一可读版本；
  新格式孤儿 cache_generation 在启动清理时删除；
  旧格式 legacy 缓存不视为可用版本，不读取、不主动删除，
  只作为惰性遗留数据由 LRU / 手动清理。
不做跨设备同步。
不把缓存当权威数据。
```

## 16. 相关专题

```text
nhlrc 格式 → nhlrc.md
翻译来源/配对 → lyrics-matching.md
翻译列编辑 → lrc-editor.md
播放器状态 → player-state.md
指纹索引 → fingerprint.md
人声缓存 → vocals-jobs.md
曲库索引 → library.md
```


## 17. 启动清理

启动时 `cache_cleanup.cleanup_startup()` 处理：

```text
wave：旧 rate/step、超过 30 天
annotations：旧 VERSION、损坏 JSON、超过 90 天
lyrics：过期负缓存、超过 180 天的正缓存
```

vocals 由独立模块处理：启动时清理新格式孤儿 cache_generation（与任务启动互斥，清理期间阻止新任务入队）；容量按 8GB LRU；legacy 旧格式缓存等 LRU / 手动清理。
其余缓存仍可用 `make clean-cache` 手动清空。
