"""Провайдер каталога и видеопотоков SameBand (sameband.studio)."""

from __future__ import annotations

import re
from typing import Any, TypedDict
from urllib.parse import urlsplit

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
from anicli_api.providers._parsers import sameband as p
from anicli_api.providers.base import BaseProvider

_RE_STREAM_CHUNK = re.compile(r"^\[(\d+)p\](.+)$")


class T_AnimeExtra(TypedDict):
    player_url: str


class T_StreamItem(TypedDict):
    url: str
    quality: int
    format: str


class T_EpisodeExtra(TypedDict):
    streams: list[T_StreamItem]
    raw: p.PlaylistJson


class SameBand(BaseProvider):
    """Провайдер каталога и видеопотоков студии озвучки SameBand (`sameband.studio`)."""

    BASE_URL = "https://sameband.studio"
    URL_PATTERN = re.compile(r"https?://(?:www\.)?sameband\.studio/anime/[^/?#]+\.html")

    def _normalize_url(self, url: str) -> str:
        if url.startswith("//"):
            return f"https:{url}"
        if url.startswith("/"):
            return f"{self.BASE_URL}{url}"
        if not url.startswith("http"):
            return f"{self.BASE_URL}/{url.lstrip('/')}"
        return url

    def _extract_id_from_url(self, url: HttpUrl) -> str:
        path = urlsplit(url).path.rstrip("/")
        slug = path.rsplit("/", 1)[-1] if path else url
        return slug.removesuffix(".html")

    async def search(self, query: str) -> list[SearchItem[dict[str, Any]]]:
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
        item = self._normalize_target(target)
        slug = item.id.removesuffix(".html")
        url = item.url or f"{self.BASE_URL}/anime/{slug}.html"
        try:
            page = await p.PageAnime.async_fetch(self.client, anime_page_url=url)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[SameBand] Failed to fetch anime page {url!r}: {exc}") from exc

        return Anime(
            id=slug,
            title=result["title"],
            url=url,
            thumbnail=result["thumbnail"],
            description=result["description"],
            extra={"player_url": result["player_url"]},
        )

    async def get_episodes(self, anime: Anime[T_AnimeExtra]) -> list[Episode[T_EpisodeExtra]]:
        player_url = anime.extra.get("player_url")
        if not player_url:
            raise APIProviderError("[SameBand] Anime extra does not contain 'player_url'")

        try:
            playlist_page = await p.PagePlaylistURL.async_fetch(self.client, player_url=player_url)
            playlist_url = playlist_page.parse()["playlist_url"]
        except Exception as exc:
            raise APIProviderError(f"[SameBand] Failed to resolve playlist URL from {player_url!r}: {exc}") from exc

        playlist = self._unwrap(await p.PlaylistTxtAPI.async_playlist(self.client, playlist_txt_url=playlist_url))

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

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_EpisodeExtra]]:
        return [
            Source(
                title="SameBand",
                url=None,
                id=episode.id,
                extra=episode.extra,
            )
        ]

    async def get_videos(self, source: SourceTarget[T_EpisodeExtra]) -> list[Video[Any]]:
        if not isinstance(source, Source):
            raise APIExtractorError("[SameBand] SameBand requires a Source object")

        streams = source.extra.get("streams", [])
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
