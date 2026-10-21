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
    """Элемент плейлиста, связывающий разрешённый видеопоток с полным контекстом релиза.

    Attributes:
        anime: Карточка аниме-тайтла :class:`~anicli_api2.models.Anime`.
        episode: Объект серии :class:`~anicli_api2.models.Episode`.
        source: Выбранный источник (озвучка/плеер) :class:`~anicli_api2.models.Source`.
        video: Разрешённый прямой медиапоток :class:`~anicli_api2.models.Video`.
        title: Сформатированное отображаемое название элемента плейлиста.
    """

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
    """Формирует стандартный заголовок серии для плейлиста.

    Args:
        anime: Карточка аниме-тайтла.
        episode: Объект текущего эпизода.
        source: Выбранный источник озвучки/плеера.
        video: Выбранный видеопоток.

    Returns:
        Строка вида ``"{anime.title} - {episode.ordinal} {episode.title}"``.
    """
    return f"{anime.title} - {episode.ordinal} {episode.title}"


def select_video_by_quality(
    videos: Sequence[Video[TExtra]],
    target_quality: int,
) -> Video[TExtra]:
    """Выбирает из последовательности видеопоток с разрешением, ближайшим к целевому.

    Args:
        videos: Непустая последовательность объектов :class:`~anicli_api2.models.Video`.
        target_quality: Желаемое разрешение видео (например, ``1080`` или ``720``).

    Returns:
        Объект :class:`~anicli_api2.models.Video` с минимальной абсолютной разницей
        ``abs(video.quality - target_quality)``.

    Raises:
        ValueError: Если последовательность ``videos`` пуста.
    """
    if not videos:
        raise ValueError("videos sequence must not be empty")
    return min(videos, key=lambda v: abs(v.quality - target_quality))


get_video_by_quality = select_video_by_quality
"""Алиас функции :func:`select_video_by_quality` для обратной совместимости."""


def get_source_identity(source: Source[Any]) -> tuple[str, str | None]:
    """Вычисляет устойчивый идентификатор источника озвучки/плеера между сериями.

    Логика сопоставления:
    - Если ``source.url`` задан, пытается определить класс видео-экстрактора через
      :meth:`~anicli_api2.providers.base.BaseProvider._find_extractor`. При успехе
      возвращает ``(source.title, extractor_cls.__name__)``, что гарантирует совпадение
      при смене зеркал (например, ``kodik.info`` -> ``kodik.biz``) или поддоменов CDN.
    - Если ``source.url`` не распознан ни одним зарегистрированным экстрактором,
      использует домен второго уровня (например, ``s1.aniboom.one`` -> ``aniboom.one``).
    - Если ``source.url`` равен ``None`` (внутренние потоки провайдера), возвращает
      ``(source.title, None)``, поскольку ``source.id`` у ряда провайдеров меняется
      от серии к серии.

    Args:
        source: Объект :class:`~anicli_api2.models.Source`.

    Returns:
        Кортеж ``(source.title, provider_or_domain_key)``.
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

    Для каждого эпизода из ``episodes``:
    1. Запрашивает доступные источники через ``await provider.get_sources(episode)``.
    2. Ищет первый источник, у которого :func:`get_source_identity` совпадает с
       ``reference_source``. Если такой источник отсутствует в серии, итерация
       прекращается.
    3. Запрашивает видеопотоки через ``await provider.get_videos(matched_source)``.
       Если список потоков пуст, итерация прекращается.
    4. Выбирает видеопоток: при ``strict_quality=False`` берёт ближайшее разрешение
       через :func:`select_video_by_quality`; при ``strict_quality=True`` ищет точное
       совпадение ``v.quality == reference_video.quality`` и пропускает серию, если
       оно не найдено.
    5. Возвращает неизменяемый объект :class:`PlaylistItem`.

    Args:
        provider: Экземпляр провайдера :class:`~anicli_api2.providers.base.BaseProvider`.
        episodes: Последовательность серий :class:`~anicli_api2.models.Episode` для обхода.
        anime: Карточка тайтла :class:`~anicli_api2.models.Anime`.
        reference_source: Эталонный источник озвучки/плеера, выбранный пользователем.
        reference_video: Эталонный видеопоток, определяющий желаемое качество.
        title_formatter: Функция форматирования названия серии (по умолчанию
            :func:`default_title_formatter`).
        strict_quality: Если ``True``, пропускать серии без точного совпадения качества
            вместо выбора ближайшего разрешения.

    Yields:
        Объекты :class:`PlaylistItem` для каждой успешно разрешённой серии.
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
