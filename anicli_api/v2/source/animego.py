from __future__ import annotations

import dataclasses
import re
from typing import Any, Optional, Union

import httpx

from anicli_api.source.parsers.animego_parser import (
    PageAnime,
    PageEpisode,
    PageOngoing,
    PageSearch,
    PageSource,
)
from anicli_api.v2.client import check_protection_blocks, is_geoblocked
from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    GeoblockedError,
    ParseError,
    ProtectionBlockError,
    ProviderError,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    OngoingResult,
    SearchResult,
    Source,
)
from anicli_api.v2.runner import BackgroundRunner, get_shared_runner
from anicli_api.v2.source.base import (
    BaseProvider,
    SupportsOngoing,
    SupportsShikimori,
)
from anicli_api.v2.source.registry import provider_registry


def _normalize_slug_and_id(
    target: Union[Anime, SearchResult, OngoingResult, Episode, str, int]
) -> tuple[str, str]:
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
        raw = str(getattr(target, "url", getattr(target, "id", target)))

    clean = raw.strip()
    if "/anime/" in clean:
        slug = clean.split("/anime/")[-1].strip("/")
    else:
        slug = clean.strip("/")

    if isinstance(target, (Anime, SearchResult, OngoingResult)) and getattr(target, "id", None):
        anime_id = str(target.id)
    elif hasattr(target, "anime_id") and getattr(target, "anime_id"):
        anime_id = str(getattr(target, "anime_id"))
    elif slug.isdigit():
        anime_id = slug
    elif "-" in slug:
        anime_id = slug.rstrip("/").split("-")[-1]
    else:
        anime_id = slug

    return slug, anime_id


def _handle_http_error(exc: httpx.HTTPStatusError, context_msg: str) -> None:
    check_protection_blocks(exc.response)
    if is_geoblocked(exc.response):
        raise GeoblockedError(
            f"Content geoblocked: {exc}",
            url=str(exc.request.url),
            status_code=exc.response.status_code,
        ) from exc
    if exc.response.status_code in (403, 503):
        server = exc.response.headers.get("server", "").lower()
        body = exc.response.text.lower() if hasattr(exc.response, "text") else ""
        if "cloudflare" in server or "cloudflare" in body or "ddos" in server or "ddos" in body:
            raise ProtectionBlockError(
                f"Request blocked by protection for {exc.request.url}",
                url=str(exc.request.url),
                status_code=exc.response.status_code,
                service=exc.response.headers.get("server") or "protection",
            ) from exc
    raise ProviderError(
        f"{context_msg}: {exc}",
        url=str(exc.request.url),
        status_code=exc.response.status_code,
        provider="animego",
    ) from exc


@provider_registry.register("animego")
class AnimeGo(BaseProvider, SupportsOngoing, SupportsShikimori):
    """Asynchronous provider for AnimeGo catalog and Kodik player embeds."""

    name: str = "animego"
    title: str = "AnimeGo"
    BASE_URL: str = "https://animego.me"
    supports_shikimori: bool = True
    supports_ongoing: bool = True
    CAN_RESOLVE_SHIKIMORI: bool = True

    def __init__(
        self,
        http: httpx.AsyncClient | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        async_client: httpx.AsyncClient | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | httpx.Timeout | None = None,
        session: Any = None,
        async_session: Any = None,
        **kwargs: Any,
    ) -> None:
        self._proxy = proxy
        c = http or client or async_client
        s = async_session or session
        if c is not None:
            self._owns_http = False
            async_client_obj = c
        elif s is not None:
            self._owns_http = False
            async_client_obj = getattr(s, "client", s)
        else:
            self._owns_http = True
            client_kwargs: dict[str, Any] = dict(kwargs)
            if proxy is not None:
                client_kwargs["proxy"] = proxy
            if headers is not None:
                client_kwargs["headers"] = headers
            if timeout is not None:
                client_kwargs["timeout"] = timeout
            async_client_obj = httpx.AsyncClient(**client_kwargs)

        super().__init__(http=async_client_obj)

    @property
    def session(self) -> httpx.AsyncClient:
        return self.http

    @property
    def client(self) -> httpx.AsyncClient:
        return self.http

    @property
    def proxy(self) -> str | None:
        return self._proxy

    async def aclose(self) -> None:
        if self._owns_http and not self.http.is_closed:
            await self.http.aclose()

    async def __aenter__(self) -> AnimeGo:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.aclose()

    async def search(self, query: str, page: int = 1) -> list[SearchResult]:
        kw: dict[str, Any] = {}
        if page > 1:
            kw["params"] = {"page": page}

        try:
            page_search = await PageSearch.async_fetch(self.http, query=query, **kw)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            _handle_http_error(exc, "HTTP error searching AnimeGo")
            return []
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise ProviderError(f"Network error searching AnimeGo: {exc}", provider="animego") from exc

        try:
            items = page_search.parse()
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
                    extra={"url_path": url_path, **item},
                )
            )
        return results

    async def ongoing(self, page: int = 1) -> list[OngoingResult]:
        kw: dict[str, Any] = {}
        if page > 1:
            kw["params"] = {"page": page}

        try:
            page_ongoing = await PageOngoing.async_fetch(self.http, **kw)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            _handle_http_error(exc, "HTTP error fetching ongoings")
            return []
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise ProviderError(f"Network error fetching ongoings: {exc}", provider="animego") from exc

        try:
            items = page_ongoing.parse()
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
                prev_dub = str(existing.extra.get("dub", ""))
                if dub_str and dub_str not in prev_dub:
                    new_extra = dict(existing.extra)
                    new_extra["dub"] = f"{prev_dub}, {dub_str}" if prev_dub else dub_str
                    dedup_map[key] = dataclasses.replace(existing, extra=new_extra)
            else:
                extra = {
                    "url_path": url_path,
                    "episode": ep_str,
                    "dub": dub_str,
                    **item,
                }
                res = OngoingResult(
                    id=item_id,
                    title=item["title"],
                    url=url,
                    thumbnail=item.get("thumbnail"),
                    description=None,
                    extra=extra,
                )
                dedup_map[key] = res
        return list(dedup_map.values())

    async def get_anime(
        self,
        target: Union[SearchResult, OngoingResult, Anime, str, int],
    ) -> Anime:
        if isinstance(target, Anime):
            return target

        if isinstance(target, str):
            clean = target.strip()
            if not clean.startswith("http") and "/" not in clean and not clean.isdigit() and not re.search(r"-\d+$", clean):
                search_res = await self.search(clean)
                if not search_res:
                    raise ContentNotFoundError(f"Anime not found for query: {target!r}")
                return await self.get_anime(search_res[0])

        slug, anime_id = _normalize_slug_and_id(target)

        try:
            page = await PageAnime.async_fetch(self.http, slug=slug)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise ContentNotFoundError(
                    f"AnimeGo title not found for '{slug}'",
                    url=str(exc.request.url),
                    status_code=404,
                ) from exc
            _handle_http_error(exc, "HTTP error fetching anime")
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise ProviderError(f"Network error fetching anime from AnimeGo: {exc}", provider="animego") from exc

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

        extra: dict[str, Any] = {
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
        final_id = str(parsed.get("id") or anime_id)
        return Anime(
            id=final_id,
            title=parsed.get("title", ""),
            url=url,
            thumbnail=parsed.get("thumbnail"),
            description=parsed.get("description", ""),
            genres=genres,
            extra=extra,
        )

    async def get_episodes(
        self,
        target: Union[Anime, SearchResult, OngoingResult, str, int],
    ) -> list[Episode]:
        _, anime_id = _normalize_slug_and_id(target)
        anime_title = (
            getattr(target, "title", "Фильм")
            if isinstance(target, (Anime, SearchResult, OngoingResult))
            else "Фильм"
        )
        headers = {"X-Requested-With": "XMLHttpRequest"}
        try:
            page = await PageEpisode.async_fetch(self.http, anime_id=str(anime_id), headers=headers)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            _handle_http_error(exc, "HTTP error fetching episodes")
            return []
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise ProviderError(f"Network error fetching episodes: {exc}", provider="animego") from exc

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
                )
            )
        return episodes

    async def get_sources(
        self,
        target: Union[Episode, str, int],
    ) -> list[Source]:
        ep_id = str(target.id) if isinstance(target, Episode) else str(target).strip()
        extra_data = getattr(target, "extra", {}) if isinstance(target, Episode) else {}

        context: dict[str, Any] = {
            "referer": "https://animego.me/",
            "headers": {"referer": "https://animego.me/"},
        }

        # Direct player URL support
        if isinstance(target, str) and (target.startswith("http://") or target.startswith("https://") or target.startswith("//")):
            player_url = target if not target.startswith("//") else f"https:{target}"
            return [
                Source(
                    id=f"direct_{abs(hash(player_url))}",
                    title="Direct",
                    url=player_url,
                    episode_id=None,
                    context=dict(context),
                    extra={},
                )
            ]

        # Single-episode film titles with direct player embeds
        if extra_data.get("is_film") and "videos" in extra_data:
            dubbers = extra_data.get("dubbers") or {}
            sources: list[Source] = []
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
                            context=dict(context),
                            extra=dict(vid),
                        )
                    )
            if sources:
                return sources

        headers = {"X-Requested-With": "XMLHttpRequest"}
        try:
            page = await PageSource.async_fetch(self.http, episode_id=ep_id, headers=headers)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            _handle_http_error(exc, "HTTP error fetching sources")
            return []
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise ProviderError(f"Network error fetching sources: {exc}", provider="animego") from exc

        try:
            parsed = page.parse()
        except Exception as exc:
            raise ParseError(f"Failed to parse AnimeGo sources for episode '{ep_id}': {exc}") from exc

        videos = parsed.get("videos") or []
        dubbers = parsed.get("dubbers") or {}
        sources = []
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
                        context=dict(context),
                        extra=dict(item),
                    )
                )
        return sources

    async def get_by_shikimori_id(self, id: Union[int, str]) -> Anime:
        shiki_url = f"https://shikimori.one/api/animes/{id}"
        headers = {"User-Agent": "anicli-api/2.0"}

        data: Optional[dict[str, Any]] = None
        # Try self.http first (supports injected MockTransport and configured proxies)
        try:
            r = await self.http.get(shiki_url, headers=headers)
            if r.status_code == 404:
                raise ContentNotFoundError(
                    f"Anime with Shikimori ID {id} not found",
                    url=shiki_url,
                    status_code=404,
                )
            if r.is_success:
                data = r.json()
        except ContentNotFoundError:
            raise
        except Exception:
            data = None

        # Fallback to direct client if not MockTransport and previous call failed
        is_mock = hasattr(self.http, "_transport") and isinstance(self.http._transport, httpx.MockTransport)
        if data is None and not is_mock:
            try:
                async with httpx.AsyncClient(headers=headers, timeout=10.0, follow_redirects=True) as direct_client:
                    r = await direct_client.get(shiki_url)
                    if r.status_code == 404:
                        raise ContentNotFoundError(
                            f"Anime with Shikimori ID {id} not found",
                            url=shiki_url,
                            status_code=404,
                        )
                    if r.is_success:
                        data = r.json()
            except ContentNotFoundError:
                raise
            except Exception:
                data = None

        if not data:
            raise ContentNotFoundError(f"Anime with Shikimori ID {id} not found", url=shiki_url)

        query = data.get("russian") or data.get("name")
        if not query:
            raise ContentNotFoundError(f"No title found from Shikimori ID {id}", url=shiki_url)

        results = await self.search(query)
        if not results:
            alt_query = data.get("name")
            if alt_query and alt_query != query:
                results = await self.search(alt_query)

        if not results:
            raise ContentNotFoundError(f"No AnimeGo match found for Shikimori ID {id} ('{query}')")

        anime = await self.get_anime(results[0])
        shiki_id_val = int(id) if str(id).isdigit() else id
        anime.extra["shikimori_id"] = shiki_id_val
        return anime


class SyncAnimeGo:
    """Synchronous adapter for AnimeGo provider (for backward compatibility)."""

    name: str = "animego"
    title: str = "AnimeGo"
    BASE_URL: str = "https://animego.me"
    supports_shikimori: bool = True
    supports_ongoing: bool = True
    CAN_RESOLVE_SHIKIMORI: bool = True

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
        self._provider = AnimeGo(http=self._async_client, proxy=proxy)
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

    def __enter__(self) -> SyncAnimeGo:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def search(self, query: str, page: int = 1) -> list[SearchResult]:
        return self._runner.run(self._provider.search(query, page=page))

    def ongoing(self, page: int = 1) -> list[OngoingResult]:
        return self._runner.run(self._provider.ongoing(page=page))

    def get_anime(self, target: Any) -> Anime:
        return self._runner.run(self._provider.get_anime(target))

    def get_episodes(self, target: Any) -> list[Episode]:
        return self._runner.run(self._provider.get_episodes(target))

    def get_sources(self, target: Any) -> list[Source]:
        return self._runner.run(self._provider.get_sources(target))

    def get_by_shikimori_id(self, id: Union[int, str]) -> Anime:
        return self._runner.run(self._provider.get_by_shikimori_id(id))


__all__ = ["AnimeGo", "SyncAnimeGo"]
