from __future__ import annotations

import re
from typing import Any, Optional, Union

import httpx

from anicli_api.source.parsers.animevost_parser import AnimeVostAPI
from anicli_api.v2.exceptions import ContentNotFoundError
from anicli_api.v2.models import Anime, Episode, OngoingResult, SearchResult, Source
from anicli_api.v2.runner import BackgroundRunner, get_shared_runner
from anicli_api.v2.source.base import BaseProvider, SupportsOngoing
from anicli_api.v2.source.registry import provider_registry


@provider_registry.register(name="animevost")
class AnimeVost(BaseProvider, SupportsOngoing):
    """Asynchronous provider for AnimeVost REST API."""

    name: str = "animevost"
    title: str = "AnimeVost"
    BASE_URL: str = "https://api.animevost.org/v1/"

    def __init__(
        self,
        http: httpx.AsyncClient | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        async_client: httpx.AsyncClient | None = None,
        session: Any = None,
        async_session: Any = None,
        **kwargs: Any,
    ) -> None:
        async_client_obj = http or client or async_client or session or async_session
        self._owns_http = async_client_obj is None
        if async_client_obj is None:
            async_client_obj = httpx.AsyncClient(**kwargs)
        super().__init__(http=async_client_obj)

    @property
    def session(self) -> httpx.AsyncClient:
        return self.http

    @property
    def client(self) -> httpx.AsyncClient:
        return self.http

    async def aclose(self) -> None:
        if self._owns_http and not self.http.is_closed:
            await self.http.aclose()

    async def __aenter__(self) -> AnimeVost:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.aclose()

    async def search(self, query: str, page: int = 1) -> list[SearchResult]:
        raw = await AnimeVostAPI.async_search(self.http, query=query)
        try:
            data_dict = self.unwrap(raw)
        except ContentNotFoundError:
            return []

        if not isinstance(data_dict, dict):
            return []

        items = data_dict.get("data", [])
        results: list[SearchResult] = []
        for item in items:
            item_id = str(item["id"])
            results.append(
                SearchResult(
                    id=item_id,
                    title=item["title"],
                    url=f"https://animevost.org/tip/tv/{item_id}-anime.html",
                    thumbnail=item.get("urlImagePreview"),
                    description=item.get("description"),
                    extra=dict(item),
                )
            )
        return results

    async def ongoing(self, page: int = 1, quantity: int = 30) -> list[OngoingResult]:
        raw = await AnimeVostAPI.async_last(self.http, page=page, quantity=quantity)
        try:
            data_dict = self.unwrap(raw)
        except ContentNotFoundError:
            return []

        if not isinstance(data_dict, dict):
            return []

        items = data_dict.get("data", [])
        results: list[OngoingResult] = []
        for item in items:
            item_id = str(item["id"])
            results.append(
                OngoingResult(
                    id=item_id,
                    title=item["title"],
                    url=f"https://animevost.org/tip/tv/{item_id}-anime.html",
                    thumbnail=item.get("urlImagePreview"),
                    description=item.get("description"),
                    extra=dict(item),
                )
            )
        return results

    def _item_to_anime(
        self,
        target_id: str,
        title: str,
        url: str,
        thumbnail: Optional[str],
        description: Optional[str],
        raw_data: dict[str, Any],
    ) -> Anime:
        genre_str = raw_data.get("genre", "")
        genres = [g.strip() for g in genre_str.split(",") if g.strip()] if genre_str else []

        rating_val = raw_data.get("rating")
        rating_float = float(rating_val) if rating_val is not None else 0.0

        votes_val = raw_data.get("votes")
        votes_int = int(votes_val) if votes_val is not None else 0

        extra = {
            "raw_response": raw_data,
            "genres": genres,
            "year": str(raw_data.get("year", "")),
            "rating": rating_float,
            "votes": votes_int,
            "director": str(raw_data.get("director", "")),
            "series": str(raw_data.get("series", "")),
            "type": str(raw_data.get("type", "")),
            **raw_data,
        }
        return Anime(
            id=target_id,
            title=title,
            url=url,
            thumbnail=thumbnail,
            description=description,
            genres=genres,
            extra=extra,
        )

    async def get_anime(
        self,
        target: Union[SearchResult, OngoingResult, Anime, dict[str, Any], str, int],
    ) -> Anime:
        if isinstance(target, Anime):
            return target

        if isinstance(target, (SearchResult, OngoingResult)):
            return self._item_to_anime(
                target_id=target.id,
                title=target.title,
                url=target.url,
                thumbnail=target.thumbnail,
                description=target.description,
                raw_data=target.extra,
            )

        if isinstance(target, dict) and "title" in target:
            target_id = str(target.get("id", ""))
            return self._item_to_anime(
                target_id=target_id,
                title=target["title"],
                url=target.get("url", f"https://animevost.org/tip/tv/{target_id}-anime.html"),
                thumbnail=target.get("urlImagePreview"),
                description=target.get("description"),
                raw_data=target,
            )

        if isinstance(target, str):
            target_clean = target.strip()
            if not target_clean.isdigit() and not re.search(r"\d+", target_clean):
                search_results = await self.search(target_clean)
                if not search_results:
                    raise ContentNotFoundError(f"Anime not found for query: {target!r}")
                return await self.get_anime(search_results[0])

        anime_id = int(self.extract_id(target))
        raw_playlist = await AnimeVostAPI.async_playlist(self.http, id=anime_id)
        playlist = self.unwrap(raw_playlist)

        return Anime(
            id=str(anime_id),
            title=f"Anime {anime_id}",
            url=f"https://animevost.org/tip/tv/{anime_id}-anime.html",
            genres=[],
            extra={"raw_response": playlist},
        )

    async def get_episodes(
        self,
        target: Union[Anime, SearchResult, OngoingResult, str, int],
    ) -> list[Episode]:
        anime_id = int(self.extract_id(target))
        raw = await AnimeVostAPI.async_playlist(self.http, id=anime_id)
        playlist_items = self.unwrap(raw)

        episodes: list[Episode] = []
        for i, item in enumerate(playlist_items, 1):
            episodes.append(
                Episode(
                    id=f"{anime_id}_{i}",
                    title=item["name"],
                    ordinal=i,
                    anime_id=str(anime_id),
                    extra={
                        "data": item,
                        "std": item["std"],
                        "hd": item["hd"],
                        "preview": item.get("preview", ""),
                    },
                )
            )
        return episodes

    async def get_sources(self, target: Union[Episode, str, int]) -> list[Source]:
        if isinstance(target, Episode):
            std = target.extra.get("std", "")
            hd = target.extra.get("hd", "")
            preview = target.extra.get("preview", "")
            return [
                Source(
                    id=f"{target.id}_animevost",
                    title="AnimeVost",
                    url=std or hd or "https://api.animevost.org",
                    episode_id=target.id,
                    context={},
                    extra={"std": std, "hd": hd, "preview": preview},
                )
            ]

        target_str = str(target).strip()
        if target_str.startswith("http://") or target_str.startswith("https://"):
            return [
                Source(
                    id="direct_animevost",
                    title="AnimeVost",
                    url=target_str,
                    episode_id=None,
                    context={},
                    extra={"std": target_str},
                )
            ]

        anime_id: Optional[int] = None
        ordinal: int = 1
        source_ep_id: str = target_str

        if "_" in target_str:
            parts = target_str.split("_", 1)
            if parts[0].isdigit() and parts[1].isdigit():
                anime_id = int(parts[0])
                ordinal = int(parts[1])
                source_ep_id = target_str
        elif target_str.isdigit():
            anime_id = int(target_str)
            ordinal = 1
            source_ep_id = f"{anime_id}_1"

        if anime_id is not None:
            raw = await AnimeVostAPI.async_playlist(self.http, id=anime_id)
            items = self.unwrap(raw)
            if 1 <= ordinal <= len(items):
                item = items[ordinal - 1]
                return [
                    Source(
                        id=f"{source_ep_id}_animevost",
                        title="AnimeVost",
                        url=item["std"] or item["hd"] or "https://api.animevost.org",
                        episode_id=source_ep_id,
                        context={},
                        extra={"std": item["std"], "hd": item["hd"], "preview": item.get("preview", "")},
                    )
                ]
            raise ContentNotFoundError(f"Episode {ordinal} out of range (total {len(items)})")

        raise ValueError(f"Invalid target for get_sources: {target!r}")


class SyncAnimeVost:
    """Synchronous adapter for AnimeVost provider (for backward compatibility)."""

    name: str = "animevost"
    title: str = "AnimeVost"
    BASE_URL: str = "https://api.animevost.org/v1/"
    supports_shikimori: bool = False
    supports_ongoing: bool = True

    def __init__(
        self,
        session: Any = None,
        *,
        client: httpx.Client | None = None,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        runner: Optional[BackgroundRunner] = None,
        **kwargs: Any,
    ) -> None:
        self._proxy = proxy
        self.http = client or session or httpx.Client(headers=headers, proxy=proxy, timeout=timeout, **kwargs)
        transport = getattr(self.http, "_transport", None)
        if transport is not None and isinstance(transport, httpx.MockTransport):
            self._async_client = httpx.AsyncClient(transport=transport)
        else:
            self._async_client = httpx.AsyncClient(headers=headers, proxy=proxy, timeout=timeout, **kwargs)
        self._provider = AnimeVost(http=self._async_client)
        if runner is not None:
            self._runner = runner
            self._owns_runner = False
        else:
            self._runner = get_shared_runner()
            self._owns_runner = False

    @property
    def session(self) -> httpx.Client:
        return self.http

    @property
    def client(self) -> httpx.Client:
        return self.http

    @property
    def proxy(self) -> str | None:
        return self._proxy

    def close(self) -> None:
        try:
            if hasattr(self.http, "close") and not getattr(self.http, "is_closed", False):
                self.http.close()
        except Exception:
            pass
        try:
            if hasattr(self._async_client, "aclose") and not getattr(self._async_client, "is_closed", False):
                self._runner.run(self._async_client.aclose())
        except Exception:
            pass
        if self._owns_runner and not self._runner.is_closed:
            self._runner.close()

    def __enter__(self) -> SyncAnimeVost:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def search(self, query: str, page: int = 1) -> list[SearchResult]:
        return self._runner.run(self._provider.search(query, page=page))

    def ongoing(self, page: int = 1, quantity: int = 30) -> list[OngoingResult]:
        return self._runner.run(self._provider.ongoing(page=page, quantity=quantity))

    def get_anime(self, target: Any) -> Anime:
        return self._runner.run(self._provider.get_anime(target))

    def get_episodes(self, target: Any) -> list[Episode]:
        return self._runner.run(self._provider.get_episodes(target))

    def get_sources(self, target: Any) -> list[Source]:
        return self._runner.run(self._provider.get_sources(target))


__all__ = [
    "AnimeVost",
    "SyncAnimeVost",
]
