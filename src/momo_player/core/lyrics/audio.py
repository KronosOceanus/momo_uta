"""读取本地音频时长。"""


def audio_duration(path) -> float:
    """本地音频时长（秒）；读不出来返回 0。"""
    try:
        from tinytag import TinyTag
        tag = TinyTag.get(str(path))
        return float(tag.duration) if tag and tag.duration else 0.0
    except Exception:
        # 时长是可选信息；坏文件/缺依赖时读不出按 0。
        return 0.0
