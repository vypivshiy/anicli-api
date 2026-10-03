from __future__ import annotations

from dataclasses import asdict as _dc_asdict
from typing import Any

from anicli_api.v2.models.entities import (
    Anime,
    Episode,
    OngoingResult,
    SearchResult,
    Source,
)
from anicli_api.v2.models.media import Media, MediaFormat, MediaStream


def asdict(obj: Any, *, dict_factory: Any = dict) -> dict[str, Any]:
    """Serialize a model or dataclass to a pure dictionary, excluding private client references."""
    if hasattr(obj, "to_dict") and callable(obj.to_dict):
        return obj.to_dict()
    return _dc_asdict(obj, dict_factory=dict_factory)


__all__ = [
    "Media",
    "MediaStream",
    "MediaFormat",
    "SearchResult",
    "OngoingResult",
    "Anime",
    "Episode",
    "Source",
    "asdict",
]
