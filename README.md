<p align="center">
  <img src="assets/momo-uta-logo.png" width="112" alt="momo uta">
</p>

<h1 align="center">桃歌 · momo uta</h1>

<p align="center">
  <strong>v1.6.22</strong>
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
  macOS 12+ · Apple Silicon / Intel · Windows 10/11 x64 · 完全本地运行
</p>

<p align="center">
  <img src="assets/momo-uta-demo-shot-03-playing-040.png" width="100%" alt="桃歌 播放界面与逐句歌词">
  <br><br>
  <img src="assets/momo-uta-demo-shot-05-lrc-edit.png" width="100%" alt="桃歌 LRC 编辑与波形对轴">
</p>

## 它是什么

桃歌（momo uta）是日语歌练习工具，也是本地日语歌曲播放器。
听歌、看注音、改读音、调速度、对 LRC 时间轴，都在同一个窗口里完成。

## 功能

### 播放

- 本地音频播放：播放、暂停、拖动、上一首、下一首
- 速度调节：0.5× ～ 1.25×
- 升降 key：-6 ～ +6 半音
- 原调 / 变速实时处理，切歌自动恢复原调
- 单句循环，适合反复练一句
- 列表循环 / 单曲循环 / 随机播放
- 关闭窗口后继续播放
- 播放和查看分离：播放 A 时查看 B，不打断 A
- 切换查看歌曲时从顶部开始，返回播放歌曲时跟随当前行
- 逐句高亮、波形图、快捷键

### 歌词与注音

- 振假名、罗马音、键盘键位、翻译
- 逐句读音编辑
- 制作信息 / credits 显示

### 歌词匹配与保存

- 自动匹配网易云音乐
- 手动重新匹配：默认网易云音乐，候选按来源分组；QQ 适配器保留为备用
- 歌词缓存，可保存为 nhlrc
- 歌词快照和保存冲突保护
- 从「关于」菜单检查更新并打开下载页

### LRC 编辑

- 时间戳、原文、翻译表格编辑
- 时间顺序校验，拒绝倒序
- 绑定当前播放时间
- 拆行、合并行、多选删除
- 撤销 / 重做
- 自动保存和冲突处理
- 导入 / 导出 LRC
- 恢复最近快照
- 禁用歌词
- 波形显示、逐句定位、波形对轴
- 编辑模式内单句循环试听

### 曲库与歌单

- 新建、重命名、删除歌单
- 导入音乐
- 导入音乐 + 本地 LRC
- 多选歌曲并移动到其他歌单
- 从歌单移除
- 曲库扫描、缺失文件重建
- 基于音频指纹识别歌曲

### 人声分离与媒体格式

- 进入 LRC 编辑模式时按需启动人声分离；任务串行执行，结果缓存
- `thin` 与 `full` 都使用 macOS 原生媒体解码，不捆绑 FFmpeg；`full` 额外包含 Demucs / PyTorch
- 人声分离需要 Demucs：`full` 提供应用内组件；`thin` 需用户自行安装并配置 Demucs
- 对原生解码明确判定为 `unsupported_format` 的文件，可选配置外部 FFmpeg；不会自动搜索、下载或安装 FFmpeg
- 其他解码错误（如损坏文件、无音轨、超时或权限错误）不会触发 FFmpeg 回退

## 媒体工具（可选）

默认媒体后端为原生 `momo-media`。通常播放、波形和人声分离输入转换不需要安装 FFmpeg。

如需处理原生解码明确不支持的格式，可先自行安装 FFmpeg，并将 `MOMO_FFMPEG` 设置为 bundle 外 FFmpeg 可执行文件的**绝对路径**（例如 `/opt/homebrew/bin/ffmpeg`）。只有显式选择 `MOMO_MEDIA_BACKEND=auto` 时，程序才会在原生返回 `unsupported_format` 后尝试该可执行文件；绝对路径无效、指向 app/bundle 内部或其他错误均不会回退。桃歌不分发、托管、下载或静默安装 FFmpeg。

本地回滚 / 对照测试可显式设置 `MOMO_MEDIA_BACKEND=ffmpeg`，此模式使用本机可找到的 FFmpeg。它不是默认，也不代表随包提供 FFmpeg。`MOMO_MEDIA_BACKEND=native` 可强制严格原生解码。

## 本地开发

开发版默认使用原生媒体后端。首次运行或修改 `momo-media` 后，先构建 helper 再启动应用：

```bash
./native/momo-media/build.sh
make app
```

`make app` 不会自动构建原生 helper；若已有其他位置的 helper，也可用 `MOMO_MEDIA=/absolute/path/to/momo-media make app` 显式指定。未构建或未指定 helper 时，严格原生默认会报告媒体组件缺失，不会自动转用 FFmpeg。

## 安装包

安装包的最低系统版本配置为 macOS 12；macOS 12 与 Intel 真机未验证，不作兼容声明。A7 本机候选已验证 Apple Silicon（arm64）与 Rosetta x86_64 的 `thin` / `full`；两种包型均不捆绑 FFmpeg，`thin` 不带 Demucs / PyTorch，`full` 带 Demucs / PyTorch。内置 Demucs 的烟测使用本机缓存模型；首次联网下载、Developer ID、公证及外部分发仍未验收。详见 [v1.6.19 发布审计](docs/audits/从1.6.12开始的更新审计-2026-12-11.md)。

Windows 版本单独维护在 [momo_uta_windows](https://github.com/KronosOceanus/momo_uta_windows)，提供 Windows 10/11 x64 的完整版和轻量版。

## 数据与隐私

歌词、歌单、读音、翻译、offset 和人声分离结果都保存在本机，不上传。

## 文档

```text
docs/architecture.md             分层、数据归属、模块边界
docs/reference/nhlrc.md          歌词文件格式
docs/reference/cache.md          缓存与持久化
docs/reference/lyrics-matching.md 歌词匹配
docs/reference/lrc-editor.md     LRC 编辑器
docs/reference/audio.md          音频引擎
docs/reference/media.md          原生媒体、格式与 FFmpeg 边界
docs/reference/vocals-jobs.md    人声与 job
docs/reference/library.md        曲库、歌单、导入
docs/reference/packaging.md      打包与自动发布
CHANGELOG.md                    版本记录
THIRD_PARTY_NOTICES.md          第三方许可证
docs/TODO.md                    长期优化方向
```
