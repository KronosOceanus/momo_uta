"""Pure lyrics candidate matching and scoring rules."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from .normalize import normalize_name
from .types import Candidate


def match_title(want: str, got: str, *, min_length: int) -> bool:
    """Match equal titles or a sufficiently long contained title."""
    a, b = normalize_name(want), normalize_name(got)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= min_length and short in long_


def accept_candidate(c: Candidate, title: str,
                     duration: float, *, min_length: int, max_delta: float,
                     is_excluded: Callable[[str], bool]) -> bool:
    """Apply the shared metadata gate with an injected title exclusion policy."""
    if not c.id or not match_title(title, c.name, min_length=min_length) or is_excluded(c.name):
        return False
    if c.duration and duration and abs(c.duration - duration) > max_delta:
        return False
    return True


def score_candidate(c: Candidate, title: str,
                    artist: str, duration: float, *, min_length: int,
                    weights: Mapping[str, float], delta_tiers: Sequence[float]) -> float:
    """Score title, artist, and known duration using the supplied weights."""
    title_matches = match_title(title, c.name, min_length=min_length)
    artist_matches = match_title(artist or "x", c.artist, min_length=min_length)
    score = weights["title"] * float(title_matches) + weights["artist"] * float(artist_matches)
    if duration and c.duration:
        delta = abs(c.duration - duration)
        tier3, tier10, tier30 = delta_tiers
        score += weights["duration"] * (
            1.0 if delta <= tier3 else 0.7 if delta <= tier10 else 0.3 if delta <= tier30 else 0.0)
    return round(score, 1)
