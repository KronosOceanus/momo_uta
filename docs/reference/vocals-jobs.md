# 人声分离任务

> 本文说明人声分离队列、任务阶段、取消、缓存和清理。通用生命周期与其他任务类型见[任务 runtime](jobs.md)，人声缓存目录见[缓存](cache.md)。
> 2026-12-23：双轨分离已实施，见[只播伴奏实施方案](../historical/features/只播伴奏实施方案-2026-12-23.md)。

按 UID 分开保存缓存和任务。播放 A 查看 B 时，当前标签仅显示 B，A 的活动任务只计入后台；确认缓存命中时不发任务、不提示。能力探测失败不改变已确认的能力，无历史结果则为 `unknown`。

## 0. 一句话

```text
job = 对外可见的任务生命周期
VOC = 人声分离执行器

job.state 管任务
job.stage 管人声真实阶段

一次任务同时产出：
  16kHz 单声道人声 → 波形 / has_vocals
  44.1kHz 立体声伴奏 → 只播伴奏
```

## 1. 触发时机

```text
普通歌词页
  → /api/song 只同步 vocals 状态
  → 切歌不创建 job

进入 LRC 编辑模式
  → openLrcEditor(entering=true)
  → auto_start=true 时 startVocals(uid)
  → auto_start=false 时不自动触发

点击伴奏按钮
  → 显式触发/复用 vocals job
  → 不受 auto_start=false 阻止

已有新格式 done / running
  → 不重复创建
```

```text
普通页切歌只更新状态；
LRC 编辑模式切歌会回到普通页，不自动触发；
伴奏按钮触发的任务在切歌时继续跑，不自动取消。
```

## 2. 两层结构

```text
service.jobs
  → core.jobs（job 表）
  → core.vocals（队列 + worker + 子进程）
```

```text
core.jobs 不执行 demucs。
core.vocals 不知道 HTTP。
```

## 3. job.state

```text
queued
running
canceling
done
failed
canceled
```

```text
queued      任务已登记，runner 尚未开始
running     job 线程正在等/执行
canceling   已请求取消，等待执行器结束
done        成功
failed      异常
canceled    取消完成
```

## 4. job.stage

```text
stage = 执行器真实阶段
```

人声任务：

```text
job.state=running
job.stage=queued | running | canceling
```

原因：

```text
VOC 队列可能还没轮到这首歌，
job 线程已经在等它。
```

```text
所以不能只看 job.state 说“demucs 正在跑”。
前端列表显示 stage。
```

## 5. VOC 队列

```text
core.vocals.ensure(uid, audio)
```

```text
已有新格式有效 meta（schema=2 且文件完整）
  → 直接返回 done

旧格式缓存 / 缺文件 / schema 不符 / cache_generation 或文件清单不合法
  → 视为无可用缓存，重新排队

已有 queued/running
  → 返回同一执行票据

已有 canceling
  → 只返回收尾状态，不交出旧票据
  → 不复用、不立即新建；等取消终态后再发起一次新请求

否则
  → _states[uid] = queued
  → 放进串行 Queue
  → 启动 worker
```

同一 UID 的任务仍在 `canceling` 时，`POST /api/jobs` 返回 `429` / `job_busy`，即使还有其他执行名额。待旧任务达到终态后再重试。若只有执行器内的旧任务仍在收尾，新 job 等它结束后才取得新票据，不继承旧任务的取消结果。

## 6. 执行流程

```text
worker:
  dequeue
  → 检查 queued 超时
  → 状态 running
  → demucs --two-stems=vocals
  → 保留 vocals.wav 与 no_vocals.wav
  → momo-media 转 16k 单声道
  → probe no_vocals：可解码 / 44.1kHz / 2 声道；不满足则转换并复验
  → 存为 44.1kHz 立体声伴奏；失败则不发布
  → analyze()
  → 原子提交 vocals / accompaniment / meta.json
  → 纯音乐只写 meta.json
```

```text
全程串行，一条一条跑。
```

```text
不做伴奏与原曲的时长容差校验：
  不设置 ±100ms 或类似阈值；
  伴奏只要可解码且符合 44.1kHz 立体声即可发布；
  seek / loop end 在播放时按实际时长 clamp。
```

## 7. demucs 子进程与 native media helper

```text
POSIX:
  start_new_session=True
  独立进程组
  超时/取消 → killpg(SIGKILL)
```

```text
子进程超时：
  run_timeout_s 默认 600
  杀整组，包含辅助进程
```

```text
arm64 full（demucs 4.1）的 HF 端点默认走 hf-mirror.com；启动预取走 Hugging Face；
x86_64 full（demucs 4.0.1）不做启动预取，实际从 torch hub / dl.fbaipublicfiles.com 下载 .th，不受 HF 端点控制；
首次分离可自行下载；模型预取失败保留提示，不改变 available。
```

```text
CI 发布门禁：缓存命中或冷缓存 best-effort seed 成功后运行真实 Demucs 烟测；
seed 失败时跳过真实模型测试但不阻塞普通构建/发布。
缓存覆盖 ~/.cache/torch 与 ~/.cache/huggingface，key 含 demucs 版本；
详见 packaging.md 与 release.yml。
```

## 8. 超时

```text
queue_timeout_s
  排队阶段超时：worker 真正取到任务时检查

run_timeout_s
  单次 demucs / 原生媒体子进程超时
```

```text
排队或子进程超时 → job failed / error_code=timeout
其他分离失败 → job failed / error_code=vocals_failed（执行器可提供更具体的错误码）
```

## 9. 取消

```text
cancel(uid)
```

queued：

```text
直接标 canceled
不会进入 demucs
```

running：

```text
状态 canceling
kill 进程组
worker 清临时目录
最终 canceled
```

```text
canceling 时取消按钮禁用。
```

```text
人声列表的单曲和全部取消操作都作用于人声任务。
切歌时页面只作废自己的等待。
```

## 10. job 取消与 VOC 取消

```text
POST /api/jobs/<id>/cancel
  → service.jobs.cancel_job
  → core.jobs.cancel
  → _cancel_requested=True
  → state=canceling
  → 调 VOC.cancel
```

```text
job.cancel 请求取消，VOC.cancel 按本次执行票据取消。
外层 job 等同一票据发布终态后释放活动名额。
同 uid 重试使用独立票据，迟到的取消请求仍只作用于原票据。
```

## 11. 结果与失败

```text
成功：
  cache_generation 文件与 meta.json 原子提交
  job done

失败：
  meta 不写
  job failed
  错误字符串截断保留
```

```text
纯音乐：
  has_vocals=false
  has_accompaniment=false
  只保留 meta.json
  不保存人声 / 伴奏 WAV
```

```text
双文件发布：
  使用 cache_generation 版本化文件名：
    vocals-<cache_generation>.wav
    accompaniment-<cache_generation>.wav
  meta.json 记录 schema=2、cache_generation、files 清单；
  meta.json 是唯一提交点，原子替换后读取方只按清单打开文件；
  不逐个覆盖固定 WAV；不出现新旧混读；
  meta.files 只允许缓存目录内受控文件名，拒绝绝对路径 / .. / 目录逃逸 / 异常链接；
  失败或取消不得发布半套缓存，旧缓存保持不变；
  缺文件、schema 不符、字段不一致都视为不可用。
```

## 12. VAD 结果

```text
16k 单声道
20ms 帧
RMS 统计
floor = 10% 分位
threshold = max(floor*floor_mult, abs_threshold)
ratio = 超阈值帧占比
has_vocals = ratio >= ratio_min
```

```text
只是“有没有人声”的判断，
不是高精度 VAD。
```

## 13. 缓存布局

```text
data/vocals/<uid>/vocals-<cache_generation>.wav         16kHz 单声道
data/vocals/<uid>/accompaniment-<cache_generation>.wav  44.1kHz 立体声 WAV
data/vocals/<uid>/meta.json                       新格式 schema=2，唯一提交点
data/tmp/vocals/job-<random>/
```

```text
数据 vocals：
  人声 + 伴奏，可重算，但很贵
  LRU + max_bytes
```

```text
新格式 meta.json 关键字段：
  schema=2
  cache_generation
  has_vocals / has_accompaniment
  files: {vocals: "vocals-<cache_generation>.wav", accompaniment: "accompaniment-<cache_generation>.wav"}
  accompaniment: {format:"wav", sample_rate:44100, channels:2}
```

```text
读取规则：
  先读 meta.json；
  校验 schema / cache_generation / files；
  只打开 files 指向的普通文件，路径必须位于本 uid 缓存目录内；
  拒绝绝对路径、..、目录逃逸、符号链接、异常文件类型；
  缺文件、字段不一致、路径不安全 → 缓存不可用，不回退到旧 cache_generation。
```

```text
并发 / 锁：
  status / ensure / _touch / publish / cleanup 涉及 meta 的读改写，
  都在 core.vocals 的同一缓存锁下序列化；
  last_used 更新在锁内重读当前 meta，按当前 cache_generation 做 CAS；
  旧 touch 不得把 meta 指针覆盖回旧 cache_generation；
  publish 在锁内重新确认票据/取消状态/当前 meta，最后原子替换 meta。
```

```text
旧格式缓存：
  只有 16k vocals + meta，或只有纯音乐 meta，且没有 schema=2 / cache_generation / files；
  不作为新格式有效缓存，不迁移、不主动删除；
  触发新任务时重新分离；旧文件作为惰性遗留数据，等 LRU 或手动清理。
```

## 14. 清理

```text
cleanup(protected, max_bytes)
```

```text
启动时清理孤儿 tmp
有效新格式缓存：按 meta 当前 cache_generation 校验；有人声必须同时有清单里的两个 WAV；纯音乐只有 meta.json
新格式孤儿 cache_generation：
  对可解析为 schema=2 的 uid 目录，删除同目录内不被当前 meta 指向的
  vocals-<id>.wav / accompaniment-<id>.wav；
  即使 uid 仍在 protected 曲库集合里也清理；
  当前 meta 指向的 cache_generation 永远保留；
  旧格式 legacy 目录不动；
  只在启动清理时执行，不做提交后立即删除，不在播放中删除；
  queued/running/canceling 跳过
新格式目录内遗留的固定名文件（如 vocals.wav）：
  即使 meta 已是 schema=2，也按 legacy 保留
  不读取、不参与孤儿清理、不主动删除、计入容量，等 LRU / 手动清理
清理与任务启动互斥：
  清理期间阻止新的 vocals 任务入队 / 启动
  孤儿检查与删除在同一缓存锁 / 维护区间内完成
  不能只取 active_uids 快照后释放锁再删
  优先在启动清理完成后再开放任务入口
旧格式 legacy 缓存：不视为有效版本，不主动删除，但计入容量，可被 LRU / 手动清理
损坏缓存：
  缺失/无法解析/非对象 meta 的目录由启动清理删除（即使 uid 在 protected 中），
  下次按需重建；运行期未清理前 cache_state=invalid，启动 cleanup 后为 none
新发布失败/取消留下的临时文件与未提交 cache_generation 可清理
超过 max_bytes(默认 8GB) 按 last_used 淘汰
淘汰时先清未 protected，再清 protected
```

```text
同一 uid 新缓存发布成功后，新缓存是唯一可读版本；
旧 cache_generation / 旧格式文件不得作为第二可读版本；不做运行时多版本读取。
新格式孤儿 cache_generation 由启动清理回收；旧格式 legacy 保留至 LRU / 手动清理。
```

## 15. API

```text
GET  /api/jobs/active
GET  /api/jobs/<id>
POST /api/jobs
POST /api/jobs/<id>/cancel
POST /api/jobs/cancel_all
```

提交时使用 `kind:"vocals"`。`active` 和 `cancel_all` 仅覆盖人声任务。`done` 结果包含 `schema`、`cache_generation`、`has_vocals`、`has_accompaniment` 等新格式状态字段。通用字段与状态见[本机 HTTP API](http-api.md)。

## 16. 只播伴奏

```text
按钮放在【原调】左边；状态只有：
  伴奏：关 / 伴奏：开 / 伴奏：不可用
默认关；切歌重置；作用于正在播放的歌；
没有当前播放曲目时禁用，曲目暂停时仍可操作。
```

`getState(uid)` 返回 `{cache, known, job, capability:{state,reason,modelState}}`。`known` 仅表示此 uid 的缓存/任务状态已确认。capability 为 `available / unavailable / unknown`；探测失败保留上次有效状态，无历史结果为 unknown。未知时按钮仍可点，后端任务裁决；播放 A 查看 B 时，A 的任务只更新后台任务计数，不覆盖 B 的 `vchip`。

```text
关 → 开：
  已有可用伴奏缓存 → 立即切伴奏
  没有可用缓存     → 按钮先变开，启动/复用 vocals job
                     当前歌曲有任务在跑时，不重复创建
开 → 关：
  切回原曲；分离任务继续，不取消
```

```text
关 → 开，但任务处于 canceling：
  按钮先变开
  toast：人声分离正在取消，完成后自动重新开始
  等取消终态；仍同歌且按钮开 → 自动重试一次新任务
  重试期间关掉 / 切歌 / 再次取消 / 失败 → 不再重试

用户主动取消且按钮原本为开：
  取消终态 → 按钮回关；不自动重试；无 toast
```

```text
分离完成：
  按钮开 且 当前播放 uid 相同 → 切伴奏
  按钮关 或 已切歌           → 只缓存，不切

失败：
  按钮回关；顶部任务显示失败；不弹 toast；可再次点击重试

纯音乐：
  按钮不可用；不保存伴奏；不弹 toast

历史 macOS thin / Windows 轻量版没有内置 Demucs：
  按钮不可用；不启动任务；不弹 toast

Demucs 已装、模型准备中：
  按钮可用；点击进任务，由顶部任务显示模型/分离状态
```

```text
Toast 仅在以下两种“关→开”场景出现：
  人声分离中，完成后自动开启伴奏
  人声分离正在取消，完成后自动重新开始
其他时机不弹新 toast。
```

```text
按钮和顶部人声分离任务读取同一份任务状态；
按钮不显示“人声分离中…”，也不维护单独的预约状态。
LRC 编辑触发分离不自动开启伴奏，也不自动切换音源。
完成 / 失败 / 取消回调必须校验 uid + jobId + intentSeq；
缓存校验使用 cache_generation，不用任务回调代次代替；
旧任务回调不得关闭新歌曲或新一轮点击的状态。
复用已有 queued/running job 时 jobId 不变；按钮以当前 intentSeq 订阅该 jobId；
LRC 启动的 job 被按钮打开后完成，按钮开且 uid 相同时切伴奏。
Demucs 可用性由后端 /api/vocals/model 的 available / reason 提供，前端不自行判断。
```

```text
前端状态快照：
  /api/song 返回的 vocals 是请求时快照；
  文档加载捕获 statusToken(epoch, refreshSeq)，旧文档 payload 不得覆盖已完成的
  任务终态或缓存刷新结果；任务/刷新更新推进 epoch；文档加载之后启动的 refresh 允许后写。
  showSong 只更新可见状态与 record，不直接改变当前播放源；伴奏切源仍由 player/source-switch 提交。
```

## 17. 已知限制

```text
1. 人声串行，没有优先级。
2. 没有切歌自动取消。
3. 没有实时进度条，只有 state/stage。
4. 队列超时在出队时检查，不是排队计时器。
5. cleanup 对非 protected 缓存较激进；新格式孤儿 cache_generation 在启动清理时回收，legacy 保留至 LRU / 手动清理。
6. 依赖 Demucs 和 native `momo-media` helper。
7. 伴奏缓存使用 44.1k 立体声 WAV，磁盘占用显著高于旧的人声缓存。
8. 旧格式缓存不兼容，需要在触发时重新分离。
9. `canceling` 中点击最多自动重试一次，不无限重试。
```

## 18. 相关

```text
cache.md
player-state.md
```
