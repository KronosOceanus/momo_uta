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
/audio/<uid>?st=...&key=...
```

不把任意本地路径暴露给前端。

## 3. 时间

```text
player.lastRenderTime
→ playerTime(forNodeTime:)
→ sampleTime / sampleRate
```

单句循环使用 `scheduleBuffer(.loops)`，  
当前时间在循环区间内取模。

前端 `NativeAudioEngine` 在两次 status 之间做本地插值，  
并限制跨睡眠/长暂停的外推。

## 4. 状态归属

```text
Swift helper   实际播放、解码、循环、TimePitch
Python bridge  helper 生命周期、路径解析、错误分类
JS facade      UI 时间插值、freeze/resync、命令队列
Playback 层    进度/波形/seek 的唯一时间来源（迁移中）
```

## 5. 失败处理

```text
helper_missing        明确报错，不播放
helper_dead/timeout   前端只恢复一次
native_error          文件/引擎错误，直接提示
```

不回退 WebAudio。

## 6. 后台与唤醒

helper 播放时持有：

```text
ProcessInfo activity
```

窗口隐藏时 JS 冻结时间插值，  
重新可见/聚焦时立即 status 校正。

## 7. 已删除

```text
AudioContext
AudioBufferSourceNode
decodeAudioData
SoundTouch 播放切源
SoundTouch service / HTTP 接口 / 缓存清理
soundstretch / libSoundTouch 打包依赖
```

播放只剩 Swift native。
