# 本机 HTTP API

> 本机桌面应用使用，只绑定 127.0.0.1。
> 需要 `X-Momo-Token`；页面 token 通过 URL fragment 传递，不出现在 HTML 里。
> 总线和分层见 [architecture](../architecture.md)。
> 2026-12-23：已实施只播伴奏的 `/audio` source 参数及 vocals 新字段，见[只播伴奏实施方案](../historical/features/只播伴奏实施方案-2026-12-23.md)。

`/api/vocals/model` 保留 `available / reason / modelState`。前端由明确的布尔值映射 `available / unavailable`，未确认时为 `unknown`；网络失败不是 `no_demucs`，模型预取状态不决定环境能力。

## 0. 基本约定

```text
服务绑定 127.0.0.1 的随机端口
桌面壳启动服务
前端通过相对路径 /api/* 调用
API/音频请求带 X-Momo-Token
HTTP 默认最多 8 个并发 handler，超限 503
```

```text
JSON 请求：Content-Type: application/json
JSON 响应：除特别说明外，统一带 ok
```

```text
ok:true   成功
ok:false  业务失败
409       版本冲突
400       参数/JSON 错误
500       未捕获异常
404       找不到资源
```

```text
HTTP 层由 http/routes.py 分发；
业务在 service/；
不直接暴露 core 文件。
```

## 1. GET

| 路径 | 说明 |
|---|---|
| `/` | 播放器 HTML，注入 `__CFG` 和 `data-theme` |
| `/static/*` | 静态 CSS/JS |
| `/api/pl` | 歌单列表 + 展开状态 |
| `/api/library` | 当前已加载曲库快照 |
| `/api/song/<uid>` | 单曲 payload |
| `/audio/<uid>` | 原曲音频流，支持 Range |
| `/audio/<uid>?source=accompaniment` | 伴奏音频流，支持 Range |
| `/api/wave/<uid>` | 波形缓存探测，`src=mix` 或 `src=vocals` |
| `/api/vocals/model` | 人声模型预取状态 + Demucs 可用性 |
| `/api/jobs/active` | 活动人声任务 |
| `/api/jobs/<id>` | 单个 job |

### 1.1 `/api/pl`

```json
{
  "ok": true,
  "lists": [{"id": "default", "name": "默认歌单", "items": []}],
  "open": ["default"]
}
```

### 1.2 `/api/library`

返回当前已加载曲库的行数组：

```json
[
  {"idx": "0", "uid": "abcdef123456", "title": "曲", "orig": "曲",
   "artist": "歌手", "key": "legacykey", "group": "导入"}
]
```

注意：

```text
这是数组，不是 {ok:true, rows:...}。
/api/library 只代表当前已加载的曲库快照，不是 music_dirs 全量。
```

### 1.3 `/api/song/<uid>`

```text
有歌词：
  {uid, idx, key, title, artist, lines, trans, version, ...}
  nhlrc 文档的 lines 从 rows 派生，按时间排序

额外字段：
  credits  歌词页顶部制作信息（metadata 中的制作信息，不含标签行）
  vocals   人声状态（none / queued / running / canceling / done / failed / canceled）
          新格式 done 时包含 schema、cache_generation、has_vocals、has_accompaniment、files 等字段；
          cache_state:"invalid" 表示旧缓存或文件清单失效；
          旧格式缓存不作为 done 返回

pending：
  {..., pending:true, lines:[]}

disabled：
  {..., disabled:true, lines:[]}
```

```text
只接受 uid，不接受 idx。
找不到 uid → 404 JSON。
```

`vocals` 是请求时快照；前端在文档加载开始时捕获 status token，旧响应不得覆盖之后的任务终态或缓存刷新结果（见 [player-state](player-state.md) 与 [vocals-jobs](vocals-jobs.md)）。

### 1.4 `/audio/<uid>`

```text
非 JSON
Content-Type: 音频类型
Accept-Ranges: bytes
```

```text
/audio/<uid>                       原曲
/audio/<uid>?source=accompaniment  伴奏
```

```text
source 省略或为 mix：原曲
source=accompaniment：按 meta 当前 cache_generation 指向的伴奏 WAV
重复 source、额外 query 参数、空值、未知 source：400
伴奏缓存不可用 / 文件缺失 / meta 或清单不合法：404
```

```text
query 严格解析：只允许空或单个 source=mix / source=accompaniment；
HTTP 与 native bridge 共用同一校验，不采用“取第一个/取最后一个”的宽松解析。
```

```text
404:
  no such song
  file missing
```

```text
前端 abort 时服务端捕获 BrokenPipe/Reset，
不写错误日志。
```

### 1.5 `/api/wave/<uid>`

`src=mix` 默认读取原曲。`src=vocals` 优先使用已生成的人声轨，尚无人声轨时回落到 `mix`。`source` 始终表示实际解析出的音源。

| 缓存状态 | HTTP 200 JSON |
|---|---|
| 命中 | `{ok:true, duration, step, audio_size, audio_mtime, peaks, key, source}` |
| 未命中 | `{ok:true, pending:true, key, source}` |

GET 只探测已完成的缓存。它不创建 job、不等待生成，也不启动外部解码器。未命中时提交 `POST /api/jobs`，请求体为 `{"kind":"waveform","uid":"…","source":"vocals"}`（或 `mix`）。job 为 `done` 后，使用 `result.source` 和 `result.key` 查询 `/api/wave/<uid>?src=<source>&key=<key>`。`key` 是实际音源、文件版本和解码参数的标识。带 `key` 查询时若当前解析出的键已变，返回 `{ok:false, error, error_code:"audio_changed"}`。页面在读取结果和更新画布前检查查看歌曲与音源请求代次。

未知歌曲返回 `404`，无效 `src` 返回 `400`，探测音源失败时可以返回 HTTP `200` 和 `{ok:false, error, error_code}`。

### 1.6 `/api/vocals/model`

```json
{
  "state": "idle|checking|downloading|ready|failed|unavailable",
  "error": null,
  "updated": 0,
  "modelState": "idle|checking|downloading|ready|failed|unavailable",
  "available": true,
  "reason": null
}
```

```text
available:
  true   Demucs 可定位：find_spec 能找到 demucs 模块，或已配置外部 demucs
  false  当前环境没有 Demucs
reason:
  null        可用
  "no_demucs" 不可用原因
state / error:
  既有模型预取状态，只用于顶部提示；checking / downloading / failed 不改变 available
```

```text
前端通过 available / reason 判断伴奏按钮是否“不可用”；
模型预取状态只显示提示，不决定环境能力。
开发环境配置外部 demucs 时 available 可以为 true，同时 state 可能为 unavailable；这不表示 macOS 仍发布 thin 包。
```

## 2. POST

### 2.1 `/api/pl`

必填：

```text
action
```

动作：

```text
list_create / list_rename / list_delete / list_clear
entry_remove / entries_remove
entry_move / entries_move
entry_reorder / list_reorder
ui_open / ui_offset / edit_clear / match
import / library_rebuild
```

```text
大多数返回 {ok, lists, missing_count, auto_rebuild}
entries_move 额外返回 moved：实际移动数量
```

`match` 和 `library_rebuild` 是同步兼容动作，通过等待适配层启动或复用同一 job。`match` 需传 `uid`，正常响应继续带 `ok`、`lists`、`missing_count` 和 `auto_rebuild`。`library_rebuild` 正常响应继续带 `ok`、`library`、`missing`、`recovered`、`lists` 和 `missing_count`，离线时可能另带 `offline:true`。

任务进入不可逆提交门后会立即唤醒同步等待者；若提交仍在执行，响应带 `{ok:true, pending:true, job_id, stage}` 和对应的歌单字段，不必等满同步等待预算。最终重建计数随 `done` 的 job 结果返回，可以用 `GET /api/jobs/<job_id>` 查询。等待预算先到、任务尚未进入提交时，返回 `ok:false` 和 `error_code:"timeout"`。正式页面直接提交 `match` 或 `rebuild` job，并轮询其 ID。

### 2.2 `/api/line`

必填：

```text
uid / line / start / reading
```

```text
改一处读音
立即写 nhlrc；只有缓存歌词时，首次改读音会创建 nhlrc
返回 line / ruby / rm / ky / rmH / kyH / version
```

页面同时提交从 `/api/song/<uid>` 读到的 `lid` 和 `version`。如果 `lid` 已失效，返回错误并提示重新加载，不退回按 `line` 写入。如果目标行仍存在但版本冲突，返回 HTTP `409`，不覆盖已保存的歌词。

### 2.3 `/api/rematch`（同步兼容）

传入 `uid`，可选 `duration`（秒）。同步搜索网易云音乐的候选元数据，保留 HTTP `200` 与 `{ok:true, stem, candidates, status}`。超时或网络失败映射为 `status: "network_error"` 和空候选。未知歌曲保留 `{ok:true, stem:"", candidates:[]}`。搜索只返回元数据，歌词缓存和 nhlrc 保持原样。同步兼容搜索并发上限为 1，名额已占用时响应 `503` / `busy`，不占用其他 API 的通用请求池。正式页面使用 `rematch` job。

### 2.4 `/api/pick`（同步兼容）

传入 `uid` 和网易云音乐候选 `id`，可选 `version`。同步 `/api/rematch` 和 `/api/pick` 只支持网易云音乐。正式 `rematch` job 默认也只搜索网易云音乐。QQ 适配器和 `kind:"pick"` + `source:"qq"` 路径保留为后续备用，当前页面不提供入口。

同步 `pick` 获取候选的 `lrc` 和 `tlyric`，验证正文与时间轴、对齐新翻译，然后备份并替换 nhlrc。旧读音和旧翻译随原文档被替换。

| 情形 | 兼容响应 |
|---|---|
| 成功 | `200`，`{ok:true, uid, idx, lines}`，`lines` 为行数 |
| 提供的版本与当前文档不一致 | `409`，`{ok:false, conflict:true, version, error}` |
| 其他业务失败 | `400`，`{ok:false, error}`，有已分类原因时可带 `error_code` |
| 进入不可逆提交门后仍在执行 | 立即返回 `200`，`{ok:true, pending:true, job_id, stage}`，可能早于同步等待预算到期；用 `GET /api/jobs/<job_id>` 读取终态 |

正式页面使用 `pick` job，必须传候选展示时捕获的歌词 `version`。旧同步接口一旦进入不可逆提交门即可返回 pending，可能短于完整等待预算；不能把它当作最终成功。

### 2.5 `/api/song`

```text
nhlrc 文档：返回 rows 派生的播放行（按时间排序）
无 nhlrc 尾部：走旧文档
```

### 2.6 `/api/import/one`

必填：

```text
paths
```

```text
音频 + 同名 .lrc/.nhlrc 的目录导入
import 可带 with_lrc；缺省只收音频
显式歌词在只导入音乐时拒绝并返回 rejected_lrc
显式歌词在 +LRC 时写 nhlrc
一次最多 5000 个路径条目；一个文件夹算一个路径
实际扫描条目最多 5000
返回 import_paths 结果 + lists
```

### 2.7 `/api/lrc`

必填：

```text
uid
```

动作：

```text
load / export / backup / snapshot / restore / persist
delete / import_lrc / load_rows / save_rows / edit_reading / playback
```

```text
save_rows 带 version；冲突 → 409 {ok:false, conflict:true}
```

```text
load:
  有效 V2 文档：model:2 + rows
  V1 / 其他文件：按普通 LRC 读正文，忽略旧尾部
  没有本地文档：缓存/旧路径返回 lines
  nhlrc 文档的 rows 与 version 来自同一次读取
  每行：id/kind/text/t/lid/tokens/trans

save_rows:
  nhlrc 编辑器唯一写入口
  rows 按 V2 保存
  translations 是 body-keyed 快照；{} 表示清空全部
  trans_lang 缺省时沿用旧文档
  不接受旧 lines 入口
```

```text
load_rows / save_rows 是 nhlrc 单一行文档入口
edit_reading 使用 lid + tid + version，不使用 line/start
playback 返回 nhlrc playable lines + body_index
export 直接序列化 rows，返回 nhlrc + 纯 lrc
导出时空行、metadata 位置、译文、lid/tid 都保留
trans_lang 原样带出
```

```text
persist：把当前缓存歌词落成 nhlrc
  只对 cache 生效；已有 nhlrc 返回 {ok:true, already:true}
  冲突 → 409 {ok:false, conflict:true}
  成功后返回新 version

snapshot：破坏性操作前保存当前时间戳快照
  backup：读取最近快照状态（不回退 canonical）
  restore：只恢复最近时间戳快照
  普通歌词页 Cmd+S 使用；成功后前端重新加载当前查看歌曲
```

### 2.8 `/api/native_audio`

```json
{"action": "load|play|pause|seek|status|volume|transform|loop|clear_loop|quit", "...": "..."}
```

```text
Swift helper 协议；只接受 /audio/<uid> 或 /audio/<uid>?source=accompaniment，不接受任意本地路径
播放/循环/变速/变调全走这里
原生错误返回 {ok:false, error, kind}
```

```text
native bridge 的 query 规则与 HTTP 相同：
无 source 或单个 mix / accompaniment；
重复 source、额外参数、空值、未知值拒绝。
```

原生音频只使用 v1 事件协议：命令响应附带 `ipc:{v,epoch,seq,load_id}`，观察者以 `{"action":"events","epoch":"…","after":42}` 短批次读取事件。查询要求本机 token，不启动 helper，不改变播放状态；无效游标返回 `400` / `invalid_cursor`。见[原生音频事件化实施方案](../historical/features/原生音频事件化实施方案.md#2-python--js短批次旁路观察)。

### 2.9 `/api/jobs`

| `kind` | 请求字段（另需 `kind`） | `done` 时的 `result` |
|---|---|---|
| `rematch` | `uid`，可选 `duration`（有限非负秒数，缺省或为 `0` 时后台读取） | `{stem, candidates, status, sources}`，`status` 为 `ok`、`no_match` 或 `partial` |
| `pick` | `uid`、候选 `source`、`id`、候选展示时捕获的非空 `version` | `{ok:true, uid, idx, lines, source, source_id}` |

| `waveform` | `uid`，可选 `source`（`mix` 默认，或 `vocals`） | `{uid, key, source}`，用于回读缓存 |
| `vocals` | `uid` | 人声/伴奏执行结果与元数据；含 `schema`、`cache_generation`、`has_vocals`、`has_accompaniment` 等 |
| `match` | `uid` | `{uid, status}`，业务状态为 `ok`、`no_match`、`no_lyrics` 或 `disabled` |
| `rebuild` | 无 | `{library, missing, recovered}`，执行重建时另带 `ok:true`，离线时可带 `offline:true` |

`rematch` 的候选按来源分组、组内按分数降序。候选中的 `(source, id)` 是身份。`sources` 逐项返回 `{name, status}`，状态为 `ok`、`no_match`、`partial`、`timeout`、`network_error` 或 `bad_response`。来源 `partial` 表示部分子查询失败但仍有成功响应或候选；顶层 `status` 只要有来源 `partial` 就是 `partial`，即使已有候选。只有所有来源正常且没有候选时顶层才是 `no_match`。两家均无成功响应时任务为 `failed`，`result` 保留来源状态。

`pick` 的 `source` 为 `netease` 或 `qq`。网易云 ID 为正整数或最多 20 位的 ASCII 数字字符串；QQ ID 为最多 32 位的非空 ASCII 字母数字字符串，保留大小写和前导零。

创建成功返回 HTTP `200` 和扁平任务快照，字段为 `id`、`kind`、`key`、`state`、`stage`、`result`、`error`、`error_code`、`since` 和 `updated`。创建或查询返回的扁平快照附带 `ok`，其值在有 `error` 时为 `false`。任务结果以 `state` 为准。

参数无效、未知 `kind` 或歌曲不可用时返回 `400`。对应类型的活动名额已满且无法复用时返回 `429` 和 `{ok:false, error, error_code:"job_busy"}`。创建 `waveform` job 时若音频不存在，返回 `404` / `audio_not_found`。音源在创建期间变化等波形准备失败返回 `409`，并附带对应的 `error_code`。

`GET /api/jobs/<id>` 返回同一快照，包括任务失败或取消的终态。未知或已回收的 ID 返回 `404`，响应体为 `null`。`GET /api/jobs/active` 返回 `{ok:true, jobs:[…]}`，只列活动的人声任务。

`pick` 版本冲突时，查询仍返回 HTTP `200`。快照为 `state:"failed"`、`error_code:"version_conflict"`，`result` 保留 `{ok:false, conflict:true, version, error}`。旧 `/api/pick` 的同一冲突使用 HTTP `409`。运行阶段和错误码见[任务 runtime](jobs.md)。

### 2.10 job 取消

| 请求 | 响应 |
|---|---|
| `POST /api/jobs/<id>/cancel`，请求体 `{}` | `200`、`{ok:true, job}`。已在取消、已进入提交或已终结时返回当前快照。未知 ID 返回 `404`。 |
| `POST /api/jobs/cancel_all`，请求体 `{"kind":"vocals"}` | `200`、`{ok:true, jobs:[…]}`。`kind` 缺省为 `vocals`，其他类型返回 `400`。 |

取消共享 job 会影响所有等待同一 ID 的调用方。仅离开页面或更换音源时，页面停止自己的等待。

### 2.11 `/api/theme`

必填：

```text
theme = dark | light
```

```text
写 data/config.json 的 player.ui.theme
更新当前进程 PUI
```

### 2.12 `/api/play_mode`

```text
POST /api/play_mode
```

必填：

```text
mode = list | one | shuffle
```

```text
写 data/config.json 的 player.ui.play_mode
更新当前进程 PUI
```

保存失败时：

```text
{ok:false, error:"..."}
```

前端会回滚到切换前的模式。


### 2.13 `/api/update/check`

```text
POST /api/update/check
{}
```

只读取固定 GitHub 仓库的 latest Release 元数据，不下载、不替换应用。

成功（版本号为字段示例，不代表当前版本）：

```json
{
  "ok": true,
  "current": "1.6.0",
  "latest": "1.6.1",
  "tag": "v1.6.1",
  "has_update": true,
  "url": "https://github.com/KronosOceanus/momo_uta/releases/tag/v1.6.1",
  "notes": "更新说明",
  "published_at": "2026-12-07T00:00:00Z"
}
```

失败返回 `ok:false` 和面向用户的错误文案。结果缓存 5 分钟；菜单点击会带 `force:true` 跳过快缓存。

### 2.14 `/api/log`

```text
前端未捕获错误上报
60 秒最多 30 条
超过返回 {ok:false, skipped:true}
```

## 3. 错误形态

```text
400 缺少参数
400 请求不是合法 JSON
404 资源不存在
409 LRC 版本冲突
500 内部错误（写 app.log traceback）
```

```text
业务规则失败通常是 200 + {ok:false,error}
例外：
  同步 /api/pick 的非冲突业务失败 → 400
  同步歌词写入冲突 → 409
  创建 job 超过该类型的活动名额 → 429 / job_busy
  job 的业务失败见查询响应的 state 和 error_code
```

```text
前端 api() 对 409 {ok:false, conflict:true} 当业务结果返回；
其他非 2xx 抛错。
```

## 4. 必填字段

```text
/api/pl          action
/api/line        uid, line, start, reading
/api/rematch     uid
/api/pick        uid, id
/api/import/one  paths
/api/lrc         uid
/api/theme       theme
/api/play_mode   mode
/api/update/check {}
```

```text
缺失 → 400，不进入 service。
```

## 5. 已知边界

```text
1. 服务绑定本机，受保护路径要求本机 Host/Origin 和 X-Momo-Token。
2. /api/library 返回数组，没有 ok 包裹。
3. job 表在进程内存，重启丢失。
4. 没有 API 版本号。
5. JSON 请求体默认上限 2 MiB，超限返回 413。
```

## 6. 相关

- [架构与边界](../architecture.md)
- [LRC 编辑器](lrc-editor.md)
- [歌词匹配](lyrics-matching.md)
- [任务 runtime](jobs.md)
- [人声分离任务](vocals-jobs.md)
