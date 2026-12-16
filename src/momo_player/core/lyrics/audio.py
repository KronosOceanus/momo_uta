"""读取本地音频时长。"""


def audio_duration(path) -> float:
    """本地音频时长（秒）；读不出来返回 0。"""
    try:
        from mutagen import File
        f = File(str(path))
        return float(f.info.length) if f and f.info else 0.0
    except Exception:
        # mutagen 对坏文件/缺依赖的异常类型不稳定；时长是可选信息，读不出按 0。
        return 0.0
