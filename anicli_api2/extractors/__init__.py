"""Пакет экстракторов сторонних видеоплееров (Kodik, Aniboom, Sibnet, Aksor, CdnVideoHub)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .aksor import Aksor
    from .aniboom import Aniboom
    from .base import VideoExtractor
    from .cdnvideohub import CdnVideoHub
    from .kodik import Kodik
    from .sibnet import Sibnet

__all__ = (
    "Aksor",
    "Aniboom",
    "CdnVideoHub",
    "Kodik",
    "Sibnet",
    "VideoExtractor",
)

_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    "VideoExtractor": (".base", "VideoExtractor"),
    "Aksor": (".aksor", "Aksor"),
    "Aniboom": (".aniboom", "Aniboom"),
    "CdnVideoHub": (".cdnvideohub", "CdnVideoHub"),
    "Kodik": (".kodik", "Kodik"),
    "Sibnet": (".sibnet", "Sibnet"),
}


def __getattr__(name: str) -> Any:
    """Лениво импортирует класс видео-экстрактора при первом обращении к атрибуту пакета."""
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
