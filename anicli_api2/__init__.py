"""Корневой пакет ``anicli_api2``: модели данных (DTO), типовые алиасы и исключения."""

from .exceptions import APIError, APIExtractorError, APIProviderError
from .models import (
    Anime,
    AnimeTarget,
    Episode,
    HttpUrl,
    MaybeUrl,
    OngoingItem,
    SearchItem,
    Source,
    SourceTarget,
    TExtra,
    Video,
)

__all__ = (
    "APIError",
    "APIExtractorError",
    "APIProviderError",
    "Anime",
    "AnimeTarget",
    "Episode",
    "HttpUrl",
    "MaybeUrl",
    "OngoingItem",
    "SearchItem",
    "Source",
    "SourceTarget",
    "TExtra",
    "Video",
)
