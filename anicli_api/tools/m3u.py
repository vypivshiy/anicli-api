"""Генераторы M3U-плейлистов для последовательностей :class:`PlaylistItem` и :class:`Video`."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeVar

from ..models import Video
from .playlist import PlaylistItem

__all__ = [
    "generate_m3u",
    "generate_m3u_from_videos",
]

_M3U_HEADER = "#EXTM3U"
_T = TypeVar("_T")


def _format_vlc_headers(headers: Mapping[str, str]) -> list[str]:
    user_agent: str | None = None
    referrer: str | None = None

    for key, value in headers.items():
        if not value:
            continue
        lower_key = key.lower()
        if lower_key == "user-agent":
            user_agent = value
        elif lower_key in ("referer", "referrer"):
            referrer = value

    lines: list[str] = []
    if user_agent is not None:
        lines.append(f"#EXTVLCOPT:http-user-agent={user_agent}")
    if referrer is not None:
        lines.append(f"#EXTVLCOPT:http-referrer={referrer}")
    return lines


def _format_entry(
    *,
    target: _T,
    video: Video[Any],
    title: str,
    rewrite_url: Callable[[_T], str] | None = None,
    rewrite_audio_url: Callable[[_T], str] | None = None,
    include_vlc_headers: bool = False,
) -> str:
    url = rewrite_url(target) if rewrite_url is not None else video.url
    audio_url = rewrite_audio_url(target) if video.audio_url and rewrite_audio_url is not None else video.audio_url

    lines: list[str] = []
    if include_vlc_headers and video.headers:
        lines.extend(_format_vlc_headers(video.headers))
    if audio_url:
        lines.append(f"#EXTVLCOPT:input-slave={audio_url}")
    lines.append(f"#EXTINF:0,{title}")
    lines.append(url)
    return "\n".join(lines)


def generate_m3u(
    items: Sequence[PlaylistItem],
    *,
    rewrite_item_url: Callable[[PlaylistItem], str] | None = None,
    rewrite_audio_url: Callable[[PlaylistItem], str] | None = None,
    include_vlc_headers: bool = False,
) -> str:
    """Формирует текст M3U-плейлиста (`#EXTM3U`) из последовательности элементов плейлиста.

    Args:
        items (Sequence[PlaylistItem]): Элементы плейлиста для включения в M3U.
        rewrite_item_url (Callable[[PlaylistItem], str] | None): Функция перезаписи URL видеопотока каждого элемента.
        rewrite_audio_url (Callable[[PlaylistItem], str] | None): Функция перезаписи URL внешней аудиодорожки.
        include_vlc_headers (bool): Добавлять ли директивы `#EXTVLCOPT` с HTTP-заголовками потока.

    Returns:
        str: Строка плейлиста в формате `#EXTM3U`.
    """
    if not items:
        return _M3U_HEADER

    blocks = [
        _format_entry(
            target=item,
            video=item.video,
            title=item.title,
            rewrite_url=rewrite_item_url,
            rewrite_audio_url=rewrite_audio_url,
            include_vlc_headers=include_vlc_headers,
        )
        for item in items
    ]
    return "\n\n".join([_M3U_HEADER, *blocks])


def generate_m3u_from_videos(
    videos: Sequence[Video[Any]],
    titles: Sequence[str] | None = None,
    *,
    rewrite_video_url: Callable[[Video[Any]], str] | None = None,
    rewrite_audio_url: Callable[[Video[Any]], str] | None = None,
    include_vlc_headers: bool = False,
) -> str:
    """Формирует текст M3U-плейлиста (`#EXTM3U`) напрямую из последовательности объектов `Video`.

    Args:
        videos (Sequence[Video[Any]]): Последовательность видеопотоков.
        titles (Sequence[str] | None): Названия серий (по умолчанию `'Episode {i + 1}'`).
        rewrite_video_url (Callable[[Video[Any]], str] | None): Функция перезаписи URL видеопотока.
        rewrite_audio_url (Callable[[Video[Any]], str] | None): Функция перезаписи URL внешней аудиодорожки.
        include_vlc_headers (bool): Добавлять ли директивы `#EXTVLCOPT` с HTTP-заголовками потока.

    Returns:
        str: Строка плейлиста в формате `#EXTM3U`.

    Raises:
        ValueError: Если `titles` передан и его длина не совпадает с длиной `videos`.
    """
    if titles is not None and len(videos) != len(titles):
        raise ValueError(f"videos and titles must have the same length, got {len(videos)} and {len(titles)}")

    if not videos:
        return _M3U_HEADER

    resolved_titles = titles if titles is not None else [f"Episode {i + 1}" for i in range(len(videos))]

    blocks = [
        _format_entry(
            target=video,
            video=video,
            title=title,
            rewrite_url=rewrite_video_url,
            rewrite_audio_url=rewrite_audio_url,
            include_vlc_headers=include_vlc_headers,
        )
        for video, title in zip(videos, resolved_titles, strict=True)
    ]
    return "\n\n".join([_M3U_HEADER, *blocks])
