"""Модели данных (DTO) и типовые алиасы для `anicli_api`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Generic, Mapping, Optional, TypeAlias, cast
from typing_extensions import TypeVar

TExtra = TypeVar("TExtra", bound=Mapping[str, Any], covariant=True, default=Any)
"""Ковариантный параметр типа для поля `extra` в моделях данных."""

HttpUrl: TypeAlias = str
"""Полный HTTP/HTTPS URL ресурса."""

MaybeUrl: TypeAlias = Optional[HttpUrl]
"""Опциональный HTTP/HTTPS URL (`HttpUrl | None`)."""


@dataclass(frozen=True, slots=True)
class SearchItem(Generic[TExtra]):
    """Карточка результата поиска в каталоге провайдера."""

    id: str
    title: str
    url: MaybeUrl = None
    thumbnail: MaybeUrl = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))
    """Дополнительные данные провайдера, передаваемые между шагами конвейера."""

    def __str__(self) -> str:
        return self.title


@dataclass(frozen=True, slots=True)
class OngoingItem(Generic[TExtra]):
    """Карточка недавно вышедшего или обновлённого релиза (онгоинга)."""

    id: str
    title: str
    url: MaybeUrl = None
    thumbnail: MaybeUrl = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))
    """Дополнительные метаданные онгоинга (номер серии, озвучка или сырой ответ API)."""

    def __str__(self) -> str:
        return self.title


@dataclass(frozen=True, slots=True)
class Anime(Generic[TExtra]):
    """Полная карточка аниме-тайтла с метаданными релиза."""

    id: str
    title: str
    url: MaybeUrl = None
    thumbnail: MaybeUrl = None
    description: Optional[str] = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))
    """Дополнительные метаданные тайтла от провайдера."""

    def __str__(self) -> str:
        return f"Anime(title={self.title})"


@dataclass(frozen=True, slots=True)
class Episode(Generic[TExtra]):
    """Отдельная серия или фильм аниме-тайтла."""

    ordinal: int
    """Порядковый номер серии (начиная с 1)."""
    title: str
    id: Optional[str] = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))
    """Контекст серии (доступные озвучки, ссылки на плееры или сырой ответ API)."""

    def __str__(self) -> str:
        return f"Episode(ordinal={self.ordinal}, title={self.title})"


@dataclass(frozen=True, slots=True)
class Source(Generic[TExtra]):
    """Вариант просмотра серии (связка озвучки/субтитров и видеоплеера)."""

    title: str
    url: MaybeUrl = None
    """URL embed-страницы внешнего видеоплеера или `None` для встроенных потоков."""
    id: Optional[str] = None
    headers: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))
    """Дополнительные параметры извлечения видеопотоков."""


@dataclass(frozen=True, slots=True)
class Video(Generic[TExtra]):
    """Прямой медиапоток, готовый для передачи в медиаплеер."""

    url: HttpUrl
    quality: int
    """Разрешение видео по короткой стороне в пикселях (например, 360, 720, 1080)."""
    format: str
    """Формат контейнера или протокола потока ('m3u8', 'mpd', 'mp4', 'webm')."""
    headers: dict[str, str] = field(default_factory=dict)
    audio_url: MaybeUrl = None
    """URL внешней аудиодорожки для демультиплексированных потоков или `None`."""
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))
    """Дополнительные метаданные медиапотока."""

    @property
    def type(self) -> str:
        """Алиас поля `format` для обратной совместимости."""
        return self.format

    def __str__(self) -> str:
        return f"[{self.quality}p] ({self.format}) {self.url}"


AnimeTarget: TypeAlias = SearchItem[TExtra] | OngoingItem[TExtra] | HttpUrl
"""Допустимая цель для `BaseProvider.get_anime()` — карточка каталога или URL тайтла."""

SourceTarget: TypeAlias = Source[TExtra] | HttpUrl
"""Допустимая цель для `get_videos()` и `extract()` — объект `Source` или URL плеера."""
