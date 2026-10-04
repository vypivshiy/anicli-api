from __future__ import annotations

from typing import Any, Optional


class AnicliError(Exception):
    """Base exception for all anicli-api v2 errors."""

    def __init__(self, message: str = "", *args: Any, **kwargs: Any) -> None:
        super().__init__(message, *args)
        self.message = message
        self.extra = kwargs

    def __str__(self) -> str:
        return self.message or self.__class__.__name__


class ProviderError(AnicliError):
    """Raised when an error occurs while communicating with or extracting from a provider."""

    def __init__(
        self,
        message: str = "",
        *,
        url: Optional[str] = None,
        status_code: Optional[int] = None,
        provider: Optional[str] = None,
        source: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.url = url
        self.status_code = status_code
        self.provider = provider or source
        self.source = self.provider


# Backward compatibility alias
SourceError = ProviderError


class ProviderNotFoundError(ProviderError, KeyError):
    """Raised when a requested provider is not found in the registry."""

    def __init__(
        self,
        message: str = "",
        *,
        provider: Optional[str] = None,
        source: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, provider=provider or source, **kwargs)


# Backward compatibility alias
SourceNotFoundError = ProviderNotFoundError


class PlayerError(AnicliError):
    """Raised when an error occurs while extracting media from a player."""

    def __init__(
        self,
        message: str = "",
        *,
        url: Optional[str] = None,
        player: Optional[str] = None,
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
        url: Optional[str] = None,
        status_code: Optional[int] = None,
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
        url: Optional[str] = None,
        status_code: Optional[int] = None,
        region: Optional[str] = None,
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
        url: Optional[str] = None,
        status_code: Optional[int] = None,
        service: Optional[str] = None,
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
        url: Optional[str] = None,
        payload: Any = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.url = url
        self.payload = payload


class UnsupportedFeatureError(AnicliError, AttributeError):
    """Raised when attempting to use a feature not supported by the provider/extractor."""

    def __init__(
        self,
        message: str = "Feature not supported",
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)


__all__ = [
    "AnicliError",
    "ProviderError",
    "SourceError",
    "ProviderNotFoundError",
    "SourceNotFoundError",
    "PlayerError",
    "ContentNotFoundError",
    "GeoblockedError",
    "ProtectionBlockError",
    "ParseError",
    "UnsupportedFeatureError",
]
