"""Провайдеры аниме-каталогов с ленивым импортом классов."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .aniliberty import Aniliberty
    from .animego import AnimeGo
    from .animevost import AnimeVost
    from .base import BaseProvider

__all__ = (
    "Aniliberty",
    "AnimeGo",
    "AnimeVost",
    "BaseProvider",
)

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "Aniliberty": (".aniliberty", "Aniliberty"),
    "AnimeGo": (".animego", "AnimeGo"),
    "AnimeVost": (".animevost", "AnimeVost"),
    "BaseProvider": (".base", "BaseProvider"),
}


def __getattr__(name: str) -> Any:
    """Лениво загружает класс провайдера при первом обращении к атрибуту пакета."""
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
