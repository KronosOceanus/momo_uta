# 打包

> 已配置 PyInstaller onedir，构建 arm64 / x86_64 的 thin / full `.app`。

> Intel / x86_64 适配方案见 [Intel Mac x86_64 适配方案](<../implementation/Intel Mac x86_64适配方案-2026-12-02.md>)。

## 0. 当前状态

```text
开发入口：
  make app
  .venv/bin/python -m momo_uta_app
```

```text
发布产物示例：
  arm64 / x86_64 的 thin / full .app
  GitHub Release 只发布 DMG
  本地构建默认只输出 .app，不生成 ZIP / DMG / VERSIONS.txt
  需要 ZIP 或 DMG 时显式设置 MOMO_PACKAGE_FORMAT
```

```text
已配置 PyInstaller onedir，两种版本、两种架构都能构建：
  thin  薄壳版（外部 demucs；媒体统一 native-only）
  full  完整版（内置 demucs + torch；不捆绑 FFmpeg）
```

```bash
# 本地构建（默认只输出 .app）
./packaging/build.sh thin|full

# 需要 ZIP 时才显式指定
MOMO_PACKAGE_FORMAT=zip ./packaging/build.sh thin|full

# GitHub 发布（只生成 DMG）
MOMO_PACKAGE_FORMAT=dmg ./packaging/build.sh thin|full

# 显式指定架构（x86_64 需要 x86_64 Python 环境）
MOMO_TARGET_ARCH=arm64 ./packaging/build.sh thin

# 清理旧版本 app / 归档；保留当前版本、dist/native 和 dist/build
make clean-dist
MOMO_TARGET_ARCH=x86_64 \
MOMO_PYTHON=.venv-x86/bin/python \
MOMO_PYINSTALLER=.venv-x86/bin/pyinstaller \
./packaging/build.sh thin
```

```text
产物（默认本地格式，按当前构建机架构）：
  dist/<arch>/thin/桃歌.app
  dist/<arch>/full/桃歌.app

MOMO_PACKAGE_FORMAT=zip 时才额外生成：
  dist/<arch>/桃歌-<version>-thin-<arch>.zip
  dist/<arch>/桃歌-<version>-full-<arch>.zip

MOMO_PACKAGE_FORMAT=dmg 时生成：
  dist/<arch>/桃歌-<version>-thin-<arch>.dmg
  dist/<arch>/桃歌-<version>-full-<arch>.dmg
```

`MOMO_TARGET_ARCH` 默认取 `uname -m`，`amd64` 会归一为 `x86_64`。
Apple Silicon 与 Intel 的产物互不覆盖。

本地默认校验 `.app`；检查 ZIP / GitHub DMG 时显式设置格式：

```bash
MOMO_PACKAGE_FORMAT=app make check-release   # 本地默认
MOMO_PACKAGE_FORMAT=zip make check-release   # ZIP
MOMO_PACKAGE_FORMAT=dmg make check-release   # GitHub DMG
```

发布校验默认矩阵：

```text
arm64: thin, full
x86_64: thin, full
```

```bash
make check-release

# 开发时只检查 arm64
MOMO_RELEASE_MATRIX=arm64:thin,full make check-release
```

x86_64 构建必须使用 x86_64 Python、PyInstaller 和 Swift helper；
只改 `target_arch` 不会把 arm64 扩展模块变成 x86_64。

Intel full 使用 Python 3.11 + torch 2.0.0 + torchaudio 2.0.1 + demucs 4.0.1；
x86_64 full 与 arm64 full 均使用随包 native `momo-media`，不读取 `MOMO_FFMPEG`。

Apple Silicon 上交叉构建 x86_64 时，构建脚本自动把 `packaging/rosetta-bin`
加入 PATH，让 PyInstaller 通过 arm64 lipo 处理 x86_64 二进制。

Apple Silicon + Rosetta 可以运行 x86 Python，但 Swift helper 还需要 x86 Swift 运行库和 SDK。
只有 arm64 Command Line Tools 时，x86 helper 可能在链接阶段失败；此时使用真实 Intel Mac 或带 x86 SDK 的完整 Xcode。

thin / full 都随包：

```text
Contents/Helpers/momo-audio
Contents/Helpers/momo-media
```

thin / full 都不随包 FFmpeg；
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

### 两个版本

| 版本 | 文件 | 内容 | 体积 |
|---|---|---|---|
| thin | `桃歌.app`（`<arch>/thin`） | 播放器 + 歌词 + LRC + 翻译 + 外部 demucs | ~231 MB |
| full | `桃歌.app`（`<arch>/full`） | thin + demucs + torch；不捆绑 FFmpeg | ~860 MB |

```text
两者共享同一份用户数据：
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
Zip：桃歌-<version>-thin.zip / 桃歌-<version>-full.zip
CFBundleName / CFBundleDisplayName：桃歌
```

保持不变的内部名：

```text
可执行文件：momo-uta-thin / momo-uta-full
Bundle ID：local.momo.uta.thin / local.momo.uta.full
数据目录：~/Library/Application Support/momo uta
helper：momo-audio
```

原因：

```text
数据目录迁移成本高
Bundle ID 影响系统身份
可执行文件和脚本路径不需要给用户看
```

thin 和 full 使用同一个 App 显示名，分别放在 `dist/<arch>/thin/`、`dist/<arch>/full/`。

`make clean-dist` 按 `pyproject.toml` 的当前版本判断：

```text
保留  dist/<arch>/<variant>/桃歌.app（当前版本）
保留  dist/native/
保留  dist/build/（构建中间目录）
删除  旧版本 .app、旧 ZIP / DMG、dist/test、dist/tools
```
zip 文件名带版本、variant 和架构，避免下载时混淆。打包后用 `scripts/fix_zip_unicode.py` 标记 UTF-8 文件名，避免其他解压工具把 `桃歌.app` 显示成乱码。

## 0.2 自动发版

`.github/workflows/release.yml` 在推送 `v*` tag 时自动构建：

```text
arm64 单 job：thin → full（顺序，避免占用两个 arm64 runner）
x86_64 thin / full（两个并行 job）
```

矩阵：

```text
arm64  → macos-15（Apple Silicon）
x86_64 → macos-15-intel（Intel）
```

每个 job 只生成 DMG，最后 release job 统一上传 DMG 和 checksums。
GitHub 会去掉资产名中的中文，因此 release 资产名使用 `momo_uta-...`；
App、窗口和文件名内部仍是「桃歌」。

Release 正文由 `scripts/release_notes.py` 从 `CHANGELOG.md` 提取当前版本段，
不再使用 GitHub 自动生成的 commit 摘要。因此发版前必须补好对应版本条目。

```bash
git tag <version>
git push origin <version>
```

只有 tag 会触发，普通 `push main` 不会。
当前仍是 ad-hoc 签名，未做 Developer ID / 公证。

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
data/curated/glossary_lyrics.json
data/curated/counters.json
data/curated/lyrics_exclude.json
data/curated/qq_lyrics_aliases.json
data/corpus/ndl_reading_stats.json
assets/momo-uta-logo.icns
```

```text
pywebview
pyobjc-core
pyobjc-framework-Cocoa
SudachiPy
sudachidict_core
mutagen
```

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
```

```text
demucs / torch 是包体大头。
full 不查找、不捆绑 FFmpeg。
`MOMO_MEDIA_BACKEND=auto/ffmpeg` 和 `MOMO_FFMPEG` 均不受支持。
```

## 5. 体积

当前实际产物：

```text
thin.app    ~231 MB
full.app    ~860 MB
```

```text
ZIP 仅在显式 MOMO_PACKAGE_FORMAT=zip 时生成。
zip 是 .app 的 --keepParent 压缩；
体积受文件系统块大小影响，du 会显示略大。
```

ZIP / DMG 构建的 sha256 见：

```text
dist/VERSIONS.txt
```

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
  → 显式 zip：ZIP
  → GitHub：DMG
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
./packaging/build.sh thin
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
3. thin 的外部 demucs 需要用户自己安装；媒体转换仍需要 native `momo-media`
4. thin / full 共享同一份 Application Support 数据
5. 尚未做 universal2
6. 尚未做正式首启迁移
```

## 13. 相关

```text
architecture.md
cache.md
development.md
```
