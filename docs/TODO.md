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
