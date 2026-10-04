from __future__ import annotations

from typing import Callable, Optional, TypeVar, Union

from anicli_api.v2.exceptions import ProviderNotFoundError
from anicli_api.v2.source.base import BaseProvider

T = TypeVar("T", bound=type[BaseProvider])


class ProviderRegistry:
    """Central registry for discovering and resolving anime catalog providers."""

    def __init__(self) -> None:
        self._providers: dict[str, type[BaseProvider]] = {}

    def register(
        self,
        name: Optional[Union[str, T]] = None,
        cls: Optional[T] = None,
    ) -> Union[T, Callable[[T], T]]:
        """Decorator or method to register a provider class."""
        if isinstance(name, type) and cls is None:
            # Used as bare decorator: @provider_registry.register
            target_cls = name
            provider_name = getattr(target_cls, "name", None) or target_cls.__name__.lower()
            self._providers[provider_name.strip().lower()] = target_cls
            return target_cls

        if cls is not None:
            # Used as direct call: provider_registry.register("name", Cls)
            provider_name = str(name) if name is not None else (getattr(cls, "name", None) or cls.__name__.lower())
            self._providers[provider_name.strip().lower()] = cls
            return cls

        # Used with arguments: @provider_registry.register(name="animevost")
        def decorator(target_cls: T) -> T:
            provider_name = str(name) if name is not None else (getattr(target_cls, "name", None) or target_cls.__name__.lower())
            norm_name = provider_name.strip().lower()
            self._providers[norm_name] = target_cls
            return target_cls

        return decorator

    def get_provider(self, name: str) -> type[BaseProvider]:
        """Get a provider class by its registered name (case-insensitive)."""
        norm_name = name.strip().lower()
        if norm_name in self._providers:
            return self._providers[norm_name]
        raise ProviderNotFoundError(f"Provider '{name}' not found in registry", provider=name)

    def list_providers(self) -> list[str]:
        """List all registered provider names."""
        return list(self._providers.keys())

    def __contains__(self, name: object) -> bool:
        if isinstance(name, str):
            return name.strip().lower() in self._providers
        return False

    def __getitem__(self, name: str) -> type[BaseProvider]:
        return self.get_provider(name)

    def __len__(self) -> int:
        return len(self._providers)


provider_registry = ProviderRegistry()
get_provider = provider_registry.get_provider
list_providers = provider_registry.list_providers

__all__ = [
    "ProviderRegistry",
    "provider_registry",
    "get_provider",
    "list_providers",
]
