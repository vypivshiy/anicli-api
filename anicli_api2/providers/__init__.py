"""Реестр провайдеров аниме-каталогов с ленивой загрузкой модулей."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .animego import AnimeGo
    from .animevost import AnimeVost
    from .base import BaseProvider

__all__ = (
    "AnimeGo",
    "AnimeVost",
    "BaseProvider",
)

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "BaseProvider": (".base", "BaseProvider"),
    "AnimeGo": (".animego", "AnimeGo"),
    "AnimeVost": (".animevost", "AnimeVost"),
}


def __getattr__(name: str) -> Any:
    """Лениво импортирует и кеширует класс провайдера при первом обращении."""
    if name in _LAZY_IMPORTS:
        module_path, attr_name = _LAZY_IMPORTS[name]
        module = importlib.import_module(module_path, __package__)
        val = getattr(module, attr_name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    """Возвращает отсортированный список публичных атрибутов пакета."""
    return sorted(__all__)
