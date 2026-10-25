"""Итератор срезов эпизодов (slice-play) и вспомогательные функции выбора видео и источников."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypeAlias
from urllib.parse import urlsplit

from ..models import Anime, Episode, Source, TExtra, Video
from ..providers.base import BaseProvider

__all__ = [
    "PlaylistItem",
    "TitleFormatter",
    "default_title_formatter",
    "get_source_identity",
    "get_video_by_quality",
    "iter_playlist",
    "select_video_by_quality",
]


@dataclass(frozen=True, slots=True)
class PlaylistItem:
    """Элемент плейлиста, связывающий разрешённый видеопоток с контекстом релиза и серии."""

    anime: Anime[Any]
    episode: Episode[Any]
    source: Source[Any]
    video: Video[Any]
    title: str


TitleFormatter: TypeAlias = Callable[[Anime[Any], Episode[Any], Source[Any], Video[Any]], str]
"""Тип функции форматирования заголовка элемента плейлиста."""


def default_title_formatter(
    anime: Anime[Any],
    episode: Episode[Any],
    source: Source[Any],
    video: Video[Any],
) -> str:
    """Формирует стандартный заголовок серии для элемента плейлиста.

    Args:
        anime (Anime[Any]): Карточка аниме-тайтла.
        episode (Episode[Any]): Объект текущего эпизода.
        source (Source[Any]): Выбранный источник озвучки и плеера.
        video (Video[Any]): Выбранный видеопоток.

    Returns:
        str: Строка вида `"{anime.title} - {episode.ordinal} {episode.title}"`.
    """
    return f"{anime.title} - {episode.ordinal} {episode.title}"


def select_video_by_quality(
    videos: Sequence[Video[TExtra]],
    target_quality: int,
) -> Video[TExtra]:
    """Выбирает из последовательности видеопоток с разрешением, ближайшим к целевому.

    Args:
        videos (Sequence[Video[TExtra]]): Непустая последовательность объектов `Video`.
        target_quality (int): Желаемое разрешение видео по короткой стороне (например, 1080).

    Returns:
        Video[TExtra]: Видеопоток с минимальным отклонением качества от `target_quality`.

    Raises:
        ValueError: Если последовательность `videos` пуста.
    """
    if not videos:
        raise ValueError("videos sequence must not be empty")
    return min(videos, key=lambda v: abs(v.quality - target_quality))


get_video_by_quality = select_video_by_quality
"""Алиас функции `select_video_by_quality` для обратной совместимости."""


def get_source_identity(source: Source[Any]) -> tuple[str, str | None]:
    """Вычисляет устойчивый ключ идентификации источника озвучки и плеера между сериями.

    Args:
        source (Source[Any]): Объект источника просмотра.

    Returns:
        tuple[str, str | None]: Пара `(source.title, идентификатор_плеера_или_домена)`.
    """
    if source.url:
        extractor_cls = BaseProvider._find_extractor(source.url)
        if extractor_cls is not None:
            return (source.title, extractor_cls.__name__)
        parsed = urlsplit(source.url)
        host = (parsed.hostname or parsed.netloc.split(":", 1)[0]).strip(".")
        domain = ".".join(host.split(".")[-2:]) if host else None
        return (source.title, domain or None)
    return (source.title, None)


async def iter_playlist(
    provider: BaseProvider,
    episodes: Sequence[Episode[Any]],
    *,
    anime: Anime[Any],
    reference_source: Source[Any],
    reference_video: Video[Any],
    title_formatter: TitleFormatter = default_title_formatter,
    strict_quality: bool = False,
) -> AsyncIterator[PlaylistItem]:
    """Асинхронно итерируется по срезу серий, подбирая совпадающий источник и качество видео.

    Args:
        provider (BaseProvider): Экземпляр провайдера аниме-каталога.
        episodes (Sequence[Episode[Any]]): Последовательность серий для обхода.
        anime (Anime[Any]): Карточка аниме-тайтла.
        reference_source (Source[Any]): Эталонный источник озвучки и плеера.
        reference_video (Video[Any]): Эталонный видеопоток, задающий целевое качество.
        title_formatter (TitleFormatter): Функция форматирования отображаемого названия серии.
        strict_quality (bool): Пропускать ли серии без точного совпадения разрешения `reference_video.quality`.

    Yields:
        PlaylistItem: Сформированный элемент плейлиста для очередной серии.
    """
    target_identity = get_source_identity(reference_source)

    for episode in episodes:
        sources = await provider.get_sources(episode)
        matched_source = next(
            (s for s in sources if get_source_identity(s) == target_identity),
            None,
        )
        if matched_source is None:
            return

        videos = await provider.get_videos(matched_source)
        if not videos:
            return

        if strict_quality:
            matched_video = next(
                (v for v in videos if v.quality == reference_video.quality),
                None,
            )
            if matched_video is None:
                continue
        else:
            matched_video = select_video_by_quality(videos, reference_video.quality)

        title = title_formatter(anime, episode, matched_source, matched_video)
        yield PlaylistItem(
            anime=anime,
            episode=episode,
            source=matched_source,
            video=matched_video,
            title=title,
        )
