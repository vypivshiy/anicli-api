from __future__ import annotations

import json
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
from anicli_api.v2.client import AsyncClientSession, ClientSession, raise_for_status
from anicli_api.v2.exceptions import (
    ContentNotFoundError,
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


class _AnimeGoTemplate:
    """Core extraction logic for AnimeGo shared across sync and async implementations."""

    _session: Any
    _proxy: Optional[str]

    @transfunction
    def search(self: Any, query: str) -> list[SearchResult]:
        try:
            with sync_context:
                parser = PageSearch.fetch(self._session.client, query=query)
            with async_context:
                parser = await_it(PageSearch.async_fetch(self._session.client, query=query))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            raise_for_status(exc.response)
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error searching AnimeGo: {exc}", source="animego") from exc

        items = parser.parse()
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
        kwargs = {}
        if page > 1:
            kwargs["params"] = {"page": page}
        try:
            with sync_context:
                parser = PageOngoing.fetch(self._session.client, **kwargs)
            with async_context:
                parser = await_it(PageOngoing.async_fetch(self._session.client, **kwargs))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return []
            raise_for_status(exc.response)
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error fetching ongoing from AnimeGo: {exc}", source="animego") from exc

        items = parser.parse()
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
                page = PageAnime.fetch(self._session.client, slug=slug)
            with async_context:
                page = await_it(PageAnime.async_fetch(self._session.client, slug=slug))
        except httpx.HTTPStatusError as exc:
            raise_for_status(exc.response)
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error fetching anime from AnimeGo: {exc}", source="animego") from exc

        title = ""
        description = ""
        thumbnail = None
        raw_json: dict[str, Any] = {}
        genres: list[str] = []

        try:
            parsed = page.parse()
            title = parsed.get("title", "")
            description = parsed.get("description", "")
            thumbnail = parsed.get("thumbnail")
            anime_id = parsed.get("id") or anime_id
            raw_json = dict(parsed.get("raw_json", {}))
        except Exception:
            # Handle upstream schema variance (missing keywords, datePublished, etc.)
            try:
                title = page._parse_title(page._doc)
            except Exception:
                title = getattr(target, "title", slug)
            try:
                description = page._parse_description(page._doc)
            except Exception:
                description = ""
            try:
                thumbnail = page._parse_thumbnail(page._doc)
            except Exception:
                thumbnail = getattr(target, "thumbnail", None)
            try:
                anime_id = page._parse_id(page._doc)
            except Exception:
                anime_id = slug.split("-")[-1]
            try:
                scripts = page._doc.cssselect("script[type='application/ld+json']")
                if scripts:
                    content = getattr(scripts[0], "text_content", lambda: getattr(scripts[0], "text", ""))()
                    raw_json = json.loads(content)
            except Exception:
                raw_json = {}

        if "genre" in raw_json:
            g = raw_json["genre"]
            genres = [g] if isinstance(g, str) else list(g)

        extra: AnimeExtra = {
            "raw_response": raw_json,
            "genres": genres,
        }
        if "alternateName" in raw_json:
            extra["alias"] = str(raw_json["alternateName"])
        if "datePublished" in raw_json:
            extra["year"] = raw_json["datePublished"]
        if "aggregateRating" in raw_json and isinstance(raw_json["aggregateRating"], dict):
            agg = raw_json["aggregateRating"]
            if "ratingValue" in agg and agg["ratingValue"] is not None:
                try:
                    extra["rating"] = float(agg["ratingValue"])
                except (ValueError, TypeError):
                    pass
            if "ratingCount" in agg and agg["ratingCount"] is not None:
                try:
                    extra["votes"] = int(agg["ratingCount"])
                except (ValueError, TypeError):
                    pass

        url = f"https://animego.me/anime/{slug}"
        return Anime(
            id=str(anime_id),
            title=title,
            url=url,
            thumbnail=thumbnail,
            description=description,
            genres=genres,
            extra=extra,
            _client=self,
        )

    @transfunction
    def get_episodes(self: Any, target: Union[Anime, SearchResult, OngoingResult, str, int]) -> list[Episode]:
        _, anime_id = _normalize_slug_and_id(target)
        anime_title = getattr(target, "title", "Фильм") if isinstance(target, (Anime, SearchResult, OngoingResult)) else "Фильм"

        try:
            with sync_context:
                page = PageEpisode.fetch(self._session.client, anime_id=anime_id)
            with async_context:
                page = await_it(PageEpisode.async_fetch(self._session.client, anime_id=anime_id))
        except httpx.HTTPStatusError as exc:
            raise_for_status(exc.response)
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error fetching episodes from AnimeGo: {exc}", source="animego") from exc

        result = page.parse()
        dubbers = result.get("dubbers", {})
        episodes_list = result.get("episodes", [])
        videos_list = result.get("videos", [])

        if episodes_list:
            return [
                Episode(
                    id=str(data["id"]),
                    title=data["title"] or f"Серия {data['num']}",
                    ordinal=int(data["num"]),
                    anime_id=anime_id,
                    extra={
                        "dubbers": dubbers,
                        "type": data.get("type", ""),
                        "released": data.get("released", ""),
                        "videos": [],
                    },
                    _client=self,
                )
                for data in episodes_list
            ]

        if videos_list:
            # Film/Movie release with direct video embeds
            return [
                Episode(
                    id=anime_id,
                    title=anime_title,
                    ordinal=1,
                    anime_id=anime_id,
                    extra={
                        "dubbers": dubbers,
                        "videos": videos_list,
                        "is_film": True,
                    },
                    _client=self,
                )
            ]

        return []

    @transfunction
    def get_sources(self: Any, target: Union[Episode, str, int]) -> list[Source]:
        cookies: dict[str, str] = {}
        if hasattr(self._session, "client") and hasattr(self._session.client, "cookies"):
            cookies = dict(self._session.client.cookies)
        referer = "https://animego.me/"
        context: SourceContext = {
            "referer": referer,
            "cookies": cookies,
            "headers": {"referer": referer},
        }

        def _sort_key(s: Source) -> int:
            try:
                default_registry.resolve(s.url)
                return 0
            except Exception:
                return 1

        # Check film case where videos are already attached to Episode
        if isinstance(target, Episode) and target.extra.get("videos"):
            dubbers = target.extra.get("dubbers", {})
            film_sources: list[Source] = []
            for idx, v in enumerate(target.extra["videos"]):
                dub_id = v.get("data_provide_dubbing", "")
                title = dubbers.get(dub_id) or v.get("data_provider", "???")
                url = v.get("player", "")
                film_sources.append(
                    Source(
                        id=f"{target.id}_{idx}",
                        title=title,
                        url=url,
                        episode_id=target.id,
                        context=cast(SourceContext, dict(context)),
                        extra={
                            "data_provider": v.get("data_provider"),
                            "data_provide_dubbing": dub_id,
                        },
                        _client=self,
                    )
                )
            film_sources.sort(key=_sort_key)
            return film_sources

        episode_id = target.id if isinstance(target, Episode) else str(target)
        try:
            with sync_context:
                page = PageSource.fetch(self._session.client, episode_id=episode_id)
            with async_context:
                page = await_it(PageSource.async_fetch(self._session.client, episode_id=episode_id))
        except httpx.HTTPStatusError as exc:
            raise_for_status(exc.response)
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Network error fetching sources from AnimeGo: {exc}", source="animego") from exc

        result = page.parse()
        dubbers = result.get("dubbers", {})
        sources: list[Source] = []
        for idx, v in enumerate(result.get("videos", [])):
            dub_id = v.get("data_provide_dubbing", "")
            title = dubbers.get(dub_id) or v.get("title") or v.get("data_translation_title") or "???"
            url = v.get("url", "")
            sources.append(
                Source(
                    id=f"{episode_id}_{idx}",
                    title=title,
                    url=url,
                    episode_id=episode_id,
                    context=cast(SourceContext, dict(context)),
                    extra={
                        "data_provider": v.get("data_provider"),
                        "data_provide_dubbing": dub_id,
                        "data_translation_title": v.get("data_translation_title"),
                    },
                    _client=self,
                )
            )
        sources.sort(key=_sort_key)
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
        if isinstance(target, Source):
            url = target.url
            context = dict(target.context)
        else:
            url = target
            base_cookies: dict[str, str] = {}
            if hasattr(self._session, "client") and hasattr(self._session.client, "cookies"):
                base_cookies = dict(self._session.client.cookies)
            referer = "https://animego.me/"
            context = {
                "referer": referer,
                "cookies": base_cookies,
                "headers": {"referer": referer},
            }

        call_kwargs: dict[str, Any] = dict(kwargs)
        if headers is not None:
            call_kwargs["headers"] = headers
        if cookies is not None:
            call_kwargs["cookies"] = cookies
        if timeout is not None:
            call_kwargs["timeout"] = timeout

        with sync_context:
            media = default_registry.extract(
                url,
                context=cast(SourceContext, context),
                session=self._session,
                proxy=self._proxy,
                **call_kwargs,
            )
        with async_context:
            media = await_it(
                default_registry.async_extract(
                    url,
                    context=cast(SourceContext, context),
                    async_session=self._session,
                    proxy=self._proxy,
                    **call_kwargs,
                )
            )
        return media

    @transfunction
    def get_by_shikimori_id(self: Any, id: Union[int, str]) -> Anime:
        headers = {"User-Agent": "anicli-api/2.0"}
        resp: Any = None
        for api_url in (f"https://shikimori.io/api/animes/{id}", f"https://shikimori.one/api/animes/{id}"):
            try:
                with sync_context:
                    candidate = self._session.get(api_url, headers=headers)
                with async_context:
                    candidate = await_it(self._session.get(api_url, headers=headers))
                if candidate.status_code == 404:
                    raise ContentNotFoundError(
                        f"Anime with Shikimori ID {id} not found on Shikimori",
                        url=api_url,
                        status_code=404,
                    )
                if candidate.is_success:
                    resp = candidate
                    break
            except ContentNotFoundError:
                raise
            except Exception:
                continue

        if resp is None or not resp.is_success:
            raise SourceError(
                f"Failed to query Shikimori API for ID {id}",
                url=f"https://shikimori.one/api/animes/{id}",
                source="shikimori",
            )

        data = resp.json()
        russian = data.get("russian")
        name = data.get("name")
        if not russian and not name:
            raise ContentNotFoundError(f"No title found on Shikimori for ID {id}")

        with sync_context:
            results = self.search(russian) if russian else []
            if not results and name:
                results = self.search(name)
        with async_context:
            results = await_it(self.search(russian)) if russian else []
            if not results and name:
                results = await_it(self.search(name))

        if not results:
            raise ContentNotFoundError(
                f"Anime with Shikimori ID {id} ({russian or name}) not found on AnimeGo"
            )

        with sync_context:
            anime = self.get_anime(results[0])
        with async_context:
            anime = await_it(self.get_anime(results[0]))

        anime.extra["shikimori_id"] = int(id) if str(id).isdigit() else id
        return anime


class SyncAnimeGo:
    """Synchronous AnimeGo extractor."""

    CAN_RESOLVE_SHIKIMORI: bool = True
    supports_shikimori: bool = True
    supports_ongoing: bool = True
    name: str = "animego"
    title: str = "AnimeGo"

    search = _AnimeGoTemplate.search.get_usual_function()
    ongoing = _AnimeGoTemplate.ongoing.get_usual_function()
    get_anime = _AnimeGoTemplate.get_anime.get_usual_function()
    get_episodes = _AnimeGoTemplate.get_episodes.get_usual_function()
    get_sources = _AnimeGoTemplate.get_sources.get_usual_function()
    get_media = _AnimeGoTemplate.get_media.get_usual_function()
    get_by_shikimori_id = _AnimeGoTemplate.get_by_shikimori_id.get_usual_function()

    def __init__(
        self,
        client: Union[ClientSession, httpx.Client, None] = None,
        *,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        **kwargs: Any,
    ) -> None:
        self.proxy = proxy
        self._proxy = proxy
        if isinstance(client, ClientSession):
            self._session = client
        elif isinstance(client, httpx.Client):
            self._session = ClientSession(client=client)
        else:
            self._session = ClientSession(
                headers=headers,
                proxy=proxy,
                timeout=timeout,
                **kwargs,
            )

    @property
    def session(self) -> ClientSession:
        """Return active client session."""
        return self._session

    @property
    def http(self) -> httpx.Client:
        """Return underlying httpx client."""
        return self._session.client

    def close(self) -> None:
        """Close client session."""
        self._session.close()

    def __enter__(self) -> SyncAnimeGo:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


class AnimeGo:
    """Asynchronous AnimeGo extractor."""

    CAN_RESOLVE_SHIKIMORI: bool = True
    supports_shikimori: bool = True
    supports_ongoing: bool = True
    name: str = "animego"
    title: str = "AnimeGo"

    search = _AnimeGoTemplate.search.get_async_function()
    ongoing = _AnimeGoTemplate.ongoing.get_async_function()
    get_anime = _AnimeGoTemplate.get_anime.get_async_function()
    get_episodes = _AnimeGoTemplate.get_episodes.get_async_function()
    get_sources = _AnimeGoTemplate.get_sources.get_async_function()
    get_media = _AnimeGoTemplate.get_media.get_async_function()
    get_by_shikimori_id = _AnimeGoTemplate.get_by_shikimori_id.get_async_function()

    def __init__(
        self,
        client: Union[AsyncClientSession, httpx.AsyncClient, None] = None,
        *,
        async_client: Union[AsyncClientSession, httpx.AsyncClient, None] = None,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        **kwargs: Any,
    ) -> None:
        self.proxy = proxy
        self._proxy = proxy
        active_client = async_client if async_client is not None else client
        if isinstance(active_client, AsyncClientSession):
            self._session = active_client
        elif isinstance(active_client, httpx.AsyncClient):
            self._session = AsyncClientSession(client=active_client)
        else:
            self._session = AsyncClientSession(
                headers=headers,
                proxy=proxy,
                timeout=timeout,
                **kwargs,
            )

    @property
    def session(self) -> AsyncClientSession:
        """Return active async client session."""
        return self._session

    @property
    def http(self) -> httpx.AsyncClient:
        """Return underlying httpx async client."""
        return self._session.client

    async def aclose(self) -> None:
        """Close async client session."""
        await self._session.aclose()

    async def __aenter__(self) -> AnimeGo:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.aclose()


__all__ = [
    "AnimeGo",
    "SyncAnimeGo",
]
