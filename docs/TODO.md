# TODO

## 长期

> 长期方向与待评估项。
> 已完成事项以 git log / tests 为准。
>
> 标记：🚧 进行中；⬜ 未做；⏸ 暂缓。

### 待做

#### 1. 播放时间收口

- 状态：✅ 已完成（07-playback、单 rAF、seekSong、旧 ST 代码与后端已删除）
- 目标：播放时间、进度条、波形、seek、单句循环统一到一个 Playback 层。
- 设计：[播放时间收口](新增功能文档/播放时间收口.md)
- 当前：原生音频为唯一播放路径；播放时间与 seek 已收口到 07-playback。

#### 2. 合盖唤醒后的播放时间跳变

- 状态：⏸ 暂缓（以后再做）
- 现象：播放中合盖再开盖，进度/波形按睡眠时长跳变；实际音频可能正常。
- 已做防护：`05-audio.js` 的 freeze/resync、`04-native-audio.js` 的 stale 状态、`07-playback.js` 的 0.8s 外推上限。
- 不足：合盖通常不触发 `visibilitychange` / `focus` / `pageshow`，freeze 不会执行；还需确认 `AVAudioPlayerNode.lastRenderTime` 在 sleep/wake 后是否连续。
- 方向：
  - 07 ticker 记录墙钟，gap > 2s 时先 `resync`，不绘制旧外推值；
  - 如 helper 的 sampleTime 也跳，唤醒后按最近可信状态恢复；
  - 更准确可监听 `NSWorkspace.didWakeNotification`。
- 验收：播放中合盖 10 秒/10 分钟再开盖，进度不按睡眠时长跳；暂停中合盖保持暂停且时间不变。
- 补充现象（2026-11-29）：暂停播放，合盖一段时间后开盖，首次状态/播放请求可能报 `helper_timeout`；helper 可能被系统挂起、管道失效或进程重启，需要和“时间跳变”分开排查。
- 补充验收：暂停中合盖 10 分钟，开盖后第一次播放/seek 不应要求重启 app；若 helper 失效，应自动重建并恢复暂停状态。

#### 3. 输出设备切换后的自动恢复

- 状态：⏸ 暂缓（最小防御已做）
- 现状：`status` 已返回 `engine` 状态；`playing && engine=false` 时前端会停止假装播放并提示“音频输出已变化，请重新播放”。
- 未做：自动重建 AVAudioEngine / 重新 connect / 从当前位置恢复播放。
- 原因：设备切换不是高频操作，完整重建容易引入新的播放边界问题。
- 方向：需要时监听 `AVAudioEngine.configurationChangeNotification`，重建 engine 后恢复 current/loop/rate/key。
- 验收：播放/暂停中插拔耳机、切换 AirPods、切换默认输出，状态与实际输出一致。

#### 4. LRC 表格整表重绘

- 状态：⬜ 未做
- 现状：很多编辑动作调用 `renderLrcTable()` 重建整个表格；短歌词无感，长歌词/连续输入时可能有布局开销。
- 可以做：只更新受影响行，或至少用 `requestAnimationFrame` 合并一帧内的重绘。
- 注意：这不是 job；是纯前端渲染优化。
- 优先级：低到中，先用实际长歌词测帧时间再决定。

#### 5. 扩展歌词匹配来源

- 状态：⬜ 未做
- 现状：歌词搜索、自动匹配、重新匹配、pick 都只接网易云一个来源。
- 目标：支持多来源候选，统一时间轴校验、候选评分、去重和来源标记。
- 可评估来源：
  - LRCLIB（开放 LRC 库）
  - QQ 音乐
  - Uta-Net 等日文歌词站
  - 本地/用户导入的 LRC 作为候选
- 设计方向：
  - 新增 provider 接口：`search(title, artist)` / `fetch(candidate)`
  - 统一返回：id、name、artist、duration、source、lrc、tlyric
  - 统一走 `valid_lrc`（时间轴 + 最少行数）
  - 候选按来源去重，再统一评分
  - rematch 列表标记来源，pick 按 source + id 抓正文
- 注意：
  - 各站 API/页面稳定性不同，失败要按来源隔离，不能一个来源挂了拖垮全部
  - 请求频率、超时和版权边界
  - 翻译缺失时不要伪造
  - 不改变现有“候选正文只在 pick 时抓”的策略
- 验收：
  - 网易云不可用时其他来源仍可返回候选
  - 多来源重复候选只出现一次
  - 无时间轴候选仍可进入列表，pick 时明确报错
  - 自动匹配和手动 pick 使用同一套校验

#### 6. LRC 编辑器旧/缓存歌词翻译错位

- 状态：✅ 已修复（main）
- 现象：没有 nhlrc 时，从缓存/旧 LRC 进入 LRC 编辑，翻译整体错位；保存成 V2 后恢复正常。
- 原因：`service/lrc.py` 的 `body_to_lyric` 把带时间戳的作词/作曲 metadata 行算进了 lyric 下标；翻译表 key 是 compact lyric 下标，因此整体偏移。
- 正确规则：metadata（包括 `is_metadata_text` 判断的 timed credit）不占 lyric 下标。
- 参考：`service/song.py::_body_layout`、`core/lrc_files.py::_body_to_lyric` 已经正确处理。
- 修复：`service/lrc.py` 的 body→compact 映射跳过 metadata；补回归测试。已检查当前保存文档 trans 正确。
- 验收：缓存歌词 + 两条 timed credit + 翻译，进入 LRC 编辑时作词/作曲无 trans，后续歌词逐行对齐。


## 架构优化（大改）

> 这些不是单点优化，而是会碰多个模块的结构调整。
> 不要求一次完成；每项都应先补等价性测试，再迁移。

### 1. 歌词单一内存模型

- 状态：⬜ 未做
- 优先级：高
- 现状：
  - V2 rows
  - compact lines
  - body_rows
  - ERows
  - translations / annotations 的紧凑下标
- 目标：
  - plain LRC / 缓存 / V2 进入系统时统一转成 rows
  - rows 成为唯一歌词内存模型
  - 播放、编辑、保存、翻译都从 rows 投影
  - 删除 body_rows ↔ compact 的双向映射
- 收益：
  - 翻译错位、读音错行、metadata 偏移从结构上消失
- 风险：
  - 会改所有歌词读写和编辑器
  - 迁移周期长
- 先做：
  - 保留现有 V2 rows 测试
  - 补 plain LRC / V2 等价性测试
  - 分阶段迁移 load / edit / save

### 2. 前端 NH 模块边界

- 状态：⬜ 未做
- 优先级：高
- 现状：
  - `window.NH`
  - 所有模块 Object.assign
  - 加载顺序是隐式依赖
  - 10-app / 20-editor / 30-playback 都是大文件
- 目标：
  - 明确 state / playback / editor / library 边界
  - 只有 owner 写状态
  - 大文件按职责拆分
- 不建议：
  - 一次性重写前端
  - 引入 React/Vue
- 先做：
  - 纯函数下沉
  - NH 所有权表（已有）
  - check_js 加载顺序（已有）
  - 逐步拆 picker / 菜单 / 纯时间函数

### 3. 统一异步任务 runtime

- 状态：⬜ 未做
- 优先级：中高
- 现状：
  - HTTP 请求线程直接做 rematch / pick / waveform
  - JOBS
  - VOC 队列
  - LRC 保存队列
  - NativeAudioEngine 命令队列
- 目标：
  - 长任务统一为 job
  - 可取消、有进度、有超时
  - rematch 不再占 HTTP handler
- 风险：
  - 会改 API 和前端任务状态
- 先做：
  - 把 rematch 改成 job
  - 统一取消语义
  - 保留现有 pick 校验

### 4. 原生音频事件化

- 状态：⬜ 未做
- 优先级：中
- 现状：
  - JS 每 100ms status
  - 前端插值
  - helper `_playing`、`NH.PLAYING_UID`、`desiredPlaying` 多份状态
  - 设备切换 / 睡眠 / helper 崩溃靠补偿
- 目标：
  - helper 主动推送 state / current / engine / ended / error
  - JS 只维护用户期望状态 + helper 实际状态
  - 取消/暂停/seek 用命令队列和事件确认
- 风险：
  - Swift IPC 协议要改
  - 需要严格事件顺序测试

### 5. 打包与分发工程

- 状态：⬜ 未做
- 优先级：低到中（看是否对外分发）
- 现状：
  - ad-hoc 签名
  - arm64 only
  - 无公证
  - 无 DMG
- 目标：
  - Developer ID + notarization
  - 可选 universal2
  - DMG
  - 发布校验脚本（已有 `make check-release`）
- 注意：
  - 不要和代码重构混在一起
