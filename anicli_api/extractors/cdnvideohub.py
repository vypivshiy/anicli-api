"""Экстрактор видеопотоков из агрегатора CdnVideoHub (используется на AnimeGo и YummyAnime)."""

from __future__ import annotations

import re
from typing import Any, ClassVar, Mapping
from urllib.parse import unquote_plus, urlsplit

import httpx2

from anicli_api.exceptions import APIExtractorError
from anicli_api.extractors._parsers import cdnvideohub as p
from anicli_api.extractors.base import VideoExtractor
from anicli_api.models import Source, SourceTarget, Video
from anicli_api.tools.manifest import expand_videos


def _build_req_kwargs(
    headers: Mapping[str, str] | None = None,
    cookies: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    req_kwargs: dict[str, Any] = {}
    if headers:
        req_kwargs["headers"] = dict(headers)
    if cookies:
        req_kwargs["cookies"] = dict(cookies)
    return req_kwargs


class CdnVideoHub(VideoExtractor):
    """Экстрактор прямых MP4, HLS (`.m3u8`) и DASH (`.mpd`) потоков из агрегатора CdnVideoHub."""

    URL_PATTERN = re.compile(
        r"""
        https?://(?:www\.)?
        (?:
            animego\.(?:me|org|site|one|club|\w+)/cdn-iframe/\d+(?:/.*|\?.+)
            |
            (?:[\w-]+\.)?yummyani\.me/iframeCVH\.html\?.+
        )
        """,
        re.X,
    )

    _RE_ANIMEGO_QUERY = re.compile(
        r"/cdn-iframe/(?P<id>\d+)(?:/(?P<season>\d+)/(?P<episode>\d+))?\?dubbing=(?P<dubber>[^&#]+)"
    )
    _RE_ANIMEGO_PATH = re.compile(
        r"/cdn-iframe/(?P<id>\d+)/(?P<dubber>[^/?#]+)(?:/(?P<season>\d+)/(?P<episode>\d+))?(?:$|[?#])"
    )

    _RESOLUTION_MAPPING: ClassVar[dict[str, int]] = {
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
        """Запрашивает прямые ссылки на видеопотоки CdnVideoHub по идентификатору `vk_id`.

        Args:
            vk_id (str): Идентификатор видео в CdnVideoHub (например, `'-220118987_456241520'`).
            headers (Mapping[str, str] | None): Опциональные HTTP-заголовки запроса.
            cookies (Mapping[str, str] | None): Опциональные HTTP-cookies запроса.

        Returns:
            list[Video[dict[str, Any]]]: Отсортированный по качеству список MP4, HLS и DASH потоков.

        Raises:
            APIExtractorError: Если запрос к API завершился ошибкой или потоки не найдены.
        """
        req_kwargs = _build_req_kwargs(headers, cookies)
        value = self._unwrap(await p.CdnVideoHubAPI.async_from_vkid(self.client, id=vk_id, **req_kwargs))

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
        episode: int | None,
        dubber: str,
        season: int | None = None,
        *,
        headers: Mapping[str, str] | None = None,
        cookies: Mapping[str, str] | None = None,
    ) -> list[Video[dict[str, Any]]]:
        """Получает видеопотоки серии или фильма в CdnVideoHub по параметрам тайтла и озвучки.

        Args:
            pub (str): Идентификатор издателя (`data-publisher-id`).
            aggr (str): Имя агрегатора (`data-aggregator`).
            id (str): Идентификатор тайтла (`data-title-id` или `anime_id`).
            episode (int | None): Порядковый номер серии или `None` для полнометражных фильмов.
            dubber (str): Название студии озвучки.
            season (int | None): Номер сезона или `None`, если фильтрация по сезону не требуется.
            headers (Mapping[str, str] | None): Опциональные HTTP-заголовки запроса.
            cookies (Mapping[str, str] | None): Опциональные HTTP-cookies запроса.

        Returns:
            list[Video[dict[str, Any]]]: Список прямых видеопотоков найденной серии или фильма.

        Raises:
            APIExtractorError: Если запрос к API завершился ошибкой или серия с озвучкой не найдена.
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
        is_serial = value.get("isSerial", True)
        target_episode = int(episode) if episode is not None else None
        target_season = int(season) if season is not None else None

        for data in value["items"]:
            item_episode = data.get("episode")
            item_season = data.get("season")
            episode_matches = (
                not is_serial or target_episode is None or item_episode is None or int(item_episode) == target_episode
            )
            season_matches = (
                not is_serial or target_season is None or item_season is None or int(item_season) == target_season
            )
            if (
                episode_matches
                and season_matches
                and (data.get("voiceStudio") == dubber or data.get("voiceType") == dubber)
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
        if isinstance(source, Source):
            cvh_extra = source.extra.get("cdnvideohub")
            if isinstance(cvh_extra, Mapping) and cvh_extra:
                req_headers = dict(source.headers) if source.headers else None
                req_cookies = dict(source.cookies) if source.cookies else None

                if vk_id := cvh_extra.get("vk_id"):
                    self._normalize_source(source, require_url=False)
                    return await self.playlist_from_vk_id(
                        str(vk_id),
                        headers=req_headers,
                        cookies=req_cookies,
                    )

                pub = cvh_extra.get("pub")
                aggr = cvh_extra.get("aggr")
                title_id = cvh_extra.get("id")
                episode = cvh_extra.get("episode")
                dubber = cvh_extra.get("dubber")
                season = cvh_extra.get("season")

                if pub is not None and aggr is not None and title_id is not None and dubber is not None:
                    self._normalize_source(source, require_url=False)
                    return await self.playlist_from_page_params(
                        str(pub),
                        str(aggr),
                        str(title_id),
                        int(episode) if episode is not None else None,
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
            episode_num = int(parts["episode"]) if parts.get("episode") is not None else None
            season_num = int(parts["season"]) if parts.get("season") is not None else None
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
            raise APIExtractorError(f"[CdnVideoHub] Failed to extract JS path from {source_url}: {exc}") from exc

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
            raise APIExtractorError(f"[CdnVideoHub] Failed to parse CVH JS params from {js_url}: {exc}") from exc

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
