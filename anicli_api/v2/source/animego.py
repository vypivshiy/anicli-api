from __future__ import annotations

from typing import Any, Optional, Union, cast

import httpx
from transfunctions import async_context, await_it, sync_context, transfunction

from anicli_api.source.parsers.animego_parser import (
    PageAnime,
    PageEpisode,
    PageOngoing,
    PageSearch,
    PageSource,
)
from anicli_api.v2.client import AsyncClient, Client, check_protection_blocks, is_geoblocked
from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    GeoblockedError,
    ParseError,
    SourceError,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    Media,
    OngoingResult,
    SearchResult,
    Source,
)
from anicli_api.v2.player import default_registry
from anicli_api.v2.typing import AnimeExtra, SourceContext


def _normalize_slug_and_id(target: Union[Anime, SearchResult, OngoingResult, str, int]) -> tuple[str, str]:
    """Normalize target entity, URL, slug, or ID into (slug, anime_id)."""
    if isinstance(target, (SearchResult, OngoingResult)):
        raw = target.url
    elif isinstance(target, Anime):
        raw = target.url or str(target.id)
    elif isinstance(target, int):
        raw = str(target)
    elif isinstance(target, str):
        raw = target
    else:
        raw = str(target)

    clean = raw.strip()
    if "/anime/" in clean:
        slug = clean.split("/anime/")[-1].strip("/")
    else:
        slug = clean.strip("/")

    if isinstance(target, (Anime, SearchResult, OngoingResult)) and getattr(target, "id", None):
        anime_id = str(target.id)
    elif slug.isdigit():
        anime_id = slug
    elif "-" in slug:
        anime_id = slug.rstrip("/").split("-")[-1]
    else:
        anime_id = slug

    return slug, anime_id


def _fetch_shikimori_sync(url: str, client: httpx.Client) -> Optional[dict[str, Any]]:
    headers = {"User-Agent": "anicli-api/2.0"}
    if hasattr(client, "_transport") and isinstance(client._transport, httpx.MockTransport):
        try:
            r = client.get(url, headers=headers)
            if r.status_code == 404:
                return None
            if r.is_success:
                return r.json()
        except Exception:
            return None
    try:
        with httpx.Client(headers=headers, timeout=10.0, follow_redirects=True) as direct_client:
            r = direct_client.get(url)
            if r.status_code == 404:
                return None
            if r.is_success:
                return r.json()
    except Exception:
        pass
    return None


async def _fetch_shikimori_async(url: str, client: httpx.AsyncClient) -> Optional[dict[str, Any]]:
    headers = {"User-Agent": "anicli-api/2.0"}
    if hasattr(client, "_transport") and isinstance(client._transport, httpx.MockTransport):
        try:
            r = await client.get(url, headers=headers)
            if r.status_code == 404:
                return None
            if r.is_success:
                return r.json()
        except Exception:
            return None
    try:
        async with httpx.AsyncClient(headers=headers, timeout=10.0, follow_redirects=True) as direct_client:
            r = await direct_client.get(url)
            if r.status_code == 404:
                return None
            if r.is_success:
                return r.json()
    except Exception:
        pass
    return None


class _AnimeGoTemplate:
    """Core extraction logic for AnimeGo shared across sync and async implementations."""

    http: Any

    @transfunction
    def search(self: Any, query: str) -> list[SearchResult]:
        try:
            with sync_context:
                page = PageSearch.fetch(self.http, query=query)
            with async_context:
                page = await_it(PageSearch.async_fetch(self.http, query=query))
        except httpx.HTTPStatusError as exc:
            check_protection_blocks(exc.response)
            if is_geoblocked(exc.response):
                raise GeoblockedError(
                    f"Content geoblocked: {exc}",
                    url=str(exc.request.url),
                    status_code=exc.response.status_code,
                ) from exc
            if exc.response.status_code == 404:
                return []
            raise SourceError(f"HTTP error searching AnimeGo: {exc}", source="animego") from exc
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error searching AnimeGo: {exc}", source="animego") from exc

        try:
            items = page.parse()
        except Exception as exc:
            raise ParseError(f"Failed to parse AnimeGo search results: {exc}") from exc

        results: list[SearchResult] = []
        for item in items:
            url_path = item["url_path"]
            url = f"https://animego.me{url_path}" if url_path.startswith("/") else url_path
            item_id = url_path.rstrip("/").split("-")[-1]
            results.append(
                SearchResult(
                    id=item_id,
                    title=item["title"],
                    url=url,
                    thumbnail=item.get("thumbnail"),
                    description=None,
                    extra={"url_path": url_path},
                    _client=self,
                )
            )
        return results

    @transfunction
    def ongoing(self: Any, page: int = 1) -> list[OngoingResult]:
        _kw = {"params": {"page": page}} if page > 1 else {}
        try:
            with sync_context:
                parser = PageOngoing.fetch(self.http, **_kw)
            with async_context:
                parser = await_it(PageOngoing.async_fetch(self.http, **_kw))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            raise SourceError(f"HTTP error fetching ongoings: {exc}", source="animego") from exc
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error fetching ongoings: {exc}", source="animego") from exc

        try:
            items = parser.parse()
        except Exception as exc:
            raise ParseError(f"Failed to parse AnimeGo ongoings: {exc}") from exc

        dedup_map: dict[tuple[str, str], OngoingResult] = {}
        for item in items:
            url_path = item["url_path"]
            url = f"https://animego.me{url_path}" if url_path.startswith("/") else url_path
            item_id = url_path.rstrip("/").split("-")[-1]
            ep_str = item.get("episode", "")
            dub_str = item.get("dub", "")
            key = (url_path, ep_str)
            if key in dedup_map:
                existing = dedup_map[key]
                prev_dub = existing.extra.get("dub", "")
                if dub_str and dub_str not in prev_dub:
                    existing.extra["dub"] = f"{prev_dub}, {dub_str}" if prev_dub else dub_str
            else:
                extra = {
                    "url_path": url_path,
                    "episode": ep_str,
                    "dub": dub_str,
                }
                res = OngoingResult(
                    id=item_id,
                    title=item["title"],
                    url=url,
                    thumbnail=item.get("thumbnail"),
                    description=None,
                    extra=extra,
                    _client=self,
                )
                dedup_map[key] = res
        return list(dedup_map.values())

    @transfunction
    def get_anime(self: Any, target: Union[SearchResult, OngoingResult, str]) -> Anime:
        slug, anime_id = _normalize_slug_and_id(target)

        try:
            with sync_context:
                page = PageAnime.fetch(self.http, slug=slug)
            with async_context:
                page = await_it(PageAnime.async_fetch(self.http, slug=slug))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise ContentNotFoundError(f"AnimeGo title not found for '{slug}'", url=str(exc.request.url)) from exc
            raise SourceError(f"HTTP error fetching anime: {exc}", source="animego") from exc
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error fetching anime from AnimeGo: {exc}", source="animego") from exc

        try:
            parsed = page.parse()
        except Exception as exc:
            raise ParseError(f"Failed to parse AnimeGo anime page '{slug}': {exc}") from exc

        raw_json = dict(parsed.get("raw_json", {})) if parsed.get("raw_json") else {}
        genres_val = raw_json.get("genre") or []
        if isinstance(genres_val, str):
            genres = [genres_val]
        elif isinstance(genres_val, (list, tuple)):
            genres = [str(g) for g in genres_val]
        else:
            genres = []

        extra: AnimeExtra = {
            "raw_response": raw_json,
            "genres": genres,
        }
        if raw_json.get("alternateName"):
            extra["alias"] = str(raw_json["alternateName"])
        if raw_json.get("datePublished"):
            extra["year"] = str(raw_json["datePublished"])
        if raw_json.get("aggregateRating") and isinstance(raw_json["aggregateRating"], dict):
            agg = raw_json["aggregateRating"]
            if agg.get("ratingValue") is not None:
                try:
                    extra["rating"] = float(agg["ratingValue"])
                except (ValueError, TypeError):
                    pass
            if agg.get("ratingCount") is not None:
                try:
                    extra["votes"] = int(agg["ratingCount"])
                except (ValueError, TypeError):
                    pass

        url = f"https://animego.me/anime/{slug}"
        return Anime(
            id=str(parsed.get("id") or anime_id),
            title=parsed.get("title", ""),
            url=url,
            thumbnail=parsed.get("thumbnail"),
            description=parsed.get("description", ""),
            genres=genres,
            extra=extra,
            _client=self,
        )

    @transfunction
    def get_episodes(self: Any, target: Union[Anime, SearchResult, OngoingResult, str, int]) -> list[Episode]:
        _, anime_id = _normalize_slug_and_id(target)
        anime_title = (
            getattr(target, "title", "Фильм")
            if isinstance(target, (Anime, SearchResult, OngoingResult))
            else "Фильм"
        )

        try:
            with sync_context:
                page = PageEpisode.fetch(self.http, anime_id=anime_id)
            with async_context:
                page = await_it(PageEpisode.async_fetch(self.http, anime_id=anime_id))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            raise SourceError(f"HTTP error fetching episodes: {exc}", source="animego") from exc
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error fetching episodes: {exc}", source="animego") from exc

        try:
            parsed = page.parse()
        except Exception as exc:
            raise ParseError(f"Failed to parse AnimeGo episodes for id '{anime_id}': {exc}") from exc

        episodes_data = parsed.get("episodes") or []
        if not episodes_data:
            videos = parsed.get("videos") or []
            if videos:
                return [
                    Episode(
                        id=str(anime_id),
                        title=f"{anime_title} (Фильм)",
                        ordinal=1,
                        anime_id=str(anime_id),
                        extra={"is_film": True, "videos": videos, "dubbers": parsed.get("dubbers", {})},
                        _client=self,
                    )
                ]
            return []

        episodes: list[Episode] = []
        dubbers = parsed.get("dubbers") or {}
        for ep in episodes_data:
            ep_id = str(ep["id"])
            num = ep.get("num", 1)
            title = ep.get("title") or f"Серия {num}"
            extra = {"dubbers": dubbers, **dict(ep)}
            episodes.append(
                Episode(
                    id=ep_id,
                    title=title,
                    ordinal=int(num),
                    anime_id=str(anime_id),
                    extra=extra,
                    _client=self,
                )
            )
        return episodes

    @transfunction
    def get_sources(self: Any, target: Union[Episode, str, int]) -> list[Source]:
        ep_id = str(target.id) if isinstance(target, Episode) else str(target)
        extra_data = getattr(target, "extra", {}) if isinstance(target, Episode) else {}

        sources: list[Source] = []
        context: SourceContext = {
            "referer": "https://animego.me/",
            "headers": {"referer": "https://animego.me/"},
        }

        if extra_data.get("is_film") and "videos" in extra_data:
            dubbers = extra_data.get("dubbers") or {}
            for vid in extra_data["videos"]:
                player_url = vid.get("player", "")
                if player_url:
                    dub_id = str(vid.get("data_provide_dubbing", ""))
                    title = dubbers.get(dub_id) or vid.get("data_translation_title") or "Дубляж"
                    sources.append(
                        Source(
                            id=f"{ep_id}_{title}",
                            title=title,
                            url=player_url,
                            episode_id=ep_id,
                            context=cast(SourceContext, dict(context)),
                            extra=dict(vid),
                            _client=self,
                        )
                    )
            if sources:
                return sources

        try:
            with sync_context:
                page = PageSource.fetch(self.http, episode_id=ep_id)
            with async_context:
                page = await_it(PageSource.async_fetch(self.http, episode_id=ep_id))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            raise SourceError(f"HTTP error fetching sources: {exc}", source="animego") from exc
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error fetching sources: {exc}", source="animego") from exc

        try:
            parsed = page.parse()
        except Exception as exc:
            raise ParseError(f"Failed to parse AnimeGo sources for episode '{ep_id}': {exc}") from exc

        videos = parsed.get("videos") or []
        dubbers = parsed.get("dubbers") or {}
        for item in videos:
            url = item.get("url") or ""
            dub_id = str(item.get("data_provide_dubbing", ""))
            title = (
                item.get("data_translation_title")
                or dubbers.get(dub_id)
                or item.get("title")
                or "Плеер"
            )
            if url:
                sources.append(
                    Source(
                        id=f"{ep_id}_{title}",
                        title=title,
                        url=url,
                        episode_id=ep_id,
                        context=cast(SourceContext, dict(context)),
                        extra=dict(item),
                        _client=self,
                    )
                )
        return sources

    @transfunction
    def get_media(
        self: Any,
        target: Union[Source, str],
        *,
        headers: Optional[dict[str, str]] = None,
        cookies: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
        **kwargs: Any,
    ) -> Media:
        url = target.url if isinstance(target, Source) else str(target)
        context = cast(SourceContext, dict(target.context)) if isinstance(target, Source) else cast(SourceContext, {})
        call_kwargs: dict[str, Any] = dict(kwargs)
        if headers is not None:
            call_kwargs["headers"] = headers
        if cookies is not None:
            call_kwargs["cookies"] = cookies
        if timeout is not None:
            call_kwargs["timeout"] = timeout

        with sync_context:
            return default_registry.extract(url, context=context, client=self.http, **call_kwargs)
        with async_context:
            return await_it(default_registry.a_extract(url, context=context, client=self.http, **call_kwargs))

    @transfunction
    def get_by_shikimori_id(self: Any, id: Union[int, str]) -> Anime:
        shiki_url = f"https://shikimori.one/api/animes/{id}"
        with sync_context:
            data = _fetch_shikimori_sync(shiki_url, self.http)
        with async_context:
            data = await_it(_fetch_shikimori_async(shiki_url, self.http))

        if not data:
            raise ContentNotFoundError(f"Anime with Shikimori ID {id} not found", url=shiki_url)

        query = data.get("russian") or data.get("name")
        if not query:
            raise ContentNotFoundError(f"No title found from Shikimori ID {id}", url=shiki_url)

        with sync_context:
            results = self.search(query)
        with async_context:
            results = await_it(self.search(query))

        if not results:
            alt_query = data.get("name")
            if alt_query and alt_query != query:
                with sync_context:
                    results = self.search(alt_query)
                with async_context:
                    results = await_it(self.search(alt_query))

        if not results:
            raise ContentNotFoundError(f"No AnimeGo match found for Shikimori ID {id} ('{query}')")

        with sync_context:
            anime = self.get_anime(results[0])
        with async_context:
            anime = await_it(self.get_anime(results[0]))

        shiki_id_val = int(id) if str(id).isdigit() else id
        anime.extra["shikimori_id"] = shiki_id_val
        return anime


class SyncAnimeGo:
    """Synchronous AnimeGo API extractor."""

    name: str = "animego"
    title: str = "AnimeGo"
    supports_shikimori: bool = True
    supports_ongoing: bool = True
    CAN_RESOLVE_SHIKIMORI: bool = True

    search = _AnimeGoTemplate.search.get_usual_function()
    ongoing = _AnimeGoTemplate.ongoing.get_usual_function()
    get_anime = _AnimeGoTemplate.get_anime.get_usual_function()
    get_episodes = _AnimeGoTemplate.get_episodes.get_usual_function()
    get_sources = _AnimeGoTemplate.get_sources.get_usual_function()
    get_media = _AnimeGoTemplate.get_media.get_usual_function()
    get_by_shikimori_id = _AnimeGoTemplate.get_by_shikimori_id.get_usual_function()

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        session: Any = None,
        **kwargs: Any,
    ) -> None:
        self._proxy = proxy
        if client is not None:
            self.http = client
        elif session is not None:
            self.http = getattr(session, "client", session)
        else:
            self.http = Client(proxy=proxy, headers=headers, **kwargs)

    @property
    def session(self) -> httpx.Client:
        return self.http

    @property
    def proxy(self) -> str | None:
        return self._proxy

    def close(self) -> None:
        if hasattr(self.http, "close") and not getattr(self.http, "is_closed", False):
            self.http.close()

    def __enter__(self) -> SyncAnimeGo:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


class AnimeGo:
    """Asynchronous AnimeGo API extractor."""

    name: str = "animego"
    title: str = "AnimeGo"
    supports_shikimori: bool = True
    supports_ongoing: bool = True
    CAN_RESOLVE_SHIKIMORI: bool = True

    search = _AnimeGoTemplate.search.get_async_function()
    ongoing = _AnimeGoTemplate.ongoing.get_async_function()
    get_anime = _AnimeGoTemplate.get_anime.get_async_function()
    get_episodes = _AnimeGoTemplate.get_episodes.get_async_function()
    get_sources = _AnimeGoTemplate.get_sources.get_async_function()
    get_media = _AnimeGoTemplate.get_media.get_async_function()
    get_by_shikimori_id = _AnimeGoTemplate.get_by_shikimori_id.get_async_function()

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        async_client: httpx.AsyncClient | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        session: Any = None,
        async_session: Any = None,
        **kwargs: Any,
    ) -> None:
        self._proxy = proxy
        c = client or async_client
        s = async_session or session
        if c is not None:
            self.http = c
        elif s is not None:
            self.http = getattr(s, "client", s)
        else:
            self.http = AsyncClient(proxy=proxy, headers=headers, **kwargs)

    @property
    def session(self) -> httpx.AsyncClient:
        return self.http

    @property
    def proxy(self) -> str | None:
        return self._proxy

    async def aclose(self) -> None:
        if hasattr(self.http, "aclose") and not getattr(self.http, "is_closed", False):
            await self.http.aclose()

    async def __aenter__(self) -> AnimeGo:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.aclose()


__all__ = ["AnimeGo", "SyncAnimeGo"]
