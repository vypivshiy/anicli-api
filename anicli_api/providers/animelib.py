# TODO: реализовать встроенный плеер при авторизации (header token)
"""Провайдер аниме-каталога ``AnimeLib`` (animelib.org / api.cdnlibs.org)."""

from __future__ import annotations

import re
from typing import Any, ClassVar, TypedDict

from anicli_api.exceptions import APIExtractorError, APIProviderError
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
from anicli_api.providers._parsers import animelib as p
from anicli_api.providers.base import BaseProvider

__all__ = (
    "AnimeLib",
    "T_AnimeExtra",
    "T_EpisodeExtra",
    "T_ListExtra",
    "T_SourceExtra",
)


class T_ListExtra(TypedDict):
    json: p.AnimeListItemJson


class T_AnimeExtra(TypedDict):
    json: p.AnimeDetailJson


class T_EpisodeExtra(TypedDict):
    json: p.EpisodeListItemJson


class T_SourceExtra(TypedDict):
    json: p.PlayerJson


class AnimeLib(BaseProvider):
    """Провайдер аниме-каталога AnimeLib (`v4.animelib.org`)."""

    BASE_URL: ClassVar[str] = "https://v4.animelib.org"
    API_BASE_URL: ClassVar[str] = "https://api.cdnlibs.org/api"
    CDN_VIDEO_BASE_URL: ClassVar[str] = "https://video1.cdnlibs.org/.%D0%B0s/"
    VIDEO_REFERER: ClassVar[str] = "https://v4.animelib.org"
    URL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"https?://(?:(?:www|v\d+)\.)?animelib\.org/(?:ru/)?anime/[\w-]+"
    )

    _SEARCH_FIELDS: ClassVar[list[str]] = ["rate", "rate_avg", "releaseDate"]
    _ONGOING_FIELDS: ClassVar[list[str]] = ["rate", "rate_avg", "userBookmark"]
    _ANIME_FIELDS: ClassVar[list[str]] = [
        "background",
        "eng_name",
        "otherNames",
        "summary",
        "releaseDate",
        "type_id",
        "caution",
        "views",
        "close_view",
        "rate_avg",
        "rate",
        "genres",
        "tags",
        "teams",
        "user",
        "franchise",
        "authors",
        "publisher",
        "userRating",
        "moderated",
        "metadata",
        "metadata.count",
        "metadata.close_comments",
        "anime_status_id",
        "time",
        "episodes",
        "episodes_count",
        "episodesSchedule",
        "shiki_rate",
    ]
    _SITE_ID: ClassVar[list[int]] = [5]

    def _anime_url(self, slug_url: str) -> str:
        return f"{self.BASE_URL}/ru/anime/{slug_url}"

    @staticmethod
    def _pick_title(data: p.AnimeListItemJson | p.AnimeDetailJson, fallback: str = "") -> str:
        return data.get("rus_name") or data.get("name") or data.get("eng_name") or fallback

    async def search(self, query: str) -> list[SearchItem[T_ListExtra]]:
        value = self._unwrap(
            await p.AnimelibOrgApi.async_list_anime(
                self.client,
                fields=self._SEARCH_FIELDS,
                site_id=self._SITE_ID,
                q=query,
            )
        )
        return [
            SearchItem(
                id=data["slug_url"],
                title=self._pick_title(data),
                url=self._anime_url(data["slug_url"]),
                thumbnail=data["cover"]["default_url"] or "",
                extra={"json": data},
            )
            for data in value["data"]
        ]

    async def ongoing(self) -> list[OngoingItem[T_ListExtra]]:
        value = self._unwrap(
            await p.AnimelibOrgApi.async_list_anime(
                self.client,
                fields=self._ONGOING_FIELDS,
                site_id=self._SITE_ID,
                status=[1],
                sort_by="last_episode_at",
            )
        )
        return [
            OngoingItem(
                id=data["slug_url"],
                title=self._pick_title(data),
                url=self._anime_url(data["slug_url"]),
                thumbnail=data["cover"]["default_url"] or "",
                extra={"json": data},
            )
            for data in value["data"]
        ]

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_AnimeExtra]:
        item = self._normalize_target(target)
        slug_url = item.id
        value = self._unwrap(
            await p.AnimelibOrgApi.async_get_anime(
                self.client,
                slug_url=slug_url,
                fields=self._ANIME_FIELDS,
            )
        )
        data = value["data"]
        return Anime(
            id=data["slug_url"],
            title=self._pick_title(data, fallback=item.title),
            url=self._anime_url(data["slug_url"]),
            thumbnail=data["cover"]["default_url"],
            description=data.get("summary") or None,
            extra={"json": data},
        )

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[T_EpisodeExtra]]:
        value = self._unwrap(await p.AnimelibOrgApi.async_list_episodes(self.client, anime_id=anime.id))
        episodes: list[Episode[T_EpisodeExtra]] = []
        for idx, data in enumerate(value["data"], 1):
            try:
                ordinal = int(float(data["number"]))
            except (ValueError, TypeError):
                ordinal = int(data.get("item_number") or idx)
            episodes.append(
                Episode(
                    id=str(data["id"]),
                    ordinal=ordinal,
                    title=data.get("name") or f"Episode {data['number']}",
                    extra={"json": data},
                )
            )
        return episodes

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_SourceExtra]]:
        raw_ep_id: str | int | None = episode.id
        if raw_ep_id is None:
            raw_ep_id = episode.extra.get("json", {}).get("id")
        if raw_ep_id is None:
            raise APIProviderError("[AnimeLib] Episode ID is required to fetch sources")
        try:
            ep_id = int(raw_ep_id)
        except (ValueError, TypeError) as exc:
            raise APIProviderError(f"[AnimeLib] Invalid numeric episode ID: {raw_ep_id!r}") from exc

        value = self._unwrap(await p.AnimelibOrgApi.async_get_episode(self.client, id=ep_id))
        sources: list[Source[T_SourceExtra]] = []
        for data in value["data"]["players"]:
            player_type = data["player"].lower()
            team_name = data["team"]["name"]
            if player_type == "kodik":
                src = data.get("src")
                if not src:
                    continue
                url = src if src.startswith("http") else f"https:{src}"
                sources.append(
                    Source(
                        title=team_name,
                        url=url,
                        id="kodik",
                        extra={"json": data},
                    )
                )
            elif player_type == "animelib":
                sources.append(
                    Source(
                        title=team_name,
                        url=None,
                        id="animelib",
                        extra={"json": data},
                    )
                )
        return sources

    async def get_videos(self, source: SourceTarget[T_SourceExtra]) -> list[Video[Any]]:
        if isinstance(source, Source) and source.id == "animelib":
            raw_video = source.extra.get("json", {}).get("video")
            qualities = raw_video.get("quality", []) if raw_video else []
            user_agent: str = source.headers.get("User-Agent") or self.client.headers.get("User-Agent") or ""
            video_headers: dict[str, str] = {
                "Referer": self.VIDEO_REFERER,
                "User-Agent": user_agent,
            }
            videos = [
                Video(
                    format="mp4",
                    quality=int(q["quality"]),
                    url=(
                        q["href"]
                        if q["href"].startswith("http")
                        else f"{self.CDN_VIDEO_BASE_URL}{q['href'].lstrip('/')}"
                    ),
                    headers=dict(video_headers),
                )
                for q in qualities
                if q.get("href")
            ]
            if not videos:
                raise APIExtractorError("[AnimeLib] No internal video streams found")
            return videos

        return await super().get_videos(source)
