from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Iterator, Literal, Optional, Union, overload

from anicli_api.v2.models.base import BaseDTO

MediaFormat = Literal["mp4", "m3u8", "mpd", "audio", "webm"]


@dataclass(frozen=True)
class Video(BaseDTO):
    """Represents an individual playable stream with quality and format metadata."""

    url: str
    quality: int
    format: str
    headers: dict[str, str] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def type(self) -> str:
        """Alias for format for backward compatibility."""
        return self.format

    def __str__(self) -> str:
        quality_str = f"{self.quality}p" if self.quality > 0 else "audio"
        return f"[{quality_str}] ({self.format}) {self.url}"


class Videos(Sequence[Video]):
    """Sequence container for Video streams with convenience filtering."""

    def __init__(
        self,
        items: Optional[Sequence[Video]] = None,
        *,
        headers: Optional[dict[str, str]] = None,
        player: Optional[str] = None,
        extra: Optional[dict[str, Any]] = None,
        streams: Optional[Sequence[Video]] = None,
    ) -> None:
        if items is None and streams is not None:
            raw_items = streams
        elif items is not None:
            raw_items = items
        else:
            raw_items = []
        self._items: list[Video] = list(raw_items)
        self.headers: dict[str, str] = dict(headers or {})
        self.player: Optional[str] = player
        self.extra: dict[str, Any] = dict(extra or {})

    @property
    def items(self) -> list[Video]:
        return self._items

    @property
    def streams(self) -> list[Video]:
        return self._items

    def __len__(self) -> int:
        return len(self._items)

    @overload
    def __getitem__(self, index: int) -> Video: ...

    @overload
    def __getitem__(self, index: slice) -> Videos: ...

    def __getitem__(self, index: Union[int, slice]) -> Union[Video, Videos]:
        if isinstance(index, slice):
            return Videos(
                self._items[index],
                headers=self.headers,
                player=self.player,
                extra=self.extra,
            )
        return self._items[index]

    def __iter__(self) -> Iterator[Video]:
        return iter(self._items)

    def __contains__(self, item: Any) -> bool:
        return item in self._items

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, Videos):
            return (
                self._items == other._items
                and self.headers == other.headers
                and self.player == other.player
                and self.extra == other.extra
            )
        if isinstance(other, (list, tuple)):
            return self._items == list(other)
        return False

    def __repr__(self) -> str:
        return f"Videos(items={self._items!r}, headers={self.headers!r}, player={self.player!r})"

    @property
    def best(self) -> Optional[Video]:
        """Return the video stream with the highest quality level."""
        if not self._items:
            return None
        return max(self._items, key=lambda v: v.quality)

    @property
    def worst(self) -> Optional[Video]:
        """Return the video stream with the lowest quality level."""
        if not self._items:
            return None
        return min(self._items, key=lambda v: v.quality)

    def get(
        self,
        quality: Optional[int] = None,
        format: Optional[str] = None,
    ) -> Optional[Video]:
        """Find a stream matching optional quality and/or format filters."""
        for video in self._items:
            if quality is not None and video.quality != quality:
                continue
            if format is not None and video.format != format:
                continue
            return video
        return None

    # Backward compatibility alias
    get_stream = get

    def to_dict(self) -> dict[str, Any]:
        """Serialize Videos container to a pure JSON-serializable dictionary."""
        return {
            "items": [v.to_dict() for v in self._items],
            "headers": dict(self.headers),
            "player": self.player,
            "extra": dict(self.extra),
        }

    def to_json(self, **kwargs: Any) -> str:
        """Serialize Videos container to a JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Videos:
        """Construct a Videos instance from a dictionary."""
        raw_items = data.get("items")
        if raw_items is None:
            raw_items = data.get("streams", [])
        items = [v if isinstance(v, Video) else Video.from_dict(v) for v in raw_items]
        return cls(
            items=items,
            headers=dict(data.get("headers", {})),
            player=data.get("player"),
            extra=dict(data.get("extra", {})),
        )

    @classmethod
    def from_json(cls, json_str: str, **kwargs: Any) -> Videos:
        """Construct a Videos instance from a JSON string."""
        return cls.from_dict(json.loads(json_str, **kwargs))


# Backward compatibility aliases
MediaStream = Video
Media = Videos

__all__ = [
    "Video",
    "Videos",
    "MediaFormat",
    "MediaStream",
    "Media",
]
