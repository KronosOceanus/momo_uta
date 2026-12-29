# 音频引擎

> 当前实现：Swift native helper。  
> 播放器状态见 [player-state](player-state.md)，分层见 [architecture](../architecture.md)。

## 0. 一句话

```text
JavaScript 通过本机 HTTP 控制 Swift helper
helper 用 AVAudioEngine 解码和输出
WebAudio 播放路径已移除
```

## 1. 结构

```text
pywebview / WKWebView
  → /api/native_audio
  → Python native_audio bridge
  → Contents/Helpers/momo-audio
  → AVAudioEngine
      AVAudioPlayerNode
      → AVAudioUnitTimePitch
      → mainMixer
```

helper 是独立子进程，  
音频输出不进入 WebContent。

## 2. 命令

```text
load      加载 /audio/<uid> 对应的本地文件
play
pause
seek
status
volume
transform rate + key
loop      start/end
clear_loop
quit
```

Python 只接受：

```text
/audio/<uid>
/audio/<uid>?source=accompaniment
```

不把任意本地路径暴露给前端。
`source` 省略或为 `mix` 表示原曲；重复 `source`、额外 query、空值和未知值拒绝；HTTP 与 native bridge 使用同一套严格规则。

## 3. 时间

```text
player.lastRenderTime
→ playerTime(forNodeTime:)
→ sampleTime / sampleRate
```

单句循环使用 `scheduleBuffer(.loops)`，  
当前时间在循环区间内取模。加载不同格式的音源时，helper 会重新连接播放节点，使循环缓冲的采样率和声道数与播放节点一致。

`playerTime.sampleTime` 在刚开始播放时可能短暂为负，helper 将其钳制为 0，避免显示时间落到 seek 目标之前。

v1 事件协议以前端收到的 `current` 快照为插值锚点，并限制跨睡眠/长暂停的外推。周期 `current` 延迟时，前端把显示位置与采样位置的误差记录为 offset，在约 0.25 秒内平滑收敛，避免进度和高亮冻结或回跳；循环 wrap 时直接接受新的循环位置。

## 4. 状态归属

```text
Swift helper   实际播放、解码、循环、TimePitch
Python bridge  helper 生命周期、路径解析、错误分类
JS facade      UI 时间插值、freeze/resync、命令队列
Playback 层    进度/波形/seek 的唯一时间来源
```

```text
用户 play/pause/toggle 意图由 PlaybackController 持有，不直接用 helper 瞬时 paused 反推；
source URL 变化会重置 native rate/key/loop；切源事务按新引擎状态恢复目标 transform，
并在失败时 fail-closed（清空 source），不写回旧 URL。
```

## 5. 失败处理

```text
helper_missing        明确报错，不播放
helper_dead/timeout   前端只恢复一次
native_error          文件/引擎错误，直接提示
同 URL 重试           失败的源可由用户显式重载；NativeAudioEngine.retry() 恢复同 URL 位置与 loop，
                      失败保持 failed；换源使旧 retry 失效
```

不回退 WebAudio。

```text
native error / natural ended 会纠正 PlaybackController 的逻辑播放意图；
源事务期间的 error 由 source transaction owner 处理，不直接覆盖在途 intent。
```

## 6. 后台与唤醒

helper 播放时持有：

```text
ProcessInfo activity
```

窗口隐藏时 JS 冻结时间插值，  
重新可见/聚焦时立即 status 校正。

## 7. 事件化迁移

v1 事件协议是唯一原生音频协议。命令回执、事件和显式 `status` 快照进入同一个按 `epoch`、`load_id`、`seq` 排序的状态 reducer；播放中不执行高频或默认 `status` 轮询，唤醒、恢复和事件重置仍通过显式 `status` 快照校正。事件查询挂起/失败采用有界退避（250ms 起步，最多 4s）；连续 3 次失败告警并只做一次 `status` 快照校正，随后仍以退避重试事件通道，不承诺持续断流期间持续可信。首个有效事件批次恢复时清除查询告警。与此不同，`reset:true` 后必须先取得越过重置基线的同世代快照；普通重置快照失败时按有界退避重试该快照本身，在成功前暂停取事件批次并保持状态非可信，成功后清除告警。确认 helper 世代丢失或 helper 生命周期故障时走 helper 恢复路径。`play`、`pause`、`seeked` 和 `ended` 由确认后的实际状态变化触发，用户播放意图与 helper 实际状态分开。阶段边界及验收见[原生音频事件化实施方案](../historical/features/原生音频事件化实施方案.md)。

`NativeAudioEngine._emit()` 会同时调用 `addEventListener` 回调和 `on*` 属性；同一个事件只允许一个状态 owner 写状态。metadata 的标记、timeline refresh 与 loop reconcile 由 `onloadedmetadata`（及独立 `durationchange` 监听器）负责，其余监听器只处理各自的展示逻辑。

## 8. 已删除

```text
AudioContext
AudioBufferSourceNode
decodeAudioData
SoundTouch 播放切源
SoundTouch service / HTTP 接口 / 缓存清理
soundstretch / libSoundTouch 打包依赖
```

播放只剩 Swift native。
