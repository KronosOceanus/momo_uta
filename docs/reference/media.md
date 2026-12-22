# 媒体解码

> 当前发行默认：原生 `momo-media`。
> 播放引擎见 [音频引擎](audio.md)，人声任务见 [人声分离任务](vocals-jobs.md)，打包见 [打包](packaging.md)。

## 0. 一句话

```text
波形图、Demucs 输入和 vocals 输出都走原生 AVFoundation helper
默认不需要 FFmpeg
外部 FFmpeg 只在用户显式配置后作为格式兜底
```

## 1. 默认链路

```text
波形图
  waveform.py
  → media.start_pcm()
  → Contents/Helpers/momo-media pcm
  → PCM s16le 单声道

Demucs 输入
  vocals.py
  → media.to_wav()
  → momo-media wav
  → 44.1 kHz / 2ch 标准 WAV

vocals 输出
  vocals.py
  → media.to_mono_16k()
  → momo-media wav
  → 16 kHz / 单声道 WAV
```

`momo-media` 是一次性 CLI：

```text
momo-media pcm --input <path> --rate <int> --channels 1 --format s16le
momo-media wav --input <path> --output <path> --rate <int> --channels <int> --bits 16
momo-media probe --input <path>
```

约定：

```text
成功 exit 0
失败 exit 非 0，stderr 一行 JSON
pcm 模式 stdout 只输出 PCM
wav 输出先写临时文件，成功后原子发布
```

## 2. 后端选择

```text
MOMO_MEDIA_BACKEND=native  严格原生，默认
MOMO_MEDIA_BACKEND=auto    原生 unsupported_format 时允许外部 FFmpeg
MOMO_MEDIA_BACKEND=ffmpeg  本地回滚 / 对照 / 测试
```

`auto` 的边界：

```text
只在原生明确返回 unsupported_format 时尝试
只使用显式 MOMO_FFMPEG 指向的 bundle 外绝对路径
只回退一次
```

以下错误不触发外部回退：

```text
decode_failed
no_audio_track
permission_denied
disk_full
audio_changed
timeout
cancelled
media_missing
```

`ffmpeg` 模式保留给本地对照，不是发行默认。

## 3. 格式范围

原生实际支持取决于 macOS 版本和 AVFoundation：

```text
wav
aiff
caf
mp3
m4a / aac
alac
flac（视 macOS 版本）
mp4 / mov 中的音频轨
```

不保证原生支持：

```text
ogg / vorbis
opus
wma
ape
dsd
部分 mkv / avi 音轨
异常封装或损坏文件
DRM 内容
```

`probe` 只用于诊断和预检，不能仅凭扩展名承诺支持。
真正能否解码以原生转换结果为准。

## 4. 外部 FFmpeg

只接受：

```text
MOMO_FFMPEG=/absolute/path/to/ffmpeg
```

不接受：

```text
普通 PATH 自动搜索
相对路径
app / PyInstaller bundle 内部路径
指向 bundle 内部的符号链接
```

外部 FFmpeg 由用户自行安装、配置和承担许可证义务。
桃歌不分发、托管、下载或静默安装 FFmpeg。

## 5. 人声分离与 Demucs

```text
thin  外部 demucs
full  内置 demucs + torch
```

两种包都不随包 FFmpeg。
原生路径会先把输入转成标准 WAV，再交给 Demucs；`full` 的 Demucs 在标准 WAV 上不需要 ffmpeg/ffprobe。

人声任务的生命周期、取消、缓存和清理见 [人声分离任务](vocals-jobs.md)。

### 5.1 启动预取

`full` 启动后会在后台检查模型缓存；缺少模型时只下载模型文件，不导入 torch、不加载 Demucs 推理模型，也不阻塞窗口启动。

状态：

```text
checking     检查缓存
downloading  下载模型文件
ready        已就绪
failed       下载失败
unavailable  thin / 不支持预取
```

前端通过 `/api/vocals/model` 轮询状态，只在 `checking` / `downloading` / `failed` 时显示提示；状态接口连续不可用达到有限重试次数后停止轮询并隐藏提示。`thin` 不做预取。

`/api/vocals/model` 同时返回 Demucs 能力字段：

```text
available=true              Demucs 可用（可导入或已配置外部 demucs）
available=false, reason=no_demucs  当前环境没有 Demucs
```

`available` 由后端 `VOC.installed()` 判定；模型 `state` 只表示预取状态。`thin` 配置外部 demucs 时，模型 `state` 可能为 `unavailable`，但 `available` 仍为 `true`。前端能力映射另有 `unknown`：探测请求失败时保留上次有效值，无历史结果时 unknown；unknown 不禁用伴奏按钮，由缓存及真实任务决定结果。只有明确 unavailable 或歌曲 cache=pure 禁止开启；已在播伴奏仍允许关闭。

首次人声分离如果遇到仍在进行的预取，会等待同一个下载任务，不会重复下载；等待最多使用 `vocals.run_timeout_s` 预算，超时后本次任务失败且可重试。预取失败不会阻止窗口启动；后续 Demucs 推理成功后，模型状态会更新为 `ready`。

## 6. 磁盘与取消

```text
波形 PCM 按块读取，不把整首歌放进内存
Demucs 输入 WAV 转码前做空间预检
临时文件位于任务临时目录
取消 / 超时 / 失败清理半成品
WAV 输出使用临时名，成功后发布
```

在 `auto` 模式且原生 `probe` 不支持该容器时，会跳过原生时长预检，改由外部 FFmpeg 的实际转换结果验证输入。

## 7. 相关实现与证据

```text
方案 A：实现、AVFoundation 管线、A0–A7 记录
方案 B：格式、错误、长音频和异常输入验收
发布审计：v1.6.12 起的发布记录
```

- [原生媒体解码方案 A](../implementation/原生媒体解码方案A-2026-12-09.md)
- [原生媒体解码方案 B](../implementation/原生媒体解码方案B-2026-12-09.md)
- [v1.6.12 起的更新审计](../audits/从1.6.12开始的更新审计-2026-12-11.md)

## 8. 测试

默认：

```bash
make test
```

真实 Demucs、无 FFmpeg、标准 WAV：

```bash
MOMO_TEST_REAL_DEMUCS=1 .venv/bin/python -m unittest \
  tests.test_media_native.TestNativeMediaIntegration.test_real_demucs_standard_wav_succeeds_without_ffmpeg
```
