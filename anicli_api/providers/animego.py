"""Провайдер аниме-каталога AnimeGo (animego.me и зеркала)."""

from __future__ import annotations

import re
from typing import Any, ClassVar, TypedDict, cast

from httpx2 import HTTPError

from anicli_api.exceptions import APIProviderError
from anicli_api.models import (
    Anime,
    AnimeTarget,
    Episode,
    OngoingItem,
    SearchItem,
    Source,
)
from anicli_api.providers._parsers import animego as p
from anicli_api.providers.base import BaseProvider


class T_OngoingExtra(TypedDict):
    episode: str
    dub: str


class T_AnimeExtra(TypedDict):
    raw_json: p.ContentJson


class T_EpisodeExtra(TypedDict):
    dubbers: p.DubbersType
    videos: list[p.EpisodeVideosType]


class AnimeGo(BaseProvider):
    """Провайдер аниме-каталога AnimeGo (`animego.me`)."""

    BASE_URL: ClassVar[str] = "https://animego.me"
    URL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"""
        https?://(?:www\.)?
        animego\.(?:me|org|site|one|club)/anime/[^/?#]+
        """,
        re.X,
    )

    async def search(self, query: str) -> list[SearchItem[dict[str, Any]]]:
        try:
            page = await p.PageSearch.async_fetch(self.client, query=query)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[AnimeGo] Search failed for query {query!r}: {exc}") from exc

        return [
            SearchItem(
                id=i["url_path"].removeprefix("/anime/"),
                title=i["title"],
                thumbnail=i["thumbnail"],
                url=(
                    f"{self.BASE_URL}{i['url_path']}"
                    if i["url_path"].startswith("/")
                    else f"{self.BASE_URL}/{i['url_path']}"
                ),
            )
            for i in result
        ]

    async def ongoing(self) -> list[OngoingItem[T_OngoingExtra]]:
        try:
            page = await p.PageOngoing.async_fetch(self.client)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[AnimeGo] Failed to fetch ongoing list: {exc}") from exc

        # для уменьшения вывода.
        # чтобы не дублировать одинаковые ссылки, но с разными dubbers
        dedup: dict[tuple[str, str], OngoingItem[T_OngoingExtra]] = {}
        for i in result:
            url_path = i["url_path"]
            episode = i["episode"]
            dub = i["dub"]
            key = (url_path, episode)
            if key in dedup:
                existing = dedup[key]
                existing_dub = existing.extra["dub"]
                existing_dubs = [d.strip() for d in existing_dub.split(",") if d.strip()]
                merged_dub = f"{existing_dub}, {dub}" if dub not in existing_dubs else existing_dub
                dedup[key] = OngoingItem(
                    id=existing.id,
                    title=existing.title,
                    thumbnail=existing.thumbnail,
                    url=existing.url,
                    extra={"episode": episode, "dub": merged_dub},
                )
            else:
                full_url = f"{self.BASE_URL}{url_path}" if url_path.startswith("/") else f"{self.BASE_URL}/{url_path}"
                dedup[key] = OngoingItem(
                    id=url_path.removeprefix("/anime/"),
                    title=i["title"],
                    thumbnail=i["thumbnail"],
                    url=full_url,
                    extra={"episode": episode, "dub": dub},
                )
        return list(dedup.values())

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_AnimeExtra]:
        item = self._normalize_target(target)
        slug = item.id.split("#", 1)[0].split("?", 1)[0].removeprefix("/anime/").strip("/")
        url = (item.url.split("#", 1)[0] if item.url else None) or f"{self.BASE_URL}/anime/{slug}"

        try:
            resp = await self.client.get(url)
        except HTTPError as exc:
            raise APIProviderError(f"[AnimeGo] HTTP transport error while fetching {url!r}: {exc}") from exc

        if resp.status_code in (403, 404):
            anime_id = slug.rsplit("-", 1)[-1]
            if anime_id.isdigit():
                return Anime(
                    id=anime_id,
                    title=item.title,
                    url=url,
                    thumbnail=item.thumbnail,
                    description=None,
                    extra={"raw_json": cast(p.ContentJson, {})},
                )
            raise APIProviderError(
                f"[AnimeGo] Anime page {url!r} returned HTTP {resp.status_code} "
                f"and numeric ID could not be extracted from slug {slug!r}"
            )

        if not resp.is_success:
            raise APIProviderError(f"[AnimeGo] Failed to fetch anime page {url!r}: HTTP {resp.status_code}")

        try:
            result = p.PageAnime(resp.text).parse()
        except Exception as exc:
            raise APIProviderError(f"[AnimeGo] Failed to parse anime page {url!r}: {exc}") from exc

        return Anime(
            id=result["id"],
            title=result["title"],
            url=url,
            description=result["description"],
            thumbnail=result["thumbnail"],
            extra={"raw_json": result["raw_json"]},
        )

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[T_EpisodeExtra]]:
        anime_id = anime.id.rstrip("/").rsplit("-", 1)[-1]
        if not anime_id:
            raise APIProviderError(f"[AnimeGo] Invalid anime ID: {anime.id!r}")

        try:
            page = await p.PageEpisode.async_fetch(self.client, anime_id=anime_id)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[AnimeGo] Failed to fetch episodes for anime_id={anime_id!r}: {exc}") from exc

        if result["episodes"]:
            return [
                Episode(
                    id=i["id"],
                    ordinal=i["num"],
                    title=i["title"],
                    extra={"dubbers": result["dubbers"], "videos": []},
                )
                for i in result["episodes"]
            ]

        if result["videos"]:
            return [
                Episode(
                    id=anime_id,
                    ordinal=1,
                    title=anime.title,
                    extra={"dubbers": result["dubbers"], "videos": result["videos"]},
                )
            ]

        return []

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[dict[str, Any]]]:
        source_headers = {"Referer": f"{self.BASE_URL}/"}
        videos = episode.extra.get("videos")
        if videos:
            dubbers = episode.extra.get("dubbers", {})
            return [
                Source(
                    title=dubbers.get(i["data_provide_dubbing"], "???"),
                    url=i["player"],
                    id=i.get("data_provider", ""),
                    headers=dict(source_headers),
                )
                for i in videos
            ]

        if not episode.id:
            raise APIProviderError("[AnimeGo] Episode id is required to fetch series sources")

        try:
            page = await p.PageSource.async_fetch(self.client, episode_id=episode.id)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[AnimeGo] Failed to fetch sources for episode_id={episode.id!r}: {exc}") from exc

        return [
            Source(
                title=result["dubbers"].get(
                    i["data_provide_dubbing"],
                    i.get("data_translation_title") or i.get("title") or "???",
                ),
                url=i["url"],
                id=i.get("data_provider", ""),
                headers=dict(source_headers),
            )
            for i in result["videos"]
        ]
