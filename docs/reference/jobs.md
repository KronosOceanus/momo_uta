# 异步任务 runtime

正式页面通过 `POST /api/jobs` 启动耗时任务，通过 `GET /api/jobs/<id>` 轮询。`service.jobs` 按 `kind` 接入业务执行器，`core.jobs` 管理进程内任务表、复用、活动名额和终态。LRC 保存会话和原生音频命令队列继续管理各自的顺序。 [本机 HTTP API](http-api.md) · [运行时实现](../../src/momo_player/core/jobs.py) · [执行器编排](../../src/momo_player/service/jobs.py)

## 生命周期与所有权

- `queued`、`running`、`canceling` 占用活动名额。runner 结束并发布 `done`、`failed` 或 `canceled` 后释放名额。终态快照受 `jobs.keep_done` 保留规则约束，重启清空任务表。
- `stage` 表示执行器阶段，可能与 `state` 不同。例如 job 已 `running` 时，人声执行器仍可处于 `queued`。进入 `canceling` 后忽略执行器的阶段更新，发布终态时 `stage` 与 `state` 一致。
- `rematch` 和 `pick` 每次创建独立 ID，同一首歌上的任务也可分别取消。候选展示时捕获 `pick` 所需歌词版本。切歌或交互失效时，页面作废本次结果并可取消自己持有的任务，包含创建回执迟到的情况。
- `vocals` 和 `match` 按 `uid`、`waveform` 按声音文件版本键、`rebuild` 按全局曲库键复用 `queued` 或 `running` 的任务。复用在检查名额前执行。页面离开当前上下文、观察请求失败或用完本地等待预算时，停止自己的等待或忽略迟到结果，不取消共享任务。向共享 ID 显式发送取消会影响所有等待者。HTTP `cancel_all` 只覆盖 `vocals`。

## 执行器与默认预算

| 类型 | 阶段与业务边界 | 默认上限 |
|---|---|---|
| `rematch` | `searching`。默认搜索和筛选网易云候选元数据；QQ 适配器保留为备用，页面不提供入口。整体共用取消信号与截止时间，候选正文留到 `pick` 获取。 | 2 项，30 秒 |
| `pick` | `fetching`、`validating`、`saving`。抓取正文与译文，在单曲写入锁中重查展示时版本，再备份并替换 nhlrc。 | 2 项，20 秒 |
| `waveform` | `waiting`、`decoding`、`committing`。缓存已存在时可直接结束。未命中时执行解码，按实际音源、文件版本和解码参数发布缓存。job 只返回读取缓存所需的引用。 | 2 项，60 秒，含等待名额 |
| `vocals` | 外层 job 镜像 VOC 队列和执行阶段。实际分离串行，按执行票据等待对应任务完成收尾。 | 2 个活动 job。排队上限 600 秒，出队时检查。每个 demucs 或 ffmpeg 子进程上限 600 秒。 |
| `match` | `searching`、`fetching`、`saving`。自动搜索并验证正文，在歌词缓存和曲库状态更新前检查取消及截止时间。正常结果可为无匹配、无可用歌词或歌词已禁用。 | 4 项，60 秒 |
| `rebuild` | `scanning`、`committing`。扫描阶段暂存索引数据，进入提交后更新和裁剪索引并发布曲库。无缺失时可直接结束。 | 1 项，120 秒 |

默认值见[默认配置](../../config/defaults.json)。人声队列和缓存细节见[人声分离任务](vocals-jobs.md)。

## 取消、提交和超时

- 取消幂等。运行时在同一任务锁下裁决取消请求、进入不可逆提交和发布终态。取消先被接受时，执行器在检查点退出并完成清理，随后发布 `canceled`。执行器退出前保持 `canceling` 并继续占用名额。
- 进入提交前检查取消和截止时间。写入边界一旦通过，取消请求返回当前快照，任务按实际写入结果结束。`stage` 是执行阶段提示，提交相关阶段可以包含仍可取消的准备工作。
- 运行预算由单调时钟计算。带预算的歌词网络请求由受监督的 `curl` 子进程执行，每次请求同时受自身限时和任务剩余时间约束。波形等待和解码在检查点使用剩余预算，超时或取消后终止并回收解码进程。人声按自身队列及子进程规则运行。
- 截止时间约束可检查的工作和受监督的子进程。阻塞的本机文件系统调用（如目录遍历、文件读取、锁等待、`fsync`）仍可能超过预算，线程只能在调用返回后的检查点响应。进入提交后，备份、索引写入和刷新也可能超过预算，已提交的写入按实际结果收束。页面等待预算独立于后端终态，超时后仍可能看到任务清理中或提交中。

桌面应用退出时停止接纳任务，通知未提交的任务取消。取消清理有 5 秒等待预算；已经进入不可逆提交的任务不受该预算约束，必须结束后应用才能刷新索引并释放单实例锁。阻塞的本机写入可能延迟退出。

## 同步等待与 pending

同步兼容入口（`/api/pick`、`/api/pl match`、`/api/pl library_rebuild`）复用 job 执行器，但只等待有限时间。

- 一旦任务进入不可逆提交门，等待者立即唤醒；若提交仍在执行，返回 `ok:true`、`pending:true`、`job_id` 和 `stage`，不必等满同步等待预算。后台任务继续执行，调用方必须用 `GET /api/jobs/<job_id>` 读取终态。
- 若等待预算先到、任务尚未进入提交，取消该 job 并返回超时错误。
- pending 不是最终成功；最终计数、歌词行数或版本冲突以 job 终态为准。

## 结果与错误

`error` 用于展示和诊断，调用方以 `state` 和 `error_code` 分支。`done` 的 `result` 按任务类型定义。`canceled` 的 `result` 为 `null`。已分类的失败可携带结果，例如 `pick` 的版本冲突携带当前文档版本。未分类异常的 `error_code` 可为 `null`。 [请求及响应字段](http-api.md#29-apijobs)

| 情形 | 状态或响应 |
|---|---|
| 已受理取消并完成清理 | `canceled` / `canceled` |
| 执行预算用尽 | `failed` / `timeout` |
| 歌词网络请求失败 | `failed` / `network_error` |
| `pick` 的展示时歌词版本过期 | `failed` / `version_conflict`，`result` 含 `conflict:true` 和当前版本 |
| `pick` 候选正文无可用时间轴或歌词不足 | `failed` / `invalid_lyrics` |
| 波形实际音源或文件版本已变 | `failed` / `audio_changed` |
| 活动名额已满且无法复用 | 创建请求 HTTP `429` / `job_busy` |
