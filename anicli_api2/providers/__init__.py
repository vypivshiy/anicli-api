"""Провайдеры аниме-каталогов с ленивым импортом классов."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .aniliberty import Aniliberty
    from .animego import AnimeGo
    from .animelib import AnimeLib
    from .animevost import AnimeVost
    from .base import BaseProvider
    from .dreamerscast import DreamersCast
    from .hdrezka import HdRezka
    from .sameband import SameBand
    from .yummy_anime import YummyAnime

__all__ = (
    "Aniliberty",
    "AnimeGo",
    "AnimeLib",
    "AnimeVost",
    "BaseProvider",
    "DreamersCast",
    "HdRezka",
    "SameBand",
    "YummyAnime",
)

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "Aniliberty": (".aniliberty", "Aniliberty"),
    "AnimeGo": (".animego", "AnimeGo"),
    "AnimeLib": (".animelib", "AnimeLib"),
    "AnimeVost": (".animevost", "AnimeVost"),
    "BaseProvider": (".base", "BaseProvider"),
    "DreamersCast": (".dreamerscast", "DreamersCast"),
    "HdRezka": (".hdrezka", "HdRezka"),
    "SameBand": (".sameband", "SameBand"),
    "YummyAnime": (".yummy_anime", "YummyAnime"),
}


def __getattr__(name: str) -> Any:
    """Лениво импортирует и кэширует класс провайдера при первом обращении к атрибуту пакета.

    Args:
        name: Имя экспортируемого атрибута.

    Returns:
        Класс провайдера или базовый класс :class:`BaseProvider`.

    Raises:
        AttributeError: Если атрибут с указанным именем не зарегистрирован.
    """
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
