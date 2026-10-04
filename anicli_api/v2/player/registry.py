from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Union

from anicli_api.v2.exceptions import PlayerError
from anicli_api.v2.models import Media
from anicli_api.v2.player.base import BasePlayer
from anicli_api.v2.typing import SourceContext

if TYPE_CHECKING:
    import httpx


class PlayerRegistry:
    """Registry managing player extractors with URL pattern dispatch."""

    def __init__(self) -> None:
        self._registry: list[tuple[re.Pattern, type[BasePlayer]]] = []

    def register(
        self,
        pattern: Union[str, re.Pattern, type[BasePlayer], None] = None,
        player_cls: type[BasePlayer] | None = None,
    ) -> Any:
        """Register a player extractor class. Can be used as a function or decorator."""
        if isinstance(pattern, type) and issubclass(pattern, BasePlayer) and player_cls is None:
            player_cls = pattern
            pattern = None

        def decorator(cls: type[BasePlayer]) -> type[BasePlayer]:
            rule = pattern if pattern is not None else getattr(cls, "URL_RULE", None)
            if not rule:
                raise ValueError(f"Player {cls.__name__} has no URL_RULE defined and no pattern provided")
            if isinstance(rule, (str, bytes)):
                compiled_pat: re.Pattern[Any] = re.compile(rule)
            elif isinstance(rule, re.Pattern):
                compiled_pat = rule
            else:
                raise TypeError(f"Invalid URL rule type for {cls.__name__}: {type(rule)}")
            # Remove existing registration of the same class if any
            self._registry = [(p, c) for p, c in self._registry if c is not cls]
            # Register with higher priority (at front)
            self._registry.insert(0, (compiled_pat, cls))
            return cls

        if player_cls is not None:
            return decorator(player_cls)
        return decorator

    def unregister(self, player_cls: type[BasePlayer]) -> bool:
        """Remove a player class from the registry."""
        initial_len = len(self._registry)
        self._registry = [(p, c) for p, c in self._registry if c is not player_cls]
        return len(self._registry) < initial_len

    def resolve(self, url: str) -> type[BasePlayer]:
        """Find the matching player extractor class for a given URL."""
        normalized = BasePlayer.normalize_url(url)
        for pattern, player_cls in self._registry:
            if pattern.match(normalized) or pattern.search(normalized):
                return player_cls
        raise PlayerError(f"No player extractor found for URL: {url}", url=url)

    def extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        client: httpx.Client | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> Media:
        """Resolve player extractor and synchronously extract Media."""
        player_cls = self.resolve(url)
        player = player_cls(client=client, proxy=proxy, headers=headers, **kwargs)
        return player.extract(url, context=context, headers=headers, **kwargs)

    async def a_extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        client: httpx.AsyncClient | None = None,
        async_client: httpx.AsyncClient | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> Media:
        """Resolve player extractor and asynchronously extract Media."""
        c = client or async_client
        player_cls = self.resolve(url)
        player = player_cls(
            async_client=c,
            proxy=proxy,
            headers=headers,
            **kwargs,
        )
        return await player.a_extract(url, context=context, headers=headers, **kwargs)

    async def async_extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        client: httpx.AsyncClient | None = None,
        async_client: httpx.AsyncClient | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> Media:
        """Alias for a_extract."""
        return await self.a_extract(
            url,
            context=context,
            client=client,
            async_client=async_client,
            proxy=proxy,
            headers=headers,
            **kwargs,
        )


default_registry = PlayerRegistry()

register = default_registry.register
unregister = default_registry.unregister
resolve = default_registry.resolve
extract = default_registry.extract
async_extract = default_registry.async_extract
a_extract = default_registry.a_extract

__all__ = [
    "PlayerRegistry",
    "default_registry",
    "register",
    "unregister",
    "resolve",
    "extract",
    "async_extract",
    "a_extract",
]
