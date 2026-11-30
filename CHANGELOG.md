# Changelog

## [Unreleased]

### 前端

- P1 审计修复：10/15 依赖方向、30 段顺序、state 独立、编辑器模型重命名。
- 合并过度拆分模块：05→04、06→00、09/13/11-wave→10、14→15、29/32/33→30。
- 新增 `00-bootstrap.js` 和 `NH.app/player/editor/playback/library/ui` facade；初始化改由 bootstrap 触发。
- `10-app` / `20-editor` / `12-library` / `30-playback` / `40-shortcuts` 的初始化收口到各自 `init()`。
- 拆出 `31-playback-events.js`，承接音频事件、速率、菜单、上下句、歌曲模式、rematch 与 loop 绑定。
- LRC 编辑状态默认值移入 `NH.editor.init`。
- 收口 editor 保存状态写入，新增 `NH.editor.setDirty` 等命令和单写入守卫测试。
- 异步会话 token 统一到 `NH.session`。
- 拆出 `21-editor-pure.js`（时间格式化/解析、行/ token 纯函数）。
- 拆出 `09-app-pure.js`（HTML 转义/时间格式/creditHtml/themeColor/authHeaders）。
- 拆出 `editorRowIndex` / 时间顺序判断 / rowHtml / lrcText / lrcPayload / mergeSavedIds / renderSide 到编辑器纯函数。
- 拆出 `29-playback-pure.js`（速度档位/标签/调性标签/播放模式元数据）。
- 拆出 `11-wave-pure.js`（波形起始/标记/窗口文本/步进/视窗）。
- 修正脚本顺序：11-wave-pure 必须在 10-app 前加载。
- 新增 `NH.ui` 稳定入口。
- 拆出 `13-ui.js`（toast / busy / lock / done / flash）。
- editor 保存/替换状态增加 begin/end 命令。
- 拆出 `22-editor-save.js`。
- 拆出 `32-playback-transport.js`。
- 拆出 `33-playback-mode.js`，保留原播放模式图标描边。
- 拆出 `14-load.js`（任务轮询/波形请求/展开状态保存）。
- 拆出 `15-song-load.js`（歌曲加载主体）。
- 暴露 `songOrderUids` / `playModeIcon` 供模式模块使用。
- 修复 player 状态初始化缺失 VIEW/OFFSET/FOLLOW/OPEN/TOAST/BUSY。
- 拆出编辑器 split/merge/ensureLid 纯函数。
- 查看/曲库/波形/UI 状态默认值移入 `NH.player.init`。
- 播放模式/KEY/PLAY_ITEM/shuffle 状态默认值移入 `NH.playback.init`。
- Python 热键/退出/提示改走 `NH.app` facade。
- 修正 bootstrap 初始化顺序：先 player 状态，再 editor/快捷键。
- 新增 `99-boot.js`，确保所有模块加载完成后再执行 boot。
- 播放按钮/空格/全局媒体键在无播放源时从当前查看歌曲开始播放。

## [1.4.0] - 2026-11-30

### V2 收口

- 读取路径统一为 rows：V2、plain LRC、缓存歌词都先投影成 rows。
- LRC 编辑器改为 rows 模式加载和保存；缓存歌词翻译按时间对齐到 rows。
- 缓存落盘、导入、pick、改读音、重置读音改走 V2 写入。
- 删除 `/api/lrc` 的旧 save action；编辑器只走 save_rows。
- 读取入口统一为 `load_rows`；plain LRC 的 metadata/blank 顺序保持。
- 删除 `save_lyrics` / `LRC.save` / `LRC.load` / `body_rows` 兼容层；编辑器和 API 只走 rows。
- 删除 `/api/lrc save` 与前端 ROWS_MODE/旧 lines 分支。

## [1.3.5] - 2026-11-29

### 修复

- LRC 编辑器加载旧/缓存歌词时，带时间戳的作词/作曲 metadata 不再占用 compact 歌词下标，翻译与读音不再错位。

## [1.3.4] - 2026-11-29

### 歌词快照

- “恢复最初”改为“恢复快照”，只恢复最近时间戳快照，不回退 canonical 最初备份。
- 导入 / pick / 恢复 / 删除 / 冲突覆盖 / 重置读音都会在操作前生成快照。
- 快照按文件名时间戳排序，不再依赖被 `copy2` 保留的 mtime。
- 快照 mtime 改为创建时间；补 5 个上限、冲突覆盖、重置读音测试。

### 文档

- 修正 topics 的 MATCH_DONE、SoundTouch、AudioContext、V1、打包体积等过时内容。
- 修复歌词数据模型断链，新增 snapshot 专题。

## [1.3.3] - 2026-11-29

### 音频

- 原生音频 status 增加 engine 状态；播放中 engine 停止时不再假装播放，提示重新播放。
- 输出设备切换的自动 engine 重建暂缓并记入 TODO。
- NativeAudioEngine 请求增加 5 秒超时和 AbortController；切换源会取消旧请求。

### 播放 / 歌词

- 回退 rematch 候选正文预抓：候选列表只按元数据过滤，无时间轴候选重新进入列表，pick 时再校验。
- 增加普通 LRC 与 V2 的播放投影等价测试（行、时间、翻译、body、metadata）。

### 任务

- vocals job 取消失败时不再永久 canceling：runner 每轮检查取消标志，超过宽限期强制结束 job。

### 检查与文档

- check_js 补 04-native-audio / 07-playback，并校验 player.html 脚本顺序。
- 架构文档增加 NH 写入所有权表和隐式 import 审计；修正 ST_SPEED/ST_KEY 旧名称。
- 新增 `make check-release`，检查 dist 版本、helper、签名和 zip。
- 记录 CSP 必须保留 `unsafe-eval`（pywebview evaluate_js 依赖）。
- 删除已被新架构取代的 SoundTouch 原调闭环文档，修正旧路径引用。
- 删除工作区 `-pitch=2` 实验残留。

## [1.3.2] - 2026-11-29

### 修复

- nhlrc 只分 V2 / 其他文件：V1 和坏尾部按普通 LRC 读取正文；rows/restore 仍只接受 V2。
- 修复 V1 文件“曲库有歌词但打开报错”的不一致。
- 删除只写不读的 `LRC_CUR` / `NAV` / `DRAWN` / `VIEW_PHASES`。
- 删除不可达的 `MATCH_DONE` 状态转换。
- 清理 Makefile 的 SoundTouch 缓存命令，更新 README 版本和展示图。
- 文档补充“其他文件”细分；坏 V2 继续回退歌词缓存。

## [1.3.1] - 2026-11-29

### 修复

- 重新匹配时预抓候选正文，没有时间轴或不足 3 行的候选不再进入候选列表。

## [1.3.0] - 2026-11-29

### 音频

- 音频输出切换为 Swift native helper，WebAudio 不再是播放路径。
- 删除 SoundTouch 前端/后端、HTTP 接口、缓存清理、打包依赖和测试。
- Swift helper 使用 AVAudioEngine / AVAudioPlayerNode / AVAudioUnitTimePitch，
  支持播放、暂停、seek、音量、变速、变调和单句循环。
- 原生音频使用 sampleTime 计算当前位置，窗口隐藏/唤醒时 freeze + resync。
- helper 缺失、崩溃、超时、非法响应会分类上报，并只做一次恢复。
- 原生音频只接受 `/audio/<uid>`，不接受任意本地路径。
- 单句循环支持 lead-in：从当前位置继续播到句尾，再从循环起点循环。
- 循环中 seek 时循环窗口跟随目标平移；恢复播放时保留 rate/key/loop。
- seek 记录期望播放状态，连续拖动不会停在暂停；seek 超时/helper 错误会提示。

### 播放层

- 新增 `07-playback.js`：snapshot、currentSongTime、seekSong、play/pause/toggle、
  volume/muted、loop、transform、单 rAF 统一入口。
- 进度条、波形、快捷键和歌词行定位改走 Playback API。
- 删除旧 `seekPrecise` / `seekPlayback` 和旧 SoundTouch 播放分支。
- 修复 waitEvent 监听泄漏、seek 目标越界、无 rAF 环境报错。
- 补并发 seek、lead-in、监听清理、seek clamp、recover 状态回归测试。

### 打包与文档

- 打包时把 `momo-audio` 放入 `Contents/Helpers` 并单独签名。
- 收口 Swift 音频迁移文档，删除 SoundTouch 旧方案文档。
- 新增 Swift 播放收口审计、死代码审计和合盖唤醒 TODO。

## [1.2.12] - 2026-11-28

### 修复

- 打包脚本在 Developer ID 签名时启用
  `com.apple.runningboard.assertions.webkit` entitlement；
  ad-hoc 签名不携带 restricted entitlement，避免 AMFI 拒绝启动。
- 扩展 LRC API 的版本保护：`import_lrc`、`restore`、`delete`
  在已有 nhlrc 时同样必须携带 version。
- 音频上下文在 `suspended` / `interrupted` 时统一尝试恢复；
  窗口重新可见或获得焦点时，正在播放的音频会主动唤醒。
- 音频恢复成功/失败写入 `resume_attempt` / `resume_done` / `resume_failed` 日志。
- metadata 去重改为按“文本 + body 位置”，不同位置的同名标签不再互相吞掉。
- 减少音频生命周期日志：正常 focus/blur 不记录，
  `audio_not_running` 不再重复写入，visibility 仅在 AudioContext 非 running 时记录。

## [1.2.11] - 2026-11-27

### 修复

- 旧 `LRC.save` 路径的 body 映射排除 metadata 行，避免 metadata 位置错位。
- 移除 `LRC.save` 的隐式 `annotation_index` 参数；metadata 位置统一由内部 body 映射计算。
- `metadata` 列表已提供位置时，不再从 body 行重复写入同一 metadata。

## [1.2.10] - 2026-11-27

### 新增

- 歌单支持选中歌曲（可多选）后右键移动到其他歌单，
  移动到目标歌单末尾，不要求长距离拖拽。
- 右键移动支持悬停 100ms 展开二级菜单，以及 Shift+F10 / 方向键 / Enter 键盘操作。
- 移动或移除后聚焦源歌单的下一条，源歌单为空时聚焦标题。
- 歌曲列表增加“正在查看”小书标记；正在播放和正在查看是同一首时只保留播放标记。

### 修复

- 菜单关闭后不再把焦点强制拉回原歌曲。
- Tab 离开菜单时自动关闭菜单。
- 深色主题菜单悬停色更明显。

### 诊断

- 增加耗时日志：`api_slow`、`loop_lag`、`input_lag`、`http_slow`，
  记录慢请求、事件循环延迟、点击到下一帧延迟和服务端处理耗时。

## [1.2.9] - 2026-11-27

### 修复

- 统一 `api()` 的错误解析：HTTP 非 2xx 的 JSON 错误显示 `error` 文本，
  不再把整段 JSON 当 toast；409 仍作为冲突对象返回。

### 诊断

- 增加 AudioContext 创建、statechange、非 running、muted、
  window focus/blur、document visibilitychange 日志，便于定位后台播放静音。
- 音频生命周期日志包含 state / playing / muted / volume。

## [1.2.8] - 2026-11-27

### 新增

- 播放模式按钮增加当前模式小图标：列表循环 / 单曲循环 / 随机播放。

### 修复

- 已有 nhlrc 时，`/api/lrc` 的 `save` / `save_rows` 必须携带 version；
  缺失时返回 409，避免外部调用静默覆盖。
- README 的签名说明改为 ad-hoc 签名、未公证。


## [1.2.7] - 2026-11-27

### 新增

- 人声分离改为只在进入 LRC 编辑模式时自动触发；
  普通歌词页只同步 `vocals` 状态，不创建任务。
- `/api/song` payload 增加 `vocals` 状态，普通页可显示已有人声结果。

### 测试

- 覆盖普通页不启动人声分离、LRC 编辑页进入触发，
  以及 `none / queued / running / done / failed` 状态载荷。

## [1.2.6] - 2026-11-27

### 新增

- 普通歌词页支持 `Cmd+S` 将当前查看歌曲的缓存歌词保存为 nhlrc；
  不跟随正在播放歌曲，已在 nhlrc 时只提示不重写。
- 保存冲突时重新加载当前查看歌曲，不静默覆盖。
- 缓存歌词保存为 nhlrc 后重新加载当前查看歌曲，刷新 ruby/credits/LINES。

### 修复

- `Cmd+S` 现在可穿透按钮焦点，播放按钮获得焦点后仍能保存。
- 修复保存缓存歌词时 metadata 行被计入歌词下标，导致翻译整体错位。
- persist 遇到损坏/不可读的歌词文档时返回具体错误，不误报“没有可保存的歌词”。
- 补真实 cache → nhlrc 的集成测试。

## [1.2.5] - 2026-11-27

### 修复

- 歌词页重新显示 metadata 制作信息，但只作为顶部静态 credits；
  不进入上一句/下一句，也不参与高亮。
- LRC 编辑模式仍可编辑 metadata 行。
- 单曲 payload 增加 `credits`，歌词页按静态块渲染，不改变 `LINES` 索引。

## [1.2.4] - 2026-11-27

### 修复

- 统一 meta 行判定：标签行与 `作詞/作曲/編曲/Lyrics by` 等制作信息
  统一写入 `kind=metadata`。
- metadata 不进入播放、导航和高亮，但保留时间戳。
- 旧 doc 投影保留 metadata 的 `t`，避免旧导出丢失 `[mm:ss.xx]`。
- 补齐 `Lyrics by` / `Produced by` / `Composed by`。
- 前后端增加同一组 meta 规则一致性测试。

## [1.2.3] - 2026-11-26

### 新增

- 升降 key 快捷键：`-` 降半音，`=` / `+` 升半音。
- 快捷键帮助和 README 快捷键表同步。

### 修复

- 按钮获得焦点时，`-` / `=` / `[` / `]` 仍能生效。
- 升降 key 到 ±6 边界后不再重复发起生成。
- 无播放歌曲时升降 key 快捷键 no-op。

### 测试

- 覆盖 `=`、`+`、按钮焦点、边界和帮助面板内容。

## [1.2.2] - 2026-11-26

### 修复

- 无播放歌曲时禁用速度 / 升降 key 按钮，速度快捷键也 no-op。
- 隐藏的 rate range 改为 `step="any"`，修复 1.25× 被吸附成 1.2×、
  列表高亮与按钮不一致的问题。
- 速度档位统一为 10%：1.25 / 1.2 / 1.1 / ... / 0.5。

### 测试

- 覆盖无播放禁用、1.25 不吸附、速度快捷键边界。

## [1.2.1] - 2026-11-26

### 文档

- README 产品描述统一为视频封面版本：日语歌练习神器、本地日语歌曲播放器、
  振假名/罗马音、逐句跟练、速度调节/升降 key、LRC 编辑/对轴、波形图、人声分离。
- 更新视频封面：合并标题、调整字号与间距、恢复底部 macOS 说明。
- 替换 README 旧截图为当前播放界面与 LRC 编辑界面。

### 说明

- 本次仅文档与封面变更，未重新打包。

## [1.2.0] - 2026-11-26

### 新增

- 播放栏支持升降 key：`-6..+6` 半音，与速度合并生成同一份 SoundTouch 音频。
- key 与速度统一为按钮 + 向上滚动列表；当前项居中并高亮。
- 速度统一为 10% 档，`1.2×` 后直接 `1.25×`；快捷键同步。

### 文档

- README 更新升降 key 截图与播放栏说明。

## [1.1.2] - 2026-11-26

### 修复

- 长训读改为 trusted 来源显式 allow_long，I7 恢复 4× 限制。
- 批量导入先读取当前歌词版本，并传给导入校验。
- SoundTouch 生成失败返回 error_code，前端区分参数/歌曲/生成器问题。
- pyflakes 纳入基础依赖，`pip install -e .` 后可直接 `make test`。
- 补充音频 open 失败、热键部分注册/注销的回归测试。

## [1.1.1] - 2026-11-26

### 修复

- 歌词保存改为延迟索引落盘，自动保存间隔 5 秒。
- 刷新时移除已删除音频；人声缓存保留有效项并按 2GB LRU 淘汰。
- 损坏的索引/歌曲属性文件不再阻止启动。
- 破坏性覆盖保留时间戳快照；换歌词校验版本。
- 长训读、ヶ/ヵ、ヴ 行罗马音、非 BMP UTF-16 偏移修正。
- 匹配任务超时/异常不再误写 NO_MATCH；波形点击与框选修复。
- 页面 token 改 URL fragment 传递，配置只注入白名单；HTTP 并发上限 8。
- 音频流先 open 再发头；退出保存失败可重试/强制退出。
- 日志去注入、文件 0600；错误细节只进日志。
- 批量导入先读取当前歌词版本并传给导入校验。
- 长训读只对 trusted 来源显式 allow_long，I7 仍保留 4×。
- SoundTouch 错误返回 error_code，前端可区分参数/歌曲/生成器问题。

### 工程

- 全局热键支持部分注册、失败日志、注销和单 worker 回调。
- 打包版本从 pyproject 注入，加入 LICENSE/THIRD_PARTY_NOTICES，支持
  `MOMO_CODESIGN_IDENTITY` / `MOMO_NOTARY_PROFILE`。
- JS 检查增加重复导出检查；Python 检查加入 pyflakes（dev 依赖）。

## [1.1.0] - 2026-11-25

### 新增

- SoundTouch 原调变速：
  - 0.50–1.25× 自动生成并播放保持原调的音频。
  - 回到 1.0× 自动切回原曲。
  - 真正切换播放歌曲时速度回到 1.00×。
  - 歌词、波形、循环、seek 按处理后的时间轴映射。
  - 生成失败回到上一个有效速度。
  - 切歌/回 1.0× 会取消后台生成。
- thin / full 都内置 `soundstretch` 和 `libSoundTouch`，full 内置 ffmpeg。
- 第三方许可证与 `THIRD_PARTY_NOTICES.md`。

### 修复

- 退出应用时取消 SoundTouch 子进程。
- 损坏的 SoundTouch 缓存会删除并重建，前端失败时回退原曲。
- `/audio?st=` 只读取缓存，不再隐式触发生成。
- SoundTouch 生成、取消、缓存、启动清理和失败增加诊断日志。

### 测试

- 时间映射、切歌竞态、失败回滚、取消、缓存校验、启动清理、
  非 1.0× 单句循环、连续 seek、音频 Range 覆盖。

## [1.0.1] - 2026-11-24

### 新增

- 快捷键 `B`：回到正在播放歌曲，只切换查看页面，不改变播放状态。

### 文档

- 快捷键帮助和 README 同步补充 `B`。

## [1.0.0] - 2026-11-24

首个正式版本。

### 播放

- 本地音频播放，支持播放 / 暂停、拖动、倍速和逐句高亮。
- 播放模式：列表循环、单曲循环、随机播放。
- 随机播放一轮内不重复。
- 查看歌曲与正在播放歌曲分离：
  - 正在查看播放歌曲时，上一首/下一首跟随页面。
  - 查看另一首时，只切换播放源，页面保持不动。
- 单句循环。
- 关闭窗口后继续播放。
- 全局快捷键：上一首、下一首、播放/暂停。

### 歌词与注音

- 振假名、罗马音、翻译。
- 逐句读音编辑。
- 网易云歌词自动匹配、手动重新匹配。
- 外部普通 LRC 导入时清理无意义的倒序空行，保留有序空行、无时间空行和 metadata。
- nhlrc 单一行模型：
  - `lyric` / `blank` / `metadata` 统一为 rows。
  - 使用稳定的行身份 `lid` 和 token 身份 `tid`。
  - 播放视图按时间从 rows 派生，同时间按文档顺序。

### LRC 编辑

- 时间轴编辑，写入前检查前后行时间顺序：
  - 允许相同时间。
  - 拒绝倒序，并恢复旧值。
- 拆行、合并行、多选删除。
- 撤销 / 重做。
- 翻译列默认开启，翻译修改可撤销。
- IME 组合输入结束后再写模型，避免日语输入中间态破坏 token。
- 自动保存、保存队列、版本冲突处理。
- 冲突时可选重新加载、本地覆盖或取消。
- 导入 / 导出、备份、恢复最初、禁用歌词。

### 曲库

- 歌单管理。
- 导入音乐。
- 导入音乐 + 本地 LRC。
- 已有 nhlrc 优先。
- 整体偏移。

### 人声

- 人声分离与纯音乐判定。
- 人声轨波形。
- 任务取消。

### 稳定性

- 单实例锁，避免第二个实例写日志或清理人声缓存。
- 配置校验；损坏配置先备份为 `config.json.bad-*`。
- 日志轮转与运行时大小轮转。
- 退出前保存 LRC 草稿。
- 修复播放时波形完全静止的问题。
- 修复大小写不敏感的 HTTP Range 请求。
- 清理生产代码和测试中的死代码、未使用导入。

### 打包

- macOS PyInstaller onedir。
- 只构建两个版本：
  - `thin`：外部 demucs / ffmpeg。
  - `full`：内置 demucs + torch + ffmpeg。
- full 构建时检查 ffmpeg：
  - `MOMO_FFMPEG`
  - `PATH`
  - `/opt/homebrew/bin`
  - `/usr/local/bin`
- 构建脚本生成 zip、sha256 和 `dist/VERSIONS.txt`。
- 源码仓库直接提供运行时词典表：
  - `data/tables/jmdict_*.json`
  - `data/corpus/ndl_reading_stats.json`
- 下载源码后不需要再下载 JMdict 或重建表。

### 文档与许可证

- 增加架构、打包、歌词格式、LRC 编辑、播放状态、音频、曲库、HTTP API、人声任务等专题文档。
- 使用 MIT License。
- 统一 nhlrc 术语：不再区分 V1 / V2，`"v": 2` 只是内部格式标记。
- README 更新源码运行、构建、验证和文档入口。

### 已知限制

- 只提供 Apple Silicon（arm64）构建。
- 暂不支持 Intel / universal2。
- 未签名 / 未公证，换机器可能被 Gatekeeper 拦截。
- 没有自动更新。
- 歌词来源目前只有网易云。
- full 首次人声分离需要下载模型。
- thin 需要外部安装 demucs / ffmpeg。
