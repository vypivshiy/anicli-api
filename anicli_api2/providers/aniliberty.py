"""Провайдер аниме-каталога ``Aniliberty`` (aniliberty.top / API v1)."""

from __future__ import annotations

import re
import sys
from typing import Any, TypedDict

if sys.version_info >= (3, 11):
    from typing import NotRequired
else:
    from typing_extensions import NotRequired

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.models import (
    Anime,
    AnimeTarget,
    Episode,
    OngoingItem,
    SearchItem,
    Source,
    SourceTarget,
    Video,
)
from anicli_api2.providers._parsers import aniliberty_parser as p
from anicli_api2.providers.base import BaseProvider


class T_CatalogExtra(TypedDict):
    """Контекст карточки каталога и релиза ``Aniliberty``."""

    json: p.CatalogReleaseJson | p.ReleaseDetailJson
    episodes: NotRequired[list[p.EpisodeJson]]


class T_EpisodeExtra(TypedDict):
    """Контекст эпизода ``Aniliberty``."""

    json: p.EpisodeJson


class T_SourceExtra(TypedDict):
    """Контекст источника видеопотоков ``Aniliberty``."""

    json: p.EpisodeJson
    hls_480: str | None
    hls_720: str | None
    hls_1080: str | None


class Aniliberty(BaseProvider):
    """Провайдер каталога и потокового видео ``Aniliberty`` (ex-AniLibria).

    Работает поверх публичного REST API ``https://aniliberty.top/api/v1``:
    - элементы каталога (:meth:`search`, :meth:`ongoing`) содержат полные метаданные
      релиза в ``extra["json"]`` и каноническую веб-ссылку
      ``https://aniliberty.top/anime/releases/release/<alias>``;
    - :meth:`get_anime` создаёт :class:`Anime` из предзагруженных данных карточки без
      дополнительного сетевого запроса, либо запрашивает ``async_get_release`` при
      передаче прямой веб-ссылки (кэшируя список эпизодов в ``Anime.extra["episodes"]``);
    - :meth:`get_videos` возвращает внутренние HLS (``m3u8``) потоки для доступных
      разрешений ``480p``, ``720p`` и опционального ``1080p``.
    """

    BASE_URL = "https://aniliberty.top"
    URL_PATTERN = re.compile(r"https?://(?:www\.)?aniliberty\.top/anime/releases/release/[\w-]+")

    def _release_url(self, alias: str) -> str:
        """Формирует канонический веб-URL страницы релиза по его ``alias``.

        Args:
            alias: Строковый символьный код (slug) релиза.

        Returns:
            Полный HTTPS URL страницы релиза на ``aniliberty.top``.
        """
        return f"{self.BASE_URL}/anime/releases/release/{alias}"

    async def search(self, query: str) -> list[SearchItem[T_CatalogExtra]]:
        """Выполняет поиск релизов в каталоге ``Aniliberty`` по текстовому запросу.

        Args:
            query: Поисковая подстрока.

        Returns:
            Список карточек :class:`SearchItem` с каноническими URL и сырым JSON в ``extra``.

        Raises:
            APIProviderError: При транспортной ошибке или HTTP-статусе ошибки API.
        """
        value = self._unwrap(await p.AnilibertyApi.async_search_catalog(self.client, search=query))
        return [
            SearchItem(
                id=str(i["id"]),
                title=i["name"]["main"],
                url=self._release_url(i["alias"]),
                thumbnail=i["poster"]["thumbnail"],
                extra={"json": i},
            )
            for i in value["data"]
        ]

    async def ongoing(self) -> list[OngoingItem[T_CatalogExtra]]:
        """Возвращает список текущих онгоингов и свежих релизов каталога ``Aniliberty``.

        Returns:
            Список карточек :class:`OngoingItem` с каноническими URL и сырым JSON в ``extra``.

        Raises:
            APIProviderError: При транспортной ошибке или HTTP-статусе ошибки API.
        """
        value = self._unwrap(await p.AnilibertyApi.async_ongoing_catalog(self.client))
        return [
            OngoingItem(
                id=str(i["id"]),
                title=i["name"]["main"],
                url=self._release_url(i["alias"]),
                thumbnail=i["poster"]["thumbnail"],
                extra={"json": i},
            )
            for i in value["data"]
        ]

    async def get_anime(self, target: AnimeTarget[T_CatalogExtra]) -> Anime[T_CatalogExtra]:
        """Возвращает полную карточку релиза :class:`Anime` по элементу каталога или веб-ссылке.

        Если передан объект :class:`SearchItem` или :class:`OngoingItem` с предзагруженным
        ``extra["json"]``, карточка :class:`Anime` собирается без дополнительных HTTP-запросов.
        При передаче прямой веб-ссылки ``https://aniliberty.top/anime/releases/release/<alias>``
        выполняется запрос ``AnilibertyApi.async_get_release``, а полученные эпизоды
        сохраняются в ``Anime.extra["episodes"]`` для последующего вызова :meth:`get_episodes`.

        Args:
            target: Карточка :class:`SearchItem`, :class:`OngoingItem` или прямая веб-ссылка.

        Returns:
            Объект :class:`Anime` с метаданными релиза.

        Raises:
            APIProviderError: Если URL не поддерживается провайдером или запрос к API завершился ошибкой.
        """
        item = self._normalize_target(target)
        if "json" in item.extra:
            data = item.extra["json"]
            return Anime(
                id=str(data["id"]),
                title=item.title,
                url=item.url or self._release_url(data["alias"]),
                thumbnail=item.thumbnail,
                description=data["description"],
                extra={"json": data},
            )

        detail = self._unwrap(await p.AnilibertyApi.async_get_release(self.client, id=item.id))
        return Anime(
            id=str(detail["id"]),
            title=detail["name"]["main"],
            url=self._release_url(detail["alias"]),
            thumbnail=detail["poster"]["thumbnail"],
            description=detail["description"],
            extra={"json": detail, "episodes": detail["episodes"]},
        )

    async def get_episodes(self, anime: Anime[T_CatalogExtra]) -> list[Episode[T_EpisodeExtra]]:
        """Возвращает список вышедших эпизодов релиза.

        Использует предзагруженный список ``anime.extra["episodes"]``, если релиз был
        получен по прямой ссылке в :meth:`get_anime`, либо запрашивает
        ``AnilibertyApi.async_get_release`` по идентификатору релиза.

        Args:
            anime: Объект :class:`Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список объектов :class:`Episode`.

        Raises:
            APIProviderError: При ошибке запроса к API релиза.
        """
        cached_episodes = anime.extra.get("episodes")
        if cached_episodes is not None:
            raw_episodes = cached_episodes
        else:
            value = self._unwrap(await p.AnilibertyApi.async_get_release(self.client, id=str(anime.id)))
            raw_episodes = value["episodes"]

        return [
            Episode(
                id=str(i["id"]),
                title=i["name"] or "Episode",
                ordinal=int(i["ordinal"]),
                extra={"json": i},
            )
            for i in raw_episodes
        ]

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_SourceExtra]]:
        """Возвращает встроенный источник ``Aniliberty`` с HLS-потоками для выбранного эпизода.

        Args:
            episode: Объект :class:`Episode`, полученный из :meth:`get_episodes`.

        Returns:
            Список из одного объекта :class:`Source` с ``url=None`` и ссылками HLS в ``extra``.
        """
        ep_json = episode.extra["json"]
        ep_id = str(episode.id) if episode.id is not None else str(ep_json["id"])
        return [
            Source(
                title="Aniliberty",
                url=None,
                id=ep_id,
                extra={
                    "json": ep_json,
                    "hls_480": ep_json.get("hls_480"),
                    "hls_720": ep_json.get("hls_720"),
                    "hls_1080": ep_json.get("hls_1080"),
                },
            )
        ]

    async def get_videos(self, source: SourceTarget[T_SourceExtra]) -> list[Video[Any]]:
        """Извлекает прямые HLS (``m3u8``) видеопотоки из объекта :class:`Source`.

        Включает все непустые разрешения из ``hls_480``, ``hls_720`` и опционального ``hls_1080``.

        Args:
            source: Объект :class:`Source`, полученный из :meth:`get_sources`.

        Returns:
            Список доступных видеопотоков :class:`Video` формата ``m3u8``.

        Raises:
            APIExtractorError: Если передан не объект :class:`Source` или отсутствуют доступные потоки.
        """
        if not isinstance(source, Source):
            raise APIExtractorError(
                f"[Aniliberty] Expected a Source instance with HLS streams in extra, got {type(source)!r}"
            )
        streams: tuple[tuple[int, str | None], ...] = (
            (480, source.extra.get("hls_480")),
            (720, source.extra.get("hls_720")),
            (1080, source.extra.get("hls_1080")),
        )
        videos = [Video(format="m3u8", quality=quality, url=url) for quality, url in streams if url]
        if not videos:
            raise APIExtractorError("[Aniliberty] No HLS streams available")
        return videos
