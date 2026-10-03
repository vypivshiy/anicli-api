from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Tuple, Union

if sys.version_info >= (3, 11):
    from typing import NotRequired, Required, TypedDict
else:
    from typing_extensions import NotRequired, Required, TypedDict


class MediaStreamExtra(TypedDict, total=False):
    resolution: str
    codec: str
    bandwidth: int
    fps: Union[float, int]
    audio_channels: int
    extra: Dict[str, Any]


class MediaExtra(TypedDict, total=False):
    subtitles: List[Dict[str, Any]]
    audio_tracks: List[Dict[str, Any]]
    skip_intervals: List[Dict[str, Any]]
    intro: Union[Tuple[int, int], List[int]]
    outro: Union[Tuple[int, int], List[int]]
    thumbnails: Union[str, List[str]]
    extra: Dict[str, Any]


class SourceContext(TypedDict, total=False):
    referer: str
    origin: str
    user_agent: str
    cookies: Dict[str, str]
    vk_id: str
    headers: Dict[str, str]
    extra: Dict[str, Any]


class AnimeExtra(TypedDict, total=False):
    shikimori_id: Union[int, str]
    raw_response: Any
    genres: List[str]
    year: Union[int, str]
    rating: float
    votes: int
    alias: str
    director: str
    series: str
    type: str
    timer: Union[float, str]
    screen_images: List[str]
    is_favorite: Union[int, bool]
    is_likes: Union[int, bool]
    extra: Dict[str, Any]


__all__ = [
    "MediaStreamExtra",
    "MediaExtra",
    "SourceContext",
    "AnimeExtra",
    "TypedDict",
    "NotRequired",
    "Required",
    "Optional",
    "Union",
]
