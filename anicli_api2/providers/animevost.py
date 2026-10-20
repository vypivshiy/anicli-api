"""Провайдер аниме-каталога AnimeVost (animevost.org / vost.pw)."""

from __future__ import annotations

import re
from re import Pattern
from typing import Any, ClassVar, TypedDict, cast

from httpx2 import HTTPError

from anicli_api2.exceptions import APIExtractorError, APIProviderError
from anicli_api2.models import (
    Anime,
    AnimeTarget,
    Episode,
    HttpUrl,
    OngoingItem,
    SearchItem,
    Source,
    SourceTarget,
    Video,
)
from anicli_api2.providers._parsers import animevost_parser as p
from anicli_api2.providers.base import BaseProvider


class T_Extra(TypedDict):
    """Дополнительные данные карточки тайтла AnimeVost."""

    json: p.ItemJson


class T_EpisodeExtra(TypedDict):
    """Дополнительные данные эпизода и источника AnimeVost."""

    json: p.PlaylistResponseJson


class AnimeVost(BaseProvider):
    """Провайдер каталога AnimeVost поверх официального JSON API (``api.animevost.org/v1``).

    Поддерживает поиск, получение списка обновлений (онгоингов), разрешение прямых
    ссылок на релизы с основного домена ``animevost.org`` и зеркал ``vost.pw``,
    а также извлечение прямых MP4-потоков ``480p`` (``std``) и ``720p`` (``hd``)
    с проверкой доступности HD-потока через ``HEAD``-запрос.

    Attributes:
        BASE_URL: Базовый URL REST API провайдера AnimeVost.
        URL_PATTERN: Регулярное выражение для проверки ссылок на страницы тайтлов
            ``animevost.org`` и зеркал ``vost.pw``.
    """

    BASE_URL: ClassVar[str] = "https://api.animevost.org/v1/"
    """Базовый URL REST API AnimeVost."""

    URL_PATTERN: ClassVar[Pattern[str]] = re.compile(
        r"https?://(?:[\w-]+\.)?(?:animevost\.org|vost\.pw)/tip/[\w-]+/\d+-[\w-]+\.html"
    )
    """Регулярное выражение для валидации прямых ссылок на релизы AnimeVost и зеркал."""

    _ID_PATTERN: ClassVar[Pattern[str]] = re.compile(r"/tip/[\w-]+/(\d+)-")

    def _extract_id_from_url(self, url: HttpUrl) -> str:
        """Извлекает числовой идентификатор релиза из URL страницы AnimeVost.

        Args:
            url: Полный HTTP/HTTPS URL страницы релиза (например,
                ``'https://animevost.org/tip/tv/1234-serial-experiments-lain.html'``).

        Returns:
            Строковое представление числового ID релиза (например, ``'1234'``).

        Raises:
            APIProviderError: Если из URL не удалось извлечь числовой ID.
        """
        match = self._ID_PATTERN.search(url)
        if not match:
            raise APIProviderError(f"[AnimeVost] Failed to extract anime ID from URL: {url!r}")
        return match[1]

    async def search(self, query: str) -> list[SearchItem[T_Extra]]:
        """Выполняет поиск тайтлов в каталоге AnimeVost по названию.

        Args:
            query: Поисковый запрос.

        Returns:
            Список найденных карточек :class:`~anicli_api2.models.SearchItem`
            с ``url=None`` и сырым JSON-объектом релиза в ``extra['json']``.

        Raises:
            APIProviderError: При транспортной ошибке или ошибке ответа API.
        """
        value = self._unwrap(await p.AnimeVostAPI.async_search(self.client, query=query))
        return [
            SearchItem(
                id=str(i["id"]),
                title=i["title"],
                thumbnail=i["urlImagePreview"],
                url=None,
                extra={"json": i},
            )
            for i in value["data"]
        ]

    async def ongoing(self) -> list[OngoingItem[T_Extra]]:
        """Возвращает список последних обновлённых релизов (онгоингов) AnimeVost.

        Returns:
            Список карточек :class:`~anicli_api2.models.OngoingItem`
            с ``url=None`` и сырым JSON-объектом релиза в ``extra['json']``.

        Raises:
            APIProviderError: При транспортной ошибке или ошибке ответа API.
        """
        value = self._unwrap(await p.AnimeVostAPI.async_last(self.client, page=1, quantity=30))
        return [
            OngoingItem(
                id=str(i["id"]),
                title=i["title"],
                thumbnail=i["urlImagePreview"],
                url=None,
                extra={"json": i},
            )
            for i in value["data"]
        ]

    async def get_anime(self, target: AnimeTarget[T_Extra]) -> Anime[T_Extra]:
        """Возвращает карточку тайтла :class:`~anicli_api2.models.Anime` по элементу каталога или URL.

        Если передан :class:`~anicli_api2.models.SearchItem` или
        :class:`~anicli_api2.models.OngoingItem` с предзагруженным словарём
        ``extra['json']``, конструирует :class:`~anicli_api2.models.Anime` без сетевых
        запросов. Если передана прямая веб-ссылка на ``animevost.org`` или ``vost.pw``,
        извлекает числовой ID через :meth:`_normalize_target` и возвращает карточку
        с минимальными метаданными для последующего вызова :meth:`get_episodes`.

        Args:
            target: Объект :class:`~anicli_api2.models.SearchItem`,
                :class:`~anicli_api2.models.OngoingItem` или прямая ссылка на релиз.

        Returns:
            Объект :class:`~anicli_api2.models.Anime`.

        Raises:
            APIProviderError: Если передан неподдерживаемый URL или некорректный тип ``target``.
        """
        item = self._normalize_target(target)
        if "json" in item.extra:
            data = item.extra["json"]
            return Anime(
                id=item.id,
                title=item.title,
                url=item.url,
                thumbnail=item.thumbnail,
                description=data.get("description"),
                extra={"json": data},
            )
        return Anime(
            id=item.id,
            title=item.title,
            url=item.url,
            thumbnail=item.thumbnail,
            description=None,
            extra=cast(Any, {}),
        )

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[T_EpisodeExtra]]:
        """Возвращает список серий для указанного тайтла из API плейлиста AnimeVost.

        Args:
            anime: Объект :class:`~anicli_api2.models.Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список объектов :class:`~anicli_api2.models.Episode` с ``id=None``,
            порядковым номером ``ordinal`` (начиная с 1) и данными потоков в ``extra['json']``.

        Raises:
            APIProviderError: Если ``anime.id`` не является числом или запрос к API
                плейлиста завершился ошибкой.
        """
        try:
            anime_id = int(anime.id)
        except ValueError as exc:
            raise APIProviderError(f"[AnimeVost] Invalid numeric anime ID: {anime.id!r}") from exc
        value = self._unwrap(await p.AnimeVostAPI.async_playlist(self.client, id=anime_id))
        return [
            Episode(id=None, title=data["name"], ordinal=i, extra={"json": data})
            for i, data in enumerate(value, 1)
        ]

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_EpisodeExtra]]:
        """Возвращает список источников просмотра для выбранного эпизода.

        Поскольку AnimeVost раздаёт собственные MP4-потоки напрямую через API плейлиста,
        возвращает единственный внутренний источник с ``title="AnimeVost"``,
        ``url=None`` и ``id=None``.

        Args:
            episode: Объект :class:`~anicli_api2.models.Episode` из :meth:`get_episodes`.

        Returns:
            Список из одного объекта :class:`~anicli_api2.models.Source` с данными
            потоков в ``extra['json']``.
        """
        return [
            Source(
                title="AnimeVost",
                url=None,
                id=None,
                extra={"json": episode.extra["json"]},
            )
        ]

    async def get_videos(self, source: SourceTarget[T_EpisodeExtra]) -> list[Video[Any]]:
        """Извлекает прямые MP4-видеопотоки из внутреннего источника AnimeVost.

        Возвращает поток ``480p`` (``std``) и проверяет доступность потока ``720p`` (``hd``)
        с помощью HTTP ``HEAD``-запроса (с ``follow_redirects=True``), так как у старых
        релизов HD-версия может отсутствовать на сервере.

        Args:
            source: Объект :class:`~anicli_api2.models.Source`, полученный из :meth:`get_sources`.

        Returns:
            Список доступных объектов :class:`~anicli_api2.models.Video` (``480p`` и,
            при успешной проверке, ``720p``).

        Raises:
            APIExtractorError: Если передан не объект :class:`~anicli_api2.models.Source`
                или не найдено ни одного доступного видеопотока.
        """
        if not isinstance(source, Source):
            raise APIExtractorError("AnimeVost requires a Source object")
        data = source.extra.get("json", {})
        std_url = data.get("std")
        hd_url = data.get("hd")

        videos: list[Video[Any]] = []
        if std_url:
            videos.append(Video(format="mp4", quality=480, url=std_url))
        if hd_url:
            req_kwargs: dict[str, Any] = {}
            if source.headers:
                req_kwargs["headers"] = source.headers
            if source.cookies:
                req_kwargs["cookies"] = source.cookies
            try:
                resp = await self.client.head(hd_url, follow_redirects=True, **req_kwargs)
                if resp.is_success:
                    videos.append(Video(format="mp4", quality=720, url=hd_url))
            except HTTPError:
                pass
        if not videos:
            raise APIExtractorError("[AnimeVost] No video streams found")
        return videos
