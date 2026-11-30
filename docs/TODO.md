# TODO

## 长期

> 长期方向与待评估项。
> 已完成事项以 git log / tests 为准。
>
> 标记：🚧 进行中；⬜ 未做；⏸ 暂缓。

### 待做

#### 1. 合盖唤醒后的播放时间跳变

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

#### 2. 输出设备切换后的自动恢复

- 状态：⏸ 暂缓（最小防御已做）
- 现状：`status` 已返回 `engine` 状态；`playing && engine=false` 时前端会停止假装播放并提示“音频输出已变化，请重新播放”。
- 未做：自动重建 AVAudioEngine / 重新 connect / 从当前位置恢复播放。
- 原因：设备切换不是高频操作，完整重建容易引入新的播放边界问题。
- 方向：需要时监听 `AVAudioEngine.configurationChangeNotification`，重建 engine 后恢复 current/loop/rate/key。
- 验收：播放/暂停中插拔耳机、切换 AirPods、切换默认输出，状态与实际输出一致。

#### 3. LRC 表格整表重绘

- 状态：⬜ 未做
- 现状：很多编辑动作调用 `renderLrcTable()` 重建整个表格；短歌词无感，长歌词/连续输入时可能有布局开销。
- 可以做：只更新受影响行，或至少用 `requestAnimationFrame` 合并一帧内的重绘。
- 注意：这不是 job；是纯前端渲染优化。
- 优先级：低到中，先用实际长歌词测帧时间再决定。

#### 4. 扩展歌词匹配来源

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


#### 5. LRC 文件编码自动检测

- 状态：⬜ 未做
- 优先级：高
- 现状：`pick_lrc_text` 固定用 `utf-8, errors="ignore"`；非 UTF-8 的 LRC 会静默丢字。
- 目标：识别并正确解码 UTF-8 / UTF-8 BOM / UTF-16 LE/BE / GB18030 / Big5 / CP932 / EUC-JP / EUC-KR。
- 参考：`Downloads/LRC-Editor-main` 的 `TextEncodingDetector.java`。
- 注意：无法确定编码时要明确提示，不能继续静默 ignore。
- 验收：中文 GBK、日文 Shift-JIS、EUC-JP 的 LRC 导入后正文不乱码。

#### 6. 多时间戳粘贴

- 状态：⬜ 未做
- 优先级：中
- 现状：粘贴正则只识别每行第一个时间戳；`[00:10][01:20]副歌` 的第二段时间会留在正文里。
- 目标：一行多个前导时间戳展开成多行，时间和文本分离正确。
- 参考：`Downloads/LRC-Editor-main` 的 `LrcPasteParser.java`。
- 验收：
  - `[00:10][01:20]副歌` → 两条，时间分别为 10 / 80 秒。
  - 无时间戳行仍保持 `t=null`。
  - 展开后仍做时间顺序校验和撤销快照。

#### 7. LRC 批量编辑增强

- 状态：⬜ 未做
- 优先级：中
- 现状：单行打点、整体 offset、普通多选；缺少按时间戳成组和批量时间操作。
- 目标：
  - 自动选择相同时间戳的所有行
  - 自动扩选 N 行
  - 给选中行批量打当前播放时间
  - 选中行时间戳统一 ±ms
- 参考：`Downloads/LRC-Editor-main` 的 `LyricEditorView.java` / `LrcDocument.java`。
- 注意：批量操作必须走同一个 undo snapshot，不能绕过撤销。
- 验收：同时间戳多行、多选打点、多选偏移后都能一次撤销。

## 架构优化（大改）

> 这些不是单点优化，而是会碰多个模块的结构调整。
> 不要求一次完成；每项都应先补等价性测试，再迁移。

### 1. 歌词单一内存模型

- 状态：✅ 已完成（`refactor/v2-only`）
- 优先级：高
- 计划：[V2-only 迁移计划](项目整理/V2-only迁移计划-2026-11-30.md)
- 审计：[V2-only 删除审计](项目整理/V2-only删除审计-2026-11-30.md)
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

- 状态：🚧 进行中（`refactor/nh-boundaries`，bootstrap/facade/初始化收口已做）
- 优先级：高
- 计划：[前端 NH 模块边界计划](项目整理/前端NH模块边界计划-2026-11-30.md)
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
