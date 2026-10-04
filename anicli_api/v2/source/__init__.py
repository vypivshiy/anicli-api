from __future__ import annotations

from __future__ import annotations

from anicli_api.v2.source.animego import AnimeGo, SyncAnimeGo
from anicli_api.v2.source.animevost import AnimeVost, SyncAnimeVost
from anicli_api.v2.source.base import (
    BaseProvider,
    SupportsOngoing,
    SupportsShikimori,
)
from anicli_api.v2.source.registry import (
    ProviderRegistry,
    get_provider,
    list_providers,
    provider_registry,
)

__all__ = [
    "BaseProvider",
    "SupportsOngoing",
    "SupportsShikimori",
    "ProviderRegistry",
    "provider_registry",
    "get_provider",
    "list_providers",
    "AnimeGo",
    "SyncAnimeGo",
    "AnimeVost",
    "SyncAnimeVost",
]

