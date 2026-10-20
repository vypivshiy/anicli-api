"""Пакет провайдеров аниме-каталогов ``anicli_api2``.

Использует ленивый импорт (PEP 562 ``__getattr__``), чтобы обращение к отдельному
провайдеру не приводило к загрузке всех остальных парсеров и схем.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .animego import AnimeGo
    from .base import BaseProvider
    from .hdrezka import HdRezka

__all__ = (
    "AnimeGo",
    "BaseProvider",
    "HdRezka",
)

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "BaseProvider": (".base", "BaseProvider"),
    "AnimeGo": (".animego", "AnimeGo"),
    "HdRezka": (".hdrezka", "HdRezka"),
}


def __getattr__(name: str) -> Any:
    """Динамически импортирует класс провайдера при первом обращении к атрибуту пакета."""
    if name in _LAZY_IMPORTS:
        module_path, attr_name = _LAZY_IMPORTS[name]
        module = importlib.import_module(module_path, __package__)
        val = getattr(module, attr_name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    """Возвращает отсортированный список публичных экспортов пакета."""
    return sorted(__all__)

