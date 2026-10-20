"""Пакет провайдеров аниме-каталогов для ``anicli_api2``.

Использует ленивый импорт модулей через ``__getattr__`` (PEP 562) для ускорения
инициализации пакета и динамического обнаружения провайдеров.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .animego import AnimeGo
    from .base import BaseProvider
    from .dreamerscast import DreamersCast

__all__ = (
    "AnimeGo",
    "BaseProvider",
    "DreamersCast",
)

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "BaseProvider": (".base", "BaseProvider"),
    "AnimeGo": (".animego", "AnimeGo"),
    "DreamersCast": (".dreamerscast", "DreamersCast"),
}


def __getattr__(name: str) -> Any:
    """Лениво импортирует и кэширует класс провайдера при первом обращении."""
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
