<p align="center">
  <img src="assets/momo-uta-logo.png" width="112" alt="momo uta">
</p>

<h1 align="center">桃歌 · momo uta</h1>

<p align="center">
  <strong>v1.6.7</strong>
  <br>

  日语歌练习神器
  <br>
  本地日语歌曲播放器
  <br>
  振假名 / 罗马音标注 · 逐句跟练
  <br>
  速度调节 / 升降 key · LRC 歌词编辑 / 对轴
  <br>
  波形图 · 人声分离
  <br>
  macOS · 本地运行 · Apple Silicon / Intel
</p>

<p align="center">
  <img src="assets/momo-uta-screenshot-key.webp" width="100%" alt="桃歌 播放界面与逐句歌词">
  <br><br>
  <img src="assets/momo-uta-screenshot-lrc.webp" width="100%" alt="桃歌 LRC 编辑与波形对轴">
</p>

## 它是什么

桃歌（momo uta）是日语歌练习神器，也是本地日语歌曲播放器。专注：

```text
振假名 / 罗马音标注
逐句跟练
速度调节 / 升降 key
LRC 文件编辑 / 对轴
波形图
人声分离
```

它把**播放、歌词、注音、翻译、时间轴编辑和波形对轴**放在同一个窗口里：

```text
听歌
  → 看振假名和罗马音
  → 改读音
  → 调速 / 升降 key
  → 改 LRC 时间轴
  → 逐句循环练习
```

歌词和歌单默认保存在本机，不上传。

歌词文档使用 nhlrc 单一行模型：

```text
lyric / blank / metadata 统一为 rows
播放视图按时间从 rows 派生
只使用 nhlrc；所有写入都是 nhlrc
```

## 功能

### 播放

```text
播放 / 暂停 / 拖动
速度调节 / 升降 key
逐句高亮
波形图
单句循环
播放模式：列表循环 / 单曲循环 / 随机播放
随机播放一轮内不重复
查看歌词与正在播放的歌曲可分离；正在查看播放歌曲时切歌会跟随
全局快捷键
关闭窗口后继续播放
```

### 速度 / 升降 key

底部播放栏提供两个按钮：

```text
[原调]  [1.0×]
```

速度范围：

```text
0.5× ～ 1.25×
```

升降 key 范围：

```text
-6 ～ +6 半音
```

播放使用 Swift 原生音频引擎：

```text
AVAudioPlayerNode
→ AVAudioUnitTimePitch
```

变速变调是实时处理：

```text
不生成额外的变速 WAV
不切换音频源
seek / 进度 / 波形仍按原曲时间
切歌自动回到 [原调] [1.0×]
```

窗口关闭后继续播放由 Swift helper 负责。

用户歌词、歌单、offset 不上传。

## 文档

```text
docs/architecture.md          分层、数据归属、模块边界
docs/reference/nhlrc.md          歌词文件格式
docs/reference/cache.md          缓存与持久化
docs/reference/fingerprint.md    音频指纹
docs/reference/lyrics-matching.md 歌词匹配
docs/reference/player-state.md   播放器状态
docs/reference/lrc-editor.md     LRC 编辑器
docs/reference/snapshot.md       歌词快照与备份
docs/reference/audio.md          音频引擎
docs/reference/vocals-jobs.md    人声与 job
docs/reference/library.md        曲库、歌单、导入
docs/reference/http-api.md       本机 HTTP API
docs/reference/development.md    开发与测试
docs/reference/packaging.md      打包
CHANGELOG.md                    版本记录
THIRD_PARTY_NOTICES.md          第三方许可证
docs/reference/lyrics-data-model.md     单一行模型
docs/historical/audits/代码架构审计-2026-11-29.md  代码/架构审计
docs/TODO.md                    长期优化方向
```
