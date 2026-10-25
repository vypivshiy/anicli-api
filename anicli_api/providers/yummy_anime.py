"""Провайдер аниме-каталога YummyAnime (`site.yummyani.me` / `api.yani.tv`)."""

from __future__ import annotations

import re
from typing import Any, ClassVar, TypedDict, cast

from ..exceptions import APIProviderError
from ..models import (
    Anime,
    AnimeTarget,
    Episode,
    OngoingItem,
    SearchItem,
    Source,
)
from ._parsers import yummy_anime as p
from .base import BaseProvider

__all__ = (
    "T_CatalogExtra",
    "T_EpisodeExtra",
    "T_SourceExtra",
    "YummyAnime",
)


def _normalize_url(url: str) -> str:
    if url.startswith("//"):
        return f"https:{url}"
    return url


class T_CatalogExtra(TypedDict):
    json: p.AnimeItemJson


class T_EpisodeExtra(TypedDict):
    videos: list[p.VideoItemJson]


class T_SourceExtra(TypedDict):
    json: p.VideoItemJson


class YummyAnime(BaseProvider):
    """Провайдер аниме-каталога YummyAnime (`site.yummyani.me`)."""

    BASE_URL: ClassVar[str] = "https://site.yummyani.me"
    URL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"https?://(?:[\w-]+\.)?(?:yummy-?ani\.me|yummy-anime\.ru)/catalog/item/[\w-]+"
    )

    @classmethod
    def _is_supported_player(cls, iframe_url: str) -> bool:
        return cls._find_extractor(iframe_url) is not None

    async def search(self, query: str) -> list[SearchItem[T_CatalogExtra]]:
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
        item = self._normalize_target(target)
        if "json" in item.extra:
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

        value = self._unwrap(await p.YummyAnimeApi.async_get_anime(self.client, id_or_alias=item.id))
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
        if "json" in anime.extra:
            anime_id = int(anime.extra["json"]["anime_id"])
        elif anime.id.isdigit():
            anime_id = int(anime.id)
        else:
            raise APIProviderError(f"[YummyAnime] Numeric anime_id is required to fetch episodes, got {anime.id!r}")

        value = self._unwrap(await p.YummyAnimeApi.async_anime_videos(self.client, id=anime_id))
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

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_SourceExtra]]:
        videos = episode.extra.get("videos", [])
        return [
            Source(
                title=v["data"]["dubbing"],
                url=_normalize_url(v["iframe_url"]),
                id=str(v["video_id"]),
                extra={"json": v},
            )
            for v in videos
        ]
