from __future__ import annotations

import sys
from typing import Any

if sys.version_info >= (3, 11):
    from typing import NotRequired, Required, TypedDict
else:
    from typing_extensions import NotRequired, Required, TypedDict


class MediaStreamExtra(TypedDict, total=False):
    resolution: str
    codec: str
    bandwidth: int
    fps: float | int
    audio_channels: int
    extra: dict[str, Any]


class MediaExtra(TypedDict, total=False):
    subtitles: list[dict[str, Any]]
    audio_tracks: list[dict[str, Any]]
    skip_intervals: list[dict[str, Any]]
    intro: tuple[int, int] | list[int]
    outro: tuple[int, int] | list[int]
    thumbnails: str | list[str]
    extra: dict[str, Any]


class SourceContext(TypedDict, total=False):
    referer: str
    origin: str
    user_agent: str
    cookies: dict[str, str]
    vk_id: str
    headers: dict[str, str]
    extra: dict[str, Any]


class AnimeExtra(TypedDict, total=False):
    shikimori_id: int | str
    raw_response: Any
    genres: list[str]
    year: int | str
    rating: float
    votes: int
    alias: str
    director: str
    series: str
    type: str
    timer: float | str
    screen_images: list[str]
    is_favorite: int | bool
    is_likes: int | bool
    extra: dict[str, Any]


__all__ = [
    "MediaStreamExtra",
    "MediaExtra",
    "SourceContext",
    "AnimeExtra",
    "TypedDict",
    "NotRequired",
    "Required",
]
