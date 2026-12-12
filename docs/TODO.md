# TODO

> 当前版本：v1.6.20
> 这里只保留未完成事项；已完成事项以 git log、CHANGELOG 和测试为准。
>
> 标记：🚧 进行中；⬜ 未做；⏸ 暂缓。

## P0 · 发布门禁

### 1. Release 前必须跑完整测试

- 状态：⬜ 未做
- 问题：`release.yml` 在 `v*` tag 上直接构建和发布，只额外跑了一个 Demucs 集成用例，没有跑 `make test`。
- 风险：打 tag 前忘记本地测试，会把未验证版本直接发出去；CHANGELOG 里的测试数字目前不是 CI 保证。
- 方向：
  - 增加独立的 `test` job，运行 `make test`
  - `build` job 设置 `needs: test`
  - 测试失败时禁止 build / publish
  - 保留现有 full Demucs 门禁
- 验收：故意让一个 Python 或 Node 测试失败，tag workflow 必须在 build 前失败。

## P1 · 结构性风险

### 2. 动态载荷缺少静态契约

- 状态：⬜ 未做
- 现状：
  - HTTP、job、歌词和缓存大量使用 `dict` 传载荷
  - 没有 TypedDict / dataclass 边界
  - 没有 mypy / pyright
  - `src/` 约 129 处 `except Exception`
  - 约 582 个函数，中位数约 9 行
- 风险：
  - 返回字段拼错、可选字段缺失只能靠测试兜住
  - 宽泛异常捕获掩盖真实失败
- 方向：
  - 先给 HTTP 响应、job 快照、歌词行、媒体 probe 结果建立 TypedDict 或 dataclass
  - 逐步引入 pyright/mypy 的类型检查，不要求一次全仓通过
  - 把 `except Exception` 收窄到明确边界，保留的必须记录原因
- 验收：核心边界有类型定义；新增字段不会靠字符串约定维持。

### 3. `library.py` 模块级可变状态

- 状态：⬜ 未做
- 现状：
  - `CACHE` / `BY_UID` / `_SCAN_*` 是模块级全局
  - 多把锁共同维护
  - 测试中需要手工 `CACHE.clear()` 重置
- 风险：这是当前最脆弱的并发状态；未来增加后台任务或并发刷新时容易出错。
- 方向：
  - 把状态收进一个明确的 LibraryState 对象
  - 锁和状态放在同一个 owner 内
  - 测试使用显式 reset/fixture，不直接改模块全局
- 验收：并发扫描、刷新、重建和测试重置都有统一入口。

## P2 · 文档与工作区

### 4. 文档开始漂移

- 状态：⬜ 未做
- 现状：
  - `docs/` 有 84 个 Markdown，约 32,383 行
  - `src/` 约 11,414 行 Python
  - 文档/Python 比例约 2.84:1
  - `docs/契约.md` 还标注 v1.6.19，当前已是 v1.6.20
- 风险：带版本号的文档会持续过期；读者容易把历史审计当现状。
- 方向：
  - 只保留无版本的设计文档和 reference
  - 版本变化沉到 CHANGELOG
  - 历史审计继续放 `historical/`
  - 契约只保留稳定不变量，减少版本号出现
- 验收：新增版本不再要求改多份“当前版本”文档。

### 5. 仓库兼作运行时数据目录

- 状态：⬜ 未做
- 现状：
  - `data/` 约 2.4G
  - 当前 `git status` 挂着 48 个未跟踪 `.nhlrc`
- 风险：工作区长期不干净，真实改动容易被噪音淹没。
- 方向：
  - 开发环境默认数据目录移出仓库
  - 或明确忽略运行时歌词/缓存，只保留 fixture 和示例
  - 清理规则写进 `reference/development.md`
- 验收：日常开发 `git status` 默认只显示代码改动。

## P3 · 代码与本地清理

### 6. 两个巨型函数

- 状态：⬜ 未做
- 位置：
  - `src/momo_uta_app/__main__.py` 的 `_run_app`，约 315 行
  - `src/momo_player/core/importing.py` 的 `import_paths`，约 294 行
- 风险：这是代码库里最明显的脚本式结构，测试和异常路径都难覆盖。
- 方向：
  - 按职责拆成窗口/菜单、桥接 API、任务启动、关闭握手等小函数
  - 导入按扫描、配对、去重、提交拆阶段
  - 每拆一步补等价性测试
- 验收：两个函数都降到可读长度，行为不变。

### 7. 本地 `dist/` 残留和 clean-dist

- 状态：⬜ 未做
- 现状：
  - `dist/x86_64/full` 仍是 1.6.10
  - 旧 full 里还带 `Contents/Frameworks/bin/ffmpeg`
  - `dist/` 被 gitignore，但会误导本地 `check-release`
- 方向：
  - 增加 `make clean-dist`
  - 清理旧架构、旧版本和 test 产物
  - 保留当前 arm64 的 thin/full 与原生 helper
- 验收：clean-dist 后 `dist/` 只包含当前版本和显式保留的本地产物。

## 功能待办

### 8. 合盖唤醒后的播放时间跳变

- 状态：⏸ 暂缓
- 现象：播放中合盖再开盖，进度/波形按睡眠时长跳变；实际音频可能正常。
- 已做防护：`playback/controller.js` 的 freeze/resync、`playback/native-audio.js` 的 stale 状态、0.8s 外推上限。
- 方向：07 ticker 记录墙钟，gap > 2s 时先 resync；需要时监听 `NSWorkspace.didWakeNotification`。
- 验收：合盖 10 秒/10 分钟再开盖，进度不按睡眠时长跳；暂停中合盖保持暂停。

### 9. 输出设备切换后的自动恢复

- 状态：⏸ 暂缓
- 现状：`status` 已返回 engine 状态；`playing && engine=false` 会停止假装播放并提示重新播放。
- 未做：自动重建 AVAudioEngine、重新 connect，并从当前位置恢复。
- 方向：监听 `AVAudioEngine.configurationChangeNotification`，恢复 current/loop/rate/key。
- 验收：插拔耳机、切换 AirPods、切换默认输出时，状态与实际输出一致。

### 10. LRC 表格整表重绘

- 状态：⬜ 未做
- 现状：很多编辑动作调用 `renderLrcTable()` 重建整个表格。
- 方向：只更新受影响行，或用 `requestAnimationFrame` 合并重绘。
- 验收：长歌词连续输入无明显布局卡顿。

### 11. 扩展歌词匹配来源

- 状态：🚧 QQ 手动来源保留备用、默认关闭；其他来源待评估
- 现状：自动与正式手动 rematch 默认只查网易云。
- 方向：统一 provider 接口、时间轴校验、候选评分和去重；各来源失败隔离。
- 参考来源：LRCLIB、QQ、Uta-Net、本地 LRC。

### 12. 多时间戳粘贴

- 状态：⬜ 未做
- 现状：粘贴正则只识别每行第一个时间戳。
- 目标：`[00:10][01:20]副歌` 展开成两条，时间分别为 10 / 80 秒。
- 验收：无时间戳行仍保持 `t=null`，展开后仍做顺序校验和撤销快照。

### 13. LRC 批量编辑增强

- 状态：⬜ 未做
- 目标：同时间戳自动成组、自动扩选 N 行、批量打当前时间、批量 ±ms。
- 注意：所有批量操作必须走同一个 undo snapshot。

## 平台与分发

### 14. 原生音频事件化实机验证

- 状态：🚧 未完成
- 范围：设备切换、合盖唤醒、发行 helper 的实机行为。
- 风险：需要覆盖 EOF、重启、事件缺口/迟到、切歌和异步 ended 的顺序。
- [分期方案与一期协议](implementation/原生音频事件化实施方案.md)

### 15. Developer ID、公证和正式分发

- 状态：⬜ 未做
- 现状：ad-hoc 签名，未公证。
- 目标：Developer ID + notarization、可选 universal2、正式首启迁移。
- 注意：不要和代码重构混在一起。
