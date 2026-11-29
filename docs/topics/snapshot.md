# 歌词快照与备份

> 本文说明 `.nhlrc` 的备份、时间戳快照和“恢复快照”。
> 格式见 [nhlrc](nhlrc.md)，编辑器入口见 [lrc-editor](lrc-editor.md)。

## 0. 一句话

```text
canonical  = 第一次覆盖前的原文件，只有 1 份
snapshot   = 最近破坏性操作前的副本，最多 5 份
恢复快照   = 只恢复最近 snapshot
```

## 1. 目录

```text
data/lyrics/bak/
  <name>.<uid>.nhlrc.bak              canonical
  <name>.<uid>.nhlrc.<stamp>.bak      timestamp snapshot
```

`stamp`：

```text
YYYYmmdd-HHMMSS-mmm
```

## 2. canonical

创建：

```text
_backup_once()
```

时机：

```text
第一次覆盖已经存在的 nhlrc 前
```

特点：

```text
最多 1 个
普通保存不会更新
当前没有 UI 入口
```

## 3. 时间戳快照

创建：

```text
_snapshot()
```

只在破坏性操作前创建：

```text
导入 LRC
pick 候选（经 import_text）
恢复快照
删除 / 禁用歌词
冲突覆盖
重置全部读音
```

普通保存、自动保存、单行编辑不创建快照。

保留：

```text
SNAPSHOT_KEEP = 5
按文件名时间戳倒序保留最近 5 个
```

## 4. 恢复快照

UI：

```text
LRC 编辑器 → 恢复快照
```

后端：

```text
backup_status(snapshots_only=True)
  → 最近时间戳快照

restore_backup(snapshots_only=True)
  → 只读该快照
  → 版本校验
  → 先快照当前文档
  → 原子写回
```

没有快照时：

```text
明确提示“没有快照”
不回退 canonical
```

## 5. 当前限制

```text
UI 只暴露最近一个快照
没有快照列表
同一毫秒的快照可能撞名
canonical 不可见
```

## 6. 相关

```text
nhlrc.md
lrc-editor.md
cache.md
```
