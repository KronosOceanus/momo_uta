# Third-Party Notices

momo uta 本身使用 MIT License。

## 媒体后端

当前 macOS 构建（v1.7.0 起）使用随包提供的原生 `momo-media` helper，不提供 FFmpeg backend，也不读取 `MOMO_FFMPEG`。`MOMO_MEDIA_BACKEND` 只接受 `native`；`auto` 与 `ffmpeg` 是不支持的配置值。

x86_64 full 的 torchaudio 保留纯 Python `torchaudio/utils/ffmpeg_utils.py` 兼容模块（导入链需要），但随包不包含 FFmpeg 可执行或 libav/libsw 动态库；FFmpeg 绑定扩展已剔除。该清理仅适用于 v1.7.0 起的构建；已发布的 v1.6.30 x86_64 full 为修复前构建，未重建、未直接核验。

## 其他组件

A7 本机候选的 ZIP 与 DMG 均确认未包含旧 FFmpeg 许可证文本。仓库保留历史许可证，供 B4 旧候选追溯。其他第三方组件及许可证以实际分发包与相应组件的许可证为准；本记录不等同于正式分发合规、Developer ID 或公证验收。
