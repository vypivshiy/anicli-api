from __future__ import annotations

from dataclasses import asdict as _dc_asdict
from typing import Any

from anicli_api.v2.models.base import BaseDTO
from anicli_api.v2.models.entities import (
    Anime,
    Episode,
    OngoingResult,
    SearchResult,
    Source,
)
from anicli_api.v2.models.media import (
    Media,
    MediaFormat,
    MediaStream,
    Video,
    Videos,
)


def asdict(obj: Any, *, dict_factory: Any = dict) -> dict[str, Any]:
    """Serialize a model or dataclass to a pure dictionary."""
    if hasattr(obj, "to_dict") and callable(obj.to_dict):
        return obj.to_dict()
    return _dc_asdict(obj, dict_factory=dict_factory)


__all__ = [
    "BaseDTO",
    "SearchResult",
    "OngoingResult",
    "Anime",
    "Episode",
    "Source",
    "Video",
    "Videos",
    "Media",
    "MediaStream",
    "MediaFormat",
    "asdict",
]
