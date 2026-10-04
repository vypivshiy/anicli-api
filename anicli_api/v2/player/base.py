from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Optional, Union

from anicli_api.v2.models import Videos

if TYPE_CHECKING:
    import httpx


class BasePlayer(ABC):
    """Abstract base class for all stateless video player extractors."""

    rule: Union[str, re.Pattern[Any]] = NotImplemented

    @classmethod
    def normalize_url(cls, url: str) -> str:
        """Normalize URL strings (e.g. scheme-relative '//' to 'https://')."""
        url = url.strip()
        if url.startswith("//"):
            return f"https:{url}"
        return url

    @classmethod
    def matches_url(cls, url: str) -> bool:
        """Check whether this extractor handles the given URL."""
        rule = getattr(cls, "rule", None)
        if rule is None or rule is NotImplemented:
            rule = getattr(cls, "URL_RULE", None)
        if rule is None or rule is NotImplemented:
            return False
        normalized = cls.normalize_url(url)
        if isinstance(rule, (str, bytes)):
            rule = re.compile(rule)
        return bool(rule.match(normalized) or rule.search(normalized))

    @classmethod
    def match(cls, url: str) -> bool:
        """Alias for matches_url."""
        return cls.matches_url(url)

    @abstractmethod
    async def extract(
        self,
        url: str,
        http: httpx.AsyncClient,
        context: Optional[dict[str, Any]] = None,
        **kwargs: Any,
    ) -> Videos:
        """Extract Videos from the player URL."""
        raise NotImplementedError


# Backward compatibility alias
BasePlayerExtractor = BasePlayer

__all__ = ["BasePlayer", "BasePlayerExtractor"]
