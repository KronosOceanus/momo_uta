# TODO

> 这里只保留未完成事项；已完成事项以 git log、CHANGELOG 和测试为准。
>
> 标记：🚧 进行中；⬜ 未做；⏸ 暂缓。

## P1 · 结构性风险

### 2. 动态载荷缺少静态契约

- 状态：🚧 进行中（首批 job 快照、media probe 已建立 TypedDict；异常收窄与审计已完成；HTTP、歌词行未做）
- 首批方案与实施记录：[动态载荷静态契约最小实施方案](implementation/动态载荷静态契约最小实施方案-2026-12-13.md)
- 现状：
  - HTTP、歌词和缓存仍大量使用 `dict`；job 快照与媒体 probe 已有局部类型边界
  - job 快照与媒体 probe 的轻量契约测试随 `make test` 运行；本轮不引入第三方静态类型检查器
  - `src/` 约 96 处 `except Exception`（逐点见 [异常收窄审计清单](implementation/异常收窄审计清单-2026-12-16.md)）
  - 约 635 个函数，中位数约 9 行
- 风险：
  - 返回字段拼错、可选字段缺失只能靠测试兜住
  - 宽泛异常捕获掩盖真实失败
- 方向：
  - 先给 HTTP 响应、job 快照、歌词行、媒体 probe 结果建立 TypedDict 或 dataclass
  - 将轻量契约测试随类型边界一同扩展，继续通过 `make test` 验证
  - 把 `except Exception` 收窄到明确边界，保留的必须记录原因
- 宽异常分类与收窄结果见 [大函数拆分与异常收窄实施方案](implementation/大函数拆分与异常收窄实施方案-2026-12-16.md) 与 [异常收窄审计清单](implementation/异常收窄审计清单-2026-12-16.md)。
- 验收：核心边界有类型定义；新增字段不会靠字符串约定维持。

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
