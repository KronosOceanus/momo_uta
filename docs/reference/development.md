# 开发与测试

> 面向维护者：常用命令、检查器边界、日志、缓存清理和开发入口。
> 当前前端是原生 ES modules；边界总览见 [项目契约](../契约.md)。

## 0. 常用命令

```bash
make test          # 架构 + Python + Node
make test-python   # Python 架构 + unittest
make arch          # check_arch + check_js
make app           # 启动桌面应用
make app-zoom      # 1600×1004 窗口 + 1.25× 内容缩放（仅 macOS 开发入口）
make api           # 命令行验证注音引擎
./packaging/build.sh full
```

```bash
make clean-cache
make clean-index
make clean-vocals
make clean-tmp
make clean-dist
make check-release
```

## 1. 安装

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

人声分离可选：

```bash
.venv/bin/python -m pip install -e '.[vocals]'
```

```text
Python 3.11+
macOS 桌面依赖：pywebview + pyobjc
Node.js：ESM 前端测试和 check_js 需要
```

## 2. 测试入口

```text
make test
  → make arch
  → make test-python
  → node --experimental-vm-modules --test tests/*.test.cjs
```

当前基线：

```text
761 Python（1 skipped）
312 Node
WKWebView smoke：页面、歌单、歌词、shutdown_ready
```

前端测试覆盖：

```text
audio_engine.test.cjs
demo_api.test.cjs
library_frontend.test.cjs
lrc_editor.test.cjs
momo_app_bridge.test.cjs
player_controller_integration.test.cjs
playback_time.test.cjs
player_view.test.cjs
shortcuts.test.cjs
source_switch.test.cjs
state_machine.test.cjs
transport_events.test.cjs
ui_status.test.cjs
update.test.cjs
view_workflows.test.cjs
vocals_frontend.test.cjs
waveform_jobs.test.cjs
```

发布/打包相关 Python 覆盖包括 `tests/test_check_release.py`（矩阵、VERSIONS、app/DMG 格式校验）与 `tests/test_vocals_demucs_command.py`（冻结 Demucs 命令路径）。

## 3. 检查器能力边界

### `check_arch.py`

```text
只检查 Python 静态 import 前缀
不查运行时动态 import
不查行为
不查前端
```

允许向下跨层；HTTP 直接 import core 仅用于协议层辅助。

### `check_js.py`

```text
player.html 唯一 ESM 入口 app.js
所有 import 必须是显式相对 .js 路径
不允许越出 /static/
不允许循环依赖
不允许生产代码出现 NH / featureStateForTests / draftForTests
window.MomoApp 只能由 platform/momo-app.js 定义
window.__MOMO_DEMO_API__ 只能由 platform/demo-api.js 定义
除 app.js 外不允许直接改写应用全局
跨域 import 必须列入白名单
```

```text
不查运行时行为，不保证 DOM 事件正确。
```

### `check_release.py`

```text
app 模式：版本 / helper / 架构 / codesign / arm64 demucs 元数据 / demo_driver.js / FFmpeg 排除
        + 第三方/数据许可通知（THIRD_PARTY_NOTICES.md、licenses/、data/tables/NOTICE.md、data/corpus/NOTICE.md）
DMG 模式：上述 app 检查 + hdiutil verify + 挂载后包内 Info.plist / helper / 架构 / codesign / demucs 元数据 / demo_driver.js + VERSIONS 对应 sha256
不验证真实 Demucs 分离、系统版本兼容或公证
```

异常捕获不在静态检查器覆盖范围；边界分类、直接 pass 允许条件和清单见：

```text
docs/契约.md §15
docs/historical/features/异常收窄审计清单-2026-12-16.md
```

新增/修改 `except Exception` 时，同步更新审计清单；不要为了减少数量把日志/诊断边界改成会递归抛出的写法。

本地 Uta-Net 歌词评测数据（`eval/gold/lyrics*.jsonl`）与抓取工具（`tools/fetch/fetch_jpop.py`）不随仓库分发；`make build-lyrics` / `eval-*` 等目标只在本机保留这些文件时可用，干净 clone/CI 会给出明确提示。完整第三方与数据许可见仓库根 `THIRD_PARTY_NOTICES.md`、`data/tables/NOTICE.md`、`eval/gold/NOTICE.md`。

## 4. 前端入口

```text
player.html
  → /static/app.js（type=module）
  → feature owners / workflows / platform ports
```

新增模块必须：

```text
在 app.js 中显式组装
不接收整份运行时
不直接改写 window 全局
不跨域 import 其他 owner（除白名单）
```

不允许恢复：

```text
window.NH
installX(NH)
模块间 NH.* 查找
```

## 5. 应用缩放入口

手动截宣传图时，用独立入口打开应用：

```bash
make app-zoom
# 等价于
.venv/bin/python scripts/run_zoom.py
```

它使用 `1600×1004` 窗口并把 WebView 页面缩放设为 `1.25`；正常 `make app` 的窗口尺寸和字号不变。

当前入口只实现 macOS 的 `WKWebView` 页面缩放，Windows 上缩放不会生效。macOS 屏幕可用高度不足时，窗口高度会被系统约束（本机实测为 1002）。

## 6. 测试改动域

| 改动 | 回归 |
|---|---|
| Python 分层 / import | `make arch` |
| nhlrc / 翻译 / offset | Python 领域测试 |
| rows / 行身份 / 导出 | `test_lyric_rows.py` + `test_v2_integration.py` |
| 切歌 / 保存 / 音频 | 前端 Node 测试 |
| 桌面桥 / demo | `test_desktop_bridge.py` / `momo_app_bridge.test.cjs` / `demo_api.test.cjs` |
| 桌面壳生命周期 / 启动清理 / 退出握手 | `test_app_lifecycle.py` / `test_quit_coordinator.py` / `test_desktop_api.py` / `test_ui_smoke.py` |
| 导入配对 / 部分成功 | `test_importing.py` / `test_importing_contract.py` |
| 播放 / 切源 / loop / 意向收敛 | `player_controller_integration.test.cjs` / `source_switch.test.cjs` / `player_view.test.cjs` / `transport_events.test.cjs` |
| 波形 / offset / 编辑时间线 | `waveform_jobs.test.cjs` / `lrc_editor.test.cjs` / `player_view.test.cjs` |
| 人声状态快照 / 旧 payload | `vocals_frontend.test.cjs` / `lrc_editor.test.cjs` |
| 发布门禁 / 打包校验 | `test_check_release.py` + `make check-release` |
| API / 跨层 | `make test` |
| 前端装配 | `check_js.py` + 相关 Node 测试 |

## 7. 日志

```text
STATE_DATA/cache/app.log
```

```text
diag.log       普通记录
diag.exception 完整 traceback
```

记录范围：

```text
HTTP 未捕获异常
job 失败
人声失败
前端上报异常
```

性能/音频诊断：

```text
api_slow      请求 ≥ 300ms
loop_lag      事件循环延迟 ≥ 300ms
input_lag     pointerdown → 下一帧 ≥ 300ms
http_slow     HTTP handler ≥ 300ms
native_* / playback_*  原生音频与播放层错误
```

## 8. 调试入口

```bash
make api
.venv/bin/python -m momo_yomi.annotate --stdio
.venv/bin/python -m momo_uta_app
```

```text
app 使用随机端口。
页面唯一宿主接口：window.MomoApp。
demo 模式按需发布 window.__MOMO_DEMO_API__。
```

## 9. 打包与运行时路径

```text
资源根 SOURCE_ROOT：开发为仓库根，打包为 PyInstaller bundle
状态根 STATE_ROOT：开发为 ~/Library/Application Support/momo uta dev
              打包为 ~/Library/Application Support/momo uta

开发版与正式版状态相互隔离。
开发版切换到新状态根时不迁移、不回读、不清理仓库已有数据；旧文件留在原处。
状态目录缺失时只初始化默认资源副本和空白用户数据，不从仓库旧运行数据复制。
```

状态根可以显式覆盖，优先级如下：

```text
MOMO_STATE_HOME > MOMO_HOME > NIHONCO_HOME > 当前模式默认目录
```

这些变量只影响状态根，不改变资源根或构建/评测工具的仓库路径。测试应设置临时 `MOMO_STATE_HOME`。

路径查看：

```text
「打开数据目录」显示当前实际 STATE_DATA（STATE_ROOT/data）。
```

### 本地 LLM 密钥

```text
DEEPSEEK_API_KEY 环境变量优先。
开发模式没有环境变量时从 SOURCE_ROOT/.env 读取。
打包模式只读取进程环境变量，不从 bundle/.env 或 STATE_ROOT/.env 读取。
.env 不应进入 app bundle；仓库 .env 由 .gitignore 排除。
```

### 打包

```bash
./packaging/build.sh full
```

```text
产物：dist/<arch>/full/桃歌.app
DMG：仅在显式设置 MOMO_PACKAGE_FORMAT=dmg 时生成（不再生成 ZIP）
包校验：make check-release（app 默认；DMG 显式设置 MOMO_PACKAGE_FORMAT=dmg，详见 packaging.md）
```

## 10. 数据安全

```text
不要用测试写真实 STATE_DATA/curated、STATE_DATA/lyrics。
测试使用 tempfile / patch 指向临时状态根。
```

```text
make clean-cache / clean-index / clean-vocals 只删可重建数据。
make clean-dist 清旧版本包，保留当前版本 app、dist/native 和 dist/build。
权威 nhlrc / playlists / song_meta / imports 不在清理命令里。
```

## 11. 已知边界

```text
1. 原生 ESM，无 bundler；新增模块要改 app.js 装配。
2. check_js 只做静态检查。
3. 测试共享 `LibraryState`，需要通过 `reset_library_state()` 布置和恢复。
4. macOS 发行包内置 demucs；发布 workflow 在缓存命中或冷缓存 best-effort seed 成功后运行真实模型烟测，seed 失败时跳过且不阻塞普通构建。
5. 打包尚未纳入 Makefile 默认测试链。
6. 整页热重载和重复应用挂载不支持。
7. v1.7.5 合规整改版已通过完整 CI 自动发布：test、arm64/x86_64 真实 Demucs、`check-release`（含许可/数据通知）、guard 与 `action-gh-release@v3`；v1.7.4 首次验证完整自动发布；ZIP 已停止构建。macOS 12、Intel 真机、Gatekeeper/公证与 Windows 仍需真实环境验收。
```

## 12. 相关

```text
../契约.md
../architecture.md
http-api.md
packaging.md
```
