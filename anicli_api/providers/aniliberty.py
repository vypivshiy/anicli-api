"""Провайдер аниме-каталога ``Aniliberty`` (aniliberty.top / API v1)."""

from __future__ import annotations

import re
import sys
from typing import Any, TypedDict

if sys.version_info >= (3, 11):
    from typing import NotRequired
else:
    from typing_extensions import NotRequired

from anicli_api.exceptions import APIExtractorError
from anicli_api.models import (
    Anime,
    AnimeTarget,
    Episode,
    OngoingItem,
    SearchItem,
    Source,
    SourceTarget,
    Video,
)
from anicli_api.providers._parsers import aniliberty as p
from anicli_api.providers.base import BaseProvider


class T_CatalogExtra(TypedDict):
    json: p.CatalogReleaseJson | p.ReleaseDetailJson
    episodes: NotRequired[list[p.EpisodeJson]]


class T_EpisodeExtra(TypedDict):
    json: p.EpisodeJson


class T_SourceExtra(TypedDict):
    json: p.EpisodeJson
    hls_480: str | None
    hls_720: str | None
    hls_1080: str | None


class Aniliberty(BaseProvider):
    """Провайдер каталога и потокового видео Aniliberty (`aniliberty.top`)."""

    BASE_URL = "https://aniliberty.top"
    URL_PATTERN = re.compile(r"https?://(?:www\.)?aniliberty\.top/anime/releases/release/[\w-]+")

    def _release_url(self, alias: str) -> str:
        return f"{self.BASE_URL}/anime/releases/release/{alias}"

    async def search(self, query: str) -> list[SearchItem[T_CatalogExtra]]:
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
