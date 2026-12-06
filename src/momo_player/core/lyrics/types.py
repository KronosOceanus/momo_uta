"""Typed internal records for lyrics providers."""
from __future__ import annotations

from dataclasses import dataclass, replace

from .normalize import format_artist


@dataclass(frozen=True, slots=True)
class Candidate:
    """A searchable song candidate, independent of provider response JSON."""

    source: str
    id: str | int
    name: str
    artists: tuple[str, ...]
    duration: float = 0.0
    album: str = ""
    score: float | None = None

    @property
    def artist(self) -> str:
        """Legacy display form used by existing API and persistence payloads."""
        return format_artist(",".join(self.artists))

    def with_score(self, score: float) -> Candidate:
        return replace(self, score=score)
