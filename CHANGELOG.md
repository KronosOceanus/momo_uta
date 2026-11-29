# Changelog

## [Unreleased]

### 新增

- 新增 Swift 原生音频 helper POC：通过 `/api/native_audio` 播放本地音频，
  绕过 WebKit 后台媒体挂起；默认关闭，配置项 `player.ui.native_audio`。
- 原生音频前端增加 currentTime 插值，波形播放头从 10Hz 状态轮询提升到逐帧估算。
- 原生音频前端增加 loadSeq / playSeq；切歌、暂停和旧加载响应不会覆盖当前歌曲。
- 原生音频失败改为分类错误：helper 缺失/崩溃/超时会提示并只恢复一次；
  恢复时重新 load、seek 到原时间并按原状态续播，不回退 WebAudio。
- Swift 原生音频改用 AVAudioPlayerNode 的 render time 计算 currentTime，
  状态读写走串行队列；不再使用 Date 作为时间源。
- Swift helper 指定 macOS 12 deployment target，与 app 的最低系统版本保持一致。
- 播放时用 requestAnimationFrame 刷新播放条；进度条和时间文字不再只有 10Hz。
- NativeAudioEngine 标记为 native；可见性变化不再写 WebAudio 的
  `audio_lifecycle` 误报日志，native 错误只走 error/recovered。
- Swift helper IPC 回传请求 id；Python 校验不匹配响应并重建 helper，
  避免迟到/错配响应污染播放状态。
- helper stderr 由后台线程排空并写入 app.log，AVAudioEngine/解码诊断不再丢失。
- Swift helper 增加 AVAudioUnitTimePitch；native 模式下速度/key 直接实时处理，
  不再生成 SoundTouch WAV。
- Swift helper 增加原生单句循环（scheduleBuffer .loops）；native 模式不再依赖 JS
  轮询边界，循环边界按音频帧。
- `/api/native_audio` 的 src 只接受 `/audio/<uid>`，不再允许任意本地路径。
- 播放 seek 记录用户期望播放状态，连续拖动进度条不会把播放留在暂停。
- native 音频 reload/recover 后重新应用 rate/key/loop，避免 UI 与 helper 状态不一致。
- seek 超时和 helper 错误会记录日志并提示；旧 seek 被取消时保持静默。
- play / pause / toggle / volume / muted 收口到 Playback API，UI 不再直接写 transport。
- 单句循环中 seek 时循环窗口跟随目标位置平移，目标位置生效。
- 单句循环支持 lead-in：从当前位置继续播到句尾，再从当前循环起点循环，不会点开就跳回句首。
- 修复 Python bridge 丢失 loop 的 `from` 参数，开启循环时能真正从当前位置 lead-in。
- seek 的 waitEvent 正确移除监听和定时器，目标按 duration clamp，ticker 兼容无 rAF 环境。
- 补 lead-in 参数、seek 监听清理、seek 超时清理、seek clamp 回归测试。
- 收口迁移文档，删除 SoundTouch 旧方案文档，历史审查加过时说明。
- 删除播放/原生音频桥的确认死代码，recover loop 恢复崩溃前位置。
- 删除无消费方的 `canplay_wait_ms` / `speed_step` 配置。
- 新增 `07-playback.js`：播放快照、统一 seek、进度/波形共用一个 rAF；
  进度条、波形、快捷键和歌词行定位改走 Playback API。
- 删除旧 `seekPrecise/seekPlayback`，seek 完整收口到 `07-playback.seekSong`。
- 删除 SoundTouch 后端、HTTP 接口、前端分支、缓存清理、打包依赖和测试。
- 删除 SoundTouch 前端播放分支、Python service/routes、缓存清理和打包依赖。
- Swift helper 在 quit/EOF 时显式停止 engine 并结束 activity。
- 默认启用 native_audio；移除 WebAudio AudioEngine，音频输出只走 Swift helper。
- 删除未使用的 `GET /api/native_audio`，只保留 POST 动作入口。
- 波形拆成静态 peaks 缓存层 + 动态播放头，并将重绘节奏从 32ms 调整为 16ms。
- 波形静态层增加左右各一屏 overscan；跟随播放时只平移裁剪，
  不再每帧重画 peaks，修复跟随失效。
- 波形点击改用当前屏幕窗口映射，并在播放帧更新 `NH.DRAWN`；
  跟随中点击不再按静态缓存窗口计算，避免 seek 位置偏移。
- 原生音频在窗口隐藏/系统唤醒时冻结插值并立即 status 重新同步，
  避免合盖后进度条和波形时间跳变；插值超过 0.8s 不再外推。
- 新增 `native/momo-audio` Swift 音频引擎、IPC、Python bridge 和前端 facade。
- 打包时把 `momo-audio` 放入 `Contents/Helpers` 并单独签名。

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
