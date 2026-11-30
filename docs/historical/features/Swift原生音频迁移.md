# Swift 原生音频迁移

> 状态：已完成。  
> 分支：`feature/native-audio`。  
> 当前播放路径：Swift helper only；WebAudio 和 SoundTouch 播放/后端已删除。

## 1. 最终链路

```text
pywebview / WKWebView
→ static/05-audio.js
→ NativeAudioEngine（04-native-audio.js）
→ POST /api/native_audio
→ service/native_audio.py
→ Contents/Helpers/momo-audio
→ AVAudioEngine
→ AVAudioPlayerNode
→ AVAudioUnitTimePitch
→ mainMixerNode
→ 系统输出
```

音频解码和输出不再经过 WKWebView。  
Python 只负责曲库路径、helper 生命周期和 HTTP/IPC。

## 2. 为什么迁出 WebAudio

后台播放时 WKWebView 需要：

```text
com.apple.runningboard.assertions.webkit
```

ad-hoc 签名无法携带这个 restricted entitlement，  
后台时 WebContent 可能挂起：

```text
AudioContext 仍显示 running
实际没有音频输出
resume() 也恢复不了
```

因此继续补 entitlement 不是可用路线，  
音频输出必须搬出 WebKit。

## 3. helper 能力

```text
load
play
pause
seek
status
volume
transform(rate,key)
loop(start,end,from)
clear_loop
quit
```

实现：

```text
AVAudioEngine
AVAudioPlayerNode
AVAudioFile
AVAudioUnitTimePitch
mainMixerNode
```

约束：

```text
min macOS 12
stdout 只输出 JSON Lines
stderr 只输出诊断
Python 负责超时、重启、退出清理
```

### 3.1 时间

普通播放：

```text
player.lastRenderTime
→ playerTime(forNodeTime:)
→ sampleTime / sampleRate
→ segmentStart + rendered
```

停止时使用 `pausedPosition`。

### 3.2 变速变调

```text
rate  = 0.5..1.25
pitch = -6..+6 半音
```

只使用 `AVAudioUnitTimePitch`，  
不再生成 SoundTouch WAV。

### 3.3 单句循环

```text
loop(start,end,from)
```

- `from` 在循环区间内：  
  先从 `from` 播到 `end`，再从 `start` 循环。
- `from` 等于/超过 `end`：  
  直接进入 `start..end` 循环。
- seek 后由 Playback 层重新传 `from=target`。

这样开启循环不会立刻跳回句首。

## 4. Python bridge

```text
src/momo_player/service/native_audio.py
```

行为：

```text
启动 helper
JSON Lines 请求/响应
校验响应 id
2 秒超时
超时/崩溃时停止 helper
只接受 /audio/<uid>
```

错误类别：

```text
helper_missing
helper_dead
helper_timeout
helper_bad_response
native_error
```

任意本地路径不会暴露给前端。

## 5. 前端

### 5.1 05-audio.js

```text
只创建 NativeAudioEngine
挂 visibilitychange / focus / pageshow
隐藏时 freeze，恢复时 resync
```

### 5.2 04-native-audio.js

负责：

```text
src / preload
play / pause / seek
volume / muted
transform
loop / clearLoop
resync / recover
```

错误恢复：

```text
load
→ 重新应用 rate/key
→ seek 回原位置
→ 重新应用 loop
→ 恢复播放
```

### 5.3 07-playback.js

唯一播放时间/seek 入口：

```text
snapshot
currentSongTime / duration
seekSong
play / pause / toggle
setVolume / setMuted
setLoop / clearLoop
setTransform
resync / kick / stop
```

规则：

```text
songTime = 当前源位置
lyricTime = songTime + OFFSET
```

seek：

```text
记录期望播放状态
暂停
preload
clamp 到 duration
seek
恢复 loop
恢复播放
```

并发 seek 只有最后一次生效。  
旧 seek 静默取消，当前 seek 失败才提示。

### 5.4 30-playback.js

负责：

```text
播放条
音量/静音
循环按钮
歌词行定位
播放模式
```

时间读取统一走 `NH.playback`。

## 6. 移除的旧实现

```text
WebAudio AudioEngine
AudioContext / AudioBufferSourceNode
decodeAudioData
SoundTouch service
/api/soundtouch
/audio?st=
SoundTouch 缓存清理
soundstretch / libSoundTouch 打包
SoundTouch 许可证
```

`experiments/native-timepitch` 仍保留历史 A/B 脚本，  
但不进入 app。

## 7. 打包

```text
packaging/build.sh
→ native/momo-audio/build.sh
→ cp dist/native/momo-audio Contents/Helpers/momo-audio
→ codesign helper + app
```

- ad-hoc 不能带 WebKit restricted entitlement。
- Developer ID 才能使用相关 entitlement。
- helper target 为 `*-apple-macos12.0`。

## 8. 测试

```text
446 Python
118 前端
```

覆盖：

```text
helper 生命周期 / 超时 / id 校验
native facade 错误与恢复
并发 seek
seek 超时/失败
reload/recover 保留 rate/key/loop
loop lead-in 参数
loop seek 平移
seek 监听清理
UI smoke
```

## 9. 已知问题

```text
合盖唤醒后进度可能跳变
最新安装包未重建
Swift deprecated API 警告保留（macOS 12 兼容）
```

## 10. 相关文档

```text
docs/reference/audio.md
docs/architecture.md
docs/historical/audits/Swift播放收口审计-2026-11-29.md
docs/historical/features/播放时间收口.md
```
