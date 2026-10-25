# TODO: реализовать встроенный плеер при авторизации (header token)
"""Провайдер аниме-каталога ``AnimeOn`` (`animeon.cc`)."""

from __future__ import annotations

import re
from typing import Any, ClassVar, TypedDict

from ..models import (
    Anime,
    AnimeTarget,
    Episode,
    OngoingItem,
    SearchItem,
    Source,
)
from ._parsers import animeon as p
from .base import BaseProvider

__all__ = (
    "AnimeOn",
    "T_AnimeExtra",
    "T_CatalogExtra",
    "T_EpisodeExtra",
    "T_SourceExtra",
    "T_SourceItem",
)


def _normalize_player_url(url: str) -> str:
    stripped = url.strip()
    if stripped.startswith("//"):
        return f"https:{stripped}"
    return stripped


class T_CatalogExtra(TypedDict):
    json: p.SearchResponseJson


class T_AnimeExtra(TypedDict):
    json: p.AnimeResponseJson


class T_SourceItem(TypedDict):
    title: str
    url: str
    translation: p.TranslationValueJson
    episode: p.EpisodeValueJson


class T_EpisodeExtra(TypedDict):
    sources: list[T_SourceItem]


class T_SourceExtra(TypedDict):
    translation: p.TranslationValueJson
    episode: p.EpisodeValueJson


class AnimeOn(BaseProvider):
    """Провайдер аниме-каталога AnimeOn (`animeon.cc`)."""

    BASE_URL: ClassVar[str] = "https://animeon.cc"
    URL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"https?://(?:www\.)?animeon\.(?:cc|fun|su|pro|cloud)/anime/[\w-]+"
    )

    _DEFAULT_LIMIT: ClassVar[int] = 50

    def _anime_url(self, slug: str) -> str:
        if slug.startswith(("http://", "https://")):
            return slug
        clean = slug.removeprefix("/anime/").strip("/")
        return f"{self.BASE_URL}/anime/{clean}"

    def _normalize_thumbnail(self, poster: str | None) -> str | None:
        if not poster:
            return None
        stripped = poster.strip()
        if not stripped:
            return None
        if stripped.startswith("//"):
            return f"https:{stripped}"
        if stripped.startswith(("http://", "https://")):
            return stripped
        if stripped.startswith("/"):
            return f"{self.BASE_URL}{stripped}"
        return f"{self.BASE_URL}/{stripped}"

    def _pick_thumbnail(
        self,
        data: p.SearchResponseJson | p.AnimeResponseJson,
        fallback: str | None = None,
    ) -> str | None:
        mat = data.get("material_data")
        mat_poster = mat.get("poster_url") if mat is not None else None
        raw = data.get("anime_poster") or data.get("poster") or mat_poster
        return self._normalize_thumbnail(raw) or fallback

    @classmethod
    def _is_supported_player(cls, player_url: str) -> bool:
        return cls._find_extractor(player_url) is not None

    async def search(self, query: str) -> list[SearchItem[T_CatalogExtra]]:
        value = self._unwrap(
            await p.ApiAnimeon.async_get_search(
                self.client,
                query=query,
                limit=self._DEFAULT_LIMIT,
            )
        )
        return [
            SearchItem(
                id=data["anime_url"],
                title=data["title"],
                url=self._anime_url(data["anime_url"]),
                thumbnail=self._pick_thumbnail(data),
                extra={"json": data},
            )
            for data in value
        ]

    async def ongoing(self) -> list[OngoingItem[T_CatalogExtra]]:
        value = self._unwrap(
            await p.ApiAnimeon.async_get_ongoing(
                self.client,
                limit=self._DEFAULT_LIMIT,
            )
        )
        return [
            OngoingItem(
                id=data["anime_url"],
                title=data["title"],
                url=self._anime_url(data["anime_url"]),
                thumbnail=self._pick_thumbnail(data),
                extra={"json": data},
            )
            for data in value
        ]

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_AnimeExtra]:
        item = self._normalize_target(target)
        raw_json = item.extra.get("json") if isinstance(item.extra, dict) else None
        if isinstance(raw_json, dict) and raw_json.get("anime_url"):
            slug = str(raw_json["anime_url"]).removeprefix("/anime/").strip("/")
        else:
            slug = item.id.removeprefix("/anime/").strip("/")

        data = self._unwrap(await p.ApiAnimeon.async_get_anime(self.client, slug=slug))
        mat = data.get("material_data")
        mat_desc = (mat.get("description") or mat.get("anime_description")) if mat is not None else None
        description = data.get("description") or mat_desc or None
        thumbnail = self._pick_thumbnail(data, fallback=item.thumbnail)

        return Anime(
            id=data["anime_url"],
            title=data["title"],
            url=self._anime_url(data["anime_url"]),
            thumbnail=thumbnail,
            description=description,
            extra={"json": data},
        )

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[T_EpisodeExtra]]:
        raw_json = anime.extra.get("json") if isinstance(anime.extra, dict) else None
        if isinstance(raw_json, dict) and "translations" in raw_json:
            translations = raw_json.get("translations") or {}
        else:
            slug = anime.id.removeprefix("/anime/").strip("/")
            data = self._unwrap(await p.ApiAnimeon.async_get_anime(self.client, slug=slug))
            translations = data.get("translations") or {}

        grouped: dict[str, list[T_SourceItem]] = {}
        for dub_name, tr_val in translations.items():
            if not tr_val:
                continue
            ep_map = tr_val.get("episodes") or {}
            for ep_num, ep_val in ep_map.items():
                if not ep_val or not ep_val.get("link"):
                    continue
                player_url = _normalize_player_url(ep_val["link"])
                if not self._is_supported_player(player_url):
                    continue
                grouped.setdefault(str(ep_num), []).append(
                    {
                        "title": dub_name,
                        "url": player_url,
                        "translation": tr_val,
                        "episode": ep_val,
                    }
                )

        def _sort_key(ep_num: str) -> tuple[int, int | str]:
            if ep_num.isdigit():
                return (0, int(ep_num))
            return (1, ep_num)

        episodes: list[Episode[T_EpisodeExtra]] = []
        for idx, ep_num in enumerate(sorted(grouped.keys(), key=_sort_key), 1):
            ordinal = int(ep_num) if ep_num.isdigit() else idx
            episodes.append(
                Episode(
                    ordinal=ordinal,
                    title=f"Episode {ep_num}",
                    id=str(ep_num),
                    extra={"sources": grouped[ep_num]},
                )
            )
        return episodes

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_SourceExtra]]:
        items = episode.extra.get("sources", []) if isinstance(episode.extra, dict) else []
        source_headers = {"Referer": f"{self.BASE_URL}/"}
        return [
            Source(
                title=item["title"],
                url=_normalize_player_url(item["url"]),
                id=item["title"],
                headers=dict(source_headers),
                extra={
                    "translation": item["translation"],
                    "episode": item["episode"],
                },
            )
            for item in items
        ]
