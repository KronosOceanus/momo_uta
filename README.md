<p align="center">
  <img src="assets/momo-uta-logo.png" width="112" alt="momo uta">
</p>

<h1 align="center">桃歌 · momo uta</h1>

<p align="center">
  <strong>v1.7.5</strong>
  <br>

  日语歌练习神器
  <br>
  本地日语歌曲播放器
  <br>
  振假名 / 罗马音标注 · 逐句跟练
  <br>
  速度调节 / 升降 key · LRC 歌词编辑 / 对轴
  <br>
  波形图 · 人声分离 · 只播伴奏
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
- 逐句高亮、波形图、快捷键、只播伴奏（K）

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

- 进入 LRC 编辑模式或点击伴奏按钮时按需启动人声分离；任务串行执行，人声与伴奏结果缓存，上限 8GB
- 只播伴奏：按钮或 `K` 切换原曲/伴奏，切歌自动回到原曲，切源时保持当前速度和升降 key
- macOS 仅发布完整版，使用原生媒体解码并内置 Demucs / PyTorch；不提供 FFmpeg 后端
- Windows 由独立项目维护，包型与发布节奏另行确定
- 媒体后端彻底 native-only；`MOMO_MEDIA_BACKEND` 只接受 `native`
- 原生不支持的格式返回 `unsupported_format`，不会启动 FFmpeg 回退

## 媒体工具

媒体后端固定为原生 `momo-media`。`MOMO_MEDIA_BACKEND=native` 可显式确认配置；`auto`、`ffmpeg` 和 `MOMO_FFMPEG` 均不受支持，配置错误会在工作流开始前返回。

## 本地开发

开发版默认使用原生媒体后端。首次运行或修改 `momo-media` 后，先构建 helper 再启动应用：

```bash
./native/momo-media/build.sh
make app
```

`make app` 不会自动构建原生 helper；若已有其他位置的 helper，也可用 `MOMO_MEDIA=/absolute/path/to/momo-media make app` 显式指定。未构建或未指定 helper 时会报告媒体组件缺失，不会自动转用其他解码器。

## 安装包

macOS 安装包最低系统版本配置为 macOS 12；macOS 12 与 Intel 真机兼容性仍须以 full 包实测为准。当前 macOS 发行矩阵只提供 Apple Silicon（arm64）与 Intel（x86_64）完整版。既往版本曾同时提供 thin/full；旧版验证情况见 [v1.6.19 发布审计](docs/historical/audits/从1.6.12开始的更新审计-2026-12-11.md)、[v1.6.30 发布记录](docs/release/桃歌1.6.30发布记录-2026-12-23.md) 与 [第四轮审计](docs/historical/audits/只播伴奏第四轮审计-2026-12-23.md)。**v1.7.5 已发布**（2026-12-29，**合规整改版**：公开历史清理 Uta-Net 数据、`mutagen`→`tinytag`、JMdict/Aozora/NDL 与第三方许可通知；完整 CI 自动发布成功），资产哈希、来源与验证边界见[桃歌 v1.7.5 发布记录](docs/release/桃歌1.7.5发布记录-2026-12-29.md)；v1.7.4、v1.7.3、v1.7.2、v1.7.1、v1.7.0 与 v1.6.30 资产作为历史版本保留（旧版本为整改前二进制）。macOS 12、Intel 真机、Gatekeeper、Developer ID、公证及外部分发仍未验收；v1.7.2 起不再构建 ZIP。

Windows 版本单独维护在 [momo_uta_windows](https://github.com/KronosOceanus/momo_uta_windows)，其完整版和轻量版不属于本仓库 macOS 发行矩阵。

## 数据与隐私

歌词、歌单、读音、翻译、offset 和人声分离结果都保存在本机，不上传。

本地歌词评测数据（`eval/gold/lyrics*.jsonl`）与 Uta-Net 抓取工具（`tools/fetch/fetch_jpop.py`）不随仓库/发行物分发，仅保留在本机开发环境。

## 许可与第三方

原创代码与文档使用 MIT License；随包第三方组件、数据来源与许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。其中 `data/tables/jmdict_*.json` 为 EDRDG JMdict 的 CC BY-SA 4.0 衍生表（见 [data/tables/NOTICE.md](data/tables/NOTICE.md)）；评测/语料来源见 [eval/gold/NOTICE.md](eval/gold/NOTICE.md) 与 [data/corpus/NOTICE.md](data/corpus/NOTICE.md)。

## 文档

```text
docs/契约.md                     项目总契约（运行时、播放、前端、打包与测试边界）
docs/architecture.md             分层、数据归属、模块边界
docs/reference/player-state.md   查看/播放/loop/Views 状态与切源语义
docs/reference/nhlrc.md          歌词文件格式
docs/reference/cache.md          缓存与持久化
docs/reference/lyrics-matching.md 歌词匹配
docs/reference/lrc-editor.md     LRC 编辑器
docs/reference/audio.md          音频引擎
docs/reference/http-api.md       本机 HTTP API
docs/reference/media.md          native-only 原生媒体、格式与错误边界
docs/reference/vocals-jobs.md    人声与 job
docs/reference/library.md        曲库、歌单、导入
docs/reference/packaging.md      打包与自动发布
docs/reference/development.md    开发、测试与检查器
docs/文档索引.md                 文档入口与发布/审计记录
docs/release/桃歌1.7.5发布记录-2026-12-29.md  v1.7.5 合规整改版发布资产、CI 与许可说明
docs/release/桃歌1.7.4发布记录-2026-12-25.md  v1.7.4 发布资产、CI 与验证边界
docs/release/桃歌1.7.3发布记录-2026-12-25.md  v1.7.3 发布资产、CI 与验证边界
docs/release/桃歌1.7.2发布记录-2026-12-25.md  v1.7.2 发布资产、CI 与验证边界
docs/release/桃歌1.7.1发布记录-2026-12-24.md  v1.7.1 发布资产、CI 与验证边界
docs/release/桃歌1.7.0发布记录-2026-12-24.md  v1.7.0 发布资产与验证边界
docs/historical/features/         开发/实施方案（以后写这里）
docs/historical/audits/           审计记录（以后写这里）
docs/historical/audits/只播伴奏第七轮审计-2026-12-24.md 最新一轮收口审计
CHANGELOG.md                    版本记录
THIRD_PARTY_NOTICES.md          第三方许可证
docs/TODO.md                    长期优化方向
```
