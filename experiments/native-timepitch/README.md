# SoundTouch vs AVAudioUnitTimePitch

独立 A/B 听感实验，不接入 momo uta 播放器。

比较：

```text
原曲片段
SoundTouch 离线生成 WAV
AVAudioUnitTimePitch 离线渲染 WAV
```

## 依赖

```bash
brew install ffmpeg sound-touch
```

Swift 工具链用于编译离线渲染器。

## 构建

```bash
./experiments/native-timepitch/build.sh
```

## 运行

```bash
.venv/bin/python experiments/native-timepitch/run.py \
  --input "$HOME/Music/网易云音乐/YOASOBI - 群青.mp3" \
  --start 30 \
  --seconds 20 \
  --speed 0.8 \
  --key 0
```

生成：

```text
experiments/native-timepitch/out/original.wav
experiments/native-timepitch/out/soundtouch-0.80-+0.wav
experiments/native-timepitch/out/native-timepitch-0.80-+0.wav
experiments/native-timepitch/report.html
```

打开：

```text
experiments/native-timepitch/report.html
```

## 注意

```text
这是离线渲染，不是实时播放
TimePitch 末尾会保留约 0.5s 渲染尾巴
不要提交 out/ 下的音频
```
