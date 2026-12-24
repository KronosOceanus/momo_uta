# 播放器状态机

> 当前实现使用各功能 owner，不再有 NH 全局对象。本文旧字段名已改成 owner 语义；具体接口见 `docs/契约.md`。

> 本文说明“查看/播放/视图/编辑”四层状态。音频算法、歌词匹配、nhlrc 格式各自有专题。
> 总体边界见 [架构文档](../architecture.md)。

### 伴奏切源的确认边界

播放器只接收 `getState / refreshState / request / retryModelProbe` 窄端口；`refreshState(uid, {force?})` 带请求代次，切源失败时强制重读缓存。切源是 token-owned latest-wins 事务；`src` 是请求地址，不是加载确认。失败时不恢复旧 URL，而是暂停并清空当前 source；activeSource / 按钮状态在释放 pending 前同步提交。按钮状态区分用户意图与实际加载源；后台任务完成 pure/unavailable 时，未实际加载伴奏的待开意图立即撤销。切源期间歌词/播放时间跟随当前事务的有效位置与用户最新 seek，不冻结为旧源快照；预检失败只记日志，音频错误复用播放错误通道。

`/api/song` 的 `vocals` 是请求时快照：文档加载捕获 `statusToken`（status epoch + refresh seq），任务/刷新推进 epoch 后旧文档 payload 不得覆盖更新状态；文档加载之后启动的 refresh 可以后写。waveform 按当前播放音频 source（`mix` / `vocals`）加载，source 变化或在途加载被取代时重载；offset 调整与 `#offchip` 重置统一经 waveform offset owner，查看 B/播放 A 时不得用 A 的播放时间高亮 B。

## 0. 一句话

```text
播放器不是一个状态机，是四层状态：
  1. 查看歌曲的加载/匹配
  2. 音频播放
  3. 页面模式
  4. LRC 草稿/保存
```

```text
四层可以组合：
  查看 B + 播放 A
  READY + LRC 编辑
  播放中 + 单句循环
```

```text
不塞进一个全局 reducer。
```

## 1. 状态总览

| 状态 | 归属 |
|---|---|
| `view phase` | 查看歌曲的加载/匹配阶段 |
| `playing.uid()` | 当前播放源 |
| `view.mode()` | `normal` / `lrc` / `kana` |
| `draft.dirty` | LRC 草稿有未保存修改 |
| `draft.pendingSave` | 当前保存请求 |
| `draft.replacing` | 导入/恢复/删除期间 |
| `draft.locked` | 编辑/flush 锁 |
| `playing.loop` / `playing.loopRow` | 单句循环 |
| `playing.mode` | 播放模式：`list` / `one` / `shuffle` |
| `playing.rate` / `playing.key` | 用户变速/变调意图；切源后按新引擎状态恢复 |
| `PlaybackIntent` / `EffectivePosition` | 用户最新播放意图与当前 source generation 的有效位置/时长 |
| `waveform.data.source` / `waveform.loading` | 当前波形音源与在途加载 |
| `vocals` status epoch / refresh seq | 文档快照、任务与缓存刷新的先后关系 |
| `draft.translation` | 翻译列开关，只影响显示 |

## 2. 查看状态机

```text
idle
  └─ LOAD_START → loading

loading
  ├─ LOAD_READY   → ready
  ├─ LOAD_PENDING → pending
  └─ LOAD_FAILED  → failed

pending
  ├─ MATCH_START → matching
  └─ LOAD_FAILED → failed

matching
  ├─ LOAD_START   → loading
  └─ MATCH_FAILED → failed

任意状态
  └─ LOAD_START → loading
```

### 2.1 阶段含义

| 阶段 | 含义 |
|---|---|
| `idle` | 还没选歌 |
| `loading` | 正在请求 `/api/song/<uid>` |
| `pending` | 没有歌词，但可以播放 |
| `matching` | 后台匹配中 |
| `ready` | 有歌词，可正常使用 |
| `failed` | 加载失败或明确没歌词，但仍可播放 |

```text
pending 不是失败。
matching 不是 pending。
failed 也可能有可播放音频。
```

### 2.2 事件过滤

```text
LOAD_START
  → 总是接受，递增 load request

其他事件
  → 必须匹配 VSTATE.request
```

```text
旧请求的 LOAD_READY / LOAD_FAILED / MATCH_* 不能改新状态。
```

### 2.3 典型序列

#### 有歌词

```text
LOAD_START → LOAD_READY → ready
```

#### 没有歌词，后台匹配

```text
LOAD_START → LOAD_PENDING → MATCH_START → matching
  → LOAD_START（重新读取）→ LOAD_READY → ready
  → MATCH_FAILED → failed
```

#### 已确认没歌词

```text
LOAD_START → LOAD_PENDING → LOAD_FAILED → failed
```

```text
failed 仍可播放；只是没有歌词。
```

## 3. 音频播放状态

```text
playing.uid()
audio.paused
controller.currentSongTime()
controller.duration()
player.playbackContext()
player.sourceGeneration()
player.refreshPlayingTimeline() / player.reconcileLoop()
player.seekBy(delta) / player.seekRatio(ratio)
```

```text
playbackContext() 返回 {time, duration, transitioning, revision, sourceToken, sourceGeneration}；
time 在切源期间优先使用最新用户 seek / EffectivePosition，而不是旧源快照。
```

```text
PLAYING_UID 是播放源。
view.song() 是当前查看页面。
```

```text
查看 B，播放 A：
  view.song() = B
  playing.uid() = A
```

### 3.1 单击 / 双击

```text
单击歌曲：
  切页面
  如果当前没有播放源，commitAudio()
  如果已有播放源，不打断旧音频

双击歌曲：
  load(uid, true)
  切页面并从头播放
```

### 3.2 pending 的播放

```text
d.pending
  → 立即 commitAudio()
  → autoplay 或当前无播放源时开始播放
  → 后台 match job
  → vocals 在进入 LRC 编辑模式或点击伴奏按钮且无可用缓存时触发/复用
```

```text
没有歌词不等于不能播。
```

### 3.3 播放源切换

```text
commitAudio() 会把 PLAYING_UID 切到 S.uid。
换歌 / 同歌重载时 closeLineLoop()。
原曲 ↔ 伴奏切源保持 loop 开关；player 在切源完成后按有效位置和 A 的最新 timeline 重建区间。
```

```text
只播伴奏属于播放层状态：
  点击伴奏按钮在原曲与伴奏源之间切换；
  保留播放位置、播放/暂停、倍速、key、单句循环、音量；
  切歌时伴奏模式重置为关；
  不改变查看层或查看歌曲。
```

```text
原曲 / 伴奏切源是有序、可取消的事务：
  捕获有效位置、播放/暂停、natural-ended、倍速、key、loop 开关、音量
  → 加载新源并等待 ready → seek → transform → loop → volume → play
  player 在 intent 稳定后，按 EffectivePosition + playing song timeline 重建 native loop；不跨源平移旧 loop 区间
  source transaction token 标识一次切源事务；PlaybackIntent.revision 只标识用户意图变化；
  jobId 标识后端任务；intentSeq 标识伴奏请求意图；
  cache_generation 标识磁盘缓存
  切歌 / 再次点击 / 新事务 → 旧事务令牌失效，旧回调不得写入新状态
  load 或 seek / transform / loop / volume / play 实际失败 → 不恢复旧 URL；暂停并清空当前 source，撤销伴奏 intent
  token owner 在 pending/transition 释放前同步提交 activeSource 与按钮状态；未知 source URL 不能当作已确认加载
  用户 intent 仍在变化 → coalesced reconcile 继续到稳定或被更新 token 取代，不把 churn 当成 native failure
  切源失败复用播放错误通道，每个事务最多一次反馈；缓存预检错误只记日志
  seek 写回 native 实际 currentTime/duration；按新源时长 clamp seek 与 loop end；natural-ended 在显式重播动作前不保留 playing intent
  source URL 更新会重置 native rate/key；切源事务按目标与新引擎状态比较并重应用 transform
  EffectivePosition 与 duration 绑定 source generation；换歌/切源开始立即失效旧值，duration 未知时不借用旧源时长
  切源期间歌词/播放时间跟随当前有效位置与用户最新 seek，不冻结为旧源快照
  duration 未知时保留已有 loop intent、不发送 native range；metadata 到达后再构建有效 range
  应用内 K 调用伴奏开关；不作为系统级或全局媒体快捷键，输入/按钮/对话框焦点遵循 shortcuts.js 规则
  单键字母忽略未列出的修饰键组合；切换类动作忽略自动重复，方向键 / seek 允许重复
  原生音频失败按契约 §8 处理
```

### 3.4 波形、offset 与状态快照

```text
waveform 数据以 (uid, source) 标识；source（mix/vocals）变化时重载，
  旧请求按 wave 请求代次丢弃；在途加载被取代时旧 loading 对象不得清掉新加载。
offset 调整与 #offchip 重置走同一 offset owner：
  更新 offset → 更新显示/编辑 chip → 重绘波形 → paintTicks → 保存 ui_offset。
  仅当正在播放当前查看歌曲时按播放时间高亮；查看 B/播放 A 时不用 A 的时间高亮 B。
```

```text
/api/song 的 vocals 快照：
  文档加载前捕获 statusToken(epoch, refreshSeq)，响应到达时用同一 token 调 showSong；
  epoch 已变化（任务/刷新已写状态）→ 保留最新 record，只重绘可见状态；
  加载后启动了 refresh → 允许 refresh 响应后写；否则文档快照使旧 refresh 失效。
```

```text
ended 回调：
  step / loop-one 重播前校验 playing UID、playing.source generation 与 audio.src；
  旧源或重载前的 ended 不得驱动新播放；意图纠正在事件到达时执行，旧源事件隔离依赖 native observer。
```

```text
PLAYING_UID 可以不等于 S。
音频加载/切换机制见 audio.md。
```

## 4. 页面模式

```text
VIEW_MODE = normal / lrc / kana
```

| 模式 | 页面 |
|---|---|
| `normal` | 普通歌词 |
| `lrc` | LRC 编辑表格 |
| `kana` | 振假名编辑 |

```text
VIEW_MODE 与 VSTATE 独立。
pending + normal 合法。
ready + lrc 合法。
```

```text
进入/退出 LRC 不改变 VSTATE。
```

## 5. 单句循环

```text
playing.loop       单句循环开关
playing.loopRow   当前播放位置所在句（由播放位置与 A 的 timeline 派生）
```

```text
单句循环只属于正在播放的 A。
```

```text
查看 B、播放 A：
  关闭单句循环 → 不切页、不跳回 A；只清理 A 的 loop
  打开单句循环 → 先 load(A) 回到 A，再按当前播放位置所在句建环
```

```text
循环开启时 seek：
  按 target 所在句设置区间，loop_from 为 target（clamp 到该句区间），不平移旧循环跨度

循环关闭时 seek：
  只定位，不建立循环；之后开启循环时按当时播放位置所在句建环
```

```text
timeline / loop 的统一入口：
  播放歌曲 timeline 以 playing UID 为归属；文档替换、offset、LRC 草稿编辑、
  metadata/durationchange、source commit 都通知 player.refreshPlayingTimeline() / reconcileLoop()。
  未知时长：保留 loop 意图并清 native range；metadata 到达后按实际时长 clamp 并重建。
  时长已知但目标句无法形成正长度 range，或 timeline 无 playable rows：关闭 loop。
  查看 B 时不得用 B 的 rows/offset 计算 A 的 loop 目标。
```

```text
循环跳转的采样定位见 audio.md。
```

```text
换歌 / 重载 → closeLineLoop()
原曲 ↔ 伴奏切源 → 保持 loop 开关，但按有效位置和 A 的最新 timeline 重建区间
```

## 6. 播放模式

```text
playing.mode = 'list' | 'one' | 'shuffle'
```

默认：

```text
list
```

按钮顺序：

```text
列表循环 → 单曲循环 → 随机播放 → 列表循环
```

行为：

```text
list     ended → 下一首，末尾回第一首
one      ended → 当前歌从头播放
shuffle  ended / 上一首 / 下一首 → 从当前列表的随机池取歌
```

随机池：

```text
进入随机播放
→ 当前歌视为本轮已播放
→ 其余歌曲洗牌进池

每次取一首
→ 池空后才重新洗牌
→ 手动点歌 / 切歌单 / 列表变化会更新池
```

一轮内不会提前重复同一首。

播放模式写入本机配置：

```text
data/config.json
player.ui.play_mode
```

保存失败时回滚到切换前的模式，并提示错误。

按钮当前只切换模式，不跳页。


## 6.1 查看歌曲与播放歌曲分离

```text
view.song()          当前查看的歌曲 B
playing.uid() 当前播放的歌曲 A
playing.item()   A 的元数据
```

当 B ≠ A：

```text
顶部标题/歌词页：B
播放栏标题：A
左侧显示：回到正在播放歌曲
```

第一行：

```text
上一句 / 下一句 / 开启单句循环
→ 先回到 A，再操作 A

关闭单句循环不切页、不跳回 A。
```

第二行：

```text
上一首 / 下一首 / 播放模式

如果切换前 A = B：
  → 跟随新的 A
  → 歌词页面一起切换

如果切换前 A ≠ B：
  → 只切换 A
  → 页面继续查看 B
```

点击“回到正在播放歌曲”：

```text
load(A, false)
→ 只切查看页面
→ 不重新绑定音频
→ 不重置播放位置
→ 保持暂停/播放状态
```

播放栏 ±10 秒和进度条：

```text
只操作正在播放的 A
不要求 A = B
不改变当前查看的 B
```

左侧歌曲列表标记：

```text
▶ 正在播放
📖 正在查看
```

如果 A = B：

```text
只显示 ▶，不再显示 📖
```

## 7. LRC 草稿与保存

```text
EROWS         编辑行（含 trans）
ESEL          当前行
SEL           多选行
UNDO / REDO   快照栈
EDIRTY        有未保存修改
SAVE_PENDING  当前保存请求
LRC_REPLACING 替换/恢复/删除排他锁
LRC_LOCKED    flush/保存期间禁止编辑/切歌
LRC_VERSION   nhlrc 全文件版本
S.version     普通页改读音请求/响应使用的同一版本
```

```text
进入/编辑/保存/离场的操作细节见 lrc-editor.md。
```

```text
SAVE_PENDING 是保存队列。
LRC_REPLACING 是排他锁。
两者不是请求 token。
```

普通歌词页 `Cmd+S`：

```text
只处理当前查看歌曲 view.song()
只保存缓存歌词
已有 nhlrc → 只提示，不重写
成功后更新 S.version / LRC_VERSION，并重新加载当前查看歌曲
```

## 8. 组合示例

### 8.1 查看 B，播放 A

```text
S=B
PLAYING_UID=A
isSelfPlaying()=false
```

```text
开启单句循环、上一句/下一句会 load(A) 把页面带回 A；关闭循环和普通 seek 不切页。
歌曲上一首/下一首：
  A = B 时跟随新 A 切页；
  A ≠ B 时只切音频，页面保持 B。
```

### 8.2 pending 但仍播放

```text
VSTATE=pending
PLAYING_UID=A
au 已绑定 A
```

```text
后台匹配不阻塞播放。
```

### 8.3 LRC 编辑 + 翻译关闭

```text
VIEW_MODE=lrc
TRANS_EDIT=false
EROWS[i].trans 仍在
lrcPayload() 仍带 trans
```

```text
关闭只是 UI，不是数据删除。
```

## 9. 不变量

```text
PLAYING_UID=null
  → 播放相关控件禁用

VSTATE=matching
  → 匹配/LRC/振假名入口禁用

VSTATE=ready/failed
  → 页面可用

LRC_REPLACING
  → 不能切歌

EDIRTY
  → 离开 LRC 前必须 flush

LRC_VERSION
  → 必须对应当前文档
S.version
  → 普通页改读音成功后同步更新

PLAYING_UID 与 S
  → 可以不同

TRANS_EDIT
  → 只影响显示，不影响 trans 数据
  → 默认开启
```

## 10. 已知边界

```text
1. VSTATE 只覆盖查看加载，不覆盖播放/编辑器。
2. 上一首/下一首：
   A = B 时查看页面跟随新 A；
   A ≠ B 时只切音频，页面保持 B。
3. 开启单句循环时会把页面带回 A；关闭循环不切页、不跳回。
4. 翻译列开关不是数据状态。
5. 歌词正/负缓存与播放器状态无关。
6. 没有统一 reducer；这是有意设计。
7. 切源期间用户意图持续变化时事务保持 pending 并继续 coalesced reconcile，不设静默轮次上限；由新 token 或用户停止操作结束。
8. 旧源 ended/error 的事件归属依赖 native observer；scheduled step/重播另有 generation + URL 守卫，意图纠错在事件到达时执行。
```

## 11. 测试

```text
tests/state_machine.test.cjs
tests/lrc_editor.test.cjs
tests/audio_engine.test.cjs
tests/player_controller_integration.test.cjs
tests/player_view.test.cjs
tests/source_switch.test.cjs
tests/transport_events.test.cjs
tests/waveform_jobs.test.cjs
tests/vocals_frontend.test.cjs
```

覆盖：

```text
idle → loading → ready
loading → pending → matching → ready/failed
旧 request 不能改新状态
LRC 保存/撤销/替换
音频 stale decode
controller/player 真实装配：切源 latest-wins、fail-closed、rate/key 恢复、churn、提交窗口、未知时长 loop
player_view：A/B timeline、offset/loop 重建、失败停止与 reload
transport_events：metadata 单次处理、ended generation/URL 守卫、error/ended 意图
waveform/vocals：source 重载、offset 保存、status token 防旧 payload
```

当前测试基线见 [开发与测试](development.md)：753 Python（1 skipped）+ 312 Node。

## 12. 相关

```text
音频指纹 → fingerprint.md
歌词缓存 → cache.md
歌词匹配 → lyrics-matching.md
音频引擎 → audio.md
```
