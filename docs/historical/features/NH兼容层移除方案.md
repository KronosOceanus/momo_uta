> 已完成的迁移方案。文中 `window.NH`、`installX(NH)` 是迁移前基线；当前实现见 [项目契约](../../契约.md) 和 [前端模块化实施记录](../../implementation/前端模块化实施记录.md)。

# NH 兼容层移除方案

> 范围：桃歌桌面播放器前端，不涉及后端 API、歌词数据格式或 V2-only 迁移。
>
> 迁移基线是 `refactor/nh-owner` 分支的首轮 ESM 版本。功能模块当时仍以 `installX(NH)` 接收共享运行时，桌面宿主和演示驱动通过 `window.NH` 使用外部接口。本轮先迁走两个外部消费者，再移除内部运行时。落地结构与验证见 [前端模块化实施记录](<../../implementation/前端模块化实施记录.md>)。

## 1. 目标与非目标

以模块依赖、命令调用和桌面桥的边界作为架构验收标准。文件按功能职责划分，数量由实现需要决定。

1. **功能模块只接收自身用到的依赖。**用 ESM 导入或在组装时传入具体能力，移除 `installX(NH)` 和整份共享运行时注入。
2. **模块通过明确的接口调用命令。**状态由各自的 owner 管理，跨领域流程由应用工作流协调。移除模块间 `NH.*` 命令查找和调用。
3. **全局桥只服务桌面宿主。**迁移期间将 `window.NH` 收窄到宿主命令，最后切换到 `window.MomoApp` 并删除 `window.NH`。宿主桥只暴露宿主所需的命令。演示驱动使用独立的受限接口或 ESM。

目标结构：

```text
player.html
  └─ app.js                         唯一页面组合根
      ├─ workflows.js               切歌、标注重置、退出保存
      ├─ lyrics/*                   viewed document、reader、timeline
      ├─ editor/*                   V2 draft、编辑命令、保存/冲突
      ├─ playback/*                 playing source、transport、native audio
      ├─ library.js                 曲库和歌单
      ├─ waveform.js                波形与视口
      ├─ vocals.js                  人声任务
      └─ platform/*                 HTTP、desktop bridge

window.MomoApp                     Python 桌面宿主最小边界
window.__MOMO_DEMO_API__           可选的只读/控制受限演示边界
```

非目标：不机械地消灭所有对象或跨模块调用，不更改服务端 API，不更改原生 Swift 音频协议，不在同一阶段重写 UI，不要求马上移除 `window.__CFG` 等与 NH 兼容层无关的启动配置。

## 2. 两层 NH 必须分别处理

### 2.1 模块内核 NH

`installX(NH)` 让模块得到整份共享运行时。即使状态读属性是 getter，这仍导致隐式依赖、命令互相查找、初始化次序难以看见。它是首要消除对象。

### 2.2 浏览器全局与迁移期消费者

最终 `window.MomoApp` 只服务 Python 桌面宿主；最终 `window.__MOMO_DEMO_API__`（若仍需要）单独服务 demo。二者是独立契约，不共用一个暴露完整状态的 facade。迁移前 Python 主要调用 `NH.app.*`；demo 读取 `NH.LIB`、`NH.S`、`NH.LINES`、播放摘要及 timeline query。

迁移期间可以保留窄的 legacy adapter，专供尚未切换的 Python 或 demo 消费点。它从 owner 的 selector 读取临时数据，功能模块经显式端口接入。本分支先上线两套新接口并迁移消费者，再删除 `window.NH` 和内部共享对象。

## 3. 目标依赖规则

1. `app.js` 是唯一组合根：构造状态 owner 和服务，连接事件/命令，不承载领域规则。
2. 功能模块从其 ESM owner 导入命令或由组合根传入最小依赖对象；不接收整个应用运行时。
3. 状态所有者只暴露必要的只读 selector 与操作命令；不得返回可被外部修改的内部数组、Set、Map 或行对象。必要时返回浅/深副本或只读 DTO。
4. 跨领域流程放在 `app.js` 或专用的 [workflows.js](<../../../src/momo_player/static/workflows.js>) 中。例如“离开 LRC → flush → 验证 load token → 取新文档 → 提交查看文档 → 需要时换音源”是工作流，不由 editor 或 reader 私自启动不透明的跨域调用。
5. UI 事件只调用本功能的命令/应用工作流，不读其他功能的私有状态。播放状态、查看文档和草稿版本始终独立。
6. 单向依赖：`app/workflows → feature owners → platform primitives`。功能 owner 不依赖组合根，不相互 import DOM 实例；跨 owner 合作通过显式 ports 或工作流完成。
7. 不新建另一个可变全局包罗万象对象（例如把 NH 改名成 `app` 或 `services` 而保留全部动态属性）。

期望的装配形态（示意）：

```js
const viewedDocument = createViewedDocument({api, session});
const editor = createEditor({api, currentDocument: viewedDocument.snapshot});
const playback = createPlayback({nativeAudio, library, timeline: viewedDocument.timeline});
const workflows = createWorkflows({viewedDocument, editor, playback});
mountReader({root, document: viewedDocument, playback, editor});
mountEditor({root, editor, waveforms, workflows});
const host = createDesktopBridge({workflows, editor, playback});
```

命名可在实施时调整，重点是依赖可见且最小，不是规定文件名或框架。

## 4. 具体所有权边界

| Owner | 私有状态 | 对外最小操作/查询 |
| --- | --- | --- |
| viewed document | 当前歌曲、歌词行、credit、当前行、查看模式、offset、加载/匹配阶段、请求代次 | `snapshot()`、`load(ref)`（或由 workflow 调用 `fetch/commit`）、`setMode()`、`selectLine()`、`currentRequest()` |
| editor | 草稿行、行/词元 ID、选区、撤销/重做、dirty、conflict、baseVersion、generation、保存队列 | `open(uid)`、`flush()`、`save()`、`isDirty()`、`hasConflict()`；读行数据用 DTO |
| playback | 当前音源 UID/item/generation、播放模式、shuffle、逐句循环、速度/音高 | `loadSource(item)`、`play/pause/seek`、`snapshot()`、播放命令 |
| library | 列表、选择范围、排序和拖放交互状态 | `snapshot()`、选择/移动/刷新命令 |
| waveform | 波形数据、每歌时间定位、视窗/缩放/跟随、编辑标记 | `load(uid)`、`setPosition()`、`mark()`、`snapshot()`、`draw()` |
| vocals | 人声任务和状态 | `showSong(uid)`、`start(uid)`、`hasAudio(uid)`、`snapshot()` |
| UI/platform | Toast/confirm、HTTP、desktop API 获取 | `ui.*` / `api.*` / `desktopApi()`；不持有领域状态 |

纯函数继续放在无状态 ESM 模块，比如时间线的 `lineT`、`navItems`、V2 行变换。纯函数不应因此包装进全局服务。

## 5. 阶段和迁移步骤

### 阶段 0：守住当前契约，建立可验证基线

- 固定现有 `window.NH.app` 的宿主消费点清单、demo 的消费点清单和启动顺序。
- 为桌面桥、模块图及其无循环规则加架构断言；给桌面宿主 mock 单元测试。
- 已有切歌保留音源、编辑 flush 失败阻止切换、迟到响应不覆盖新会话等回归继续作为迁移门禁。
- 每个小步骤运行 `make arch`、相关 Node 测试；收口批次运行 `make test` 和 WKWebView 冒烟。

验收：迁移前后桥接和关键异步语义均被测试固定；没有借机改后端或更换用户数据。

### 阶段 1：清点状态读别名与 owner 写入点

- 以目录/模块为批次，先迁 `lyrics/document`、`editor`、`playback/player`、`library`、`waveform`、`vocals`。
- 先分别清点 runtime alias 的读取点，以及各 owner 内部真实状态写入点；不要把 getter alias 当成写入位置。
- 迁移基线中的 `expose` 定义的是只读 getter；view、draft、playing、library 各 owner 内部持有实际写入。读端从 `NH.S`、`NH.LINES` 等转为窄 selector/DTO；状态写入继续由 owner 自己完成，并用命令对外修改。
- 删除生产入口中的 `featureStateForTests`、`draftForTests`、`draftFields` 等 live owner/内部映射导出；测试不通过另一模块 import 或修改生产实例的内部 owner。
- 单测通过 owner 构造器和 fake ports 测行为；集成测试装配真实 owner，只观测公开命令、结果和 UI，不 import/修改生产 runtime。测试夹具用测试侧的 VM 加载器注入独立 owner 状态与假端口，生产入口不导出实例。
- 每迁一域就删该域的 runtime alias；未迁移消费者所需的字段在 legacy adapter 中只读映射 owner selector，不进入内部模块依赖。

验收：生产 `app.js` 不再导出 `featureStateForTests` 等 live owner 或 backing store/字段映射；未迁移旧消费者只经 legacy adapter 读取 owner selector；模块外快照的更改不会反写 owner。

### Selector / snapshot 的性能规则

- 高频播放 tick、波形绘制或每帧 UI 更新路径，只使用 primitive 或小型稳定值 selector（例如 `currentTime()`、`playingUid()`、`currentLine()`、`isPlaying()`）；禁止在这些调用中深拷贝歌词、歌单或草稿。
- 大数据 DTO / 完整快照（例如 `snapshotLyrics()`、`snapshotLibrary()`、`snapshotDraft()`）只用于低频操作，如初始化/文档切换、demo、调试、跨桥请求、测试；明确快照的创建频率和大小。
- 视图确需一组行数据时，在文档/草稿 revision 改变时创建快照或用 selector 逐项读取；播放 tick 只传当前行 primitive/index，不重新序列化整份文档。

### 阶段 2：把模块间 NH 动态查找改成显式端口

优先拆分边界模糊、依赖密集的地方：

- `playback/player.js` 拆成播放状态与编排、UI/事件装配、时间线查询消费。保留 `playback/controller.js` 作为明确的输送控制 owner。
- `editor/view.js` 与 `editor/session.js` 共享的 draft 只能经 editor facade；document/view/workflow 之间不互相写领域状态。
- `lyrics/document.js` 仅拥有查看文档；阅读 DOM 独立 mount，跨“确认离开编辑、加载、提交、预载”由 app workflow 协调。
- waveform 从查看文档、编辑器、播放 owner 收到 selector/回调，不再查询任意 `NH.*`。
- 删除旧的 `platform/host.js` 安装器。组合根负责启动，桌面门面接收已建成的具名命令。

逐步把 `installX(NH)` 收敛成 `createX(deps)` / `mountX(deps)`。避免把整个依赖对象继续叫 NH；每个调用点依赖的对象字段必须有类型/注释或测试可检查。

验收：生产功能模块不包含 `NH` 参数和 `NH.*` 动态访问；依赖图单向无环；DOM listener 所属功能明确。

### Mount 与 DOM 生命周期规则

- 独立状态 owner 不直接查 `document`、全局选择器或绑定 DOM listener；交互由对应 view/mount 层执行。单页面静态 UI 可以由组合根提供 DOM 端口并按页面生命周期 mount。
- `app.js` 在页面生命周期内仅调用一次组合/启动入口；重复 boot 必须幂等，不能重复注册事件。
- 可重挂载的 `mountX()` 返回 `{destroy()}`，清理其注册的 listener、observer、timer 和订阅；destroy 后可安全再次 mount。
- 对明确随页面创建一次且不支持重新挂载的静态 UI，可以由组合根保证单次调用，不必为其引入复杂状态；但在实施记录中说明其生命周期。

### 阶段 3：收口应用工作流与命令

- 将 `runtime.load` 中的保存/验证/提交/加载音源逻辑提炼为具名 `switchViewedSong` 工作流，统一返回布尔结果。完成当前文档加载时为 `true`，取消、保存失败、请求过期或加载失败时为 `false`。
- 将 rematch/pick、persist/refresh、读音编辑等跨 await 操作改为捕获 uid + 请求代次的用例函数；每个副作用点前验证仍为当前会话。
- 让“查看另一首不换音源”与“显式播放才换 source”的规则只在 workflow/player owner 中定义，UI 不自行判断多处状态组合。
- 给工作流写真实 owner 装配的集成测试，避免 tests 依赖拼接旧脚本或在通用 runtime 上挂大量别名。

验收：跨域命令可以从组合根读懂，特定用户动作只触发一个 workflow；无重复的会话/dirty/version 决策。

### 阶段 4：迁移 demo，替换桌面桥全局

迁移前桌面 Python 直接 evaluate 以下入口：后台保存 flush、媒体上一首/下一首/播放暂停、done/toast、退出 flush/确认。demo 使用 `NH.LIB`、`NH.S`、`NH.LINES`、`NH.loop`、`NH.au`、timeline 函数和 `NH.load`。需分别迁移：

1. Python 只调用 `window.MomoApp`，其方法白名单为 `done(message)`、`prepareBackgroundFlush()`、`prepareShutdown()`、`mediaPrev()`、`mediaNext()`、`mediaToggle()`。所有 evaluate 调用用单一 helper 构造/校验，不接受任意方法路径或内存对象访问。
2. demo 只调用独立的 `window.__MOMO_DEMO_API__`。演示驱动通过 `momo:request-demo-api` 按需请求。曲库查询返回必要的摘要 DTO，不返回可变歌曲、歌词行、播放状态对象；audio 与 timeline 只公开演示步骤需要的有限命令/query。
3. 迁移期 `window.NH` legacy adapter 保持为第三个独立接口，仅供尚未迁移的旧消费者使用；禁止内部模块引用。Python 与 demo 迁完各自接口后，才删除 legacy adapter。
4. 桌面桥和 demo 各自通过白名单方法访问所需能力。日常启动只发布桌面桥。
5. 固定 bridge 对象身份：在 app boot 前安装一次冻结的 `window.MomoApp` bridge，之后不替换整个对象；内部实现就绪时只绑定其闭包转发目标。调用者即使提前保存引用，也不会拿到过期 stub。
6. readiness 按方法规定，不能把“未就绪”统一解释成 `false`：
   - `prepareShutdown(): Promise<boolean>`：未绑定时最多等 4 秒。准备流程明确返回 `true` 才确认可退出，超时或失败返回 `false`。
   - `prepareBackgroundFlush(): Promise<boolean>`：boot 未就绪时按“尚无可保存页面状态”返回成功；boot 后返回真实 flush 结果。
   - `mediaPrev` / `mediaNext` / `mediaToggle`：未就绪时 no-op，就绪后派发命令。
7. Python 通过 `evaluate_js` 执行 `void` 异步函数。该函数等待 `prepareShutdown()` 并调用 `shutdown_ready(ok, attempt)`。Python 以匹配本次 `attempt` 的回调和 5 秒等待上限为准。失败或超时取消本次退出并提示，连续三次失败保留强退路径。
8. 用 bridge 测试覆盖：页面加载早期调用、boot 超时、正常 flush、flush 失败、重复调用、退出回调与 timeout；过渡期测试断言旧 `window.NH` 最终未定义。

验收：应用内不读 `window.NH`；Python 不再生成 `NH.*` evaluate 字符串；demo 不再访问领域状态对象；页面唯一外部宿主 API 是窄的 `window.MomoApp`，demo API 若存在则单独、可选。

### 阶段 5：删除临时适配器和文档收口

- 删除应用内 `runtime`/alias 暴露、过渡代理和 legacy test globals。
- owner 单测用构造器和 fake ports；集成测试只通过公开命令、返回值和 DOM 行为检查，不能 import 生产 runtime 的 live owner 或测试专用 live export。测试 harness 不在 VM 全局复制 runtime 字段。
- `check_js.py` 加静态规则：生产代码禁止 `NH` 标识符/`window.NH`，只允许 app 发布的 `window.MomoApp` 和规定的 demo namespace；检查未列出的跨域 import。
- 更新开发架构图、host 契约和故障处理说明。

最终验收：

- `player.html` 只有一个 ESM app 入口。
- 生产前端没有 `NH` 内核、`installX(NH)`、runtime 状态别名或 `window.NH`。
- 状态每域唯一 owner；跨域行为只走显式依赖或 app workflow。
- Python host 和 demo 的能力由冻结、窄、可测的独立接口提供；迁移期 legacy adapter 已删除。
- `make test`、WKWebView 冒烟、桌面 bridge 单测通过；无新增后端/用户文件差异。

## 6. 本次审计出的主要 NH 族群

- **查看状态/请求**：`S`、`LINES`、`CREDITS`、`CUR`、`VIEW_MODE`、`OFFSET`、`NO_MATCH`、`VSTATE`、`REQ`、`session`、`viewDispatch`。
- **编辑草稿/操作**：`editor.*`、`EROWS`/dirty/conflict/version 相关测试兼容别名、`saveLrc`、`flushLrc`、`openLrcEditor`、`lrcPayload`、`mergeSavedIds`、`snapshot` 等。
- **播放/音源**：`PLAYING_UID`、`PLAY_ITEM`、`loop`、`LOOP_ROW`、速率/调性/队列字段、`au`、`playback.*`、`seekIdx`、`playLine`、`stepSong`。
- **曲库/歌单**：`LIB`、`PLS` 和选择/拖动字段，`library.*`、`loadLib`、`selectSongRange` 等。
- **波形/人声/UI**：`WAVE`、定位/viewport、vocals task fields、toast/confirm/lock、HTTP/error reporting、theme/shell。
- **宿主契约**：Python 中 `NH.app.*` 调用；demo 中对 `NH.*` 的只读和控制访问。这些是外部消费者，不应由内部模块去依赖。

这些族群刻画迁移范围，不能直接当自动替换清单；以使用点、写入点和调用后的异步副作用逐项迁移。

## 7. 主要风险与处置

- **把 NH 改名造成“换皮全局”**：禁止；接口必须按 domain 拆分，依赖最小且静态可见。
- **view 与 draft 混淆**：view document 的 version 和 draft baseVersion、generation 不合并；回执只修改捕获会话。
- **音频行为意外回归**：保持 viewed song 与 playing source 独立，单独回归播放 A 时查看 B、显式播放 B、loop/source generation。
- **桌面退出语义丢失**：`prepareShutdown()` 失败必须回报 false；宿主以带本次尝试编号的回调和 5 秒等待上限处理结果。
- **演示接口重新暴露内核**：只给演示脚本提供具体步骤所需能力，禁止返回 runtime、owner 或可变内部状态。
- **ESM 初始化时序/循环**：模块顶层只定义/构造，不隐式启动跨域流程；boot 顺序由 app 组合根控制，静态检查禁止循环依赖。
- **重构太大难以定位**：每阶段独立提交前验证；一次只迁一个状态域或一个 host 消费者，先保持接口语义，再删旧桥。

## 8. 本分支实施顺序

1. 建立单一 ESM 入口和依赖图检查，明确查看、播放和草稿的所有权。
2. 迁移 Python 到 `MomoApp`，迁移 demo 到按请求发布的演示接口，删除旧全局。
3. 各域切换到显式工厂和 selector。组合根连接跨域流程，移除内部安装器、状态别名和生产测试导出。
4. 将测试迁到独立 owner 夹具，追加模块边界检查。运行 `make test` 与真实 WKWebView 冒烟。
