from __future__ import annotations

import asyncio
from typing import Any, Optional, Union, cast

import httpx
from httpx import Response

from anicli_api._http import (
    ANUBIS_CHALLENGE_MARKERS,
    DDOS_SERVICES,
    BaseHTTPAsync,
    BaseHTTPSync,
    DDOSServerDetectError,
)
from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    GeoblockedError,
    ProtectionBlockError,
    SourceError,
    UnsupportedFeatureError,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    OngoingResult,
    SearchResult,
    Source,
    Videos,
)
from typing import TYPE_CHECKING

from anicli_api.v2.player import player_registry
from anicli_api.v2.runner import BackgroundRunner

if TYPE_CHECKING:
    from anicli_api.v2.source.base import BaseProvider

GEOBLOCK_MARKERS = (
    "доступ ограничен",
    "недоступно в вашем регионе",
    "видео заблокировано в вашей стране",
    "blocked in your country",
    "not available in your region",
)

_UNSET = object()


def check_protection_blocks(response: Response) -> None:
    """Detect unbypassed anti-bot or DDoS challenges in HTTP responses."""
    content_type = response.headers.get("content-type", "").lower()
    if "html" in content_type:
        text = response.text
        if all(marker in text for marker in ANUBIS_CHALLENGE_MARKERS):
            raise ProtectionBlockError(
                f"Anubis anti-bot challenge was not bypassed for {response.url}",
                url=str(response.url),
                status_code=response.status_code,
                service="anubis",
            )

    if response.status_code == 403:
        server = response.headers.get("server", "").lower()
        for ddos_srv in DDOS_SERVICES:
            if ddos_srv in server:
                raise ProtectionBlockError(
                    f"DDoS protection challenge (403) from {response.headers.get('server')} for {response.url}",
                    url=str(response.url),
                    status_code=403,
                    service=response.headers.get("server"),
                )


def is_geoblocked(response: Response) -> bool:
    """Check if the response indicates regional restriction or geoblocking."""
    if response.status_code == 451:
        return True
    if response.status_code in (403, 404):
        body = response.text.lower()
        if any(marker in body for marker in GEOBLOCK_MARKERS):
            return True
    return False


def raise_for_status(response: Response) -> None:
    """Translate HTTP response errors and blocks into typed anicli-api v2 exceptions."""
    check_protection_blocks(response)

    if is_geoblocked(response):
        raise GeoblockedError(
            f"Content geoblocked for {response.url} (HTTP {response.status_code})",
            url=str(response.url),
            status_code=response.status_code,
        )

    if response.status_code == 404:
        raise ContentNotFoundError(
            f"Content not found (HTTP 404) for {response.url}",
            url=str(response.url),
            status_code=404,
        )

    if not response.is_success:
        raise SourceError(
            f"HTTP error {response.status_code} for {response.url}",
            url=str(response.url),
            status_code=response.status_code,
        )


def _v2_response_hook(response: Response) -> None:
    """HTTP response middleware hook to detect protection blocks."""
    check_protection_blocks(response)


async def _v2_async_response_hook(response: Response) -> None:
    """Async HTTP response middleware hook to detect protection blocks."""
    check_protection_blocks(response)


class HTTPClient(BaseHTTPSync):
    """Synchronous low-level HTTP client with retry transport and protection detection."""

    def __init__(
        self,
        *,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        **kwargs: Any,
    ) -> None:
        event_hooks = kwargs.pop("event_hooks", None) or {}
        resp_hooks = list(event_hooks.get("response", []))
        if _v2_response_hook not in resp_hooks:
            resp_hooks.append(_v2_response_hook)
        event_hooks["response"] = resp_hooks

        self._owns_client = True
        super().__init__(
            headers=headers,
            proxy=proxy,
            timeout=timeout,
            event_hooks=event_hooks,
            **kwargs,
        )

    @property
    def client(self) -> HTTPClient:
        return self

    @property
    def http(self) -> HTTPClient:
        return self


class AsyncHTTPClient(BaseHTTPAsync):
    """Asynchronous low-level HTTP client with retry transport and protection detection."""

    def __init__(
        self,
        *,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        **kwargs: Any,
    ) -> None:
        event_hooks = kwargs.pop("event_hooks", None) or {}
        resp_hooks = list(event_hooks.get("response", []))
        if _v2_async_response_hook not in resp_hooks:
            resp_hooks.append(_v2_async_response_hook)
        event_hooks["response"] = resp_hooks

        self._owns_client = True
        super().__init__(
            headers=headers,
            proxy=proxy,
            timeout=timeout,
            event_hooks=event_hooks,
            **kwargs,
        )

    @property
    def client(self) -> AsyncHTTPClient:
        return self

    @property
    def http(self) -> AsyncHTTPClient:
        return self


def create_client(*, headers: dict[str, str] | None = None, proxy: str | None = None, **kwargs: Any) -> HTTPClient:
    """Create a synchronous low-level HTTP client."""
    return HTTPClient(headers=headers, proxy=proxy, **kwargs)


def create_async_client(
    *, headers: dict[str, str] | None = None, proxy: str | None = None, **kwargs: Any
) -> AsyncHTTPClient:
    """Create an asynchronous low-level HTTP client."""
    return AsyncHTTPClient(headers=headers, proxy=proxy, **kwargs)


def _merge_session_request_kwargs(
    session_headers: dict[str, str],
    kwargs: dict[str, Any],
    owns_client: bool,
) -> dict[str, Any]:
    merged = kwargs.copy()
    headers = dict(session_headers)
    call_headers = merged.pop("headers", None)
    if call_headers:
        headers.update(call_headers)

    cookies_val = merged.pop("cookies", None)
    if cookies_val:
        if isinstance(cookies_val, dict):
            cookie_str = "; ".join(f"{k}={v}" for k, v in cookies_val.items())
        else:
            cookie_str = str(cookies_val)
        existing_cookie = headers.get("cookie") or headers.get("Cookie")
        headers["cookie"] = f"{existing_cookie}; {cookie_str}" if existing_cookie else cookie_str

    if headers:
        merged["headers"] = headers
    return merged


class ClientSession:
    """Synchronous HTTP client session with retry, Anubis bypass, proxy support, and typed error translation."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        **kwargs: Any,
    ) -> None:
        self._session_headers = headers or {}
        if client is not None:
            self._client = client
            self._owns_client = False
        else:
            self._client = HTTPClient(
                headers=headers,
                proxy=proxy,
                timeout=timeout,
                **kwargs,
            )
            self._owns_client = True

    @property
    def client(self) -> httpx.Client:
        return self._client

    @property
    def http(self) -> httpx.Client:
        return self._client

    @property
    def headers(self) -> httpx.Headers:
        return self._client.headers

    @property
    def is_closed(self) -> bool:
        return self._client.is_closed

    def _prepare_kwargs(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        return _merge_session_request_kwargs(self._session_headers, kwargs, self._owns_client)

    def request(
        self,
        method: str,
        url: str | httpx.URL,
        *,
        raise_for_status_code: bool = False,
        **kwargs: Any,
    ) -> Response:
        kwargs = self._prepare_kwargs(kwargs)
        try:
            resp = self._client.request(method, url, **kwargs)
            check_protection_blocks(resp)
            if raise_for_status_code:
                raise_for_status(resp)
            return resp
        except DDOSServerDetectError as exc:
            raise ProtectionBlockError(
                f"DDoS protection service detected for {url}: {exc}",
                url=str(url),
                service="ddos",
            ) from exc
        except httpx.TimeoutException as exc:
            raise SourceError(f"Timeout requesting {url}: {exc}", url=str(url)) from exc
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Transport error connecting to {url}: {exc}", url=str(url)) from exc

    def get(self, url: str | httpx.URL, **kwargs: Any) -> Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str | httpx.URL, **kwargs: Any) -> Response:
        return self.request("POST", url, **kwargs)

    def head(self, url: str | httpx.URL, **kwargs: Any) -> Response:
        return self.request("HEAD", url, **kwargs)

    def close(self) -> None:
        if self._owns_client and hasattr(self._client, "close") and not self._client.is_closed:
            self._client.close()

    def __enter__(self) -> ClientSession:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


class AsyncClientSession:
    """Asynchronous HTTP client session with retry, Anubis bypass, proxy support, and typed error translation."""

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        **kwargs: Any,
    ) -> None:
        self._session_headers = headers or {}
        if client is not None:
            self._client = client
            self._owns_client = False
        else:
            self._client = AsyncHTTPClient(
                headers=headers,
                proxy=proxy,
                timeout=timeout,
                **kwargs,
            )
            self._owns_client = True

    @property
    def client(self) -> httpx.AsyncClient:
        return self._client

    @property
    def http(self) -> httpx.AsyncClient:
        return self._client

    @property
    def headers(self) -> httpx.Headers:
        return self._client.headers

    @property
    def is_closed(self) -> bool:
        return self._client.is_closed

    def _prepare_kwargs(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        return _merge_session_request_kwargs(self._session_headers, kwargs, self._owns_client)

    async def request(
        self,
        method: str,
        url: str | httpx.URL,
        *,
        raise_for_status_code: bool = False,
        **kwargs: Any,
    ) -> Response:
        kwargs = self._prepare_kwargs(kwargs)
        try:
            resp = await self._client.request(method, url, **kwargs)
            check_protection_blocks(resp)
            if raise_for_status_code:
                raise_for_status(resp)
            return resp
        except DDOSServerDetectError as exc:
            raise ProtectionBlockError(
                f"DDoS protection service detected for {url}: {exc}",
                url=str(url),
                service="ddos",
            ) from exc
        except httpx.TimeoutException as exc:
            raise SourceError(f"Timeout requesting {url}: {exc}", url=str(url)) from exc
        except (httpx.TransportError, httpx.NetworkError) as exc:
            raise SourceError(f"Transport error connecting to {url}: {exc}", url=str(url)) from exc

    async def get(self, url: str | httpx.URL, **kwargs: Any) -> Response:
        return await self.request("GET", url, **kwargs)

    async def post(self, url: str | httpx.URL, **kwargs: Any) -> Response:
        return await self.request("POST", url, **kwargs)

    async def head(self, url: str | httpx.URL, **kwargs: Any) -> Response:
        return await self.request("HEAD", url, **kwargs)

    async def aclose(self) -> None:
        if self._owns_client and hasattr(self._client, "aclose") and not self._client.is_closed:
            await self._client.aclose()

    async def __aenter__(self) -> AsyncClientSession:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.aclose()


BaseHTTPClient = ClientSession
BaseAsyncHTTPClient = AsyncClientSession


# ============================================================================
# High-Level Ergonomic Client Interfaces (v2 Architecture)
# ============================================================================


class BoundProvider:
    """Wraps a BaseProvider instance with an injected AsyncClient, providing polymorphic
    navigation, seamless video extraction, and capability protocol forwarding.
    """

    def __init__(self, provider: Optional[BaseProvider], http: httpx.AsyncClient) -> None:
        self.provider = provider
        self.http = http
        if self.supports_ongoing:
            self.ongoing = self._ongoing
        if self.supports_shikimori:
            self.get_by_shikimori_id = self._get_by_shikimori_id

    @property
    def name(self) -> str:
        """Registered provider identifier."""
        if self.provider is None:
            return ""
        return getattr(self.provider, "name", "") or self.provider.__class__.__name__.lower()

    @property
    def title(self) -> str:
        """Human-readable provider title."""
        if self.provider is None:
            return ""
        return getattr(self.provider, "title", "") or self.name

    @property
    def supports_ongoing(self) -> bool:
        """Whether the wrapped provider supports retrieving ongoing titles."""
        if self.provider is None:
            return False
        from anicli_api.v2.source.base import SupportsOngoing

        return isinstance(self.provider, SupportsOngoing)

    @property
    def supports_shikimori(self) -> bool:
        """Whether the wrapped provider supports resolving anime by Shikimori ID."""
        if self.provider is None:
            return False
        from anicli_api.v2.source.base import SupportsShikimori

        return isinstance(self.provider, SupportsShikimori)

    async def search(self, query: str, page: int = 1) -> list[SearchResult]:
        """Search anime titles matching query."""
        if self.provider is None:
            raise RuntimeError("BoundProvider has no attached provider")
        return await self.provider.search(query, page=page)

    async def get_anime(
        self,
        target: Union[SearchResult, OngoingResult, str, int, dict[str, Any], Any],
    ) -> Anime:
        """Fetch full anime metadata for a search result, ongoing result, or identifier."""
        if self.provider is None:
            raise RuntimeError("BoundProvider has no attached provider")
        return await self.provider.get_anime(target)

    async def get_episodes(
        self,
        target: Union[Anime, SearchResult, OngoingResult, str, int, dict[str, Any], Any],
    ) -> list[Episode]:
        """Fetch episode list for an anime, search result, ongoing result, or identifier."""
        if self.provider is None:
            raise RuntimeError("BoundProvider has no attached provider")
        return await self.provider.get_episodes(target)

    async def get_sources(
        self,
        target: Union[Episode, str, int, dict[str, Any], Any],
    ) -> list[Source]:
        """Fetch video embed sources for an episode or identifier."""
        if self.provider is None:
            raise RuntimeError("BoundProvider has no attached provider")
        return await self.provider.get_sources(target)

    async def extract_video(self, source: Union[Source, str, Any], **kwargs: Any) -> Videos:
        """Seamless video extraction delegating to player_registry with direct source fallback."""
        if isinstance(source, Source):
            url = source.url
            context = source.context
            extra = source.extra
            title = source.title
        elif isinstance(source, str):
            url = source
            context = kwargs.pop("context", None)
            extra = kwargs.pop("extra", {})
            title = kwargs.pop("title", "direct")
        elif hasattr(source, "url"):
            url = getattr(source, "url")
            context = getattr(source, "context", None)
            extra = getattr(source, "extra", {})
            title = getattr(source, "title", "direct")
        else:
            raise TypeError(f"Expected Source instance or URL string, got {type(source)!r}")

        call_context = kwargs.pop("context", context)
        call_extra = kwargs.pop("extra", extra)
        call_player = kwargs.pop("player", getattr(source, "title", None) or title)

        return await player_registry.extract(
            url,
            http=self.http,
            context=call_context,
            extra=call_extra,
            player=call_player,
            **kwargs,
        )

    extract = extract_video

    async def _ongoing(self, page: int = 1) -> list[OngoingResult]:
        """Fetch ongoing releases if supported by the provider."""
        return await self.provider.ongoing(page=page)  # type: ignore[attr-defined]

    async def _get_by_shikimori_id(self, id: Union[int, str]) -> Anime:
        """Fetch anime metadata by Shikimori ID if supported by the provider."""
        return await self.provider.get_by_shikimori_id(id)  # type: ignore[attr-defined]

    def __getattr__(self, name: str) -> Any:
        if name == "get_by_shikimori_id":
            raise UnsupportedFeatureError(
                f"Provider '{self.name}' does not support Shikimori resolution",
                provider=self.name,
                feature="shikimori",
            )
        if name == "ongoing":
            raise UnsupportedFeatureError(
                f"Provider '{self.name}' does not support ongoing releases",
                provider=self.name,
                feature="ongoing",
            )
        if self.provider is not None:
            return getattr(self.provider, name)
        raise AttributeError(f"'BoundProvider' object has no attribute '{name}'")

    def __repr__(self) -> str:
        return f"<BoundProvider name={self.name!r} provider={self.provider!r}>"


class Client:
    """High-level asynchronous client managing HTTP session lifecycle and provider configurations."""

    def __init__(
        self,
        *,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        http: httpx.AsyncClient | None = None,
        client: httpx.AsyncClient | None = None,
        **kwargs: Any,
    ) -> None:
        self._default_headers = dict(headers) if headers else {}
        self._default_proxy = proxy
        self._default_timeout = timeout
        self._default_transport = transport
        self._extra_kwargs = dict(kwargs)
        self._scoped_clients: list[httpx.AsyncClient] = []

        raw_client = http or client
        if raw_client is not None:
            self._http = raw_client
            self._owns_http = False
        else:
            self._http = self._create_async_client(
                headers=self._default_headers,
                proxy=self._default_proxy,
                timeout=self._default_timeout,
                transport=self._default_transport,
                **self._extra_kwargs,
            )
            self._owns_http = True

        self._closed = False

    @staticmethod
    def _create_async_client(
        *,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        **kwargs: Any,
    ) -> httpx.AsyncClient:
        event_hooks = kwargs.pop("event_hooks", None) or {}
        resp_hooks = list(event_hooks.get("response", []))
        if _v2_async_response_hook not in resp_hooks:
            resp_hooks.append(_v2_async_response_hook)
        event_hooks["response"] = resp_hooks

        client_kwargs: dict[str, Any] = {
            "headers": headers,
            "timeout": timeout,
            "event_hooks": event_hooks,
            **kwargs,
        }
        if proxy is not None:
            client_kwargs["proxy"] = proxy
        if transport is not None:
            client_kwargs["transport"] = transport

        return httpx.AsyncClient(**client_kwargs)

    @property
    def http(self) -> httpx.AsyncClient:
        """The underlying httpx.AsyncClient instance."""
        return self._http

    @property
    def client(self) -> httpx.AsyncClient:
        """Alias for http."""
        return self._http

    @property
    def is_closed(self) -> bool:
        """Whether the client has been closed."""
        return self._closed or self._http.is_closed

    def provider(
        self,
        name: str | type[BaseProvider],
        *,
        proxy: Any = _UNSET,
        headers: dict[str, str] | None = None,
        timeout: Any = _UNSET,
        **kwargs: Any,
    ) -> BoundProvider:
        """Create a BoundProvider instance with cascading configuration.

        Configuration priority:
        1. Explicit kwargs passed to provider()
        2. Client defaults set during Client.__init__()
        """
        from anicli_api.v2.source.base import BaseProvider
        from anicli_api.v2.source.registry import provider_registry

        if isinstance(name, str):
            provider_cls = provider_registry.get_provider(name)
        elif isinstance(name, type) and issubclass(name, BaseProvider):
            provider_cls = name
        else:
            raise TypeError(f"Expected provider name (str) or BaseProvider subclass, got {type(name)!r}")

        has_overrides = (
            proxy is not _UNSET
            or headers is not None
            or timeout is not _UNSET
            or bool(kwargs)
        )

        effective_proxy = proxy if proxy is not _UNSET else self._default_proxy

        if not has_overrides:
            provider_http = self._http
        else:
            merged_headers = dict(self._default_headers)
            if headers:
                merged_headers.update(headers)

            effective_timeout = timeout if timeout is not _UNSET else self._default_timeout

            scoped_kwargs = dict(self._extra_kwargs)
            scoped_kwargs.update(kwargs)

            # Preserve mock/custom transport if set on client and not overridden
            scoped_transport = scoped_kwargs.pop("transport", None)
            if scoped_transport is None:
                if isinstance(self._default_transport, httpx.MockTransport):
                    scoped_transport = self._default_transport
                elif proxy is _UNSET:
                    scoped_transport = self._default_transport

            provider_http = self._create_async_client(
                headers=merged_headers,
                proxy=effective_proxy,
                timeout=effective_timeout,
                transport=scoped_transport,
                **scoped_kwargs,
            )
            self._scoped_clients.append(provider_http)

        try:
            provider_inst = provider_cls(http=provider_http, proxy=effective_proxy)
        except TypeError:
            provider_inst = provider_cls(http=provider_http)

        return BoundProvider(provider=provider_inst, http=provider_http)

    get_provider = provider

    def animego(self, **kwargs: Any) -> BoundProvider:
        """Get bound AnimeGo provider."""
        return self.provider("animego", **kwargs)

    def animevost(self, **kwargs: Any) -> BoundProvider:
        """Get bound AnimeVost provider."""
        return self.provider("animevost", **kwargs)

    async def extract_video(self, source: Union[Source, str, Any], **kwargs: Any) -> Videos:
        """Extract videos for a source using default client."""
        bound = BoundProvider(provider=cast(Any, None), http=self._http)
        return await bound.extract_video(source, **kwargs)

    extract = extract_video

    async def aclose(self) -> None:
        """Close primary HTTP client and all scoped provider clients."""
        if self._closed:
            return
        self._closed = True

        for client in self._scoped_clients:
            if not client.is_closed:
                try:
                    await client.aclose()
                except Exception:
                    pass
        self._scoped_clients.clear()

        if self._owns_http and not self._http.is_closed:
            await self._http.aclose()

    async def __aenter__(self) -> Client:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.aclose()

    def __repr__(self) -> str:
        return f"<Client closed={self.is_closed}>"


AsyncClient = Client


class SyncBoundProvider:
    """Synchronous facade wrapping BoundProvider, executing coroutines via BackgroundRunner."""

    def __init__(self, bound: BoundProvider, runner: BackgroundRunner) -> None:
        self._bound = bound
        self._runner = runner
        if bound.supports_ongoing:
            self.ongoing = self._ongoing
        if bound.supports_shikimori:
            self.get_by_shikimori_id = self._get_by_shikimori_id

    @property
    def name(self) -> str:
        """Registered provider identifier."""
        return self._bound.name

    @property
    def title(self) -> str:
        """Human-readable provider title."""
        return self._bound.title

    @property
    def supports_ongoing(self) -> bool:
        """Whether the wrapped provider supports retrieving ongoing titles."""
        return self._bound.supports_ongoing

    @property
    def supports_shikimori(self) -> bool:
        """Whether the wrapped provider supports resolving anime by Shikimori ID."""
        return self._bound.supports_shikimori

    @property
    def http(self) -> httpx.AsyncClient:
        """Underlying async client for this provider."""
        return self._bound.http

    @property
    def bound_provider(self) -> BoundProvider:
        """Underlying async BoundProvider."""
        return self._bound

    @property
    def provider(self) -> BaseProvider:
        """Underlying BaseProvider instance."""
        return self._bound.provider

    def search(self, query: str, page: int = 1) -> list[SearchResult]:
        """Search anime titles matching query."""
        return self._runner.run(self._bound.search(query, page=page))

    def get_anime(
        self,
        target: Union[SearchResult, OngoingResult, str, int, dict[str, Any], Any],
    ) -> Anime:
        """Fetch full anime metadata for a search result, ongoing result, or identifier."""
        return self._runner.run(self._bound.get_anime(target))

    def get_episodes(
        self,
        target: Union[Anime, SearchResult, OngoingResult, str, int, dict[str, Any], Any],
    ) -> list[Episode]:
        """Fetch episode list for an anime, search result, ongoing result, or identifier."""
        return self._runner.run(self._bound.get_episodes(target))

    def get_sources(
        self,
        target: Union[Episode, str, int, dict[str, Any], Any],
    ) -> list[Source]:
        """Fetch video embed sources for an episode or identifier."""
        return self._runner.run(self._bound.get_sources(target))

    def extract_video(self, source: Union[Source, str, Any], **kwargs: Any) -> Videos:
        """Extract videos for a source."""
        return self._runner.run(self._bound.extract_video(source, **kwargs))

    extract = extract_video

    def _ongoing(self, page: int = 1) -> list[OngoingResult]:
        """Fetch ongoing releases."""
        return self._runner.run(self._bound.ongoing(page=page))

    def _get_by_shikimori_id(self, id: Union[int, str]) -> Anime:
        """Fetch anime metadata by Shikimori ID."""
        return self._runner.run(self._bound.get_by_shikimori_id(id))

    def __getattr__(self, name: str) -> Any:
        if name == "get_by_shikimori_id":
            raise UnsupportedFeatureError(
                f"Provider '{self.name}' does not support Shikimori resolution",
                provider=self.name,
                feature="shikimori",
            )
        if name == "ongoing":
            raise UnsupportedFeatureError(
                f"Provider '{self.name}' does not support ongoing releases",
                provider=self.name,
                feature="ongoing",
            )
        attr = getattr(self._bound, name)
        if callable(attr):
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                res = attr(*args, **kwargs)
                if asyncio.iscoroutine(res):
                    return self._runner.run(res)
                return res
            return wrapper
        return attr

    def __repr__(self) -> str:
        return f"<SyncBoundProvider name={self.name!r} bound={self._bound!r}>"


class SyncClient:
    """Synchronous client facade managing HTTP sessions and background runner."""

    def __init__(
        self,
        *,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        runner: BackgroundRunner | None = None,
        http: httpx.AsyncClient | None = None,
        client: httpx.AsyncClient | None = None,
        **kwargs: Any,
    ) -> None:
        if runner is not None:
            self._runner = runner
            self._owns_runner = False
        else:
            self._runner = BackgroundRunner()
            self._owns_runner = True

        self._async_client = Client(
            headers=headers,
            proxy=proxy,
            timeout=timeout,
            transport=transport,
            http=http,
            client=client,
            **kwargs,
        )

    @property
    def http(self) -> httpx.AsyncClient:
        """Underlying httpx.AsyncClient instance."""
        return self._async_client.http

    @property
    def client(self) -> httpx.AsyncClient:
        """Alias for http."""
        return self._async_client.http

    @property
    def is_closed(self) -> bool:
        """Whether the client or runner has been closed."""
        return self._async_client.is_closed or self._runner.is_closed

    @property
    def runner(self) -> BackgroundRunner:
        """The BackgroundRunner instance."""
        return self._runner

    def provider(
        self,
        name: str | type[BaseProvider],
        *,
        proxy: Any = _UNSET,
        headers: dict[str, str] | None = None,
        timeout: Any = _UNSET,
        **kwargs: Any,
    ) -> SyncBoundProvider:
        """Create a SyncBoundProvider with cascading configuration."""
        bound = self._async_client.provider(
            name,
            proxy=proxy,
            headers=headers,
            timeout=timeout,
            **kwargs,
        )
        return SyncBoundProvider(bound=bound, runner=self._runner)

    get_provider = provider

    def animego(self, **kwargs: Any) -> SyncBoundProvider:
        """Get bound sync AnimeGo provider."""
        return self.provider("animego", **kwargs)

    def animevost(self, **kwargs: Any) -> SyncBoundProvider:
        """Get bound sync AnimeVost provider."""
        return self.provider("animevost", **kwargs)

    def extract_video(self, source: Union[Source, str, Any], **kwargs: Any) -> Videos:
        """Extract videos for a source using default client."""
        return self._runner.run(self._async_client.extract_video(source, **kwargs))

    extract = extract_video

    def close(self) -> None:
        """Close async clients and background runner."""
        try:
            if not self._async_client.is_closed:
                self._runner.run(self._async_client.aclose())
        finally:
            if self._owns_runner:
                self._runner.close()

    def __enter__(self) -> SyncClient:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def __repr__(self) -> str:
        return f"<SyncClient closed={self.is_closed}>"


__all__ = [
    # High-level v2 interfaces
    "Client",
    "AsyncClient",
    "SyncClient",
    "BoundProvider",
    "SyncBoundProvider",
    # Low-level sessions & utilities
    "HTTPClient",
    "AsyncHTTPClient",
    "create_client",
    "create_async_client",
    "ClientSession",
    "AsyncClientSession",
    "BaseHTTPClient",
    "BaseAsyncHTTPClient",
    "check_protection_blocks",
    "is_geoblocked",
    "raise_for_status",
]
