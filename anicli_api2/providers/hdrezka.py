"""Провайдер аниме-каталога HdRezka (``hdrezka-home.tv``).

Поддерживает прозрачный per-request обход антибот-защиты Anubis через
:func:`~anicli_api2.http.anubis_headers` без мутации разделяемого HTTP-клиента,
единую обработку сериалов и полнометражных фильмов, а также ленивое получение
прямых видеопотоков (HLS ``m3u8`` и ``mp4``) через внутренний AJAX-эндпоинт CDN.
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from re import Pattern
from time import time
from typing import Any, ClassVar, TypedDict, cast

from ..exceptions import APIExtractorError, APIProviderError
from ..http import anubis_headers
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
from ._parsers import hdrezka_parser as p
from .base import BaseProvider

__all__ = (
    "HdRezka",
    "HdrezkaApiPayloadMovie",
    "HdrezkaApiPayloadSeries",
    "T_AnimeExtra",
    "T_EpisodeExtra",
    "T_SourceExtra",
)


class _HdRezkaStreamError(APIProviderError, APIExtractorError):
    """Ошибка получения или парсинга видеопотоков CDN HdRezka."""


class HdrezkaApiPayloadSeries(TypedDict):
    """Параметры POST-запроса ``get_stream`` к ``/ajax/get_cdn_series/`` для серии сериала."""

    id: str
    translator_id: str
    season: str
    episode: str
    favs: str


class HdrezkaApiPayloadMovie(TypedDict):
    """Параметры POST-запроса ``get_movie`` к ``/ajax/get_cdn_series/`` для фильма."""

    id: str
    translator_id: str
    favs: str


class T_AnimeExtra(TypedDict):
    """Дополнительные метаданные карточки :class:`Anime` провайдера :class:`HdRezka`."""

    page: p.PageAnimeType


class T_EpisodeExtra(TypedDict):
    """Контекст серии :class:`Episode` провайдера :class:`HdRezka`."""

    page: p.PageAnimeType
    episode: p.EpisodeType
    is_movie: bool


class T_SourceExtra(TypedDict):
    """Контекст источника :class:`Source` провайдера :class:`HdRezka`."""

    payload: HdrezkaApiPayloadSeries | HdrezkaApiPayloadMovie
    is_movie: bool


class HdRezka(BaseProvider):
    """Провайдер аниме-раздела каталога HdRezka (``https://hdrezka-home.tv``).

    Особенности реализации:
    - На каждый HTTP-запрос провайдера (``search``, ``ongoing``, ``get_anime``,
      ``get_videos``) передаются per-request заголовки ``anubis_headers(self.client.headers)``
      без изменения ``self.client.headers`` в ``__init__`` и без добавления заголовков
      Anubis в итоговые объекты :class:`Video`.
    - Для полнометражных фильмов (когда ``episode_list`` на странице пуст) в
      :meth:`get_episodes` синтезируется единственный эпизод с ``ordinal=1`` и
      ``is_movie=True`` в ``extra``.
    - Ссылки на видеопотоки запрашиваются лениво в :meth:`get_videos` через
      ``HdrezkaCdnSeriesAPI.async_get_movie`` (для фильмов) или ``async_get_stream``
      (для сериалов).
    """

    BASE_URL: ClassVar[str] = "https://hdrezka-home.tv"
    URL_PATTERN: ClassVar[Pattern[str]] = re.compile(
        r"https?://(?:www\.)?hdrezka(?:-home)?\.\w+/animation/[^/?#]+/[^/?#]+\.html"
    )

    def _req_headers(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        """Формирует per-request заголовки с обходом защиты Anubis без мутации клиента.

        Args:
            extra: Дополнительные заголовки запроса (например, из ``Source.headers``).

        Returns:
            Новый словарь HTTP-заголовков с модифицированным ``User-Agent``.
        """
        base = anubis_headers(self.client.headers)
        if not extra:
            return base
        merged = {**extra, **base}
        if "User-Agent" in extra:
            merged.update(anubis_headers(extra))
        return merged

    def _parse_videos(self, raw_urls: str) -> list[Video[Any]]:
        """Парсит строку потоков CDN HdRezka в список объектов :class:`Video`.

        Формат элементов в ответе CDN (разделены запятыми):
        ``"[{int}p (Ultra)?]https://...manifest.m3u8 or https://...mp4"``

        Args:
            raw_urls: Сырая строка ``url`` из JSON-ответа ``HdrezkaCdnSeriesAPI``.

        Returns:
            Список распознанных видеопотоков :class:`Video` с заголовком ``Referer``.
        """
        videos: list[Video[Any]] = []
        video_headers = {"Referer": f"{self.BASE_URL}/"}
        for part in raw_urls.split(","):
            part = part.strip()
            if not part:
                continue
            match = re.search(r"\[.*?(\d+).*?\]", part)
            if not match:
                continue
            quality = int(match[1])
            urls_part = part.split("]", 1)[1]
            for raw_url in urls_part.split(" or "):
                stream_url = raw_url.strip()
                if not stream_url.startswith("http"):
                    continue
                fmt = "mp4" if stream_url.endswith(".mp4") else "m3u8"
                videos.append(
                    Video(
                        format=fmt,
                        quality=quality,
                        url=stream_url,
                        headers=dict(video_headers),
                    )
                )
        return videos

    async def search(self, query: str) -> list[SearchItem[dict[str, Any]]]:
        """Выполняет поиск аниме на HdRezka по текстовому запросу.

        Args:
            query: Поисковая подстрока.

        Returns:
            Список карточек :class:`SearchItem` (отфильтрованных по разделу ``/animation/``).

        Raises:
            APIProviderError: При сетевой ошибке или ошибке парсинга HTML-страницы поиска.
        """
        try:
            page = await p.PageSearch.async_fetch(
                self.client,
                query=query,
                headers=self._req_headers(),
            )
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[HdRezka] Failed to search {query!r}: {exc}") from exc
        return [
            SearchItem(
                id=self._extract_id_from_url(i["url"]),
                title=f"{i['title']} {i['season']}".strip(),
                url=i["url"],
                thumbnail=i["thumbnail"],
            )
            for i in result
        ]

    async def ongoing(self) -> list[OngoingItem[dict[str, Any]]]:
        """Возвращает список последних аниме-обновлений (онгоингов) с главной страницы HdRezka.

        Returns:
            Список карточек :class:`OngoingItem`.

        Raises:
            APIProviderError: При сетевой ошибке или ошибке парсинга HTML-страницы.
        """
        try:
            page = await p.PageOngoing.async_fetch(
                self.client,
                headers=self._req_headers(),
            )
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[HdRezka] Failed to fetch ongoing feed: {exc}") from exc
        return [
            OngoingItem(
                id=self._extract_id_from_url(i["url"]),
                title=f"{i['title']} {i['season']}".strip(),
                url=i["url"],
                thumbnail=i["thumbnail"],
            )
            for i in result
        ]

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_AnimeExtra]:
        """Загружает страницу аниме-тайтла и извлекает метаданные, список серий и озвучек.

        Args:
            target: Карточка :class:`SearchItem`, :class:`OngoingItem` или прямая ссылка
                на страницу аниме на HdRezka (:data:`HttpUrl`).

        Returns:
            Объект :class:`Anime` с распакованной структурой ``PageAnimeType`` в ``extra["page"]``.

        Raises:
            APIProviderError: Если URL отсутствует, не поддерживается провайдером или
                произошла ошибка загрузки/парсинга страницы.
        """
        item = self._normalize_target(target)
        if not item.url:
            raise APIProviderError("[HdRezka] Full anime URL is required to fetch anime page")
        try:
            page = await p.PageAnime.async_fetch_from_url(
                self.client,
                anime_url=item.url,
                headers=self._req_headers(),
            )
            data = page.parse()
        except Exception as exc:
            raise APIProviderError(
                f"[HdRezka] Failed to fetch anime from {item.url!r}: {exc}"
            ) from exc
        anime_id = str(data["id"]) if data.get("id") else item.id
        return Anime(
            id=anime_id,
            title=data["title"],
            url=item.url,
            thumbnail=data["thumbnail"],
            description=data["description"],
            extra={"page": data},
        )

    async def get_episodes(self, anime: Anime[T_AnimeExtra]) -> list[Episode[T_EpisodeExtra]]:
        """Возвращает список серий для сериала или синтезирует единственную серию для фильма.

        Args:
            anime: Объект :class:`Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список объектов :class:`Episode`. Если ``episode_list`` на странице пуст
            (полнометражный фильм), возвращает список из одного элемента с ``ordinal=1``
            и ``is_movie=True`` в ``extra``.
        """
        data = anime.extra["page"]
        if data["episode_list"]:
            return [
                Episode(
                    ordinal=i,
                    title=e["title"],
                    id=str(e["data_episode_id"]),
                    extra={"page": data, "episode": e, "is_movie": False},
                )
                for i, e in enumerate(data["episode_list"], 1)
            ]
        fake_ep: p.EpisodeType = {
            "data_id": data["id"],
            "data_season_id": 0,
            "data_episode_id": 1,
            "title": data["title"],
        }
        return [
            Episode(
                ordinal=1,
                title=data["title"],
                id=str(data["id"]),
                extra={"page": data, "episode": fake_ep, "is_movie": True},
            )
        ]

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_SourceExtra]]:
        """Формирует список вариантов озвучки (:class:`Source`) для выбранной серии или фильма.

        Если список ``translation_list`` на странице пуст (доступна единственная дорожка
        по умолчанию), создаёт один источник ``title="hdrezka"`` с ``translation_id``
        из инициализационного скрипта плеера.

        Args:
            episode: Объект :class:`Episode`, полученный из :meth:`get_episodes`.

        Returns:
            Список объектов :class:`Source` с ``url=None`` и подготовленным ``payload``
            в ``extra``.
        """
        data = episode.extra["page"]
        ep = episode.extra["episode"]
        is_movie = episode.extra["is_movie"]
        translations: list[p.TranslationType] = data["translation_list"] or [
            {"title": "hdrezka", "data_translator_id": str(data["translation_id"])}
        ]
        sources: list[Source[T_SourceExtra]] = []
        for tr in translations:
            translator_id = str(tr["data_translator_id"])
            if is_movie:
                payload: HdrezkaApiPayloadSeries | HdrezkaApiPayloadMovie = {
                    "id": str(data["id"]),
                    "translator_id": translator_id,
                    "favs": data["favs"],
                }
            else:
                payload = {
                    "id": str(ep["data_id"]),
                    "translator_id": translator_id,
                    "season": str(ep["data_season_id"]),
                    "episode": str(ep["data_episode_id"]),
                    "favs": data["favs"],
                }
            sources.append(
                Source(
                    title=tr["title"],
                    url=None,
                    id=translator_id,
                    extra={"payload": payload, "is_movie": is_movie},
                )
            )
        return sources

    async def get_videos(self, source: SourceTarget[T_SourceExtra]) -> list[Video[Any]]:
        """Лениво запрашивает у CDN HdRezka прямые потоки (``mp4`` и ``m3u8``) для выбранной озвучки.

        Вызывает ``HdrezkaCdnSeriesAPI.async_get_movie`` (при ``is_movie=True``) или
        ``HdrezkaCdnSeriesAPI.async_get_stream`` (при ``is_movie=False``), передавая
        per-request заголовки ``anubis_headers(self.client.headers)``. В результирующих
        объектах :class:`Video` передаётся только ``headers={"Referer": f"{self.BASE_URL}/"}``.

        Args:
            source: Объект :class:`Source`, полученный из :meth:`get_sources`.

        Returns:
            Список объектов :class:`Video` с прямыми ссылками на потоки.

        Raises:
            APIExtractorError: Если передан не объект :class:`Source`, запрос к CDN
                завершился ошибкой или не удалось распарсить ни одного видеопотока.
            APIProviderError: При ошибке запроса к API CDN (через :meth:`_unwrap`).
        """
        if not isinstance(source, Source):
            raise _HdRezkaStreamError("[HdRezka] get_videos() requires a Source object")
        is_movie = source.extra.get("is_movie", False)
        payload = source.extra.get("payload")
        if not payload:
            raise _HdRezkaStreamError("[HdRezka] Source is missing CDN payload in extra")

        ts = int(time() - 40)
        req_headers = self._req_headers(source.headers)
        extra_kw: dict[str, Any] = {"headers": req_headers}
        if source.cookies:
            extra_kw["cookies"] = dict(source.cookies)

        try:
            if is_movie:
                movie_payload = cast(HdrezkaApiPayloadMovie, payload)
                res = await p.HdrezkaCdnSeriesAPI.async_get_movie(
                    self.client,
                    timestamp=ts,
                    id=movie_payload["id"],
                    translator_id=movie_payload["translator_id"],
                    favs=movie_payload["favs"],
                    **extra_kw,
                )
            else:
                series_payload = cast(HdrezkaApiPayloadSeries, payload)
                res = await p.HdrezkaCdnSeriesAPI.async_get_stream(
                    self.client,
                    timestamp=ts,
                    id=series_payload["id"],
                    translator_id=series_payload["translator_id"],
                    season=series_payload["season"],
                    episode=series_payload["episode"],
                    favs=series_payload["favs"],
                    **extra_kw,
                )
            value = self._unwrap(res)
        except APIProviderError as exc:
            raise _HdRezkaStreamError(str(exc)) from exc

        videos = self._parse_videos(value["url"])
        if not videos:
            raise _HdRezkaStreamError("[HdRezka] No video streams found in CDN response")
        return videos
