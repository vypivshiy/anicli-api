"""Провайдер аниме-каталога AnimeVost (animevost.org / vost.pw)."""

from __future__ import annotations

import re
from typing import Any, ClassVar, TypedDict, cast

from httpx2 import HTTPError

from anicli_api.exceptions import APIExtractorError, APIProviderError
from anicli_api.models import (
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
from anicli_api.providers._parsers import animevost as p
from anicli_api.providers.base import BaseProvider


class T_Extra(TypedDict):
    json: p.ItemJson


class T_EpisodeExtra(TypedDict):
    json: p.PlaylistResponseJson


class AnimeVost(BaseProvider):
    """Провайдер аниме-каталога AnimeVost (`animevost.org` / `vost.pw`)."""

    BASE_URL: ClassVar[str] = "https://api.animevost.org/v1/"
    URL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"https?://(?:[\w-]+\.)?(?:animevost\.org|vost\.pw)/tip/[\w-]+/\d+-[\w-]+\.html"
    )

    def _extract_id_from_url(self, url: HttpUrl) -> str:
        return super()._extract_id_from_url(url).split("-", 1)[0]

    async def search(self, query: str) -> list[SearchItem[T_Extra]]:
        res = await p.AnimeVostAPI.async_search(self.client, query=query)
        if isinstance(res, p.AnimeVostAPIErr404NotFound):
            return []
        value = self._unwrap(res)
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
        try:
            anime_id = int(anime.id)
        except ValueError as exc:
            raise APIProviderError(f"[AnimeVost] Invalid numeric anime ID: {anime.id!r}") from exc
        value = self._unwrap(await p.AnimeVostAPI.async_playlist(self.client, id=anime_id))
        return [
            Episode(id=None, title=data["name"], ordinal=i, extra={"json": data}) for i, data in enumerate(value, 1)
        ]

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_EpisodeExtra]]:
        return [
            Source(
                title="AnimeVost",
                url=None,
                id=None,
                extra={"json": episode.extra["json"]},
            )
        ]

    async def get_videos(self, source: SourceTarget[T_EpisodeExtra]) -> list[Video[Any]]:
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
