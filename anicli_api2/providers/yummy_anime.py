"""Провайдер аниме-каталога YummyAnime (``site.yummyani.me`` / ``api.yani.tv``).

Работает поверх публичного REST API ``api.yani.tv`` с русской локализацией (``Lang: ru``),
поддерживает получение карточки тайтла без лишних сетевых запросов из элементов поиска
и онгоингов, разрешение прямых веб-ссылок на каталог, автоматическую фильтрацию
неподдерживаемых сторонних iframe-плееров (например, ``alloha``) на этапе формирования
списка серий и делегирование извлечения видеопотоков зарегистрированным
классам :class:`~anicli_api2.extractors.base.VideoExtractor` (включая
:class:`~anicli_api2.extractors.CdnVideoHub` и :class:`~anicli_api2.extractors.Kodik`).
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from re import Pattern
from typing import Any, ClassVar, TypedDict, cast

from .. import extractors
from ..exceptions import APIProviderError
from ..models import (
    Anime,
    AnimeTarget,
    Episode,
    OngoingItem,
    SearchItem,
    Source,
    SourceTarget,
    Video,
)
from ._parsers import yummy_anime_me_parser as p
from .base import BaseProvider

__all__ = (
    "T_CatalogExtra",
    "T_EpisodeExtra",
    "T_SourceExtra",
    "YummyAnime",
)


def _normalize_url(url: str) -> str:
    """Преобразует protocol-relative URL (``//...``) в полный HTTPS URL.

    Args:
        url: Исходная ссылка на постер или iframe плеера.

    Returns:
        Полный URL со схемой ``https:``, если исходная строка начиналась с ``//``,
        иначе исходная строка без изменений.
    """
    if url.startswith("//"):
        return f"https:{url}"
    return url


class T_CatalogExtra(TypedDict):
    """Дополнительные метаданные карточки каталога и тайтла :class:`YummyAnime`.

    Attributes:
        json: Полный JSON-объект тайтла ``AnimeItemJson`` из ответа ``api.yani.tv``.
    """

    json: p.AnimeItemJson


class T_EpisodeExtra(TypedDict):
    """Контекст серии :class:`Episode` провайдера :class:`YummyAnime`.

    Attributes:
        videos: Отфильтрованный список поддерживаемых видеозаписей серии из ``api.yani.tv``.
    """

    videos: list[p.VideoItemJson]


class T_SourceExtra(TypedDict):
    """Контекст источника :class:`Source` провайдера :class:`YummyAnime`.

    Attributes:
        json: Исходный JSON-объект видеозаписи ``VideoItemJson``.
    """

    json: p.VideoItemJson


class YummyAnime(BaseProvider):
    """Провайдер аниме-каталога YummyAnime (``https://site.yummyani.me``).

    Использует REST API ``https://api.yani.tv`` с заголовком ``Lang: ru`` для получения
    русскоязычных названий и описаний.
    """

    BASE_URL: ClassVar[str] = "https://site.yummyani.me"
    URL_PATTERN: ClassVar[Pattern[str]] = re.compile(
        r"https?://(?:[\w-]+\.)?(?:yummyani\.me|yummy-anime\.ru)/catalog/item/[\w-]+"
    )

    @classmethod
    def _is_supported_player(cls, iframe_url: str) -> bool:
        """Проверяет, поддерживается ли ``iframe_url`` хотя бы одним зарегистрированным экстрактором.

        Args:
            iframe_url: Нормализованный HTTP/HTTPS URL на embed-страницу плеера.

        Returns:
            ``True``, если один из классов в :mod:`anicli_api2.extractors` возвращает
            ``True`` при вызове ``suitable(iframe_url)``, иначе ``False``.
        """
        for name in extractors.__all__:
            if name == "VideoExtractor":
                continue
            extractor_cls = getattr(extractors, name)
            if extractor_cls.suitable(iframe_url):
                return True
        return False

    async def search(self, query: str) -> list[SearchItem[T_CatalogExtra]]:
        """Выполняет поиск аниме по текстовому запросу через ``GET /anime``.

        Args:
            query: Поисковая подстрока.

        Returns:
            Список карточек :class:`~anicli_api2.models.SearchItem` с предзагруженным
            JSON-объектом тайтла в ``extra["json"]``.

        Raises:
            APIProviderError: При транспортной ошибке или ответе с ошибкой от ``api.yani.tv``.
        """
        value = self._unwrap(
            await p.YummyAnimeApi.async_search_anime(
                self.client,
                q=query,
                offset=0,
                limit=20,
            )
        )
        return [
            SearchItem(
                id=str(data["anime_id"]),
                title=data["title"],
                thumbnail=_normalize_url(data["poster"]["medium"]),
                url=f"{self.BASE_URL}/catalog/item/{data['anime_url']}",
                extra={"json": data},
            )
            for data in value["response"]
        ]

    async def ongoing(self) -> list[OngoingItem[T_CatalogExtra]]:
        """Возвращает список вышедших онгоингов (``status=ongoing``, ``ep_from=1``).

        Returns:
            Список карточек :class:`~anicli_api2.models.OngoingItem` с предзагруженным
            JSON-объектом тайтла в ``extra["json"]``.

        Raises:
            APIProviderError: При транспортной ошибке или ответе с ошибкой от ``api.yani.tv``.
        """
        value = self._unwrap(
            await p.YummyAnimeApi.async_ongoing(
                self.client,
                offset=0,
                limit=20,
            )
        )
        return [
            OngoingItem(
                id=str(data["anime_id"]),
                title=data["title"],
                thumbnail=_normalize_url(data["poster"]["medium"]),
                url=f"{self.BASE_URL}/catalog/item/{data['anime_url']}",
                extra={"json": data},
            )
            for data in value["response"]
        ]

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_CatalogExtra]:
        """Возвращает карточку :class:`~anicli_api2.models.Anime` из элемента каталога или по URL.

        Если передан :class:`~anicli_api2.models.SearchItem` или
        :class:`~anicli_api2.models.OngoingItem` с предзагруженным ``extra["json"]``,
        формирует объект :class:`~anicli_api2.models.Anime` мгновенно без дополнительных
        HTTP-запросов. При передаче прямой веб-ссылки запрашивает ``GET /anime/{id_or_alias}``.

        Args:
            target: Карточка :class:`~anicli_api2.models.SearchItem`,
                :class:`~anicli_api2.models.OngoingItem` или прямая ссылка на страницу
                тайтла (:data:`~anicli_api2.models.HttpUrl`).

        Returns:
            Объект :class:`~anicli_api2.models.Anime` с метаданными и ``extra["json"]``.

        Raises:
            APIProviderError: Если URL не поддерживается провайдером или запрос к API
                завершился ошибкой.
        """
        item = self._normalize_target(target)
        if isinstance(item.extra, Mapping) and "json" in item.extra:
            data = cast(p.AnimeItemJson, item.extra["json"])
            url = item.url or f"{self.BASE_URL}/catalog/item/{data['anime_url']}"
            thumbnail = item.thumbnail or _normalize_url(data["poster"]["medium"])
            return Anime(
                id=str(data["anime_id"]),
                title=data["title"],
                url=url,
                thumbnail=thumbnail,
                description=data["description"],
                extra={"json": data},
            )

        value = self._unwrap(
            await p.YummyAnimeApi.async_get_anime(self.client, id_or_alias=item.id)
        )
        data = value["response"]
        return Anime(
            id=str(data["anime_id"]),
            title=data["title"],
            url=f"{self.BASE_URL}/catalog/item/{data['anime_url']}",
            thumbnail=_normalize_url(data["poster"]["medium"]),
            description=data["description"],
            extra={"json": data},
        )

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[T_EpisodeExtra]]:
        """Загружает список видеозаписей тайтла, фильтрует неподдерживаемые плееры и группирует по сериям.

        Плееры, для которых ни один зарегистрированный :class:`~anicli_api2.extractors.base.VideoExtractor`
        не возвращает ``suitable(iframe_url) == True`` (например, ``alloha``), автоматически
        отбрасываются.

        Args:
            anime: Объект :class:`~anicli_api2.models.Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список объектов :class:`~anicli_api2.models.Episode`, сгруппированных по номеру серии.

        Raises:
            APIProviderError: Если не удалось определить числовой ``anime_id`` или запрос
                к ``GET /anime/{id}/videos`` завершился ошибкой.
        """
        if isinstance(anime.extra, Mapping) and "json" in anime.extra:
            anime_id = int(anime.extra["json"]["anime_id"])
        elif anime.id.isdigit():
            anime_id = int(anime.id)
        else:
            raise APIProviderError(
                f"[YummyAnime] Numeric anime_id is required to fetch episodes, got {anime.id!r}"
            )

        value = self._unwrap(
            await p.YummyAnimeApi.async_anime_videos(self.client, id=anime_id)
        )
        mapping_videos: dict[str, list[p.VideoItemJson]] = {}
        for video in value["response"]:
            iframe_url = _normalize_url(video["iframe_url"])
            if not self._is_supported_player(iframe_url):
                continue
            normalized_video: p.VideoItemJson = {
                **video,
                "iframe_url": iframe_url,
            }
            mapping_videos.setdefault(video["number"], []).append(normalized_video)

        episodes: list[Episode[T_EpisodeExtra]] = []
        for idx, (num, videos) in enumerate(mapping_videos.items(), 1):
            ordinal = int(num) if num.isdigit() else idx
            episodes.append(
                Episode(
                    ordinal=ordinal,
                    title=f"Episode {num}",
                    id=str(num),
                    extra={"videos": videos},
                )
            )
        return episodes

    async def get_sources(
        self, episode: Episode[T_EpisodeExtra]
    ) -> list[Source[T_SourceExtra]]:
        """Формирует список вариантов озвучки и плееров (:class:`~anicli_api2.models.Source`) для серии.

        Args:
            episode: Объект :class:`~anicli_api2.models.Episode`, полученный из :meth:`get_episodes`.

        Returns:
            Список объектов :class:`~anicli_api2.models.Source` с нормализованным ``url``
            на embed-страницу плеера.
        """
        videos = episode.extra.get("videos", []) if isinstance(episode.extra, Mapping) else []
        return [
            Source(
                title=v["data"]["dubbing"],
                url=_normalize_url(v["iframe_url"]),
                id=str(v["video_id"]),
                extra={"json": v},
            )
            for v in videos
        ]

    async def get_videos(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        """Извлекает прямые видеопотоки из выбранного источника через зарегистрированные экстракторы.

        Делегирует разрешение ссылки ``source.url`` базовому методу
        :meth:`BaseProvider.get_videos`, который автоматически подбирает подходящий
        :class:`~anicli_api2.extractors.base.VideoExtractor` (например,
        :class:`~anicli_api2.extractors.CdnVideoHub`, :class:`~anicli_api2.extractors.Kodik`,
        :class:`~anicli_api2.extractors.Sibnet`, :class:`~anicli_api2.extractors.Aniboom`
        или :class:`~anicli_api2.extractors.Aksor`).

        Args:
            source: Объект :class:`~anicli_api2.models.Source` из :meth:`get_sources`
                или прямая ссылка на iframe-плеер.

        Returns:
            Список доступных видеопотоков :class:`~anicli_api2.models.Video`.

        Raises:
            APIExtractorError: Если у источника отсутствует URL, плеер не поддерживается
                или извлечение видеопотоков завершилось ошибкой.
        """
        return await super().get_videos(source)
