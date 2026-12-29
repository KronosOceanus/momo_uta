# TODO

> 这里只保留未完成事项；已完成事项以 git log、CHANGELOG 和测试为准。
>
> 标记：🚧 进行中；⬜ 未做；⏸ 暂缓。

## P1 · 结构性风险

### 2. 动态载荷缺少静态契约

- 状态：🚧 进行中（首批 job 快照、media probe 已建立 TypedDict；异常收窄与审计已完成；HTTP、歌词行未做）
- 首批方案与实施记录：[动态载荷静态契约最小实施方案](historical/features/动态载荷静态契约最小实施方案-2026-12-13.md)
- 现状：
  - HTTP、歌词和缓存仍大量使用 `dict`；job 快照与媒体 probe 已有局部类型边界
  - job 快照与媒体 probe 的轻量契约测试随 `make test` 运行；本轮不引入第三方静态类型检查器
  - `src/` 约 96 处 `except Exception`（逐点见 [异常收窄审计清单](historical/features/异常收窄审计清单-2026-12-16.md)）
  - 约 635 个函数，中位数约 9 行
- 风险：
  - 返回字段拼错、可选字段缺失只能靠测试兜住
  - 宽泛异常捕获掩盖真实失败
- 方向：
  - 先给 HTTP 响应、job 快照、歌词行、媒体 probe 结果建立 TypedDict 或 dataclass
  - 将轻量契约测试随类型边界一同扩展，继续通过 `make test` 验证
  - 把 `except Exception` 收窄到明确边界，保留的必须记录原因
- 宽异常分类与收窄结果见 [大函数拆分与异常收窄实施方案](historical/features/大函数拆分与异常收窄实施方案-2026-12-16.md) 与 [异常收窄审计清单](historical/features/异常收窄审计清单-2026-12-16.md)。
- 验收：核心边界有类型定义；新增字段不会靠字符串约定维持。

## 只播伴奏后续

### A3 `vocals.py` 拆分

- 状态：⏸ 暂缓（三轮架构审计后决定后置）
- 现状：缓存边界已通过 `_safe_uid_directory` / `cache_files` / `cache_snapshot` 收口；`vocals.py` 仍同时承担队列、缓存、模型、media、VAD。
- 方向：先拆 `vocals_cache.py`，再拆 `vocals_model.py`；`vocals.py` 保留队列/执行/media/VAD。
- 记录：[只播伴奏架构审计](historical/audits/只播伴奏架构审计-2026-12-23.md) §8.7 / §9。

### 只播伴奏补充测试与发布验证

- 状态：🚧 v1.7.5 已发布（2026-12-29，**合规整改版**：公开历史清理 Uta-Net 数据、`mutagen`→`tinytag`、JMdict/Aozora/NDL 与第三方许可通知；完整 CI 自动发布成功）；剩余 macOS 12 / Intel 真机 / Gatekeeper / 公证 / Windows 等真实环境验收，以及旧 Release（v1.6.x–v1.7.4）许可补强/官网演示视频/GitHub 旧缓存清理等后续（v1.6.30 / v1.7.0 / v1.7.1 / v1.7.2 / v1.7.3 / v1.7.4 已发布，作为历史版本不再处理）
- 本轮已完成（决定与实现详见[第四轮审计](historical/audits/只播伴奏第四轮审计-2026-12-23.md) §6、[第五轮审计](historical/audits/只播伴奏第五轮审计-2026-12-23.md) §11/§12）：
  - ✅ x86_64 旧版 Demucs 不做不匹配的 HF 启动预取；首次真实分离自行下载；
  - ✅ arm64 full 打包 demucs 分发元数据，冻结包启动预取可用；模型预取失败保留提示并写入契约；
  - ✅ 音频预加载失败后“开始”不再继续 seek/play；
  - ✅ 同歌重载/开始保持伴奏/变调/变速、不保持单句循环；自动恢复失败 toast + 回滚到新源默认状态；
  - ✅ 切源进行中用户 seek/播放暂停/变速/升降 key/单句循环/音量按最新状态生效；
  - ✅ pending intent 按契约不掩盖 unavailable；
  - ✅ 清理 restore loop 残留；等待在途 transform 增加超时；native audio 测试窗口放宽。
  - ✅ 单句循环统一按 seek target 选择歌词句；循环开关只在开启时可能切回正在播放的歌曲。
  - ✅ 所有 seek 入口统一走 `player.seekPlayback`；相对定位（±10s / 波形步进 / 拖条 / 上一句下一句）使用 `playbackContext` 最新有效位置与时长。
  - ✅ 切源中相对 seek 从最新用户意图累积；快速二次切源继承未完成事务的意图，旧事务按 token 丢弃。
  - ✅ `PlaybackIntent.revision` 与 `EffectivePosition` / `playbackContext` 收口；`applyLatest` 内部应用不递增 revision；新源时长差异按有效位置 clamp。
  - ✅ 播放 A 查看 B：关闭循环不切页/不跳回，开启才回 A；播放歌曲时间线按 uid 刷新并校验。
  - ✅ 真实 controller + player 集成回归（快速二次切源、短源 clamp、applyLatest revision 收敛）。
  - ✅ 第六轮收口（见[第六轮审计](historical/audits/只播伴奏第六轮审计-2026-12-24.md)）：逻辑播放意图与失败/ended/error 纠错；latest-wins + fail-closed 切源、无上限 coalesced reconcile、原子提交；source generation 隔离 EffectivePosition；切源 rate/key 恢复、native retry；loop/timeline 统一 reconcile 与未知时长处理；Views offset/waveform/旧 payload/ended token 收口；`check-release` 内容/清单校验与 workflow 门禁。
  - ✅ 第七轮收口与发布验收：native metadata 单次处理、CI Demucs 缓存路径/版本 key；冻结包缺少 `demo_driver.js` 导致 `--demo`/`--demo-auto` 失败的问题已修复并纳入 `check-release`；发布 workflow 首次全自动成功（两架构 build、真实 Demucs seed/verify、check-release、checksums 与 release 发布）。
- 发布状态：**v1.7.5 已发布**（2026-12-29 20:59 北京时间），tag `v1.7.5`（`b0390e0` → `8f9a2ea`）；CI run `52522417842` 全自动成功（test、arm64/x86_64 构建与真实 Demucs、guard、`action-gh-release@v3`、checksums 全部通过）。资产为 CI 构建的两架构 DMG + checksums，详见[桃歌 v1.7.5 发布记录](release/桃歌1.7.5发布记录-2026-12-29.md)。同日公开历史已重写（Uta-Net 数据退出历史）；旧发布记录中的 commit/tag hash 失效，Release 资产保留；见[发布记录索引](release/README.md)。`v1.7.4` 及更早资产作为历史版本保留，不删除。
- 待完成：macOS 12、Intel 真机/Rosetta 实机运行、本机安装/Gatekeeper、Developer ID/公证与 Windows 冒烟；真实用户曲库上的长时间播放/切源/分离回归；旧 Release（v1.6.x–v1.7.4）许可补强未重建；官网演示视频/截图未处理；GitHub 旧 SHA 缓存清理建议向 Support 申请。真实 Demucs 冷/热缓存、CI seed/真实模型门禁已在 v1.7.1–v1.7.5 验证；ZIP 已停止构建。
- 本地状态：本地 `dist/` 为本地构建的 v1.7.5 两架构 app/DMG（重写后 main 重建，`VERSIONS.txt` commit `eeccbb9`；无 ZIP；本地哈希与 CI 不同）。v1.7.5 Release 两架构为 CI 构建（arm64 `8617fb00…9e9a`、x86_64 `362b0232…0655`），以 Release/发布记录为准；`action-gh-release@v3` 已在 v1.7.4/v1.7.5 CI 实跑验证。
- 补测：`no_vocals.wav` 缺失/损坏、`meta.files` 负例、HTTP/native 伴奏 404/HEAD、legacy meta、publish 第二文件替换失败、960×600 布局自动化断言。
- 手动验证：macOS 12、Intel 真机或 Rosetta、本机安装/Gatekeeper、Developer ID/公证、Windows 冒烟与真实用户曲库长时回归。
- 记录：[只播伴奏架构审计](historical/audits/只播伴奏架构审计-2026-12-23.md) §9 · [第三轮审计](historical/audits/只播伴奏第三轮审计-2026-12-23.md) · [第四轮审计](historical/audits/只播伴奏第四轮审计-2026-12-23.md) · [第五轮审计](historical/audits/只播伴奏第五轮审计-2026-12-23.md) · [第六轮审计](historical/audits/只播伴奏第六轮审计-2026-12-24.md) · [第七轮审计](historical/audits/只播伴奏第七轮审计-2026-12-24.md) · [版权与许可整改记录](historical/features/版权与许可整改-2026-12-29.md) · [v1.7.5 发布记录](release/桃歌1.7.5发布记录-2026-12-29.md) · [v1.7.4 发布记录](release/桃歌1.7.4发布记录-2026-12-25.md) · [v1.7.3 发布记录](release/桃歌1.7.3发布记录-2026-12-25.md) · [v1.7.2 发布记录](release/桃歌1.7.2发布记录-2026-12-25.md) · [v1.7.1 发布记录](release/桃歌1.7.1发布记录-2026-12-24.md) · [v1.7.0 发布记录](release/桃歌1.7.0发布记录-2026-12-24.md)。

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
- 参考来源：LRCLIB、QQ、本地 LRC（Uta-Net 仅本机个人评测使用，不抓取/不随仓库分发）。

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
- [分期方案与一期协议](historical/features/原生音频事件化实施方案.md)

### 15. Developer ID、公证和正式分发

- 状态：⬜ 未做
- 现状：ad-hoc 签名，未公证。
- 目标：Developer ID + notarization、可选 universal2、正式首启迁移。
- 注意：不要和代码重构混在一起。

## 交互与可用性

### 16. 应用内普通文本不可选中复制

- 状态：⬜ 未做（方案待定）
- 现象：歌词、标题、翻译、罗马音、错误提示等普通展示文本无法拖选/复制；LRC 编辑器输入框仍可编辑。
- 原因：`webview.create_window()` 未显式设置 `text_select`，pywebview 默认 `text_select=False`，会向页面注入 `body { user-select: none; cursor: default; }`。
- 待决定：
  - A. 全局开启 `text_select=True`，再用 CSS 让按钮、控制条、列表行保持不可选。
  - B. 只让歌词、翻译、罗马音、标题、错误提示等阅读内容可选。
  - C. 保持全局不可选，增加歌词/整首复制按钮或右键复制入口。
- 注意：需要验证歌词行点击、拖拽、单句循环、快捷键和编辑模式不受影响。
- 验收：确定方案后，目标文本可正常选中复制，且不破坏原有点击与快捷键交互。

## 歌单与同步

### 17. 公开歌单只读同步

- 状态：⬜ 未做（方案 A 已定：只做公开歌单，不做登录）
- 边界：远端只读，不向网易云 / QQ 写入任何内容；不登录、不保存 Cookie、不读取私有歌单。
- 基础：`archive/playlist-import` 分支已有网易云 / QQ 公开歌单导入（一次性追加、不删除、不重排）；`main` 当前没有，需要先评估移植或重做。
- 第一版同步语义：
  - 远端歌单是真源；本地同步歌单由同步维护，禁止手动增删改排序，支持解除同步。
  - 远端新增、移除、顺序变化都同步到本地；删除和重排前预览确认。
  - 只匹配本地曲库；未匹配歌曲只展示数量和列表，不占位、不自动下载。
  - 网络失败保留上次本地快照并标记同步失败/过期；远端歌单删除或转私密时不自动清空本地。
  - 保存 `source` / `source_id`、上次同步时间及远端曲目到本地 uid 的映射，避免重新匹配失败被误判成远端删歌。
- 不做：登录态、Cookie、私有歌单、收藏/每日推荐、自动下载、写回远端。
- 平台：第一版优先网易云公开歌单；QQ 公开歌单是否一起做在实现前确认。
- 验收：公开歌单链接可完成同步；顺序与远端一致；无登录态；失败不误删本地；自动化测试使用固定 fixture，不访问真实网络。
