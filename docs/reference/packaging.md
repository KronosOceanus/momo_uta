# 打包

> 已配置 PyInstaller onedir；当前 macOS 只构建 arm64 / x86_64 的 full `.app`。

> Intel / x86_64 适配方案见 [Intel Mac x86_64 适配方案](<../historical/features/Intel Mac x86_64适配方案-2026-12-02.md>)。

## 0. 当前状态

```text
开发入口：
  make app
  .venv/bin/python -m momo_uta_app
```

```text
发布产物示例：
  arm64 / x86_64 的 full .app
  GitHub Release 只发布 DMG
  本地构建默认只输出 .app，不生成 DMG / VERSIONS.txt
  需要 DMG 时显式设置 MOMO_PACKAGE_FORMAT=dmg；不再构建 ZIP
```

```text
已配置 PyInstaller onedir，唯一 macOS 发行版为 full：内置 demucs + torch，媒体统一 native-only。
```

```bash
# 本地构建（默认只输出 .app）
./packaging/build.sh full

# GitHub 发布（只生成 DMG）
MOMO_PACKAGE_FORMAT=dmg ./packaging/build.sh full

# 显式指定架构（x86_64 需要 x86_64 Python 环境）
MOMO_TARGET_ARCH=arm64 ./packaging/build.sh full

# 清理旧版本 app / 归档；保留当前版本、dist/native 和 dist/build
make clean-dist
MOMO_TARGET_ARCH=x86_64 \
MOMO_PYTHON=.venv-x86/bin/python \
MOMO_PYINSTALLER=.venv-x86/bin/pyinstaller \
./packaging/build.sh full
```

```text
产物（默认本地格式，按当前构建机架构）：
  dist/<arch>/full/桃歌.app

MOMO_PACKAGE_FORMAT=dmg 时生成：
  dist/<arch>/桃歌-<version>-full-<arch>.dmg
  VERSIONS.txt
```

ZIP 已停止构建：不再生成、不再上传、`check-release` 不再接受 `zip` 格式。旧版本 ZIP 只作为历史发行物保留在外部 Release；本地 `clean-dist` 会删除 `dist` 下所有 ZIP，避免残留文件被误认为可发布产物。

`MOMO_TARGET_ARCH` 默认取 `uname -m`，`amd64` 会归一为 `x86_64`。
Apple Silicon 与 Intel 的产物互不覆盖。

本地默认校验 `.app`；检查 GitHub DMG 时显式设置格式：

```bash
MOMO_PACKAGE_FORMAT=app make check-release   # 本地默认
MOMO_PACKAGE_FORMAT=dmg make check-release   # GitHub DMG
```

发布校验默认矩阵：

```text
arm64: full
x86_64: full
```

```bash
make check-release

# 开发时只检查 arm64
MOMO_RELEASE_MATRIX=arm64:full make check-release
```

当前本地 `dist/` 为本地构建的 **v1.7.5** 两架构 full 产物（重写后 main 重建；`VERSIONS.txt` 记录构建时 HEAD `eeccbb9`；app + DMG，无 ZIP）。检查本地用 `MOMO_RELEASE_MATRIX='arm64:full;x86_64:full' MOMO_PACKAGE_FORMAT=dmg make check-release`；重新构建前先按当前版本运行 `make clean-dist`。v1.7.5 Release 两架构为 CI 构建，与本地哈希不同；本地 1.7.5 仅作验证/本地使用，Release 以 CI 产物为准。

x86_64 构建必须使用 x86_64 Python、PyInstaller 和 Swift helper；
只改 `target_arch` 不会把 arm64 扩展模块变成 x86_64。

Intel full 使用 Python 3.11 + numpy 1.26.4 + torch 2.0.0 + torchaudio 2.0.1 + demucs 4.0.1；
arm64 full 使用 Python 3.13 + numpy 2.5.5 + torch 2.15.0 + demucs 4.1.0（demucs 4.1.0 在 macOS arm64 不声明 numpy，需显式安装，否则冻结包 `--momo-demucs` 导入失败）；
x86_64 full 与 arm64 full 均使用随包 native `momo-media`，不读取 `MOMO_FFMPEG`。

Apple Silicon 上交叉构建 x86_64 时，构建脚本自动把 `packaging/rosetta-bin`
加入 PATH，让 PyInstaller 通过 arm64 lipo 处理 x86_64 二进制。

Apple Silicon + Rosetta 可以运行 x86 Python，但 Swift helper 还需要 x86 Swift 运行库和 SDK。
只有 arm64 Command Line Tools 时，x86 helper 可能在链接阶段失败；此时使用真实 Intel Mac 或带 x86 SDK 的完整 Xcode。

full 包随包：

```text
Contents/Helpers/momo-audio
Contents/Helpers/momo-media
```

打包后会剔除 torchaudio 的 FFmpeg 动态扩展（`libtorchaudio_ffmpeg.so` / `_torchaudio_ffmpeg.so`），保留纯 Python 的 `torchaudio/utils/ffmpeg_utils.py` 兼容模块（torchaudio 2.0 导入链需要它，但缺少 FFmpeg 动态库时不会启用 FFmpeg 功能）；`check-release` 拒绝 ffmpeg/ffprobe/ffplay、libav*/libsw* 以及 torchaudio_ffmpeg 动态库。该清理从 v1.7.0 构建开始生效；v1.6.30 已发布 x86_64 full 为修复前构建，未重建、未直接核验；
`check-release` 同时校验 arm64 full 内含 `demucs-*.dist-info`，避免冻结包启动预取因缺少分发元数据而静默失效。
第三方说明见 `THIRD_PARTY_NOTICES.md`。

原生音频 helper：

```text
Contents/Helpers/momo-audio
```

由 `native/momo-audio/build.sh` 编译，
`packaging/build.sh` 放入 app 并单独签名。

```text
当前为 ad-hoc 签名，未公证。
正式分发需要 Developer ID + notarization。
```

```text
不支持 wheel / pip 安装入口。
交付形态只有 macOS .app；wheel 不包含 config、static、tables、corpus。
pyproject 不注册 console script，避免安装出一个不可用的 momo-uta 命令。
```

### 当前版本

| 版本 | 文件 | 内容 |
|---|---|---|
| full | `桃歌.app`（`<arch>/full`） | 播放器 + 歌词 + LRC + 翻译 + Demucs + PyTorch；native-only |

旧版本曾发布 thin 包；当前构建和发布矩阵不再生成 thin。

```text
arm64 与 x86_64 full 共享同一份用户数据：
  ~/Library/Application Support/momo uta/data
```

```text
full 里的 demucs 通过 app 的 --momo-demucs 子命令运行；
入口先调用 multiprocessing.freeze_support()，避免子进程重开窗口。
```

## 0.1 显示名与内部名

对外名称：

```text
App：桃歌.app
CFBundleName / CFBundleDisplayName：桃歌
```

保持不变的内部名：

```text
可执行文件：momo-uta-full
Bundle ID：local.momo.uta.full
数据目录：~/Library/Application Support/momo uta
helper：momo-audio
```

原因：

```text
数据目录迁移成本高
Bundle ID 影响系统身份
可执行文件和脚本路径不需要给用户看
```

arm64 与 x86_64 full 使用同一 App 显示名，分别放在 `dist/<arch>/full/`。

`make clean-dist` 按 `pyproject.toml` 的当前版本清理：

```text
保留  dist/<arch>/full/桃歌.app（当前版本）
保留  dist/<arch>/桃歌-<version>-full-<arch>.dmg（当前版本）
删除  dist 下所有 .zip（含当前版本历史 ZIP）
删除  thin app 与旧版本 .app / DMG
保留  dist/native/
保留  dist/build/（构建中间目录）
删除  dist/test、dist/tools
```

当前不再生成 ZIP；`clean-dist` 无条件删除 `dist` 下所有 `.zip`（不再按版本保留）。旧的 `scripts/fix_zip_unicode.py` 已随 ZIP 打包路径一并移除。

## 0.2 自动发版

`.github/workflows/release.yml` 在推送 `v*` tag 时自动构建：

> **v1.7.5 已发布**（2026-12-29 20:59 北京时间；**合规整改版**：公开历史清理 Uta-Net 数据、`mutagen`→`tinytag`、JMdict/Aozora/NDL 与第三方许可通知；完整 CI 自动发布成功）；`v1.7.4` 及更早资产作为历史版本保留，不删除；2026-12-29 历史重写后旧 commit/tag 对象 hash 失效，见[发布记录索引](../release/README.md)。资产哈希、CI 过程与验证边界见[桃歌 v1.7.5 发布记录](../release/桃歌1.7.5发布记录-2026-12-29.md)。

```text
arm64 full 与 x86_64 full（两个并行 job）
```

矩阵：

```text
arm64  → macos-15（Apple Silicon）
x86_64 → macos-15-intel（Intel）
```

```text
arm64:  Python 3.13 + numpy 2.5.5 + torch 2.15.0 + demucs 4.1.0
x86_64: Python 3.11 + numpy 1.26.4 + torch 2.0.0 + torchaudio 2.0.1 + demucs 4.0.1
```

每个 job 只生成 DMG，最后 release job 统一上传 DMG 和 checksums。
GitHub 会去掉资产名中的中文，因此 release 资产名使用 `momo_uta-...`；
App、窗口和文件名内部仍是「桃歌」。

构建 job 在打包后还会执行：

```text
冻结包导入门禁：dist/<arch>/full/桃歌.app/Contents/MacOS/momo-uta-full --momo-demucs --help
构建产物校验：MOMO_RELEASE_MATRIX=<arch>:full MOMO_PACKAGE_FORMAT=dmg make check-release
```

`check-release` 除了 app 检查，还会挂载 DMG 核对包内 Info.plist / helper / 架构 / arm64 demucs 元数据 / codesign / `demo_driver.js`，并核对 `VERSIONS.txt` 中对应产物的 sha256。

真实 Demucs 模型测试不再永远跳过：

```text
缓存命中 → 直接运行真实分离测试
冷缓存   → best-effort seed（x86_64 下载 torch hub .th；arm64 下载 HF htdemucs）后运行
seed 失败 → 跳过真实模型测试，但不阻塞普通构建/发布
```

缓存同时覆盖 `~/.cache/torch` 与 `~/.cache/huggingface`，key 包含 Demucs 版本与架构（矩阵 `demucs` 字段同时驱动安装和缓存键）。网络不可用时仍不会把发布变成模型下载可用性测试；但缓存/seed 成功时门禁可达。

v1.7.1 的 run `51533906384` 首次验证了这条完整链路：arm64 与 x86_64 均成功 seed 并运行真实 Demucs（分别 14.43s / 48.22s），两架构 `check-release` 通过，release job 通过 checksums 校验后自动发布。

workflow 已关闭 `cancel-in-progress`；发布 job 先 checkout，再运行守卫脚本。发布前会用带分页的 Release 列表按 `tag_name` 检查，当前 tag 对应的 draft 或已发布 Release 会阻止重复发布；无 tag / `untagged-*` 的历史 draft 只告警，不阻塞不相关的新 tag，列表 API 失败仍 fail closed。随后强制校验两个架构的 DMG 与 checksums。不要通过移动已发布 tag 触发重跑；发布失败时优先修复并仅补发缺失产物（手动兜底流程见下）。

Release 正文由 `scripts/release_notes.py` 从 `CHANGELOG.md` 提取当前版本段，
不再使用 GitHub 自动生成的 commit 摘要。因此发版前必须补好对应版本条目。

发布记录、README/TODO 的验收状态允许在 GitHub Release 完成后以普通文档提交补录；
这种 post-release 文档提交不会移动或重打既有 tag，因此检出 tag 得到的是发布时快照，
不保证包含后补的 `docs/release/` 发布记录。若某版本要求 tag 快照内也可追溯完整验收记录，
则必须在创建 tag 前提交该记录及 README/TODO 更新。

2026-12-29 的版权/许可整改额外做了一次全历史重写（移除 Uta-Net 歌词与抓取工具）：52 个 tag 的 commit 指向全部改变，旧发布记录中的 commit/tag 对象 hash 与 `VERSIONS` commit 字段不再解析；tag 名、Release 资产、下载量与发布时间保持不变。说明见 [发布记录索引](../release/README.md) 与 [版权与许可整改记录](../historical/features/版权与许可整改-2026-12-29.md)。

```bash
git tag <version>
git push origin <version>
```

只有 tag 会触发，普通 `push main` 不会。
当前仍是 ad-hoc 签名，未做 Developer ID / 公证。

### 0.2.1 手动补发（hosted runner 失败兜底）

当两个架构的自动构建/发布无法完成时，允许按以下顺序手动补齐，并在 `docs/release/` 写发布记录：

```text
1. 本地构建 arm64 full app + DMG，执行 check-release / hdiutil verify / 冻结包导入门禁；
2. 另一架构优先从成功的 CI build artifact 下载并核对来源 run 与 hdiutil verify；artifact 不可用或下载受限时，用 .venv-x86-311 从同一 tag commit 本地交叉构建并验证；
3. 将两个 DMG 重命名为 GitHub 可接受的 ASCII 资产名，生成 checksums.txt；
4. 先核对 tag 指向的 commit 与当前 tag 尚无 Release（手动路径绕过 guard），再创建/补传资产；不要覆盖已有 Release 或移动已发布 tag；
5. 用 scripts/release_notes.py 生成正文，补齐发布记录，并在 Release 正文补发布记录链接；
6. 记录两架构来源：若均为本地构建，本地 VERSIONS 与 Release 哈希一致；若含 CI 构建，记录差异；同时记录真实 Demucs / macOS 12 / Intel 等未验收项。
```

手动补发只是兜底；下一次 tag 发布仍应优先走 workflow，并在发布前确认两个架构资产与 checksums 都实际存在。

## 1. 运行结构

```text
Python 进程
  ├─ ThreadingHTTPServer（随机端口）
  ├─ pywebview 窗口
  ├─ Swift native 音频 helper
  └─ 全局热键（Carbon）
```

```text
音频、HTML、CSS、JS 都在本机。
不依赖外部服务启动。
```

## 2. 必须打包

```text
Python 运行时
src/momo_yomi
src/momo_player
src/momo_uta_app
config/defaults.json
static/player.html/.css/.js
data/tables/jmdict_*.json
data/tables/NOTICE.md
data/tables/LICENSE-CC-BY-SA-4.0.txt
data/curated/glossary_lyrics.json
data/curated/counters.json
data/curated/lyrics_exclude.json
data/curated/qq_lyrics_aliases.json
data/corpus/ndl_reading_stats.json
data/corpus/NOTICE.md
assets/momo-uta-logo.icns
LICENSE
THIRD_PARTY_NOTICES.md
packaging/licenses/          （随包 third-party license 全文）
```

```text
pywebview
pyobjc-core
pyobjc-framework-Cocoa
SudachiPy
sudachidict_core
tinytag
```

### 2.1 许可与数据来源

- 原创代码/文档为 MIT；随包第三方组件、版本、许可与来源由 `scripts/collect_licenses.py` 根据 `packaging/third_party.json` 生成到 `THIRD_PARTY_NOTICES.md`，完整 license 文本在 `packaging/licenses/`（app 内 `Contents/Resources/licenses/`）；`check-release` 会校验通知与关键许可文件存在。
- `mutagen`（GPL-2.0-or-later）已替换为 MIT 的 `tinytag`；`lameenc`（LGPL-3.0-or-later，demucs 依赖）以动态库随包并附许可/来源说明；PyInstaller 使用带 bootloader exception 的 GPL；FFmpeg 自 v1.7.0 起不随包，旧 `ffmpeg-GPLv3.txt` 仅归档在 `packaging/licenses-archive/`。
- `data/tables/jmdict_*.json` 来自 EDRDG JMdict，按 CC BY-SA 4.0 使用；署名/修改/许可见 `data/tables/NOTICE.md` 与 `LICENSE-CC-BY-SA-4.0.txt`。
- `eval/gold/gold.jsonl`、`plain.txt` 来自青空文庫公有领域文本（书目元数据 CC BY 4.0）；`data/corpus/ndl_reading_stats.json` 来自 NDL 青空文庫コーパス频次统计；说明见各自 `NOTICE.md`。
- `eval/gold/lyrics*.jsonl` 与 `tools/fetch/fetch_jpop.py` 为本地 Uta-Net 评测数据/工具，不随仓库和发行包分发。
- v1.6.x–v1.7.4 旧 Release 资产在本通知机制之前发布，未重建/未删除；其许可与源码获取说明见当前仓库 `THIRD_PARTY_NOTICES.md` 与历史发布记录。

## 3. 不能打包

```text
data/lyrics/       用户歌词资产
data/curated/      用户歌单/元数据/导入历史
                   （只打包上节列出的默认表和只读别名表）
data/config.json   本机配置
data/cache/        可重建缓存
data/vocals/       人声缓存
data/sources/      原始素材
data/corpus/       语料统计（仅 ndl_reading_stats.json 随包）
eval/              评测资产
```

```text
首次启动时创建用户数据目录。
```

## 4. 可选依赖

```text
demucs
torch
numpy
```

```text
demucs / torch 是包体大头；arm64 full 的 demucs 4.1.0 还需要显式安装 numpy。
`copy_metadata("demucs")` 随包提供 demucs 分发元数据，供 arm64 full 在冻结包里判断 demucs 版本并启用启动预取；x86_64 full 的 demucs 4.0.1 静默跳过启动预取，首次分离时从 torch hub 下载。
full 不查找、不随包 FFmpeg 可执行或 libav/libsw 动态库；x86_64 full 的 torchaudio 仅保留纯 Python `ffmpeg_utils.py` 兼容模块，不启用 FFmpeg。
`MOMO_MEDIA_BACKEND=auto/ffmpeg` 和 `MOMO_FFMPEG` 均不受支持。
```

## 5. 体积

当前实际产物：

```text
  full.app    ~790–800 MB
```

```text
DMG 仅在显式 MOMO_PACKAGE_FORMAT=dmg 时生成。
ZIP 已停止构建；历史 ZIP 仅存在于旧版本发行物，本地已清理，不参与当前校验与发布。
```

DMG 构建的 sha256 见：

```text
dist/VERSIONS.txt
```

`VERSIONS.txt` 只在下一次 DMG 构建时重写；`clean-dist` 会清理旧 thin app / ZIP / DMG，但不会回写旧 `VERSIONS.txt`。每次重新构建后需核对 `VERSIONS.txt` 与本地产物一致（`make check-release` 在 DMG 模式会校验对应条目）。

注意：`VERSIONS.txt` 描述本机 `dist/` 产物。v1.7.5 / v1.7.4 Release 两架构均来自 CI 构建，与本地构建哈希不同；v1.7.3 / v1.7.2 Release 两架构来自本机干净 tag 构建，哈希与当时本地 `VERSIONS.txt` 一致；v1.7.1 Release 的 arm64 / x86_64 DMG 来自 CI 构建；v1.7.0 时本地 x86_64 与 Release 也不同。历史差异见各发布记录。

主要占用：

```text
Python 运行时       ~75 MB
Sudachi 词典        ~193 MB
PyObjC / pywebview  ~5–10 MB
JMDict 表           ~10 MB
应用/前端           ~1 MB
full 额外 torch + demucs
```

```text
full 的体积主要来自 torch、torch 依赖和 demucs。
```


## 6. 打包方式

已使用：

```text
PyInstaller onedir
  → .app
  → 本地默认：只保留 .app
  → 显式 dmg / GitHub：DMG
  → 不再生成 ZIP
```

```text
不用 onefile：
  启动解压慢
  调试困难
  资源路径更容易出错
```

## 7. 路径问题

```text
paths.SOURCE_ROOT / paths.BUNDLE
  = 开发时仓库根，打包时 .app 内只读资源（PyInstaller _MEIPASS）

paths.STATE_ROOT / paths.ROOT
  = 可写用户状态根
    开发：~/Library/Application Support/momo uta dev
    打包：~/Library/Application Support/momo uta

状态根优先级：MOMO_STATE_HOME > MOMO_HOME > NIHONCO_HOME > 模式默认值。
开发版新状态目录不迁移、不回读仓库旧运行数据；旧文件留在原处。
打包版保留现有旧品牌目录兼容行为。可写状态不得落到 .app 内部。
```

只读资源：

```text
config/defaults.json
data/tables
data/curated/glossary_lyrics.json
data/curated/counters.json
data/curated/lyrics_exclude.json
data/curated/qq_lyrics_aliases.json
static
```

可写用户数据：

```text
data/curated
data/lyrics
data/cache
data/vocals
data/config.json
```

```text
首次启动由 paths.bootstrap() 建目录并复制默认表。
可写目录不能落到 .app 内部。
```

```text
LLM 密钥：DEEPSEEK_API_KEY 环境变量始终优先；开发模式允许从 SOURCE_ROOT/.env 读取。
冻结打包模式不读取 bundle/.env 或 STATE_ROOT/.env，.env 不得进入 app bundle。
```

## 8. 菜单栏名称

```text
window title：桃歌
CFBundleName / CFBundleDisplayName：桃歌
```

```text
已写入 Info.plist，不在运行时改 AppKit 进程名。
```


## 9. 签名与公证

```text
默认：ad-hoc codesign
正式分发：MOMO_CODESIGN_IDENTITY + MOMO_NOTARY_PROFILE
```

```text
应用 entitlements：
  packaging/entitlements.plist

当前包含：
  com.apple.runningboard.assertions.webkit

用途：
  WebKit 后台媒体播放断言
  避免后台时 WebContent 被挂起导致无声

限制：
  这是 restricted entitlement
  ad-hoc 签名不能携带，否则 AMFI 拒绝启动
  只有 Developer ID 签名路径才会启用
```

```text
entitlements 同时写入：
  momo_uta.spec 的 BUNDLE
  build.sh 的最终 codesign
```

```bash
MOMO_CODESIGN_IDENTITY="Developer ID Application: ..." \
MOMO_NOTARY_PROFILE="momo-notary" \
./packaging/build.sh full
```

```text
有 MOMO_CODESIGN_IDENTITY 时使用 hardened runtime + timestamp；
有 MOMO_NOTARY_PROFILE 时提交 notarytool 并 staple。
没有证书时仍是 ad-hoc 签名，只能本机/自用。
```

```text
全局热键用 Carbon 系统框架，不需要 Accessibility。
```

## 10. 前端资源

```text
static/ 直接随包
不经过 Vite/Webpack
__CFG 由服务端注入
```

```text
不能把 page.html 当静态文件直接打开：
  需要 __CFG
  需要本机 HTTP 服务
```

## 11. 打包后要验证

```text
启动
--demo / --demo-auto（确认 demo_driver.js 随包可用）
打开窗口
扫描曲库
播放音频
打开 LRC
保存 nhlrc
导入
切换主题
打开数据路径
全局热键
关闭窗口后台播放
Dock 重新显示
```

## 12. 已知未做

```text
1. 没有签名 / 公证
2. 没有自动更新
3. 历史 thin 包仍可能保留在旧 release；当前不再构建或发布
4. 尚未做 universal2
5. 尚未做正式首启迁移
6. v1.7.5 已通过完整 CI 自动发布（mutagen→tinytag、许可/数据通知、两架构真实 Demucs、check-release、guard、action v3）；本地重建亦通过 check-release / hdiutil verify / 导入门禁；v1.6.x–v1.7.4 旧 Release 资产未重建/未删除，其许可缺口见 `THIRD_PARTY_NOTICES.md`。仍待验收 macOS 12、Intel 真机/Rosetta、Gatekeeper、Developer ID/公证与 Windows
```

## 13. 相关

```text
architecture.md
cache.md
development.md
```
