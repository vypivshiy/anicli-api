"""Экстрактор видеопотоков из агрегатора CdnVideoHub (используется на AnimeGo и YummyAnime)."""

from __future__ import annotations

import re
from typing import Any, Mapping
from urllib.parse import unquote_plus, urlsplit

import httpx2

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors._parsers import cdnvideohub_parser as p
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.models import Source, SourceTarget, Video
from anicli_api2.tools.manifest import expand_videos


def _build_req_kwargs(
    headers: Mapping[str, str] | None = None,
    cookies: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Формирует словарь аргументов ``headers``/``cookies`` без затирания дефолтов ``sscgen``."""
    req_kwargs: dict[str, Any] = {}
    if headers:
        req_kwargs["headers"] = dict(headers)
    if cookies:
        req_kwargs["cookies"] = dict(cookies)
    return req_kwargs


class CdnVideoHub(VideoExtractor):
    """Экстрактор прямых MP4, HLS (``.m3u8``) и DASH (``.mpd``) потоков из CdnVideoHub.

    Поддерживает три сценария извлечения:
    1. Напрямую по ``vk_id`` из ``source.extra["cdnvideohub"]["vk_id"]`` (через :meth:`playlist_from_vk_id`).
    2. По предзагруженным параметрам страницы ``pub``, ``aggr``, ``id``, ``episode``, ``dubber``
       (и опционально ``season``) из ``source.extra["cdnvideohub"]`` (через :meth:`playlist_from_page_params`).
    3. По ссылкам на iframe-плееры провайдеров:
       - ``https://animego.me/cdn-iframe/<id>/<dubber>/<season>/<episode>``
       - ``https://animego.me/cdn-iframe/<id>/<season>/<episode>?dubbing=<dubber>``
       - ``https://ru.yummyani.me/iframeCVH.html?dubbing_code=...&anime_id=...&episode=...``
    """

    URL_PATTERN = re.compile(
        r"""
        https?://(?:www\.)?
        (?:
            animego\.(?:me|org|site|one|club|\w+)/cdn-iframe/\d+/.*
            |
            (?:[\w-]+\.)?yummyani\.me/iframeCVH\.html\?.+
        )
        """,
        re.X,
    )

    _RE_ANIMEGO_QUERY = re.compile(
        r"/cdn-iframe/(?P<id>\d+)/(?P<season>\d+)/(?P<episode>\d+)\?dubbing=(?P<dubber>[^&#]+)"
    )
    _RE_ANIMEGO_PATH = re.compile(
        r"/cdn-iframe/(?P<id>\d+)/(?P<dubber>[^/?#]+)/(?P<season>\d+)/(?P<episode>\d+)"
    )

    _RESOLUTION_MAPPING: dict[str, int] = {
        "mpegTinyUrl": 144,
        "mpegLowestUrl": 240,
        "mpegLowUrl": 360,
        "mpegMediumUrl": 480,
        "mpegHighUrl": 720,
        "mpegFullHdUrl": 1080,
        "mpegQhdUrl": 1440,
        "mpeg2kUrl": 2048,
        "mpeg4kUrl": 4096,
    }

    async def playlist_from_vk_id(
        self,
        vk_id: str,
        *,
        headers: Mapping[str, str] | None = None,
        cookies: Mapping[str, str] | None = None,
    ) -> list[Video[dict[str, Any]]]:
        """Запрашивает прямые ссылки на видеопотоки CdnVideoHub по известному ``vk_id``.

        Args:
            vk_id: Идентификатор видео (например, ``'-220118987_456241520'``).
            headers: Опциональные HTTP-заголовки запроса (также определяют ``User-Agent``
                в возвращаемых объектах :class:`~anicli_api2.models.Video`).
            cookies: Опциональные HTTP-cookies запроса.

        Returns:
            Отсортированный по качеству список MP4-потоков и манифестов HLS/DASH.

        Raises:
            APIExtractorError: Если запрос к API завершился ошибкой или не вернул потоков.
        """
        req_kwargs = _build_req_kwargs(headers, cookies)
        value = self._unwrap(
            await p.CdnVideoHubAPI.async_from_vkid(self.client, id=vk_id, **req_kwargs)
        )

        user_agent = self.client.headers.get("User-Agent", "")
        if headers:
            for k, v in headers.items():
                if k.lower() == "user-agent":
                    user_agent = v
                    break

        sources: dict[str, str] = dict(value["sources"])  # type: ignore[arg-type]
        videos: list[Video[dict[str, Any]]] = []
        hls_video = sources.pop("hlsUrl", "")
        dash_video = sources.pop("dashUrl", "")
        headers_stream = {"User-Agent": user_agent}

        for k, video in sources.items():
            if not video:
                continue
            quality = self._RESOLUTION_MAPPING.get(k)
            if quality is None:
                continue
            videos.append(
                Video(
                    url=video,
                    format="mp4",
                    quality=quality,
                    headers=dict(headers_stream),
                )
            )

        if videos:
            videos.sort(key=lambda i: i.quality)
            max_quality = videos[-1].quality
        else:
            max_quality = 1080

        if hls_video:
            videos.append(
                Video(
                    url=hls_video,
                    format="m3u8",
                    quality=max_quality,
                    headers=dict(headers_stream),
                )
            )
        if dash_video:
            videos.append(
                Video(
                    url=dash_video,
                    format="mpd",
                    quality=max_quality,
                    headers=dict(headers_stream),
                )
            )

        if not videos:
            raise APIExtractorError(f"[CdnVideoHub] No playable video streams found for vk_id={vk_id!r}")

        return await expand_videos(videos, self.client)

    async def playlist_from_page_params(
        self,
        pub: str,
        aggr: str,
        id: str,
        episode: int,
        dubber: str,
        season: int | None = None,
        *,
        headers: Mapping[str, str] | None = None,
        cookies: Mapping[str, str] | None = None,
    ) -> list[Video[dict[str, Any]]]:
        """Ищет ``vkId`` серии в плейлисте CdnVideoHub и возвращает список её видеопотоков.

        Args:
            pub: Идентификатор издателя (``data-publisher-id``).
            aggr: Имя агрегатора (``data-aggregator``).
            id: Идентификатор тайтла (``data-title-id`` или ``anime_id``).
            episode: Порядковый номер серии.
            dubber: Название студии озвучки (``voiceStudio``).
            season: Номер сезона. Если равен ``None`` (например, для YummyAnime),
                сопоставление выполняется без фильтрации по сезону.
            headers: Опциональные HTTP-заголовки запроса.
            cookies: Опциональные HTTP-cookies запроса.

        Returns:
            Список объектов :class:`~anicli_api2.models.Video`, полученный через :meth:`playlist_from_vk_id`.

        Raises:
            APIExtractorError: Если запрос к API завершился ошибкой или серия/озвучка не найдена.
        """
        req_kwargs = _build_req_kwargs(headers, cookies)
        value = self._unwrap(
            await p.CdnVideoHubAPI.async_get_params_from_page(
                self.client,
                pub=str(pub),
                aggr=str(aggr),
                id=str(id),
                **req_kwargs,
            )
        )
        target_episode = int(episode)
        target_season = int(season) if season is not None else None

        for data in value["items"]:
            if (
                int(data["episode"]) == target_episode
                and data["voiceStudio"] == dubber
                and (target_season is None or int(data["season"]) == target_season)
            ):
                vk_id = data["vkId"]
                return await self.playlist_from_vk_id(
                    vk_id,
                    headers=headers,
                    cookies=cookies,
                )

        raise APIExtractorError(
            f"[CdnVideoHub] No matching stream found for id={id!r}, season={season!r}, "
            f"episode={episode!r}, dubber={dubber!r}"
        )

    async def extract(self, source: SourceTarget[Any]) -> list[Video[dict[str, Any]]]:
        """Извлекает видеопотоки из :class:`~anicli_api2.models.Source` или iframe URL CdnVideoHub.

        Args:
            source: Объект :class:`~anicli_api2.models.Source` (с ``extra["cdnvideohub"]`` или ``url``)
                или прямая ссылка на iframe CdnVideoHub (AnimeGo / YummyAnime).

        Returns:
            Список объектов :class:`~anicli_api2.models.Video` (MP4, HLS ``m3u8``, DASH ``mpd``).

        Raises:
            APIExtractorError: Если источник не поддерживается, HTML/JS не удалось распарсить
                или API не вернул видеопотоки.
        """
        if isinstance(source, Source) and isinstance(source.extra, Mapping):
            cvh_extra = source.extra.get("cdnvideohub")
            if isinstance(cvh_extra, Mapping) and cvh_extra:
                item = self._normalize_source(source, require_url=False)
                req_headers = dict(item.headers) if item.headers else None
                req_cookies = dict(item.cookies) if item.cookies else None

                if vk_id := cvh_extra.get("vk_id"):
                    return await self.playlist_from_vk_id(
                        str(vk_id),
                        headers=req_headers,
                        cookies=req_cookies,
                    )

                pub = cvh_extra.get("pub") or cvh_extra.get("data_publisher_id")
                aggr = cvh_extra.get("aggr") or cvh_extra.get("data_aggregator")
                title_id = cvh_extra.get("id") or cvh_extra.get("data_title_id")
                episode = cvh_extra.get("episode")
                dubber = cvh_extra.get("dubber") or cvh_extra.get("voiceStudio")
                season = cvh_extra.get("season")

                if (
                    pub is not None
                    and aggr is not None
                    and title_id is not None
                    and episode is not None
                    and dubber is not None
                ):
                    return await self.playlist_from_page_params(
                        str(pub),
                        str(aggr),
                        str(title_id),
                        int(episode),
                        str(dubber),
                        int(season) if season is not None else None,
                        headers=req_headers,
                        cookies=req_cookies,
                    )

        item = self._normalize_source(source, require_url=True)
        assert item.url is not None
        source_url = item.url
        req_headers = dict(item.headers) if item.headers else None
        req_cookies = dict(item.cookies) if item.cookies else None

        if "animego." in source_url and "/cdn-iframe/" in source_url:
            match = (
                self._RE_ANIMEGO_QUERY.search(source_url)
                if "?dubbing=" in source_url
                else self._RE_ANIMEGO_PATH.search(source_url)
            )
            if not match:
                raise APIExtractorError(f"[CdnVideoHub] Malformed AnimeGo iframe URL: {source_url}")

            parts = match.groupdict()
            episode_num = int(parts["episode"])
            season_num = int(parts["season"])
            dubber_name = unquote_plus(parts["dubber"])

            try:
                resp = await self.client.get(source_url, headers=req_headers, cookies=req_cookies)
            except httpx2.HTTPError as exc:
                raise APIExtractorError(f"[CdnVideoHub] Transport error while fetching {source_url}: {exc}") from exc

            if not resp.is_success:
                raise APIExtractorError(f"[CdnVideoHub] HTTP {resp.status_code} while fetching {source_url}")

            try:
                page = p.PageParseCdnVideoData(resp.text).parse()
            except Exception as exc:
                raise APIExtractorError(f"[CdnVideoHub] Failed to parse iframe page {source_url}: {exc}") from exc

            return await self.playlist_from_page_params(
                page["data_publisher_id"],
                page["data_aggregator"],
                page["data_title_id"],
                episode_num,
                dubber_name,
                season=season_num,
                headers=req_headers,
                cookies=req_cookies,
            )

        if "yummyani.me/iframeCVH.html?" in source_url:
            try:
                iframe_params = p.PageCVHIframeParams(source_url).parse()
            except Exception as exc:
                raise APIExtractorError(
                    f"[CdnVideoHub] Failed to parse YummyAnime iframe URL params {source_url}: {exc}"
                ) from exc

            dubbing_code = unquote_plus(iframe_params["dubbing_code"])
            anime_id = str(iframe_params["anime_id"])
            episode_num = int(iframe_params["episode"])

            try:
                resp = await self.client.get(source_url, headers=req_headers, cookies=req_cookies)
            except httpx2.HTTPError as exc:
                raise APIExtractorError(f"[CdnVideoHub] Transport error while fetching {source_url}: {exc}") from exc

            if not resp.is_success:
                raise APIExtractorError(f"[CdnVideoHub] HTTP {resp.status_code} while fetching {source_url}")

            try:
                js_path = p.extract_cvh_path(resp.text)
            except Exception as exc:
                raise APIExtractorError(
                    f"[CdnVideoHub] Failed to extract JS path from {source_url}: {exc}"
                ) from exc

            parsed_url = urlsplit(source_url)
            scheme = parsed_url.scheme or "https"
            netloc = parsed_url.netloc or "yummyani.me"
            js_url = js_path if js_path.startswith("http") else f"{scheme}://{netloc}/{js_path.lstrip('/')}"

            try:
                resp_js = await self.client.get(js_url, headers=req_headers, cookies=req_cookies)
            except httpx2.HTTPError as exc:
                raise APIExtractorError(f"[CdnVideoHub] Transport error while fetching JS {js_url}: {exc}") from exc

            if not resp_js.is_success:
                raise APIExtractorError(f"[CdnVideoHub] HTTP {resp_js.status_code} while fetching JS {js_url}")

            try:
                js = p.PageJsCVHParams(resp_js.text).parse()
            except Exception as exc:
                raise APIExtractorError(
                    f"[CdnVideoHub] Failed to parse CVH JS params from {js_url}: {exc}"
                ) from exc

            return await self.playlist_from_page_params(
                js["data_pub_id"],
                js["aggr"],
                anime_id,
                episode_num,
                dubbing_code,
                season=None,
                headers=req_headers,
                cookies=req_cookies,
            )

        raise APIExtractorError(f"[CdnVideoHub] Unknown cdnvideohub target: {source_url!r}")
