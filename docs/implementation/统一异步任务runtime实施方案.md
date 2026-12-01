# 统一异步任务 runtime 实施方案

**四期接入与自动化集成验收完成**

正式页面通过统一接口提交耗时任务、查询实际阶段和请求取消。运行时与 HTTP 字段以当前参考文档为准。本文保留各阶段的边界、兼容决策和验收清单。 [项目规划第 3 项](<../TODO.md#3-统一异步任务-runtime>) · [任务 runtime](../reference/jobs.md) · [本机 HTTP API](../reference/http-api.md)

## 分期实施

| 阶段 | 接入范围 | 验收重点 |
|---|---|---|
| 一、手动 `rematch` | 页面发起独立搜索 job。搜索只返回候选元数据，共享用例约束网络传输与总预算。 | 阻塞搜索桩时创建请求仍能返回。候选筛选、搜索失败分类、取消占位和切歌竞态按首期细案检查。 |
| 二、`vocals`、`match`、`rebuild` | 人声按执行票据等待 VOC 真正收尾。自动匹配在歌词缓存更新前设提交边界。重建在扫描期间检查取消与截止时间，在提交后更新索引、裁剪并发布曲库。 | 队列及子进程超时映射、取消后同曲重试、缓存与曲库状态一致。 |
| 三、`waveform` | GET 快速探测缓存。页面在未命中时提交共享 job，等待解码和写缓存，再用 `result.key` 与 `result.source` 回读峰值。 | 命中不触发解码、并发复用、切换音源后旧结果失效、ffmpeg 终止回收，以及源文件版本变化拦截。 |
| 四、`pick` | 页面提交独立 job，传候选展示时捕获的歌词版本。抓正文和校验后，在单曲锁内重查版本、备份并写入。 | 分别控制取消和提交先通过边界时的文件状态与单一终态。验证 `failed` / `version_conflict` 携带冲突结果及成功后刷新。 |

[首期手动匹配细案](<手动歌词匹配任务实施方案.md>) · [执行器编排](../../src/momo_player/service/jobs.py) · [曲库重建](../../src/momo_player/core/library.py#L429) · [波形执行器](../../src/momo_player/core/waveform.py#L356) · [版本化写入](../../src/momo_player/core/lrc_files.py#L552)

## 兼容与所有权

- 同步 `/api/rematch` 保留响应形态，超时和网络失败映射为 HTTP `200` 与 `status:"network_error"`。同步 `/api/pick` 保留成功、普通失败和 HTTP `409` 版本冲突契约。
- `/api/pl` 的 `match` 与 `library_rebuild` 通过等待适配层接入同一 job runtime，完成时保留旧同步响应。同步等待到期且提交仍在执行时，响应返回 `pending:true` 及任务 ID，最终计数可从任务结果读取。正式页面通过 job 接口启动这四类工作。
- `rematch`、`pick` 归发起交互所有，交互失效时可按该次 ID 取消。人声、波形、自动匹配和重建可被多个调用方复用，页面失效时处理自身等待，显式取消影响整个共享 job。
- 截止时间控制检查点与受监督子进程。阻塞的本机文件系统调用在返回后才能响应取消与到期。跨过提交边界后，按写入的实际结果发布终态。

## 集成验收记录

- 自动化覆盖提交边界前后取消、任务退出前继续占用名额及退出后回收、超时与写入失败、共享 job 复用与源文件版本变化；`pick`、自动匹配及曲库重建都有提交竞态验收。
- 回环 HTTP 验证 `/api/rematch` 同步结果和网络失败映射、`/api/pick` 的 409 版本冲突与提交期间 pending，以及 `/api/pl` 的 match 提交期间 pending。其余兼容动作及字段仍按上文保留。
- 正式前端路径有 rematch、pick 创建/轮询/取消竞态测试，waveform 共享任务与旧视图作废测试；歌词匹配、候选点选、波形加载均使用 jobs 接口。桌面 UI smoke 通过。
- 验证命令：`make test`（547 Python、203 JavaScript）、`.venv/bin/python -m unittest discover -s tests -p test_ui_smoke.py`、`git diff --check`，全部通过。
- 已修复两个同步兼容入口的问题：`JOBS.wait(..., committing_ok=True)` 之前不会因提交边界变化而提前唤醒；`/api/pl` 的 `match` 丢弃了提交中 pending 状态。现均有回归覆盖。
- 兼容入口继续保留。实际部署中的音频设备、文件系统长时间阻塞和发行包等环境行为不由自动化测试保证。
