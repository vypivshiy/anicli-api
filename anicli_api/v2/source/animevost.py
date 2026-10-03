from __future__ import annotations

import re
from typing import Any, List, Optional, Union, cast

import httpx
from transfunctions import async_context, await_it, sync_context, transfunction

from anicli_api.source.parsers.animevost_parser import (
    AnimeVostAPI,
    AnimeVostAPIErr200Error,
    AnimeVostAPIErr404,
    PlaylistResponseJson,
    SearchResponseJson,
    TransportErr,
)
from anicli_api.v2.client import AsyncClientSession, ClientSession
from anicli_api.v2.exceptions import ContentNotFoundError, SourceError, UnsupportedFeatureError
from anicli_api.v2.models import (
    Anime,
    Episode,
    Media,
    MediaStream,
    OngoingResult,
    SearchResult,
    Source,
)
from anicli_api.v2.typing import AnimeExtra


class _BaseAnimeVost:
    """Common helper methods shared between sync and async AnimeVost extractors."""

    def _extract_id(self, target: Union[Anime, SearchResult, OngoingResult, str, int, dict[str, Any]]) -> int:
        if isinstance(target, (Anime, SearchResult, OngoingResult)):
            return int(target.id)
        if isinstance(target, dict) and "id" in target:
            return int(target["id"])
        if isinstance(target, int):
            return target
        if isinstance(target, str):
            target_str = target.strip()
            if target_str.isdigit():
                return int(target_str)
            match = re.search(r"(\d+)", target_str)
            if match:
                return int(match.group(1))
            raise ValueError(f"Could not extract anime ID from: {target!r}")
        raise TypeError(f"Unsupported target type for ID extraction: {type(target)!r}")

    def _item_to_anime(
        self: Any,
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

        extra: AnimeExtra = {
            "raw_response": raw_data,
            "genres": genres,
            "year": str(raw_data.get("year", "")),
            "rating": rating_float,
            "votes": votes_int,
            "director": str(raw_data.get("director", "")),
            "series": str(raw_data.get("series", "")),
            "type": str(raw_data.get("type", "")),
            "extra": raw_data,
        }
        return Anime(
            id=target_id,
            title=title,
            url=url,
            thumbnail=thumbnail,
            description=description,
            genres=genres,
            extra=extra,
            _client=self,
        )


class _AnimeVostTemplate(_BaseAnimeVost):
    """Template implementing core extraction logic using transfunctions."""

    @transfunction
    def search(self: Any, query: str) -> list[SearchResult]:
        with sync_context:
            result = AnimeVostAPI.search(self.http, query=query)
        with async_context:
            result = await_it(AnimeVostAPI.async_search(self.http, query=query))

        if isinstance(result, TransportErr):
            raise SourceError(f"Transport error during search: {result.cause}", source="animevost")
        if isinstance(result, AnimeVostAPIErr404):
            return []
        if isinstance(result, AnimeVostAPIErr200Error):
            err_msg = str(result.value.get("error", ""))
            if "не найдено" in err_msg.lower() or "not found" in err_msg.lower():
                return []
            raise SourceError(f"API error during search: {err_msg}", source="animevost", status_code=200)
        if not result.is_ok:
            return []

        data = cast(SearchResponseJson, result.value).get("data", [])
        results: list[SearchResult] = []
        for item in data:
            item_id = str(item["id"])
            results.append(
                SearchResult(
                    id=item_id,
                    title=item["title"],
                    url=f"https://animevost.org/tip/tv/{item_id}-anime.html",
                    thumbnail=item.get("urlImagePreview"),
                    description=item.get("description"),
                    extra=dict(item),
                    _client=self,
                )
            )
        return results

    @transfunction
    def ongoing(self: Any, page: int = 1, quantity: int = 30) -> list[OngoingResult]:
        with sync_context:
            result = AnimeVostAPI.last(self.http, page=page, quantity=quantity)
        with async_context:
            result = await_it(AnimeVostAPI.async_last(self.http, page=page, quantity=quantity))

        if isinstance(result, TransportErr):
            raise SourceError(f"Transport error during ongoing: {result.cause}", source="animevost")
        if isinstance(result, AnimeVostAPIErr404):
            return []
        if isinstance(result, AnimeVostAPIErr200Error):
            err_msg = str(result.value.get("error", ""))
            if "не найдено" in err_msg.lower() or "not found" in err_msg.lower():
                return []
            raise SourceError(f"API error during ongoing: {err_msg}", source="animevost", status_code=200)
        if not result.is_ok:
            return []

        data = cast(SearchResponseJson, result.value).get("data", [])
        results: list[OngoingResult] = []
        for item in data:
            item_id = str(item["id"])
            results.append(
                OngoingResult(
                    id=item_id,
                    title=item["title"],
                    url=f"https://animevost.org/tip/tv/{item_id}-anime.html",
                    thumbnail=item.get("urlImagePreview"),
                    description=item.get("description"),
                    extra=dict(item),
                    _client=self,
                )
            )
        return results

    @transfunction
    def get_anime(self: Any, target: Union[SearchResult, OngoingResult, str, int]) -> Anime:
        if isinstance(target, Anime):
            if target._client is self:
                return target
            data = target.to_dict()
            return Anime(
                id=data["id"],
                title=data["title"],
                url=data["url"],
                thumbnail=data.get("thumbnail"),
                description=data.get("description"),
                genres=list(data.get("genres", [])),
                extra=cast(AnimeExtra, dict(data.get("extra", {}))),
                _client=self,
            )

        if isinstance(target, (SearchResult, OngoingResult)):
            raw_data = target.extra
            return self._item_to_anime(
                target_id=target.id,
                title=target.title,
                url=target.url,
                thumbnail=target.thumbnail,
                description=target.description,
                raw_data=raw_data,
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

        # Check if target is a string query rather than an ID
        is_query = False
        if isinstance(target, str):
            target_clean = target.strip()
            if not target_clean.isdigit() and not re.search(r"\d+", target_clean):
                is_query = True

        if is_query and isinstance(target, str):
            with sync_context:
                search_res = AnimeVostAPI.search(self.http, query=target)
            with async_context:
                search_res = await_it(AnimeVostAPI.async_search(self.http, query=target))

            if not search_res.is_ok or not search_res.value.get("data"):
                raise ContentNotFoundError(f"Anime not found for query: {target!r}")
            item = search_res.value["data"][0]
            item_id = str(item["id"])
            return self._item_to_anime(
                target_id=item_id,
                title=item["title"],
                url=f"https://animevost.org/tip/tv/{item_id}-anime.html",
                thumbnail=item.get("urlImagePreview"),
                description=item.get("description"),
                raw_data=dict(item),
            )

        anime_id = self._extract_id(target)
        with sync_context:
            result = AnimeVostAPI.playlist(self.http, id=anime_id)
        with async_context:
            result = await_it(AnimeVostAPI.async_playlist(self.http, id=anime_id))

        if isinstance(result, AnimeVostAPIErr404):
            raise ContentNotFoundError(f"Anime with id {anime_id} not found", status_code=404)
        if isinstance(result, TransportErr):
            raise SourceError(f"Transport error fetching anime {anime_id}: {result.cause}", source="animevost")
        if not result.is_ok:
            raise ContentNotFoundError(f"Anime with id {anime_id} not found")

        return Anime(
            id=str(anime_id),
            title=f"Anime {anime_id}",
            url=f"https://animevost.org/tip/tv/{anime_id}-anime.html",
            genres=[],
            extra={"raw_response": result.value},
            _client=self,
        )

    @transfunction
    def get_episodes(self: Any, target: Union[Anime, SearchResult, OngoingResult, str, int]) -> list[Episode]:
        anime_id = self._extract_id(target)
        with sync_context:
            result = AnimeVostAPI.playlist(self.http, id=anime_id)
        with async_context:
            result = await_it(AnimeVostAPI.async_playlist(self.http, id=anime_id))

        if isinstance(result, AnimeVostAPIErr404):
            raise ContentNotFoundError(f"Playlist for anime {anime_id} not found", status_code=404)
        if isinstance(result, TransportErr):
            raise SourceError(f"Transport error fetching playlist: {result.cause}", source="animevost")
        if isinstance(result, AnimeVostAPIErr200Error):
            err_msg = str(result.value.get("error", ""))
            if "не найдено" in err_msg.lower() or "not found" in err_msg.lower():
                raise ContentNotFoundError(f"Playlist for anime {anime_id} not found: {err_msg}")
            raise SourceError(f"API error fetching playlist: {err_msg}", source="animevost", status_code=200)
        if not result.is_ok:
            raise SourceError("Failed to fetch playlist", source="animevost")

        playlist_items = cast(List[PlaylistResponseJson], result.value)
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
                    _client=self,
                )
            )
        return episodes

    @transfunction
    def get_sources(self: Any, target: Union[Episode, str, int]) -> list[Source]:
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
                    _client=self,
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
                    _client=self,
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
            with sync_context:
                result = AnimeVostAPI.playlist(self.http, id=anime_id)
            with async_context:
                result = await_it(AnimeVostAPI.async_playlist(self.http, id=anime_id))

            if isinstance(result, AnimeVostAPIErr404) or not result.is_ok:
                raise ContentNotFoundError(f"Playlist for anime {anime_id} not found")
            items = cast(List[PlaylistResponseJson], result.value)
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
                        _client=self,
                    )
                ]
            raise ContentNotFoundError(f"Episode {ordinal} out of range (total {len(items)})")

        raise ValueError(f"Invalid target for get_sources: {target!r}")

    @transfunction
    def get_media(
        self: Any,
        target: Union[Source, str],
        *,
        headers: Optional[dict[str, str]] = None,
        cookies: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Media:
        if isinstance(target, Source):
            std_url = target.extra.get("std") or target.url
            hd_url = target.extra.get("hd")
            req_headers = dict(target.context.get("headers", {}))
        elif isinstance(target, str):
            std_url = target
            hd_url = None
            req_headers = {}
        else:
            raise ValueError(f"Invalid target for get_media: {target!r}")

        if headers:
            req_headers.update(headers)

        req_kwargs: dict[str, Any] = {
            "timeout": timeout if timeout is not None else 5.0,
        }
        if req_headers:
            req_kwargs["headers"] = req_headers
        if cookies is not None:
            req_kwargs["cookies"] = cookies

        streams: list[MediaStream] = []
        if std_url and std_url != "https://api.animevost.org":
            quality = 720 if "720" in std_url else 480
            streams.append(
                MediaStream(
                    url=std_url,
                    quality=quality,
                    format="mp4",
                    headers=req_headers,
                )
            )

        has_hd = False
        if hd_url:
            with sync_context:
                has_hd = False
                try:
                    head_fn = getattr(self.http, "head", None) or self.session.head
                    resp = head_fn(hd_url, follow_redirects=True, **req_kwargs)
                    if resp.is_success:
                        has_hd = True
                except Exception:
                    pass
            with async_context:
                has_hd = False
                try:
                    head_fn = getattr(self.http, "head", None) or self.session.head
                    resp = await_it(head_fn(hd_url, follow_redirects=True, **req_kwargs))
                    if resp.is_success:
                        has_hd = True
                except Exception:
                    pass

        if hd_url and has_hd:
            streams.append(
                MediaStream(
                    url=hd_url,
                    quality=720,
                    format="mp4",
                    headers=req_headers,
                )
            )

        return Media(streams=streams, headers=req_headers)

    @transfunction
    def get_by_shikimori_id(self: Any, id: Union[int, str]) -> Anime:
        with sync_context:
            raise UnsupportedFeatureError("AnimeVost does not support Shikimori resolution.")
        with async_context:
            raise UnsupportedFeatureError("AnimeVost does not support Shikimori resolution.")


class SyncAnimeVost(_BaseAnimeVost):
    """Synchronous AnimeVost API client."""

    CAN_RESOLVE_SHIKIMORI: bool = False
    supports_shikimori: bool = False
    name: str = "animevost"
    title: str = "AnimeVost"
    BASE_URL = "https://api.animevost.org/v1/"

    def __init__(
        self,
        session: ClientSession | None = None,
        *,
        client: httpx.Client | None = None,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        **kwargs: Any,
    ) -> None:
        if session is not None:
            self._session = session
        elif client is not None:
            self._session = ClientSession(client=client)
        else:
            self._session = ClientSession(headers=headers, proxy=proxy, timeout=timeout, **kwargs)

    @property
    def session(self) -> ClientSession:
        return self._session

    @property
    def client(self) -> httpx.Client:
        return self._session.client

    @property
    def http(self) -> httpx.Client:
        return self._session.client

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> SyncAnimeVost:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    search = _AnimeVostTemplate.search.get_usual_function()
    ongoing = _AnimeVostTemplate.ongoing.get_usual_function()
    get_anime = _AnimeVostTemplate.get_anime.get_usual_function()
    get_episodes = _AnimeVostTemplate.get_episodes.get_usual_function()
    get_sources = _AnimeVostTemplate.get_sources.get_usual_function()
    get_media = _AnimeVostTemplate.get_media.get_usual_function()
    get_by_shikimori_id = _AnimeVostTemplate.get_by_shikimori_id.get_usual_function()


class AnimeVost(_BaseAnimeVost):
    """Asynchronous AnimeVost API client."""

    CAN_RESOLVE_SHIKIMORI: bool = False
    supports_shikimori: bool = False
    name: str = "animevost"
    title: str = "AnimeVost"
    BASE_URL = "https://api.animevost.org/v1/"

    def __init__(
        self,
        session: AsyncClientSession | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        async_client: httpx.AsyncClient | None = None,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        **kwargs: Any,
    ) -> None:
        raw_client = client or async_client
        if session is not None:
            self._session = session
        elif raw_client is not None:
            self._session = AsyncClientSession(client=raw_client)
        else:
            self._session = AsyncClientSession(headers=headers, proxy=proxy, timeout=timeout, **kwargs)

    @property
    def session(self) -> AsyncClientSession:
        return self._session

    @property
    def client(self) -> httpx.AsyncClient:
        return self._session.client

    @property
    def http(self) -> httpx.AsyncClient:
        return self._session.client

    async def aclose(self) -> None:
        await self._session.aclose()

    async def __aenter__(self) -> AnimeVost:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.aclose()

    search = _AnimeVostTemplate.search.get_async_function()
    ongoing = _AnimeVostTemplate.ongoing.get_async_function()
    get_anime = _AnimeVostTemplate.get_anime.get_async_function()
    get_episodes = _AnimeVostTemplate.get_episodes.get_async_function()
    get_sources = _AnimeVostTemplate.get_sources.get_async_function()
    get_media = _AnimeVostTemplate.get_media.get_async_function()
    get_by_shikimori_id = _AnimeVostTemplate.get_by_shikimori_id.get_async_function()

    # Convenience async aliases
    a_search = search
    a_ongoing = ongoing
    a_get_anime = get_anime
    a_get_episodes = get_episodes
    a_get_sources = get_sources
    a_get_media = get_media
    a_get_by_shikimori_id = get_by_shikimori_id


__all__ = ["AnimeVost", "SyncAnimeVost"]
