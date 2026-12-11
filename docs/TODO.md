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
- 已做防护：`playback/controller.js` 的 freeze/resync、`playback/native-audio.js` 的 stale 状态、播放帧的 0.8s 外推上限。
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

- 状态：🚧 QQ 手动来源代码保留为备用、默认关闭；其他来源待评估
- 现状：自动与正式手动 rematch 默认只查网易云；QQ 适配器和 `source=qq` 的 `pick` 路径保留备用，页面不提供入口。
- 目标：继续扩展来源，统一时间轴校验、候选评分、去重和来源标记。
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


#### 5. 多时间戳粘贴

- 状态：⬜ 未做
- 优先级：中
- 现状：粘贴正则只识别每行第一个时间戳；`[00:10][01:20]副歌` 的第二段时间会留在正文里。
- 目标：一行多个前导时间戳展开成多行，时间和文本分离正确。
- 参考：`Downloads/LRC-Editor-main` 的 `LrcPasteParser.java`。
- 验收：
  - `[00:10][01:20]副歌` → 两条，时间分别为 10 / 80 秒。
  - 无时间戳行仍保持 `t=null`。
  - 展开后仍做时间顺序校验和撤销快照。

#### 6. LRC 批量编辑增强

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

### 1. 原生音频事件化实机验证

- 状态：🚧 未完成
- 优先级：中
- 范围：
  - 验证设备切换、合盖唤醒和发行 helper 的实机行为
- 风险：
  - 必须覆盖 EOF、重启、事件缺口/迟到、切歌和异步 ended 的顺序
- [分期方案与一期协议](implementation/原生音频事件化实施方案.md)

### 2. 打包与分发工程

- 优先级：低到中（看是否对外分发）
- 现状：
  - ad-hoc 签名
  - 未公证
- 目标：
  - Developer ID + notarization
  - 可选 universal2
  - 正式首启迁移
- 注意：
  - 不要和代码重构混在一起

## 原生媒体解码路线图

> 方案与验收细节： [方案 A](implementation/原生媒体解码方案A-2026-12-09.md)（实现/候选基线） · [方案 B](implementation/原生媒体解码方案B-2026-12-09.md)（发布前强化验收）。本节只追踪当前状态与下一步，不重复完整设计。
>
> 范围决定（2026-12-10）：macOS 12 与 Intel 真机验证不做；属于未验证平台，不列为待办、不宣称兼容。方案 B/A7 完成前不改正式默认、release workflow 或 full 包内 FFmpeg。

### 方案 A：实现与候选验证

- 状态：✅ A0–A6 本机可验证的软件实现和测试已完成；未执行正式发行切换。
- 记录：双架构候选、测试和未完成的外部发布门见[方案 A记录](implementation/原生媒体解码方案A-2026-12-09.md)。Developer ID/notarization 等外部分发验收未做；macOS 12/Intel 按上述决定不做。

### 方案 B：候选发布前的格式与异常验收

- 状态：✅ B1 本轮证据已记录（APE/DSD 暂缓）；B2 已实现，B3/B4 本机验收完成。未执行正式发行切换。
- **B1 格式矩阵/错误分类（本轮记录）**：两架构（macOS 27.2.1 arm64 + Apple Silicon Rosetta x86_64）native probe/decode 成功：96 kHz PCM WAV、5.1 PCM WAV、Ogg/Vorbis、Ogg/Opus、双音轨 AAC/M4A；WMA v1/v2 in ASF 两架构均为 `decode_failed`，diagnostic `AVFoundationErrorDomain:-11828`，不推断为 `unsupported_format`。30 分钟合成 AAC/M4A 两架构均完整解码成功，约 54.9 MiB PCM；结果不代表所有编码/系统版本兼容。夹具、数据和限制详见[方案 B当前记录](implementation/原生媒体解码方案B-2026-12-09.md)。
- B1 暂缓项：APE、DSD 等待可合法使用的固定样本；公开样本下载不稳定，不阻塞后续 B2/B3。超 30 分钟音频、更多 WMA profile 和异常容器未覆盖。
- **B2 错误分类与回退边界（已实现）**：`auto` 下，waveform 和通过原生预检的 vocals 转码仅对明确 `unsupported_format` 尝试一次显式配置的外部 FFmpeg。不搜索 PATH、不使用包内工具；默认与严格 `native` 不变。真实固定夹具验证负向分类，正向使用合成错误，尚无真实 `decoderNotFound` 样本。
- **B3 长音频与异常恢复（本机验收完成）**：已验证失败清理、缓存保护、输入变更和后续重试。arm64 原生波形测至 60 分钟；真实 Demucs 测至 30 分钟，采样进程树峰值约 6.1 GiB，不外推至 60 分钟或低内存机器。数据及范围见[方案 B 的 B3 记录](implementation/原生媒体解码方案B-2026-12-09.md#L561)。
- **B4 双架构候选与文档（本机验收完成）**：arm64/Rosetta x86_64 的 thin/full ZIP 与 DMG 均通过校验、启动与原生 PCM 烟测；两组 full 保留 FFmpeg，且内置 Demucs 在缓存模型和空 PATH 下通过。首次联网取模型、Developer ID、公证及外部分发未验收。详见[方案 B 的 B4 记录](implementation/原生媒体解码方案B-2026-12-09.md#L575)。

### A7：正式发行切换（单独门槛，不属当前实施）

- 状态：⏸ 方案 B 本机候选验收完成；A7 等另行授权，外部分发门槛尚未验证。
- 届时才将正式默认切到 native，移除 full 随包 FFmpeg，并更新 PyInstaller spec、release workflow、`check_release.py`、PATH 注入、许可/安装文档。
- 发布候选验收 arm64/x86_64 thin/full、签名、包内容、启动、人声分离与回归；保留旧版回滚路径。macOS 12/Intel 不作通过声明。
