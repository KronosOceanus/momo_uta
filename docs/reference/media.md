# 媒体解码

> 当前发行默认：原生 `momo-media`。
> 播放引擎见 [音频引擎](audio.md)，人声任务见 [人声分离任务](vocals-jobs.md)，打包见 [打包](packaging.md)。

## 0. 一句话

```text
波形图、Demucs 输入和 vocals 输出都走原生 AVFoundation helper
严格使用原生 helper；不支持 FFmpeg 回退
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

## 2. 后端选择（仅 native）

```text
MOMO_MEDIA_BACKEND=native  唯一支持值，也是默认值
```

`MOMO_MEDIA_BACKEND=auto` 和 `MOMO_MEDIA_BACKEND=ffmpeg` 均为配置错误，HTTP / 服务入口会在创建波形或人声 job 前明确失败，不启动 Demucs，也不写半成品缓存；core 保留防御性检查。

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

## 4. 不提供 FFmpeg 后端

当前产品不读取 `MOMO_FFMPEG`，也不通过 `PATH`、相对路径或显式配置启用 FFmpeg。原生 helper 不支持的格式会返回 `unsupported_format`，用户需要转换为原生支持的格式后重试。

## 5. 人声分离与 Demucs

```text
thin  外部 demucs
full  内置 demucs + torch
```

两种包都不随包 FFmpeg。
原生路径会先把输入转成标准 WAV，再交给 Demucs；Demucs 输入、人声输出和伴奏输出均由 `momo-media` 完成。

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
available=true              Demucs 可定位（find_spec 能找到 demucs 模块，或已配置外部 demucs）
available=false, reason=no_demucs  当前环境没有 Demucs
```

`available` 由后端 `VOC.installed()` 做轻量能力探测，不实际 import demucs/torch；它表示“可定位”，实际执行仍可能因损坏安装或依赖缺失失败。模型 `state` 只表示预取状态。`thin` 配置外部 demucs 时，模型 `state` 可能为 `unavailable`，但 `available` 仍为 `true`。前端能力映射另有 `unknown`：探测请求失败时保留上次有效值，无历史结果时 unknown；unknown 不禁用伴奏按钮，由缓存及真实任务决定结果。只有明确 unavailable 或歌曲 cache=pure 禁止开启；已在播伴奏仍允许关闭。

首次人声分离如果遇到仍在进行的预取，会等待同一个下载任务，不会重复下载；等待最多使用 `vocals.run_timeout_s` 预算，超时后本次任务失败且可重试。预取失败不会阻止窗口启动；后续 Demucs 推理成功后，模型状态会更新为 `ready`。

## 6. 磁盘与取消

```text
波形 PCM 按块读取，不把整首歌放进内存
Demucs 输入 WAV 转码前做空间预检
临时文件位于任务临时目录
取消 / 超时 / 失败清理半成品
WAV 输出使用临时名，成功后发布
```

backend 配置错误会在创建临时任务目录前失败，避免产生半成品 cache。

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
