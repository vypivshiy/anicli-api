"""Провайдер каталога и видеопотоков SameBand (sameband.studio)."""

from __future__ import annotations

import re
from typing import Any, TypedDict
from urllib.parse import urlsplit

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
from anicli_api2.providers._parsers import sameband_parser as p
from anicli_api2.providers.base import BaseProvider

_RE_STREAM_CHUNK = re.compile(r"^\[(\d+)p\](.+)$")


class T_AnimeExtra(TypedDict):
    """Дополнительные метаданные карточки тайтла :class:`SameBand`.

    Attributes:
        player_url: Полный URL на iframe-страницу встроенного плеера SameBand.
    """

    player_url: str


class T_StreamItem(TypedDict):
    """Описание отдельного потока качества из плейлиста SameBand.

    Attributes:
        url: Полный HTTP/HTTPS URL на манифест потока (``.m3u8``).
        quality: Разрешение видео по короткой стороне (например, ``480``, ``720``, ``1080``).
        format: Формат видеопотока (``'m3u8'``).
    """

    url: str
    quality: int
    format: str


class T_EpisodeExtra(TypedDict):
    """Контекст серии :class:`SameBand`, передаваемый в ``Episode.extra`` и ``Source.extra``.

    Attributes:
        streams: Распарсенный список потоков различного разрешения для серии.
        raw: Исходный JSON-объект элемента плейлиста из ``PlaylistTxtAPI``.
    """

    streams: list[T_StreamItem]
    raw: p.PlaylistJson


class SameBand(BaseProvider):
    """Провайдер студии озвучки `sameband.studio <https://sameband.studio>`_.

    Извлекает карточки поиска и новинок из HTML-страниц сайта, парсит карточку
    тайтла для получения ссылки на iframe плеера, затем разрешает ссылку на
    JSON-плейлист ``Playerjs`` и формирует прямые HLS (``m3u8``) потоки в
    разрешениях ``480p``, ``720p`` и ``1080p``.
    """

    BASE_URL = "https://sameband.studio"
    URL_PATTERN = re.compile(r"https?://(?:www\.)?sameband\.studio/anime/[^/?#]+\.html")

    def _normalize_url(self, url: str) -> str:
        """Приводит относительный или protocol-relative URL к полному виду.

        Args:
            url: Исходная ссылка из HTML-разметки.

        Returns:
            Полный HTTP/HTTPS URL с доменом ``sameband.studio``.
        """
        if url.startswith("//"):
            return f"https:{url}"
        if url.startswith("/"):
            return f"{self.BASE_URL}{url}"
        if not url.startswith("http"):
            return f"{self.BASE_URL}/{url.lstrip('/')}"
        return url

    def _extract_id_from_url(self, url: HttpUrl) -> str:
        """Извлекает slug тайтла из URL страницы (без суффикса ``.html``).

        Args:
            url: Полный HTTP/HTTPS URL страницы тайтла на ``sameband.studio``.

        Returns:
            Строковый slug тайтла (например, ``'20-госпожа-кагуя-3'``).
        """
        path = urlsplit(url).path.rstrip("/")
        slug = path.rsplit("/", 1)[-1] if path else url
        return slug.removesuffix(".html")

    async def search(self, query: str) -> list[SearchItem[dict[str, Any]]]:
        """Выполняет поиск тайтлов на ``sameband.studio`` по текстовому запросу.

        Note:
            Поиск на стороне ``sameband.studio`` требует длину запроса не менее
            4 символов и ориентирован на кириллические названия.

        Args:
            query: Поисковый запрос.

        Returns:
            Список найденных карточек :class:`~anicli_api2.models.SearchItem`.

        Raises:
            APIProviderError: При сетевой ошибке или сбое парсинга HTML.
        """
        try:
            page = await p.PageSearch.async_fetch(self.client, query=query)
            results = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[SameBand] Search failed for query {query!r}: {exc}") from exc

        return [
            SearchItem(
                id=self._extract_id_from_url(i["url"]),
                title=i["title"],
                url=self._normalize_url(i["url"]),
                thumbnail=i["thumbnail"],
            )
            for i in results
        ]

    async def ongoing(self) -> list[OngoingItem[dict[str, Any]]]:
        """Возвращает список новинок (онгоингов) со страницы ``/novinki``.

        Returns:
            Список карточек :class:`~anicli_api2.models.OngoingItem`.

        Raises:
            APIProviderError: При сетевой ошибке или сбое парсинга HTML.
        """
        try:
            page = await p.PageOngoing.async_fetch(self.client)
            results = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[SameBand] Failed to fetch ongoing list: {exc}") from exc

        return [
            OngoingItem(
                id=self._extract_id_from_url(i["url"]),
                title=i["title"],
                url=self._normalize_url(i["url"]),
                thumbnail=i["thumbnail"],
            )
            for i in results
        ]

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_AnimeExtra]:
        """Получает полную карточку аниме-тайтла по элементу каталога или прямой ссылке.

        Args:
            target: Объект :class:`~anicli_api2.models.SearchItem`,
                :class:`~anicli_api2.models.OngoingItem` или URL страницы тайтла.

        Returns:
            Объект :class:`~anicli_api2.models.Anime` с сохранённым ``player_url`` в ``extra``.

        Raises:
            APIProviderError: Если URL не поддерживается провайдером, страница
                недоступна или не удалось извлечь метаданные.
        """
        item = self._normalize_target(target)
        slug = item.id.removesuffix(".html")
        url = item.url or f"{self.BASE_URL}/anime/{slug}.html"
        try:
            page = await p.PageAnime.async_fetch(self.client, anime_page_url=url)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(
                f"[SameBand] Failed to fetch anime page {url!r}: {exc}"
            ) from exc

        return Anime(
            id=slug,
            title=result["title"],
            url=url,
            thumbnail=result["thumbnail"],
            description=result["description"],
            extra={"player_url": result["player_url"]},
        )

    async def get_episodes(self, anime: Anime[T_AnimeExtra]) -> list[Episode[T_EpisodeExtra]]:
        """Получает список серий тайтла из встроенного плейлиста SameBand.

        Запрашивает HTML-страницу iframe-плеера для извлечения пути к файлу
        плейлиста (``.txt``), затем загружает JSON-плейлист через ``PlaylistTxtAPI``
        и разбирает строки вида ``[480p]/v/anime/...m3u8,[720p]...``.

        Args:
            anime: Объект :class:`~anicli_api2.models.Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список серий :class:`~anicli_api2.models.Episode` с распарсенными потоками в ``extra``.

        Raises:
            APIProviderError: При отсутствии ``player_url``, ошибке получения
                страницы плеера или ошибке загрузки JSON-плейлиста.
        """
        player_url = anime.extra.get("player_url") if isinstance(anime.extra, dict) else None
        if not player_url:
            raise APIProviderError("[SameBand] Anime extra does not contain 'player_url'")

        try:
            playlist_page = await p.PagePlaylistURL.async_fetch(
                self.client, player_url=player_url
            )
            playlist_url = playlist_page.parse()["playlist_url"]
        except Exception as exc:
            raise APIProviderError(
                f"[SameBand] Failed to resolve playlist URL from {player_url!r}: {exc}"
            ) from exc

        playlist = self._unwrap(
            await p.PlaylistTxtAPI.async_playlist(self.client, playlist_txt_url=playlist_url)
        )

        episodes: list[Episode[T_EpisodeExtra]] = []
        for i, item in enumerate(playlist, 1):
            streams: list[T_StreamItem] = []
            for chunk in item["file"].split(","):
                chunk_str = chunk.strip()
                if not chunk_str:
                    continue
                match = _RE_STREAM_CHUNK.match(chunk_str)
                if not match:
                    continue
                quality = int(match[1])
                path = match[2].strip()
                stream_url = path if path.startswith("http") else f"{self.BASE_URL}{path}"
                streams.append(
                    {
                        "url": stream_url,
                        "quality": quality,
                        "format": "m3u8",
                    }
                )
            episodes.append(
                Episode(
                    ordinal=i,
                    title=f"Серия {i}",
                    id=str(i),
                    extra={"streams": streams, "raw": item},
                )
            )
        return episodes

    async def get_sources(
        self, episode: Episode[T_EpisodeExtra]
    ) -> list[Source[T_EpisodeExtra]]:
        """Возвращает внутренний источник воспроизведения ``SameBand`` для серии.

        Args:
            episode: Объект :class:`~anicli_api2.models.Episode` из :meth:`get_episodes`.

        Returns:
            Список из одного объекта :class:`~anicli_api2.models.Source` с ``url=None``
            и данными потоков в ``extra``.
        """
        return [
            Source(
                title="SameBand",
                url=None,
                id=episode.id,
                extra=episode.extra,
            )
        ]

    async def get_videos(self, source: SourceTarget[T_EpisodeExtra]) -> list[Video[Any]]:
        """Извлекает прямые HLS (``m3u8``) видеопотоки из внутреннего источника ``SameBand``.

        Args:
            source: Объект :class:`~anicli_api2.models.Source`, полученный из :meth:`get_sources`.

        Returns:
            Список объектов :class:`~anicli_api2.models.Video` для каждого доступного разрешения.

        Raises:
            APIExtractorError: Если передан не объект :class:`~anicli_api2.models.Source`
                или список потоков в ``source.extra`` пуст.
        """
        if not isinstance(source, Source):
            raise APIExtractorError("[SameBand] SameBand requires a Source object")

        streams = source.extra.get("streams", []) if isinstance(source.extra, dict) else []
        if not streams:
            raise APIExtractorError("[SameBand] No video streams found")

        return [
            Video(
                format=s["format"],
                quality=s["quality"],
                url=s["url"],
            )
            for s in streams
        ]
