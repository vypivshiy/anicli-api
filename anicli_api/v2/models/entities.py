from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from anicli_api.v2.models.base import BaseDTO


@dataclass(frozen=True)
class SearchResult(BaseDTO):
    """Represents a search result entry from an anime provider."""

    id: str
    title: str
    url: str
    thumbnail: Optional[str] = None
    description: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.title


@dataclass(frozen=True)
class OngoingResult(BaseDTO):
    """Represents an ongoing/recently updated anime release entry."""

    id: str
    title: str
    url: str
    thumbnail: Optional[str] = None
    description: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.title


@dataclass(frozen=True)
class Anime(BaseDTO):
    """Represents full metadata of an anime title."""

    id: str
    title: str
    url: str
    thumbnail: Optional[str] = None
    description: Optional[str] = None
    genres: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.title


@dataclass(frozen=True)
class Episode(BaseDTO):
    """Represents a specific episode of an anime."""

    id: str
    title: str
    ordinal: int
    anime_id: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return f"[{self.ordinal}] {self.title}"


@dataclass(frozen=True)
class Source(BaseDTO):
    """Represents a video source (player embed) for an episode with extraction context."""

    id: str
    title: str
    url: str
    episode_id: Optional[str] = None
    context: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return f"[{self.title}] {self.url}"


__all__ = [
    "SearchResult",
    "OngoingResult",
    "Anime",
    "Episode",
    "Source",
]
