from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Iterator, Literal, cast

from anicli_api.v2.typing import MediaExtra, MediaStreamExtra

MediaFormat = Literal["mp4", "m3u8", "mpd", "audio", "webm"]


@dataclass
class MediaStream:
    """Represents an individual playable stream with quality and format metadata."""

    url: str
    quality: int
    format: MediaFormat
    headers: dict[str, str] = field(default_factory=dict)
    extra: MediaStreamExtra = field(default_factory=lambda: cast(MediaStreamExtra, {}))

    @property
    def type(self) -> MediaFormat:
        """Alias for format for backward compatibility."""
        return self.format

    def to_dict(self) -> dict[str, Any]:
        """Serialize stream to a pure JSON-serializable dictionary."""
        return {
            "url": self.url,
            "quality": self.quality,
            "format": self.format,
            "headers": dict(self.headers),
            "extra": dict(self.extra),
        }

    def to_json(self, **kwargs: Any) -> str:
        """Serialize stream to JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MediaStream:
        """Construct a MediaStream from a dictionary."""
        # Support both 'format' and legacy 'type'
        fmt = data.get("format") or data.get("type", "mp4")
        return cls(
            url=str(data["url"]),
            quality=int(data.get("quality", 0)),
            format=fmt,
            headers=dict(data.get("headers", {})),
            extra=cast(MediaStreamExtra, dict(data.get("extra", {}))),
        )

    @classmethod
    def from_json(cls, json_str: str, **kwargs: Any) -> MediaStream:
        """Construct a MediaStream from a JSON string."""
        return cls.from_dict(json.loads(json_str, **kwargs))

    def __str__(self) -> str:
        quality_str = f"{self.quality}p" if self.quality > 0 else "audio"
        return f"[{quality_str}] ({self.format}) {self.url}"


@dataclass
class Media:
    """Container for playable video/audio streams, player headers, and metadata."""

    streams: list[MediaStream] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    extra: MediaExtra = field(default_factory=lambda: cast(MediaExtra, {}))

    def to_dict(self) -> dict[str, Any]:
        """Serialize Media to a pure JSON-serializable dictionary."""
        return {
            "streams": [s.to_dict() for s in self.streams],
            "headers": dict(self.headers),
            "extra": dict(self.extra),
        }

    def to_json(self, **kwargs: Any) -> str:
        """Serialize Media to JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Media:
        """Construct a Media instance from a dictionary."""
        raw_streams = data.get("streams", [])
        streams = [s if isinstance(s, MediaStream) else MediaStream.from_dict(s) for s in raw_streams]
        return cls(
            streams=streams,
            headers=dict(data.get("headers", {})),
            extra=cast(MediaExtra, dict(data.get("extra", {}))),
        )

    @classmethod
    def from_json(cls, json_str: str, **kwargs: Any) -> Media:
        """Construct a Media instance from a JSON string."""
        return cls.from_dict(json.loads(json_str, **kwargs))

    def __iter__(self) -> Iterator[MediaStream]:
        return iter(self.streams)

    def __len__(self) -> int:
        return len(self.streams)

    def __getitem__(self, index: int) -> MediaStream:
        return self.streams[index]

    def get_stream(
        self,
        quality: int | None = None,
        format: str | None = None,
    ) -> MediaStream | None:
        """Find a stream matching optional quality and/or format filters."""
        for stream in self.streams:
            if quality is not None and stream.quality != quality:
                continue
            if format is not None and stream.format != format:
                continue
            return stream
        return None

    @property
    def best(self) -> MediaStream | None:
        """Return the stream with the highest quality level."""
        if not self.streams:
            return None
        return max(self.streams, key=lambda s: s.quality)


__all__ = ["MediaFormat", "MediaStream", "Media", "asdict"]
