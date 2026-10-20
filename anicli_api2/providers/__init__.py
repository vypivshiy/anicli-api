"""Реестр провайдеров аниме-каталогов ``anicli_api2`` с ленивой подгрузкой модулей."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .animego import AnimeGo
    from .base import BaseProvider
    from .sameband import SameBand

__all__ = (
    "AnimeGo",
    "BaseProvider",
    "SameBand",
)

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "BaseProvider": (".base", "BaseProvider"),
    "AnimeGo": (".animego", "AnimeGo"),
    "SameBand": (".sameband", "SameBand"),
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
