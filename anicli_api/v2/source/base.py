from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Protocol, Union, runtime_checkable

from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    ProtectionBlockError,
    ProviderError,
)
from anicli_api.v2.models import Anime, Episode, OngoingResult, SearchResult, Source

if TYPE_CHECKING:
    import httpx


@runtime_checkable
class SupportsOngoing(Protocol):
    """Capability protocol for providers that support retrieving ongoing releases."""

    async def ongoing(self, page: int = 1) -> list[OngoingResult]:
        ...


@runtime_checkable
class SupportsShikimori(Protocol):
    """Capability protocol for providers that support resolving anime metadata by Shikimori ID."""

    async def get_by_shikimori_id(self, id: Union[int, str]) -> Anime:
        ...


class BaseProvider(ABC):
    """Abstract base class for all anime catalog providers."""

    name: str = ""
    title: str = ""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http = http

    @abstractmethod
    async def search(self, query: str, page: int = 1) -> list[SearchResult]:
        """Search anime titles matching the given query."""
        raise NotImplementedError

    @abstractmethod
    async def get_anime(self, target: Union[SearchResult, OngoingResult, str]) -> Anime:
        """Fetch full anime metadata for a search result, ongoing result, or identifier."""
        raise NotImplementedError

    @abstractmethod
    async def get_episodes(self, target: Union[Anime, SearchResult, str]) -> list[Episode]:
        """Fetch episode list for an anime, search result, or identifier."""
        raise NotImplementedError

    @abstractmethod
    async def get_sources(self, target: Union[Episode, str]) -> list[Source]:
        """Fetch video player embed sources for an episode or identifier."""
        raise NotImplementedError

    def extract_id(self, target: Any) -> str:
        """Extract a string ID from a model, dictionary, URL, or raw value."""
        if hasattr(target, "id"):
            return str(getattr(target, "id"))
        if isinstance(target, dict) and "id" in target:
            return str(target["id"])
        if isinstance(target, int):
            return str(target)
        if isinstance(target, str):
            target_str = target.strip()
            if target_str.isdigit():
                return target_str
            match = re.search(r"/(\d+)(?:-[^/]+)?(?:\.html)?/?$", target_str)
            if match:
                return str(match.group(1))
            match_digits = re.search(r"(\d+)", target_str)
            if match_digits and ("/" in target_str or target_str.startswith("http")):
                return str(match_digits.group(1))
            return target_str
        raise TypeError(f"Unsupported target type for ID extraction: {type(target)!r}")

    def extract_url(self, target: Any) -> str:
        """Extract a URL string from a model, dictionary, or raw string."""
        if hasattr(target, "url"):
            return getattr(target, "url")
        if isinstance(target, dict) and "url" in target:
            return target["url"]
        if isinstance(target, str):
            return target.strip()
        raise TypeError(f"Unsupported target type for URL extraction: {type(target)!r}")

    def unwrap(self, result: Any) -> Any:
        """Unwrap sscgen Ok/Err results into data or raise typed domain exceptions."""
        is_ok = getattr(result, "is_ok", None)
        if is_ok is True:
            return getattr(result, "value", result)
        if is_ok is False:
            status = getattr(result, "status", 0)
            err_msg = ""
            value = getattr(result, "value", None)
            if isinstance(value, dict):
                err_msg = str(value.get("error", ""))
            elif isinstance(value, str):
                err_msg = value
            elif hasattr(result, "cause") and result.cause:
                err_msg = str(result.cause)

            msg_lower = err_msg.lower()
            if status == 404 or "not found" in msg_lower or "не найдено" in msg_lower:
                raise ContentNotFoundError(
                    err_msg or "Content not found",
                    status_code=status or 404,
                )
            if status in (403, 503) and ("cloudflare" in msg_lower or "ddos" in msg_lower or "captcha" in msg_lower):
                raise ProtectionBlockError(
                    err_msg or "Request blocked by protection",
                    status_code=status,
                )
            raise ProviderError(
                err_msg or f"Provider request failed (status {status})",
                status_code=status,
            )
        return result


__all__ = [
    "BaseProvider",
    "SupportsOngoing",
    "SupportsShikimori",
]
