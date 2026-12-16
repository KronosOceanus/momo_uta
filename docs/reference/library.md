# 曲库、歌单与导入

> 本文说明曲库快照、uid、歌单、导入配对和 offset。
> 内存状态由 `library.LibraryState` owner 管理；调用方使用 `snapshot()`、`resolve()`、`missing_snapshot()`，不直接访问内部 `cache` / `by_uid`。
> 身份算法见 [fingerprint](fingerprint.md)，缓存见 [cache](cache.md)。

## 0. 一句话

```text
当前会话曲库快照 = cache
UID 查询索引 = by_uid
playlists = uid 列表
imports = 不在 music_dirs 里的音频路径
```

```text
idx 只用于展示。
uid 才是歌曲身份。
```

## 1. 内存模型

```python
# library.py 内部，由一个 LibraryState owner 持有
LibraryState.cache: dict[str, dict]   # idx -> entry
LibraryState.by_uid: dict[str, dict]  # uid -> 条目查询索引
LibraryState.last_missing: list[str]
```

生产调用方不直接读写这些内部容器：`snapshot()` / `resolve()` 返回条目副本，`missing_snapshot()` 返回独立 UID 列表。`_publish()` 和 reset 派生索引时，`by_uid` 指向 cache 中同 UID 的同一条目；默认重复 UID 选择 cache 插入顺序中的最后一项。`refresh()` 为保留经文件/指纹重新验证的 live-copy，可能把一个新构造的条目放入 `by_uid`，而该对象尚未写回另一条重复 UID 的 cache entry，因此不应假设任意时刻全局 `by_uid` 与 cache 都共享对象身份。对具体 refresh 分支的 identity 要求由针对性测试定义。

### 测试夹具入口（非生产 API）

`reset_library_state()` 无参时清空 owner；只传 `last_missing` 时只替换缺失 UID；只传 `cache` 时按最后一个同 UID 条目重建索引。显式传 `by_uid` 必须同时传 `cache`，并且映射完整覆盖每个 UID；每个 value 必须是 cache seed 中同 UID 的原始对象（不是等值副本）。这允许测试显式选择重复 UID 的某个副本；只传 `by_uid`、传 `by_uid=None` 或传入不匹配对象都会抛 `ValueError`。

entry 主要字段：

```text
key / uid / file / stem / orig
group / title / artist / source / lang
has_lyric / suspect
```

```text
当前曲库快照只代表“本次已加载的曲库”，
不等于 music_dirs 全量。
```

```text
/api/library 读的是当前曲库快照，不是全盘扫描。
```

## 2. idx / uid / key

```text
uid   音频指纹，身份
idx   展示位置，会变
key   md5(stem)[:12]，历史字段
```

```text
前后端歌曲接口只接受 uid。
idx 不能用于查找、写歌单、写歌词。
```

## 3. 启动加载

```text
load_for_playlists()
  → 收集所有歌单 uid
  → 先用 fingerprints / library_index 找路径
  → 缺失的再从 imports 补
  → _entry 组装
  → publish
  → 更新 owner 内 last_missing（通过 missing_snapshot() 读取）
```

```text
不递归扫描无关目录。
不加载不在歌单里的歌。
```

```text
load_cache_for_playlists()
  = load_for_playlists + _publish
```

## 4. 全量扫描

```text
scan_library(folder=None)
```

```text
遍历 music_dirs
  → 扩展名过滤
  → _entry
  → 去重
  → 附带 imports

全量扫描还会：
  LI.prune(valid)
  FP.prune(valid)
```

```text
显式扫描临时目录不裁剪全局索引。
```

## 5. 组装 entry

```python
_entry(p, group, stored=None, force_fp=False)
```

流程：

```text
LI.get(path)
  → 命中：复用已解析字段
  → 未命中：fingerprint + split_name
  → 查 nhlrc / 歌词缓存判断 has_lyric
  → LI.put
```

```text
force_fp=True：
  强制重算指纹
  用于文件内容变化后刷新 uid
```

```text
has_lyric 是“当前有没有可用歌词”，
不是“有没有 .nhlrc 文件”。
```

## 6. refresh

```text
refresh(uid)
```

```text
uid 已在当前曲库缓存中：
  → _entry(force_fp=True)
  → 换 uid 时清理旧 UID 索引项
  → 用 _live_copy 找仍然匹配的旧副本

uid 不在当前曲库缓存中：
  → 只从已有索引/imports 找
  → 不扫全库
```

```text
保存歌词后 refresh 失败，
不能伪装成歌词没保存。
```

## 7. 自动重建

```text
missing_snapshot()
  最近一次加载没解析到的歌单 uid（返回独立列表快照）
```

```text
should_auto_rebuild()
  → 有 missing
  → 且这次 missing 和上次不同
  → 才自动重建
```

```text
rebuild_library()
  → scan_library()
  → publish
  → 重算 missing
  → 记录 last_missing / last_rebuild / last_recovered
```

```text
同一缺失集合不重复重试，避免每次启动都全量扫。
```

## 8. 歌单

```text
data/curated/playlists.json
```

```text
开发时 data = ~/Library/Application Support/momo uta dev/data；
打包后 data = ~/Library/Application Support/momo uta/data。
```

结构：

```json
{
  "lists": [{"id": "default", "name": "默认歌单"}],
  "members": {"default": ["uid1", "uid2"]},
  "list_order": ["user:..."],
  "open": ["default"]
}
```

```text
一个歌单就是一串 uid。
同一首歌可以出现在多个歌单。
默认歌单置顶、不可改名/删除。
```

```text
build(lib)
  → 把 uid 映射成当前曲库条目
  → 找不到的 uid 保留在文件里，只增加 missing 计数
```

```text
不清洗 members，避免临时缺文件导致歌单内容被误删。
```

## 9. 歌单操作

```text
list_create / list_rename / list_delete / list_clear
entry_remove / entries_remove
entry_move / entries_move
entry_reorder / list_reorder
ui_open
```

```text
所有写操作都走 fsio.locked + atomic_write。
默认歌单锁定规则在 service/core 检查。
```

### 9.1 右键移动

歌曲列表支持选中一首或多首后：

```text
右键 → 移动到歌单 ▸
```

行为：

```text
鼠标悬停 100ms 或点击展开二级菜单
Shift+F10 打开歌曲菜单
方向键 / Home / End 选择目标
Enter 移动，Esc 关闭
目标歌单排除源歌单
移动到目标末尾
```

完成移动或移除后：

```text
聚焦源歌单中选中项的下一条
没有下一条则聚焦前一条
源歌单为空则聚焦标题
```

接口仍是 `entries_move`，返回实际移动数量 `moved`。

## 10. imports

```text
data/curated/imports.json
```

```json
[{"audio": "/path/a.mp3", "title": "曲", "artist": "歌手"}]
```

```text
用于导入过、但不在 music_dirs 里的音频。
启动加载时作为缺失 uid 的补充路径。
```

```text
写入前加文件锁。
不是曲库身份来源。
```

## 11. 导入

两个入口，语义不同：

```text
导入音乐
  import_paths(paths, with_lrc=False)
  → 只收音频
  → 目录里的 .lrc / .nhlrc 不扫描
  → 显式选中的 .lrc / .nhlrc 被拒绝并提示
  → 不写 nhlrc
  → 歌词走待匹配

导入音乐+LRC
  import_paths(paths, with_lrc=True)
  → 收音频和显式/目录里的 .lrc / .nhlrc
  → 本批音频 + 合格 pool 音频 + 候选歌词统一构图
  → 按同目录精确 / 同目录归一化 / 全局精确 / 全局归一化分层
  → 只有 1:1 自动配对
  → 1:N / N:1 / N:M 整体判歧义并 consumed
  → 校验选中的歌词正文
  → 使用目标版本 baseline 写入 nhlrc
```

同 base 的 `.lrc` / `.nhlrc` 不是歧义，按以下顺序选择：

```text
显式 nhlrc
显式 lrc
自动 nhlrc
自动 lrc
```

自动候选无效时，只继续尝试同 base 的下一文件；显式候选无效不回退。
明确无歌词的 V2 文档不回退。

```text
已有 data/lyrics 下的 nhlrc 仍然按 uid 优先；
自动发现的 LRC 不覆盖已有歌词；
显式 LRC 覆盖必须通过目标版本 check。
```

```text
不是 .lrc 导入 LRC 编辑器那条路径。
```

```text
配对、校验失败：
  音频仍可加入曲库
  本地已有可用歌词时保持原歌词，不进入 pending
  没有可用歌词且写入失败时进入 pending
```

导入是部分成功语义，不做整体事务回滚：

```text
第一个音频写入成功、后续失败：保留已成功文件，后续继续处理
incoming 音频始终进入 added；写入失败按需进入 pending / failed
pool 音频只在写入成功且原本没有权威歌词时进入 added；不进入 pending
版本冲突/写入失败/显式歌词无效进入 failed；单音频失败不阻止后续
invalid_auto 当前不追加 failed
只有提交阶段写 nhlrc；配对/选择阶段只读
```

导入限制：

```text
max_import_paths = 5000
  最多 5000 个路径条目
  一个文件夹算一个路径

max_scan_files = 5000
  实际扫描的文件/目录条目上限
```

返回字段保持：

```text
added
pending
overwritten
unpaired
ambiguous
rejected_lrc
failed
failed_count
audio_found
lrc_found
```

不新增诊断字段；歧义范围用 `ambiguous` 和 `failed[]` 表达。

## 12. offset

```text
data/curated/song_meta.json
{ "<uid>": {"offset": 0.4} }
```

```text
offset 是歌曲属性，不是文件名属性。
```

```text
song_payload 读取
ui_offset 写入
```

```text
offset 只影响歌词/波形显示对齐，
不改音频，不写 nhlrc。
```

## 13. 已知限制

```text
1. 当前曲库快照是已加载子集，不是全库。
2. idx 会随加载/重建变化。
3. 歌单暂时找不到的 uid 会保留，并计入 missing。
4. 自动重建只由缺失触发。
5. 目录导入是同步的，大批量会让 UI 等待。
6. imports 是路径登记，不是身份。
```

## 14. 测试

```text
tests/test_library.py
tests/test_library_index.py
tests/test_library_selective.py
tests/test_library_identity.py
tests/test_playlists_api.py
tests/test_playlists_move.py
tests/test_importing.py
```

## 15. 相关

```text
fingerprint.md
cache.md
lyrics-matching.md
lrc-editor.md
http-api.md
```
