# Third-Party Notices

momo uta 本身使用 MIT License。

## A7 媒体后端与 FFmpeg

A7 的 `thin` / `full` 候选均不捆绑 FFmpeg。默认媒体解码使用随包提供的原生 `momo-media` helper。`auto` 模式仅在原生后端明确返回 `unsupported_format`，且用户通过 `MOMO_FFMPEG` 指定了 bundle 外、有效的 FFmpeg 绝对路径时，才可能调用该外部程序。其他错误不会触发回退。

FFmpeg 是用户自行选择、安装和配置的可选工具，不由桃歌分发、托管、下载或静默安装。用户从其他来源取得的 FFmpeg，其版本、构建选项、依赖、许可证及相应义务由该实际构建和分发方的材料决定；不能仅依据本项目历史候选包中的许可证结论推断用户所安装版本。

本地回滚或对照测试仍可显式选择 `MOMO_MEDIA_BACKEND=ffmpeg`；该测试后端不是发行默认，也不表示 app 内带有 FFmpeg。

## 其他组件

A7 本机候选的 ZIP 与 DMG 均确认未包含旧 FFmpeg 许可证文本。仓库保留历史许可证，供 B4 旧候选追溯。其他第三方组件及许可证以实际分发包与相应组件的许可证为准；本记录不等同于正式分发合规、Developer ID 或公证验收。
