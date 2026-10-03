from __future__ import annotations

from typing import Any


class AnicliError(Exception):
    """Base exception for all anicli-api v2 errors."""

    def __init__(self, message: str = "", *args: Any, **kwargs: Any) -> None:
        super().__init__(message, *args)
        self.message = message
        self.extra = kwargs

    def __str__(self) -> str:
        return self.message or self.__class__.__name__


class SourceError(AnicliError):
    """Raised when an error occurs while communicating with or extracting from a source."""

    def __init__(
        self,
        message: str = "",
        *,
        url: str | None = None,
        status_code: int | None = None,
        source: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.url = url
        self.status_code = status_code
        self.source = source


class SourceNotFoundError(SourceError, KeyError):
    """Raised when a requested source is not found in the source catalog."""

    def __init__(
        self,
        message: str = "",
        *,
        source: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, source=source, **kwargs)


class PlayerError(AnicliError):
    """Raised when an error occurs while extracting media from a player."""

    def __init__(
        self,
        message: str = "",
        *,
        url: str | None = None,
        player: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.url = url
        self.player = player


class ContentNotFoundError(AnicliError):
    """Raised when requested content (anime, episode, source, or video) cannot be found or is deleted."""

    def __init__(
        self,
        message: str = "Content not found",
        *,
        url: str | None = None,
        status_code: int | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.url = url
        self.status_code = status_code


class GeoblockedError(AnicliError):
    """Raised when access to content is restricted in caller's region/country."""

    def __init__(
        self,
        message: str = "Content is geoblocked",
        *,
        url: str | None = None,
        status_code: int | None = None,
        region: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.url = url
        self.status_code = status_code
        self.region = region


class ProtectionBlockError(AnicliError):
    """Raised when request is blocked by anti-bot or DDoS protection (Cloudflare, DDoS-Guard, Anubis)."""

    def __init__(
        self,
        message: str = "Request blocked by bot protection or DDoS mitigation",
        *,
        url: str | None = None,
        status_code: int | None = None,
        service: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.url = url
        self.status_code = status_code
        self.service = service


class ParseError(AnicliError):
    """Raised when markup, JSON, or player scripts fail to parse."""

    def __init__(
        self,
        message: str = "Failed to parse content",
        *,
        url: str | None = None,
        payload: Any = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.url = url
        self.payload = payload


class DetachedEntityError(AnicliError):
    """Raised when invoking a bound method on a deserialized/detached entity without an active client."""

    def __init__(
        self,
        message: str = "Entity is detached from client session. Call client.<method>(entity) instead.",
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)


class UnsupportedFeatureError(AnicliError):
    """Raised when attempting to use a feature not supported by the extractor (e.g. Shikimori resolution)."""

    def __init__(
        self,
        message: str = "Feature not supported by this extractor",
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)


__all__ = [
    "AnicliError",
    "SourceError",
    "SourceNotFoundError",
    "PlayerError",
    "ContentNotFoundError",
    "GeoblockedError",
    "ProtectionBlockError",
    "ParseError",
    "DetachedEntityError",
    "UnsupportedFeatureError",
]
