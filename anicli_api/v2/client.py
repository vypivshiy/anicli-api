from __future__ import annotations

from typing import Any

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
)

GEOBLOCK_MARKERS = (
    "доступ ограничен",
    "недоступно в вашем регионе",
    "видео заблокировано в вашей стране",
    "blocked in your country",
    "not available in your region",
)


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


class Client(BaseHTTPSync):
    """Synchronous HTTP client with retry transport, passive Anubis bypass, and protection detection."""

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
    def client(self) -> Client:
        return self

    @property
    def http(self) -> Client:
        return self


class AsyncClient(BaseHTTPAsync):
    """Asynchronous HTTP client with retry transport, passive Anubis bypass, and protection detection."""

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
    def client(self) -> AsyncClient:
        return self

    @property
    def http(self) -> AsyncClient:
        return self


def create_client(*, headers: dict[str, str] | None = None, proxy: str | None = None, **kwargs: Any) -> Client:
    """Create a synchronous v2 HTTP client."""
    return Client(headers=headers, proxy=proxy, **kwargs)


def create_async_client(
    *, headers: dict[str, str] | None = None, proxy: str | None = None, **kwargs: Any
) -> AsyncClient:
    """Create an asynchronous v2 HTTP client."""
    return AsyncClient(headers=headers, proxy=proxy, **kwargs)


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
            self._client = Client(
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
            self._client = AsyncClient(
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

__all__ = [
    "Client",
    "AsyncClient",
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
