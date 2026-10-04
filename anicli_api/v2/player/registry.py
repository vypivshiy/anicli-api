from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Callable, Optional, Union

from anicli_api.v2.exceptions import PlayerError
from anicli_api.v2.models import Videos
from anicli_api.v2.player.base import BasePlayer

if TYPE_CHECKING:
    import httpx


class PlayerRegistry:
    """Registry managing player extractors with URL pattern dispatch."""

    def __init__(self) -> None:
        self._registry: list[tuple[re.Pattern[Any], type[BasePlayer]]] = []

    def register(
        self,
        rule_or_cls: Union[str, re.Pattern[Any], type[BasePlayer], None] = None,
        player_cls: Optional[type[BasePlayer]] = None,
        *,
        rule: Union[str, re.Pattern[Any], None] = None,
    ) -> Any:
        """Register a player extractor class. Can be used as a function or decorator.

        Examples:
            @player_registry.register
            class MyPlayer(BasePlayer):
                rule = r"..."

            @player_registry.register(r"https://example.com/.*")
            class MyPlayer(BasePlayer):
                ...

            player_registry.register(MyPlayer)
        """
        def _register_class(cls: type[BasePlayer], custom_rule: Union[str, re.Pattern[Any], None]) -> type[BasePlayer]:
            effective_rule = custom_rule or getattr(cls, "rule", None)
            if effective_rule is None or effective_rule is NotImplemented:
                effective_rule = getattr(cls, "URL_RULE", None)

            if not effective_rule or effective_rule is NotImplemented:
                raise ValueError(f"Player {cls.__name__} has no rule defined and no pattern provided")

            if isinstance(effective_rule, (str, bytes)):
                compiled_pat: re.Pattern[Any] = re.compile(effective_rule)
            elif isinstance(effective_rule, re.Pattern):
                compiled_pat = effective_rule
            else:
                raise TypeError(f"Invalid URL rule type for {cls.__name__}: {type(effective_rule)}")

            # Remove existing registration of the same class if any
            self._registry = [(p, c) for p, c in self._registry if c is not cls]
            # Register with higher priority (at front)
            self._registry.insert(0, (compiled_pat, cls))
            return cls

        # Case 1: Direct decorator usage: @player_registry.register
        if isinstance(rule_or_cls, type) and issubclass(rule_or_cls, BasePlayer) and player_cls is None:
            return _register_class(rule_or_cls, rule)

        # Case 2: player_cls is passed explicitly: register(rule, player_cls)
        if player_cls is not None:
            custom_rule = rule or (rule_or_cls if isinstance(rule_or_cls, (str, re.Pattern)) else None)
            return _register_class(player_cls, custom_rule)

        # Case 3: Decorator factory usage: @player_registry.register(...) or @player_registry.register(rule=...)
        custom_rule = rule or (rule_or_cls if isinstance(rule_or_cls, (str, re.Pattern)) else None)

        def decorator(cls: type[BasePlayer]) -> type[BasePlayer]:
            return _register_class(cls, custom_rule)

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

    async def extract(
        self,
        url: str,
        http: Optional[httpx.AsyncClient] = None,
        context: Optional[dict[str, Any]] = None,
        *,
        client: Optional[httpx.AsyncClient] = None,
        **kwargs: Any,
    ) -> Videos:
        """Resolve player extractor and asynchronously extract Videos."""
        actual_http = http or client
        if actual_http is None:
            raise TypeError("extract() missing required argument: 'http'")

        player_cls = self.resolve(url)
        player = player_cls()
        return await player.extract(url, actual_http, context=context, **kwargs)

    # Aliases
    async_extract = extract
    a_extract = extract


player_registry = PlayerRegistry()
default_registry = player_registry

register: Callable[..., Any] = player_registry.register
unregister: Callable[[type[BasePlayer]], bool] = player_registry.unregister
resolve: Callable[[str], type[BasePlayer]] = player_registry.resolve


async def extract(
    url: str,
    http: Optional[httpx.AsyncClient] = None,
    context: Optional[dict[str, Any]] = None,
    *,
    client: Optional[httpx.AsyncClient] = None,
    **kwargs: Any,
) -> Videos:
    """Module-level helper to resolve player and extract Videos."""
    return await player_registry.extract(url, http=http, context=context, client=client, **kwargs)


async_extract = extract
a_extract = extract

__all__ = [
    "PlayerRegistry",
    "player_registry",
    "default_registry",
    "register",
    "unregister",
    "resolve",
    "extract",
    "async_extract",
    "a_extract",
]
