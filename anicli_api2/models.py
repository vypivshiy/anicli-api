"""Модели данных (DTO) и типовые алиасы для ``anicli_api2``.

Все модели представляют собой неизменяемые (``frozen=True, slots=True``) датаклассы,
не содержащие состояния HTTP-клиента или сетевой логики. Для типобезопасной передачи
сырых ответов API или промежуточных параметров между шагами конвейера каждая модель
параметризуется ковариантным дженериком :data:`TExtra` (обычно ``TypedDict``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Generic, Mapping, Optional, TypeAlias, cast
from typing_extensions import TypeVar

TExtra = TypeVar("TExtra", bound=Mapping[str, Any], covariant=True, default=Any)
"""Ковариантный параметр типа для поля ``extra`` в DTO.

По умолчанию равен ``Any``, что позволяет использовать модели без явного указания
типа (например, ``Anime`` вместо ``Anime[Any]``). В конкретных провайдерах и
экстракторах рекомендуется передавать ``TypedDict`` для сохранения автодополнения
и статической проверки типов в ``mypy``.
"""

HttpUrl: TypeAlias = str
"""Полный HTTP/HTTPS URL (например, ссылка на страницу тайтла или iframe плеера).

Используется в сигнатурах для разграничения внешних веб-ссылок и внутренних
идентификаторов (``id``, ``slug``).
"""

MaybeUrl: TypeAlias = Optional[HttpUrl]
"""Опциональный HTTP/HTTPS URL (``HttpUrl | None``).

Применяется в полях DTO, где внешняя ссылка может отсутствовать (например,
в API-only провайдерах со встроенными потоками), а также в методах ``suitable()``.
"""


@dataclass(frozen=True, slots=True)
class SearchItem(Generic[TExtra]):
    """Карточка результата поиска в каталоге провайдера.

    Attributes:
        id: Внутренний идентификатор тайтла в провайдере (числовой ID в виде строки
            или URL slug страницы).
        title: Название тайтла (предпочтительно на русском языке, если доступно).
        url: Полный HTTP/HTTPS URL веб-страницы тайтла или ``None``, если провайдер
            работает только через API без публичных веб-страниц.
        thumbnail: URL изображения постера/превью или ``None``.
        extra: Словарь с дополнительными данными провайдера (например, полный JSON
            объект релиза в API-only источниках для создания :class:`Anime` без
            повторного сетевого запроса).
    """

    id: str
    title: str
    url: MaybeUrl = None
    thumbnail: MaybeUrl = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))

    def __str__(self) -> str:
        return self.title


@dataclass(frozen=True, slots=True)
class OngoingItem(Generic[TExtra]):
    """Карточка недавно вышедшего или обновлённого релиза (онгоинга).

    Attributes:
        id: Внутренний идентификатор тайтла в провайдере (числовой ID в виде строки
            или URL slug страницы).
        title: Название тайтла.
        url: Полный HTTP/HTTPS URL веб-страницы тайтла или ``None``.
        thumbnail: URL изображения постера/превью или ``None``.
        extra: Словарь с дополнительными данными провайдера (например, номер вышедшей
            серии, название озвучки или сырой JSON релиза).
    """

    id: str
    title: str
    url: MaybeUrl = None
    thumbnail: MaybeUrl = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))

    def __str__(self) -> str:
        return self.title


@dataclass(frozen=True, slots=True)
class Anime(Generic[TExtra]):
    """Полная карточка аниме-тайтла с метаданными релиза.

    Attributes:
        id: Внутренний идентификатор тайтла в провайдере, используемый для запроса
            списка эпизодов в ``get_episodes()``.
        title: Основное название тайтла.
        url: Полный HTTP/HTTPS URL страницы тайтла или ``None``.
        thumbnail: URL постера тайтла или ``None``.
        description: Синопсис (описание) тайтла или ``None``, если описание отсутствует
            либо SSR-страница была недоступна и сработал graceful fallback.
        extra: Словарь с дополнительными метаданными провайдера (например, ``raw_json``
            из ``application/ld+json``, зашифрованный плейлист плеера или полный ответ API).
    """

    id: str
    title: str
    url: MaybeUrl = None
    thumbnail: MaybeUrl = None
    description: Optional[str] = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))

    def __str__(self) -> str:
        return f"Anime(title={self.title})"


@dataclass(frozen=True, slots=True)
class Episode(Generic[TExtra]):
    """Отдельная серия (или фильм) аниме-тайтла.

    Attributes:
        ordinal: Порядковый номер серии (начиная с 1; для полнометражных фильмов
            обычно 1 или 0 в зависимости от источника).
        title: Название серии (или стандартная подпись вида ``'Episode 1'`` / ``'Серия 1'``,
            если источник не хранит индивидуальные названия эпизодов).
        id: Внутренний идентификатор серии в API провайдера или ``None``, если
            источник не использует отдельные ID серий (например, отдаёт готовый плейлист).
        extra: Словарь с контекстом серии (доступные дабберы, предзагруженные ссылки
            на плееры или сырой JSON эпизода).
    """

    ordinal: int
    title: str
    id: Optional[str] = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))

    def __str__(self) -> str:
        return f"Episode(ordinal={self.ordinal}, title={self.title})"


@dataclass(frozen=True, slots=True)
class Source(Generic[TExtra]):
    """Вариант просмотра серии (связка озвучки/субтитров и источника видео).

    Представляет либо ссылку на сторонний встроенный видеоплеер (Kodik, Aniboom,
    Sibnet и др.), либо контейнер с прямыми потоками собственного CDN провайдера.

    Attributes:
        title: Отображаемое имя источника — название студии озвучки/субтитров
            или имя видеохостинга (если озвучка единственная).
        url: HTTP/HTTPS URL на embed-страницу стороннего видеоплеера или ``None``,
            если провайдер отдаёт собственные видеопотоки напрямую через ``extra``.
        id: Внутренний идентификатор варианта просмотра/провайдера плеера или ``None``.
        headers: HTTP-заголовки (например, ``Referer``), которые необходимо передать
            при обращении к ``url`` в :class:`~anicli_api2.extractors.base.VideoExtractor`.
        cookies: HTTP-cookies, необходимые для запроса к ``url`` в видео-экстракторе.
        extra: Дополнительные параметры извлечения (например, ``vk_id`` / ``pub`` / ``aggr``
            для CdnVideoHub или прямые HLS/MP4 ссылки для API-only провайдеров).
    """

    title: str
    url: MaybeUrl = None
    id: Optional[str] = None
    headers: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))


@dataclass(frozen=True, slots=True)
class Video(Generic[TExtra]):
    """Прямой медиапоток, готовый для передачи в медиаплеер (mpv, VLC, ffmpeg и др.).

    Attributes:
        url: Прямая HTTP/HTTPS ссылка на видеофайл или манифест потока.
        quality: Разрешение видео по короткой стороне в пикселях
            (например, ``360``, ``480``, ``720``, ``1080``, ``2048``, ``4096``).
        format: Формат контейнера или протокола потоковой передачи
            (например, ``'m3u8'``, ``'mpd'``, ``'mp4'``, ``'webm'``).
        headers: HTTP-заголовки (``Referer``, ``Origin``, ``User-Agent``,
            ``Accept-Language``), которые медиаплеер обязан передавать при запросе
            видеопотока во избежание ошибки HTTP 403 или ограничения скорости.
        audio_url: Прямая HTTP/HTTPS ссылка на внешнюю (раздельную) аудиодорожку
            для демультиплексированных HLS/DASH потоков или ``None``, если звук
            уже встроен в видеопоток.
        extra: Дополнительные метаданные потока (субтитры, таймкоды опенинга/эндинга и т.д.).
    """

    url: HttpUrl
    quality: int
    format: str
    headers: dict[str, str] = field(default_factory=dict)
    audio_url: MaybeUrl = None
    extra: TExtra = field(default_factory=lambda: cast(Any, {}))

    @property
    def type(self) -> str:
        """Алиас поля :attr:`format` для обратной совместимости со старым API."""
        return self.format

    def __str__(self) -> str:
        return f"[{self.quality}p] ({self.format}) {self.url}"


AnimeTarget: TypeAlias = SearchItem[TExtra] | OngoingItem[TExtra] | HttpUrl
"""Допустимая цель для вызова ``BaseProvider.get_anime(target)``.

Позволяет передавать как объекты :class:`SearchItem` и :class:`OngoingItem`,
полученные из ``search()`` / ``ongoing()``, так и прямую веб-ссылку :data:`HttpUrl`.
За счёт ковариантности :data:`TExtra` при различающихся типах ``extra`` у поиска
и онгоингов допускается запись ``AnimeTarget[TSearchExtra | TOngoingExtra]``.
"""

SourceTarget: TypeAlias = Source[TExtra] | HttpUrl
"""Допустимая цель для извлечения прямых видеопотоков в ``get_videos()`` и ``extract()``.

Принимает объект :class:`Source` (содержащий ``url``, ``headers``, ``cookies`` и ``extra``)
или прямую HTTP/HTTPS ссылку на страницу видеоплеера (:data:`HttpUrl`).
"""
