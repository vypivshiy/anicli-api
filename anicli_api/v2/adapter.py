from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Optional, Union, cast

from attrs import define, field
import httpx

from anicli_api.base import (
    BaseAnime,
    BaseEpisode,
    BaseExtractor,
    BaseOngoing,
    BaseSearch,
    BaseSource,
)
from anicli_api.player.base import Video as V1Video
from anicli_api.v2.models import (
    Anime as V2Anime,
    Episode as V2Episode,
    OngoingResult as V2OngoingResult,
    SearchResult as V2SearchResult,
    Source as V2Source,
)
from anicli_api.v2.player.registry import player_registry
from anicli_api.v2.runner import BackgroundRunner
from anicli_api.v2.source.base import BaseProvider, SupportsOngoing
from anicli_api.v2.source.registry import provider_registry

if TYPE_CHECKING:
    from httpx import AsyncClient, Client


@define(kw_only=True)
class LegacySearch(BaseSearch):
    data: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    extra: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    _v2_result: Optional[V2SearchResult] = field(default=None, repr=False, eq=False, hash=False, alias="_v2_result")
    _provider: Optional[BaseProvider] = field(default=None, repr=False, eq=False, hash=False, alias="_provider")
    _runner: Optional[BackgroundRunner] = field(default=None, repr=False, eq=False, hash=False, alias="_runner")

    @property
    def id(self) -> str:
        if self._v2_result is not None:
            return str(self._v2_result.id)
        return str(self.data.get("id", ""))

    @property
    def description(self) -> str:
        if self._v2_result is not None and self._v2_result.description:
            return self._v2_result.description
        return str(self.data.get("description", ""))

    def get_anime(self) -> LegacyAnime:
        if self._runner is not None and not self._runner.is_closed:
            return self._runner.run(self.a_get_anime())
        return asyncio.run(self.a_get_anime())

    async def a_get_anime(self) -> LegacyAnime:
        if self._provider is None:
            raise RuntimeError("No provider attached to LegacySearch")
        target: Any = (
            self._v2_result
            if self._v2_result is not None
            else (self.url if self.url and self.url != "_" else self.data or self.title)
        )
        v2_anime = await self._provider.get_anime(target)
        raw_data = v2_anime.extra.get("raw_response", v2_anime.extra) if v2_anime.extra else self.data
        return LegacyAnime(
            title=v2_anime.title,
            thumbnail=v2_anime.thumbnail or self.thumbnail or "",
            description=v2_anime.description or "",
            data=dict(raw_data),
            extra=dict(v2_anime.extra),
            _v2_anime=v2_anime,
            _provider=self._provider,
            _runner=self._runner,
            http=self.http,
            http_async=self.http_async,
        )


@define(kw_only=True)
class LegacyOngoing(BaseOngoing):
    data: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    extra: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    _v2_result: Optional[V2OngoingResult] = field(default=None, repr=False, eq=False, hash=False, alias="_v2_result")
    _provider: Optional[BaseProvider] = field(default=None, repr=False, eq=False, hash=False, alias="_provider")
    _runner: Optional[BackgroundRunner] = field(default=None, repr=False, eq=False, hash=False, alias="_runner")

    @property
    def id(self) -> str:
        if self._v2_result is not None:
            return str(self._v2_result.id)
        return str(self.data.get("id", ""))

    @property
    def episode(self) -> str:
        if self._v2_result is not None and "episode" in self._v2_result.extra:
            return str(self._v2_result.extra["episode"])
        return str(self.data.get("episode", ""))

    def get_anime(self) -> LegacyAnime:
        if self._runner is not None and not self._runner.is_closed:
            return self._runner.run(self.a_get_anime())
        return asyncio.run(self.a_get_anime())

    async def a_get_anime(self) -> LegacyAnime:
        if self._provider is None:
            raise RuntimeError("No provider attached to LegacyOngoing")
        target: Any = (
            self._v2_result
            if self._v2_result is not None
            else (self.url if self.url and self.url != "_" else self.data or self.title)
        )
        v2_anime = await self._provider.get_anime(target)
        raw_data = v2_anime.extra.get("raw_response", v2_anime.extra) if v2_anime.extra else self.data
        return LegacyAnime(
            title=v2_anime.title,
            thumbnail=v2_anime.thumbnail or self.thumbnail or "",
            description=v2_anime.description or "",
            data=dict(raw_data),
            extra=dict(v2_anime.extra),
            _v2_anime=v2_anime,
            _provider=self._provider,
            _runner=self._runner,
            http=self.http,
            http_async=self.http_async,
        )


@define(kw_only=True)
class LegacyAnime(BaseAnime):
    data: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    extra: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    _v2_anime: Optional[V2Anime] = field(default=None, repr=False, eq=False, hash=False, alias="_v2_anime")
    _provider: Optional[BaseProvider] = field(default=None, repr=False, eq=False, hash=False, alias="_provider")
    _runner: Optional[BackgroundRunner] = field(default=None, repr=False, eq=False, hash=False, alias="_runner")

    @property
    def id(self) -> str:
        if self._v2_anime is not None:
            return str(self._v2_anime.id)
        return str(self.data.get("id", ""))

    @property
    def url(self) -> str:
        if self._v2_anime is not None:
            return self._v2_anime.url
        return str(self.data.get("url", ""))

    @property
    def genres(self) -> list[str]:
        if self._v2_anime is not None:
            return self._v2_anime.genres
        return cast(list[str], self.data.get("genres", []))

    def get_episodes(self) -> list[LegacyEpisode]:
        if self._runner is not None and not self._runner.is_closed:
            return self._runner.run(self.a_get_episodes())
        return asyncio.run(self.a_get_episodes())

    async def a_get_episodes(self) -> list[LegacyEpisode]:
        if self._provider is None:
            raise RuntimeError("No provider attached to LegacyAnime")
        target: Any = self._v2_anime if self._v2_anime is not None else (self.id or self.title)
        v2_episodes = await self._provider.get_episodes(target)
        return [
            LegacyEpisode(
                title=ep.title,
                ordinal=ep.ordinal,
                data=dict(ep.extra.get("data", ep.extra)),
                extra=dict(ep.extra),
                _v2_episode=ep,
                _provider=self._provider,
                _runner=self._runner,
                http=self.http,
                http_async=self.http_async,
            )
            for ep in v2_episodes
        ]


@define(kw_only=True)
class LegacyEpisode(BaseEpisode):
    data: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    extra: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    _v2_episode: Optional[V2Episode] = field(default=None, repr=False, eq=False, hash=False, alias="_v2_episode")
    _provider: Optional[BaseProvider] = field(default=None, repr=False, eq=False, hash=False, alias="_provider")
    _runner: Optional[BackgroundRunner] = field(default=None, repr=False, eq=False, hash=False, alias="_runner")

    @property
    def id(self) -> str:
        if self._v2_episode is not None:
            return str(self._v2_episode.id)
        return str(self.data.get("id", self.ordinal))

    def get_sources(self) -> list[LegacySource]:
        if self._runner is not None and not self._runner.is_closed:
            return self._runner.run(self.a_get_sources())
        return asyncio.run(self.a_get_sources())

    async def a_get_sources(self) -> list[LegacySource]:
        if self._provider is None:
            raise RuntimeError("No provider attached to LegacyEpisode")
        target: Any = (
            self._v2_episode
            if self._v2_episode is not None
            else V2Episode(
                id=str(self.id),
                title=self.title,
                ordinal=self.ordinal,
                extra=self.extra or {"data": self.data},
            )
        )
        v2_sources = await self._provider.get_sources(target)
        return [
            LegacySource(
                title=src.title,
                url=src.url,
                data=dict(src.extra),
                extra=dict(src.extra),
                context=dict(src.context),
                _v2_source=src,
                _provider=self._provider,
                _runner=self._runner,
                http=self.http,
                http_async=self.http_async,
            )
            for src in v2_sources
        ]


@define(kw_only=True)
class LegacySource(BaseSource):
    data: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    extra: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    context: dict[str, Any] = field(factory=dict, repr=False, eq=False, hash=False)
    _v2_source: Optional[V2Source] = field(default=None, repr=False, eq=False, hash=False, alias="_v2_source")
    _provider: Optional[BaseProvider] = field(default=None, repr=False, eq=False, hash=False, alias="_provider")
    _runner: Optional[BackgroundRunner] = field(default=None, repr=False, eq=False, hash=False, alias="_runner")

    @property
    def id(self) -> str:
        if self._v2_source is not None:
            return str(self._v2_source.id)
        return str(self.data.get("id", ""))

    @property
    def hd(self) -> str:
        if self._v2_source is not None and "hd" in self._v2_source.extra:
            return str(self._v2_source.extra["hd"])
        return str(self.extra.get("hd", self.data.get("hd", "")))

    @property
    def std(self) -> str:
        if self._v2_source is not None and "std" in self._v2_source.extra:
            return str(self._v2_source.extra["std"])
        return str(self.extra.get("std", self.data.get("std", "")))

    def get_videos(
        self,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> list[V1Video]:
        if self._runner is not None and not self._runner.is_closed:
            return self._runner.run(
                self.a_get_videos(headers=headers, cookies=cookies, timeout=timeout, **kwargs)
            )
        return asyncio.run(
            self.a_get_videos(headers=headers, cookies=cookies, timeout=timeout, **kwargs)
        )

    async def a_get_videos(
        self,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> list[V1Video]:
        url = self.url
        context = dict(self.context)
        extra = dict(self.extra)
        if self._v2_source is not None:
            url = self._v2_source.url or url
            if self._v2_source.context:
                context = {**self._v2_source.context, **context}
            if self._v2_source.extra:
                extra = {**self._v2_source.extra, **extra}

        call_kwargs: dict[str, Any] = dict(kwargs)
        if headers is not None:
            call_kwargs["headers"] = headers
        if cookies is not None:
            call_kwargs["cookies"] = cookies
        if timeout is not None:
            call_kwargs["timeout"] = timeout

        # 1. Attempt extraction via player_registry
        if url and url != "_":
            try:
                v2_videos = await player_registry.extract(
                    url,
                    http=self.http_async,
                    context=context,
                    **call_kwargs,
                )
                if v2_videos:
                    v1_videos: list[V1Video] = []
                    for v in v2_videos:
                        h = dict(v2_videos.headers or {})
                        if v.headers:
                            h.update(v.headers)
                        v1_videos.append(
                            V1Video(
                                type=cast(Any, v.format or v.type),
                                quality=v.quality,
                                url=v.url,
                                headers=h,
                            )
                        )
                    if v1_videos:
                        return v1_videos
            except Exception:
                pass

        # 2. Direct fallback (e.g. std/hd streams in extra)
        std_url = extra.get("std") or self.std
        hd_url = extra.get("hd") or self.hd
        if std_url or hd_url:
            direct_videos: list[V1Video] = []
            if std_url:
                direct_videos.append(V1Video(type="mp4", quality=480, url=std_url, headers=headers or {}))
            if hd_url:
                req_kwargs: dict[str, Any] = {}
                if headers:
                    req_kwargs["headers"] = headers
                if cookies:
                    req_kwargs["cookies"] = cookies
                req_kwargs["timeout"] = timeout if timeout is not None else 5.0
                try:
                    head_resp = await self.http_async.head(hd_url, follow_redirects=True, **req_kwargs)
                    if head_resp.is_success:
                        direct_videos.append(V1Video(type="mp4", quality=720, url=hd_url, headers=headers or {}))
                except Exception:
                    pass
            if direct_videos:
                return direct_videos

        # 3. Direct video URL fallback
        if url and url.endswith((".mp4", ".m3u8", ".mpd", ".webm")):
            fmt = url.split("?")[0].split(".")[-1]
            return [V1Video(type=cast(Any, fmt), quality=720, url=url, headers=headers or {})]

        # 4. Fallback to v1 BaseSource extraction if any
        try:
            v1_extracted = await super().a_get_videos(headers=headers, cookies=cookies, timeout=timeout)
            if v1_extracted:
                return list(v1_extracted)
        except Exception:
            pass

        return []


class LegacyAdapter(BaseExtractor):
    """Adapts a v2 BaseProvider instance, class, or name to the v1 BaseExtractor interface."""

    def __init__(
        self,
        provider: Union[BaseProvider, type[BaseProvider], str],
        http_client: Optional[Client] = None,
        http_async_client: Optional[AsyncClient] = None,
        *,
        runner: Optional[BackgroundRunner] = None,
        **kwargs: Any,
    ) -> None:
        if isinstance(provider, str):
            provider_cls = provider_registry.get_provider(provider)
            super().__init__(http_client=http_client, http_async_client=http_async_client)
            self.provider: BaseProvider = provider_cls(http=self.http_async, **kwargs)
        elif isinstance(provider, type) and issubclass(provider, BaseProvider):
            super().__init__(http_client=http_client, http_async_client=http_async_client)
            self.provider = provider(http=self.http_async, **kwargs)
        elif isinstance(provider, BaseProvider):
            self.provider = provider
            if http_async_client is not None:
                super().__init__(http_client=http_client, http_async_client=http_async_client)
                self.provider.http = http_async_client
            elif hasattr(provider, "http") and isinstance(provider.http, httpx.AsyncClient):
                super().__init__(http_client=http_client, http_async_client=provider.http)
            else:
                super().__init__(http_client=http_client, http_async_client=None)
        else:
            raise TypeError(f"Expected BaseProvider instance, subclass, or provider name, got {type(provider)!r}")

        if runner is not None:
            self._runner = runner
            self._owns_runner = False
        else:
            self._runner = BackgroundRunner()
            self._owns_runner = True

    @classmethod
    def from_provider(
        cls,
        provider_cls_or_name: Union[type[BaseProvider], str, BaseProvider],
        http_client: Optional[Client] = None,
        http_async_client: Optional[AsyncClient] = None,
        *,
        runner: Optional[BackgroundRunner] = None,
        **kwargs: Any,
    ) -> LegacyAdapter:
        """Factory method to construct LegacyAdapter from a provider class, name, or instance."""
        return cls(
            provider_cls_or_name,
            http_client=http_client,
            http_async_client=http_async_client,
            runner=runner,
            **kwargs,
        )

    @property
    def BASE_URL(self) -> str:  # type: ignore[override]
        if hasattr(self, "provider"):
            return getattr(self.provider, "BASE_URL", "")
        return ""

    @property
    def http_async(self) -> AsyncClient:
        return self._http_async

    @http_async.setter
    def http_async(self, http_async_client: AsyncClient) -> None:
        self._http_async = http_async_client
        self._owns_http_async = False
        if hasattr(self, "provider") and hasattr(self.provider, "http"):
            self.provider.http = http_async_client

    @property
    def http(self) -> Client:
        return self._http

    @http.setter
    def http(self, http_client: Client) -> None:
        self._http = http_client
        self._owns_http = False

    def close(self) -> None:
        super().close()
        if self._owns_runner and not self._runner.is_closed:
            self._runner.close()

    async def aclose(self) -> None:
        if hasattr(self.provider, "aclose") and callable(self.provider.aclose):
            await self.provider.aclose()
        await super().aclose()
        if self._owns_runner and not self._runner.is_closed:
            self._runner.close()

    def search(self, query: str) -> list[LegacySearch]:
        return self._runner.run(self.a_search(query))

    async def a_search(self, query: str) -> list[LegacySearch]:
        try:
            results = await self.provider.search(query)
        except Exception:
            return []
        return [
            LegacySearch(
                title=res.title,
                thumbnail=res.thumbnail or "",
                url=res.url,
                extra=dict(res.extra),
                data=dict(res.extra),
                _v2_result=res,
                _provider=self.provider,
                _runner=self._runner,
                http=self.http,
                http_async=self.http_async,
            )
            for res in results
        ]

    def ongoing(self) -> list[LegacyOngoing]:
        return self._runner.run(self.a_ongoing())

    async def a_ongoing(self) -> list[LegacyOngoing]:
        if not isinstance(self.provider, SupportsOngoing) and not hasattr(self.provider, "ongoing"):
            return []
        try:
            results = await self.provider.ongoing()  # type: ignore[misc]
        except Exception:
            return []
        return [
            LegacyOngoing(
                title=res.title,
                thumbnail=res.thumbnail or "",
                url=res.url,
                extra=dict(res.extra),
                data=dict(res.extra),
                _v2_result=res,
                _provider=self.provider,
                _runner=self._runner,
                http=self.http,
                http_async=self.http_async,
            )
            for res in results
        ]


__all__ = [
    "LegacyAdapter",
    "LegacySearch",
    "LegacyOngoing",
    "LegacyAnime",
    "LegacyEpisode",
    "LegacySource",
]
