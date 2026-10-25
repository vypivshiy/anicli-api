"""Провайдер аниме-каталога HdRezka (`hdrezka-home.tv`)."""

from __future__ import annotations

from collections.abc import Mapping
import re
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
from ._parsers import hdrezka as p
from .base import BaseProvider

__all__ = (
    "HdRezka",
    "HdrezkaApiPayloadMovie",
    "HdrezkaApiPayloadSeries",
    "T_AnimeExtra",
    "T_EpisodeExtra",
    "T_SourceExtra",
)


class HdrezkaApiPayloadSeries(TypedDict):
    id: str
    translator_id: str
    season: str
    episode: str
    favs: str


class HdrezkaApiPayloadMovie(TypedDict):
    id: str
    translator_id: str
    favs: str


class T_AnimeExtra(TypedDict):
    page: p.PageAnimeType


class T_EpisodeExtra(TypedDict):
    page: p.PageAnimeType
    episode: p.EpisodeType
    is_movie: bool


class T_SourceExtra(TypedDict):
    payload: HdrezkaApiPayloadSeries | HdrezkaApiPayloadMovie
    is_movie: bool


class HdRezka(BaseProvider):
    """Провайдер аниме-раздела каталога HdRezka (`hdrezka-home.tv`)."""

    BASE_URL: ClassVar[str] = "https://hdrezka-home.tv"
    URL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"https?://(?:www\.)?hdrezka(?:-home)?\.\w+/animation/[^/?#]+/[^/?#]+\.html"
    )

    def _req_headers(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        base = anubis_headers(self.client.headers)
        if not extra:
            return base
        merged = {**extra, **base}
        if "User-Agent" in extra:
            merged.update(anubis_headers(extra))
        return merged

    def _parse_videos(self, raw_urls: str) -> list[Video[Any]]:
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
            raise APIProviderError(f"[HdRezka] Failed to fetch anime from {item.url!r}: {exc}") from exc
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
        if not isinstance(source, Source):
            raise APIExtractorError("[HdRezka] get_videos() requires a Source object")
        is_movie = source.extra.get("is_movie", False)
        payload = source.extra.get("payload")
        if not payload:
            raise APIExtractorError("[HdRezka] Source is missing CDN payload in extra")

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
            raise APIExtractorError(str(exc)) from exc

        videos = self._parse_videos(value["url"])
        if not videos:
            raise APIExtractorError("[HdRezka] No video streams found in CDN response")
        return videos
