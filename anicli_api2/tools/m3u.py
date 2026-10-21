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
    """Формирует директивы ``#EXTVLCOPT`` из HTTP-заголовков видеопотока.

    Args:
        headers: Словарь HTTP-заголовков объекта :class:`~anicli_api2.models.Video`.

    Returns:
        Список строк ``#EXTVLCOPT:http-user-agent=...`` и/или ``#EXTVLCOPT:http-referrer=...``.
    """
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
    """Форматирует один элемент M3U-плейлиста с применением колбэков перезаписи URL."""
    url = rewrite_url(target) if rewrite_url is not None else video.url
    audio_url = (
        rewrite_audio_url(target)
        if video.audio_url and rewrite_audio_url is not None
        else video.audio_url
    )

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
    """Формирует строку M3U-плейлиста (``#EXTM3U``) из последовательности :class:`PlaylistItem`.

    При наличии раздельной аудиодорожки в ``item.video.audio_url`` автоматически добавляет
    директиву ``#EXTVLCOPT:input-slave={audio_url}`` перед ``#EXTINF``.

    Args:
        items: Последовательность элементов плейлиста :class:`~anicli_api2.tools.playlist.PlaylistItem`.
        rewrite_item_url: Опциональная функция для перезаписи URL видеопотока каждого элемента
            (например, для маршрутизации потока через локальный реверс-прокси).
            Принимает :class:`~anicli_api2.tools.playlist.PlaylistItem` и возвращает строку URL.
        rewrite_audio_url: Опциональная функция для перезаписи URL внешней аудиодорожки
            (вызывается только тогда, когда ``item.video.audio_url`` задан).
            Принимает :class:`~anicli_api2.tools.playlist.PlaylistItem` и возвращает строку URL.
        include_vlc_headers: Если ``True``, добавляет директивы ``#EXTVLCOPT:http-user-agent=...``
            и ``#EXTVLCOPT:http-referrer=...`` перед ``#EXTINF`` при наличии соответствующих
            заголовков в ``item.video.headers``.

    Returns:
        Строка плейлиста в формате ``#EXTM3U``, где элементы разделены ``\\n\\n``.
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
    """Формирует строку M3U-плейлиста (``#EXTM3U``) напрямую из последовательности объектов :class:`Video`.

    При наличии раздельной аудиодорожки в ``video.audio_url`` автоматически добавляет
    директиву ``#EXTVLCOPT:input-slave={audio_url}`` перед ``#EXTINF``.

    Args:
        videos: Последовательность объектов :class:`~anicli_api2.models.Video`.
        titles: Опциональная последовательность названий серий, соответствующая ``videos``.
            Если равна ``None``, используются заголовки по умолчанию ``"Episode {i + 1}"``.
        rewrite_video_url: Опциональная функция для перезаписи URL каждого объекта
            :class:`~anicli_api2.models.Video`.
        rewrite_audio_url: Опциональная функция для перезаписи URL внешней аудиодорожки
            каждого объекта :class:`~anicli_api2.models.Video` (вызывается только тогда,
            когда ``video.audio_url`` задан).
        include_vlc_headers: Если ``True``, добавляет директивы ``#EXTVLCOPT:http-user-agent=...``
            и ``#EXTVLCOPT:http-referrer=...`` перед ``#EXTINF`` при наличии соответствующих
            заголовков в ``video.headers``.

    Returns:
        Строка плейлиста в формате ``#EXTM3U``, где элементы разделены ``\\n\\n``.

    Raises:
        ValueError: Если ``titles`` передан и ``len(videos) != len(titles)``.
    """
    if titles is not None and len(videos) != len(titles):
        raise ValueError(
            f"videos and titles must have the same length, got {len(videos)} and {len(titles)}"
        )

    if not videos:
        return _M3U_HEADER

    resolved_titles = (
        titles if titles is not None else [f"Episode {i + 1}" for i in range(len(videos))]
    )

    blocks = [
        _format_entry(
            target=video,
            video=video,
            title=title,
            rewrite_url=rewrite_video_url,
            rewrite_audio_url=rewrite_audio_url,
            include_vlc_headers=include_vlc_headers,
        )
        for video, title in zip(videos, resolved_titles)
    ]
    return "\n\n".join([_M3U_HEADER, *blocks])
