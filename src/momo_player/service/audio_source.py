"""Shared, strict resolution for the mix and accompaniment audio sources."""
from __future__ import annotations

from urllib.parse import parse_qsl, unquote, urlsplit

from ..core import library as LIB
from ..core import vocals as VOC


class AudioSourceError(ValueError):
    """Malformed /audio URL or unsupported source query."""


class AudioSourceNotFound(FileNotFoundError):
    """Song exists nowhere or its requested cache generation is unavailable."""


def parse_source_query(query: str) -> str:
    """Accept only no query or exactly one source=mix|accompaniment pair."""
    if not query:
        return "mix"
    try:
        fields = parse_qsl(query, keep_blank_values=True, strict_parsing=True,
                           max_num_fields=2)
    except (ValueError, UnicodeError) as exc:
        raise AudioSourceError("音频 source 参数无效") from exc
    if len(fields) != 1 or fields[0][0] != "source" or fields[0][1] not in {
            "mix", "accompaniment"}:
        raise AudioSourceError("音频 source 参数无效")
    return fields[0][1]


def resolve_audio(uid: str, source: str = "mix") -> str:
    item = LIB.resolve(str(uid))
    if not item:
        raise AudioSourceNotFound("歌曲已不可用")
    if source == "mix":
        return str(item["file"])
    if source != "accompaniment":
        raise AudioSourceError("音频 source 参数无效")
    files = VOC.cache_files(str(uid))
    path = files.get("accompaniment") if files else None
    if path is None:
        raise AudioSourceNotFound("伴奏缓存不可用")
    return str(path)


def resolve_audio_url(url: str) -> str:
    """Resolve a constrained /audio/<uid>[?source=...] URL to a local file."""
    try:
        parsed = urlsplit(str(url or ""))
    except ValueError as exc:
        raise AudioSourceError("音频地址无效") from exc
    if (parsed.scheme or parsed.netloc or parsed.fragment
            or not parsed.path.startswith("/audio/")):
        raise AudioSourceError("原生音频只接受 /audio/<uid> 地址")
    encoded_uid = parsed.path[len("/audio/"):]
    uid = unquote(encoded_uid)
    if not uid or "/" in uid or "\\" in uid or uid in {".", ".."}:
        raise AudioSourceError("音频 uid 无效")
    return resolve_audio(uid, parse_source_query(parsed.query))
