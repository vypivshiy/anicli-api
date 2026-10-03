from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional, cast

from anicli_api.v2.exceptions import DetachedEntityError
from anicli_api.v2.typing import AnimeExtra, SourceContext


@dataclass
class SearchResult:
    """Represents a search result entry from an anime source."""

    id: str
    title: str
    url: str
    thumbnail: Optional[str] = None
    description: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)
    _client: Any = field(default=None, repr=False, compare=False)

    def get_anime(self) -> Any:
        """Retrieve full Anime metadata for this search result."""
        if self._client is None:
            raise DetachedEntityError(
                "Entity is detached from client session. Use client.get_anime(entity) instead."
            )
        return self._client.get_anime(self)

    def to_dict(self) -> dict[str, Any]:
        """Serialize search result to a pure JSON-serializable dictionary without client references."""
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "thumbnail": self.thumbnail,
            "description": self.description,
            "extra": dict(self.extra),
        }

    def to_json(self, **kwargs: Any) -> str:
        """Serialize search result to a JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SearchResult:
        """Construct a SearchResult instance from a dictionary."""
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            url=str(data["url"]),
            thumbnail=data.get("thumbnail"),
            description=data.get("description"),
            extra=dict(data.get("extra", {})),
        )

    @classmethod
    def from_json(cls, json_str: str, **kwargs: Any) -> SearchResult:
        """Construct a SearchResult instance from a JSON string."""
        return cls.from_dict(json.loads(json_str, **kwargs))


@dataclass
class OngoingResult:
    """Represents an ongoing anime release entry from a source's main page or catalog."""

    id: str
    title: str
    url: str
    thumbnail: Optional[str] = None
    description: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)
    _client: Any = field(default=None, repr=False, compare=False)

    def get_anime(self) -> Any:
        """Retrieve full Anime metadata for this ongoing release."""
        if self._client is None:
            raise DetachedEntityError(
                "Entity is detached from client session. Use client.get_anime(entity) instead."
            )
        return self._client.get_anime(self)

    def to_dict(self) -> dict[str, Any]:
        """Serialize ongoing result to a pure JSON-serializable dictionary without client references."""
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "thumbnail": self.thumbnail,
            "description": self.description,
            "extra": dict(self.extra),
        }

    def to_json(self, **kwargs: Any) -> str:
        """Serialize ongoing result to a JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OngoingResult:
        """Construct an OngoingResult instance from a dictionary."""
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            url=str(data["url"]),
            thumbnail=data.get("thumbnail"),
            description=data.get("description"),
            extra=dict(data.get("extra", {})),
        )

    @classmethod
    def from_json(cls, json_str: str, **kwargs: Any) -> OngoingResult:
        """Construct an OngoingResult instance from a JSON string."""
        return cls.from_dict(json.loads(json_str, **kwargs))


@dataclass
class Anime:
    """Represents an anime title with metadata and episodes lookup."""

    id: str
    title: str
    url: str
    thumbnail: Optional[str] = None
    description: Optional[str] = None
    genres: list[str] = field(default_factory=list)
    extra: AnimeExtra = field(default_factory=lambda: cast(AnimeExtra, {}))
    _client: Any = field(default=None, repr=False, compare=False)

    def get_episodes(self) -> Any:
        """Retrieve the list of episodes for this anime."""
        if self._client is None:
            raise DetachedEntityError(
                "Entity is detached from client session. Use client.get_episodes(entity) instead."
            )
        return self._client.get_episodes(self)

    def to_dict(self) -> dict[str, Any]:
        """Serialize anime to a pure JSON-serializable dictionary without client references."""
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "thumbnail": self.thumbnail,
            "description": self.description,
            "genres": list(self.genres),
            "extra": dict(self.extra),
        }

    def to_json(self, **kwargs: Any) -> str:
        """Serialize anime to a JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Anime:
        """Construct an Anime instance from a dictionary."""
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            url=str(data["url"]),
            thumbnail=data.get("thumbnail"),
            description=data.get("description"),
            genres=list(data.get("genres", [])),
            extra=cast(AnimeExtra, dict(data.get("extra", {}))),
        )

    @classmethod
    def from_json(cls, json_str: str, **kwargs: Any) -> Anime:
        """Construct an Anime instance from a JSON string."""
        return cls.from_dict(json.loads(json_str, **kwargs))


@dataclass
class Episode:
    """Represents an individual episode within an anime series or movie."""

    id: str
    title: str
    ordinal: int
    anime_id: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)
    _client: Any = field(default=None, repr=False, compare=False)

    def get_sources(self) -> Any:
        """Retrieve available video sources / dubbers for this episode."""
        if self._client is None:
            raise DetachedEntityError(
                "Entity is detached from client session. Use client.get_sources(entity) instead."
            )
        return self._client.get_sources(self)

    def to_dict(self) -> dict[str, Any]:
        """Serialize episode to a pure JSON-serializable dictionary without client references."""
        return {
            "id": self.id,
            "title": self.title,
            "ordinal": self.ordinal,
            "anime_id": self.anime_id,
            "extra": dict(self.extra),
        }

    def to_json(self, **kwargs: Any) -> str:
        """Serialize episode to a JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Episode:
        """Construct an Episode instance from a dictionary."""
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            ordinal=int(data["ordinal"]),
            anime_id=data.get("anime_id"),
            extra=dict(data.get("extra", {})),
        )

    @classmethod
    def from_json(cls, json_str: str, **kwargs: Any) -> Episode:
        """Construct an Episode instance from a JSON string."""
        return cls.from_dict(json.loads(json_str, **kwargs))


@dataclass
class Source:
    """Represents a video source (player embed) for an episode with extraction context."""

    id: str
    title: str
    url: str
    episode_id: Optional[str] = None
    context: SourceContext = field(default_factory=lambda: cast(SourceContext, {}))
    extra: dict[str, Any] = field(default_factory=dict)
    _client: Any = field(default=None, repr=False, compare=False)

    def get_media(self) -> Any:
        """Extract playable Media (streams, headers, metadata) from this source."""
        if self._client is None:
            raise DetachedEntityError(
                "Entity is detached from client session. Use client.get_media(entity) instead."
            )
        return self._client.get_media(self)

    def to_dict(self) -> dict[str, Any]:
        """Serialize source to a pure JSON-serializable dictionary without client references."""
        return {
            "id": self.id,
            "title": self.title,
            "url": self.url,
            "episode_id": self.episode_id,
            "context": dict(self.context),
            "extra": dict(self.extra),
        }

    def to_json(self, **kwargs: Any) -> str:
        """Serialize source to a JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Source:
        """Construct a Source instance from a dictionary."""
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            url=str(data["url"]),
            episode_id=data.get("episode_id"),
            context=cast(SourceContext, dict(data.get("context", {}))),
            extra=dict(data.get("extra", {})),
        )

    @classmethod
    def from_json(cls, json_str: str, **kwargs: Any) -> Source:
        """Construct a Source instance from a JSON string."""
        return cls.from_dict(json.loads(json_str, **kwargs))


__all__ = [
    "SearchResult",
    "OngoingResult",
    "Anime",
    "Episode",
    "Source",
]
