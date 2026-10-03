from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from anicli_api.v2.exceptions import SourceNotFoundError
from anicli_api.v2.source.animego import AnimeGo, SyncAnimeGo
from anicli_api.v2.source.animevost import AnimeVost, SyncAnimeVost


@dataclass
class SourceMetadata:
    """Metadata and capabilities descriptor for a registered v2 anime source."""

    name: str
    title: str
    supports_shikimori: bool
    supports_ongoing: bool
    async_cls: type
    sync_cls: type
    description: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize metadata descriptor to dictionary."""
        return {
            "name": self.name,
            "title": self.title,
            "supports_shikimori": self.supports_shikimori,
            "supports_ongoing": self.supports_ongoing,
            "async_cls": self.async_cls.__name__,
            "sync_cls": self.sync_cls.__name__,
            "description": self.description,
        }


class _SourceCatalog(dict[str, SourceMetadata]):
    """Catalog mapping source identifiers to SourceMetadata with case-insensitivity."""

    def __getitem__(self, key: str) -> SourceMetadata:
        norm_key = key.strip().lower()
        if super().__contains__(norm_key):
            return super().__getitem__(norm_key)
        raise SourceNotFoundError(f"Source '{key}' not found in registry", source=key)

    def __contains__(self, key: object) -> bool:
        if isinstance(key, str):
            return super().__contains__(key.strip().lower())
        return super().__contains__(key)

    def get(self, key: str, default: Any = None) -> Any:  # type: ignore[override]
        norm_key = key.strip().lower()
        if super().__contains__(norm_key):
            return super().__getitem__(norm_key)
        return default


SOURCES: dict[str, SourceMetadata] = _SourceCatalog(
    {
        "animevost": SourceMetadata(
            name="animevost",
            title="AnimeVost",
            supports_shikimori=False,
            supports_ongoing=True,
            async_cls=AnimeVost,
            sync_cls=SyncAnimeVost,
            description="AnimeVost REST API extractor",
        ),
        "animego": SourceMetadata(
            name="animego",
            title="AnimeGo",
            supports_shikimori=True,
            supports_ongoing=True,
            async_cls=AnimeGo,
            sync_cls=SyncAnimeGo,
            description="AnimeGo HTML/JSON extractor with Kodik player integration",
        ),
    }
)

# Convenient alias matching central source catalog specification
sources = SOURCES


def get_source_metadata(name: str) -> SourceMetadata:
    """Retrieve metadata descriptor for a registered source by name."""
    if name not in SOURCES:
        raise SourceNotFoundError(f"Source '{name}' not found in registry", source=name)
    return SOURCES[name]


def get_source(name: str, *, sync: bool = False) -> type:
    """Retrieve source client class (sync or async) by name."""
    meta = get_source_metadata(name)
    return meta.sync_cls if sync else meta.async_cls


def list_sources() -> list[SourceMetadata]:
    """Return a list of all registered source metadata descriptors."""
    return list(SOURCES.values())


__all__ = [
    "SourceMetadata",
    "SOURCES",
    "sources",
    "get_source",
    "get_source_metadata",
    "list_sources",
]
