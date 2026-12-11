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

> 方案与验收细节： [方案 A](implementation/原生媒体解码方案A-2026-12-09.md)（实现/候选基线） · [方案 B](implementation/原生媒体解码方案B-2026-12-09.md)（发布前强化验收）。本节只追踪状态，不替代 A7 候选证据。
>
> 范围决定（2026-12-10）：macOS 12 与 Intel 真机验证不做；属于未验证平台，不列为待办、不宣称兼容。本机候选验收不等于发布授权。

### 方案 A：实现与候选验证

- 状态：✅ A0–A6 软件实现和方案 B 本机候选验收已有记录；这些结果不代表 A7 发布候选已验证，也不表示已切换正式发行。
- 记录：双架构候选、测试和未完成的外部分发门见[方案 A记录](implementation/原生媒体解码方案A-2026-12-09.md)及[方案 B记录](implementation/原生媒体解码方案B-2026-12-09.md)。

### A7：正式发行切换

- 状态：✅ A7 切换实现和本机候选验收完成，未推送、未发布。证据见 [方案 A 的 A7 记录](implementation/原生媒体解码方案A-2026-12-09.md#L407)。
- 发行默认使用原生 `momo-media`。`MOMO_MEDIA_BACKEND=auto` 必须显式启用；仅当原生明确返回 `unsupported_format`，且用户提供 bundle 外可执行 FFmpeg 的绝对路径 `MOMO_FFMPEG` 时，才尝试一次外部回退。损坏、无音轨、解码/权限/磁盘/超时/取消等其他错误不得回退。
- `MOMO_MEDIA_BACKEND=ffmpeg` 保留为本地回滚、对照与测试后端；不得把它描述成发行默认或包内工具。`native` 为严格原生模式。
- `thin` / `full` 发行包均不捆绑 FFmpeg。FFmpeg 是可选的用户自备工具：不由应用搜索 PATH 来启用 `auto`、不下载、不托管、不静默安装；无效路径或指向 app/PyInstaller bundle 的路径不得使用。
- 四组候选（arm64 / Rosetta x86_64 × thin / full）的 ZIP/DMG、ad-hoc 签名、空 PATH 启动和原生 PCM 通过；两个 full 内置 Demucs 用缓存模型通过。首次联网下载和人工界面交互未验收。
- 签名与公证是外部分发门槛：区分 ad-hoc 本机检查、Developer ID 签名、notarytool 提交/公证结果与外部分发验收，不互相推定。macOS 12 与 Intel 真机仍未验证，不作通过或兼容声明。
- A7 起始基线：B2–B4 回滚点 `fa2cfe1`；基线候选保留 FFmpeg。A7 结果与历史 B4 证据分别记录。

#### 历史 B4 证据（保留，不代表 A7）

- arm64 / Rosetta x86_64 的 thin/full ZIP 与 DMG 均通过旧版 B4 候选的校验、启动与原生 PCM 烟测；两组 full 保留随包 FFmpeg。
- 两组 full 的包内 Demucs 在缓存模型和空 PATH 下完成分离；首次联网取模型曾遇到连接拒绝/超时，未验证。
- 旧候选包与签名均为本机证据；Developer ID、公证及外部分发未验收。完整范围和限制见[方案 B 的 B4 记录](implementation/原生媒体解码方案B-2026-12-09.md#L575)。这些结果不得用作 A7 无 FFmpeg 候选的通过证据。
