"""Базовый класс и контракты провайдеров каталогов аниме."""

from __future__ import annotations

from abc import abstractmethod
import re
from re import Pattern
from typing import Any, ClassVar, TypeAlias
from urllib.parse import urlsplit
from typing_extensions import TypeVar

from httpx2 import AsyncClient

from .. import extractors
from ..exceptions import APIExtractorError, APIProviderError
from ..http import new_client
from ..models import (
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
from ._parsers.sscgen_runtime import Err, Ok, TransportErr

_T = TypeVar("_T")

# Алиас для обратной совместимости существующих модулей провайдеров
ANIME_URL: TypeAlias = HttpUrl


class BaseProvider:
    """Абстрактный базовый класс провайдера аниме-каталога (сайта или REST API).

    Определяет единый асинхронный 4-шаговый конвейер получения медиапотоков:
    ``search() / ongoing() -> get_anime() -> get_episodes() -> get_sources() -> get_videos()``.

    Поддерживает два режима работы с HTTP-клиентом:
    1. **Собственный клиент (owned)**: если ``client`` не передан в ``__init__``,
       создаётся новый экземпляр ``httpx2.AsyncClient`` через :func:`~anicli_api2.http.new_client`
       с настроенным :class:`~anicli_api2.http.RetryTransport`. При выходе из блока
       ``async with`` такой клиент закрывается автоматически.
    2. **Внешний клиент (borrowed)**: если передан готовый ``client``, провайдер
       использует его без модификации и **не закрывает** при выходе из ``async with``.

    Attributes:
        URL_PATTERN: Регулярное выражение (скомпилированный ``Pattern[str]`` или строка)
            для проверки принадлежности HTTP/HTTPS ссылки на страницу тайтла данному
            провайдеру через :meth:`suitable`. Если провайдер не поддерживает резолв
            по веб-ссылкам, может оставаться ``None``.
        BASE_URL: Базовый URL (origin или корневой endpoint API) провайдера.
            Используется для сборки полных ссылок из относительных путей и формирования
            заголовка ``Referer``.
    """

    URL_PATTERN: ClassVar[str | Pattern[str] | None] = None
    """Регулярное выражение для валидации URL страницы тайтла в :meth:`suitable`."""

    BASE_URL: ClassVar[str] = ""
    """Базовый URL сайта или API провайдера (для конкатенации относительных путей и ``Referer``)."""

    def __init__(
        self,
        client: AsyncClient | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        cookies: dict[str, str] | None = None,
        verify: bool = True,
    ) -> None:
        """Инициализирует провайдер с переданным или новым ``httpx2.AsyncClient``.

        Args:
            client: Внешний экземпляр ``httpx2.AsyncClient``. Если передан, параметры
                ``proxy``, ``headers``, ``cookies``, ``verify`` игнорируются, а жизненный
                цикл клиента остаётся на вызывающем коде.
            proxy: URL прокси-сервера (HTTP/SOCKS5) для нового клиента.
            headers: Переопределение базовых HTTP-заголовков для нового клиента.
            cookies: Начальные cookies для нового клиента.
            verify: Проверять ли TLS-сертификаты при создании нового клиента.
        """
        self._owns_client = client is None
        self.client = client or new_client(
            proxy=proxy,
            headers=headers,
            cookies=cookies,
            verify=verify,
        )

    @classmethod
    def suitable(cls, url: MaybeUrl) -> bool:
        """Проверяет, относится ли переданный URL к данному провайдеру.

        Используется для роутинга прямых ссылок на страницы тайтлов (в стиле ``yt-dlp``)
        перед вызовом :meth:`get_anime`. Безопасно обрабатывает ``None`` и пустые строки.

        Args:
            url: HTTP/HTTPS ссылка для проверки или ``None``.

        Returns:
            ``True``, если :attr:`URL_PATTERN` задан и совпадает с ``url``, иначе ``False``.
        """
        if not url or cls.URL_PATTERN is None:
            return False
        if isinstance(cls.URL_PATTERN, Pattern):
            return cls.URL_PATTERN.search(url) is not None
        return re.search(cls.URL_PATTERN, url) is not None

    def _unwrap(self, result: Ok[_T] | Err[Any]) -> _T:
        """Распаковывает результат вызова сгенерированного ``sscgen`` REST-парсера.

        Позволяет избежать ручных проверок ``if not result.is_ok`` и вызовов ``cast()``
        в методах провайдера: при успешном ответе возвращает типизированный ``result.value``,
        а при ошибке автоматически выбрасывает :class:`~anicli_api2.exceptions.APIProviderError`.

        Args:
            result: Объект ``Ok[T]`` или ``Err`` (включая ``TransportErr`` и ``UnknownErr``)
                из сгенерированного модуля ``_parsers``.

        Returns:
            Распакованное и типизированное значение ``result.value``.

        Raises:
            APIProviderError: Если запрос завершился транспортной ошибкой или HTTP-статусом ошибки.
        """
        if result.is_ok:
            return result.value
        if isinstance(result, TransportErr) or hasattr(result, "cause"):
            cause = getattr(result, "cause", "")
            raise APIProviderError(f"[{self.__class__.__name__}] Transport error: {cause}")
        raise APIProviderError(
            f"[{self.__class__.__name__}] API error (HTTP {result.status}): {result.value!r}"
        )

    def _extract_id_from_url(self, url: HttpUrl) -> str:
        """Извлекает идентификатор или slug тайтла из веб-ссылки.

        По умолчанию возвращает последний непустой сегмент пути URL
        (например, ``'eksperimenty-leyn-1114'`` из
        ``'https://animego.me/anime/eksperimenty-leyn-1114'``).
        Провайдеры с нестандартной схемой URL могут переопределить этот метод.

        Args:
            url: Полный HTTP/HTTPS URL страницы тайтла.

        Returns:
            Извлечённый строковый идентификатор или slug.
        """
        path = urlsplit(url).path.rstrip("/")
        return path.rsplit("/", 1)[-1] if path else url

    def _normalize_target(
        self, target: AnimeTarget[TExtra]
    ) -> SearchItem[TExtra] | OngoingItem[TExtra]:
        """Приводит входной ``target`` к объекту карточки (:class:`SearchItem` или :class:`OngoingItem`).

        Избавляет реализации :meth:`get_anime` от написания веток ``isinstance(target, str)``:
        - если передан :class:`SearchItem` или :class:`OngoingItem`, возвращает его без изменений;
        - если передана строка :data:`HttpUrl`, проверяет её через :meth:`suitable` и оборачивает
          в :class:`SearchItem` с ``id``, извлечённым через :meth:`_extract_id_from_url`.

        Args:
            target: Объект :class:`SearchItem`, :class:`OngoingItem` или строка URL.

        Returns:
            Нормализованный объект :class:`SearchItem` или :class:`OngoingItem`, у которого
            гарантированно доступны поля ``id``, ``title``, ``url``, ``thumbnail``, ``extra``.

        Raises:
            APIProviderError: Если передана строка URL, не проходящая проверку :meth:`suitable`,
                либо объект неподдерживаемого типа.
        """
        if isinstance(target, (SearchItem, OngoingItem)):
            return target
        if isinstance(target, str):
            if not self.suitable(target):
                raise APIProviderError(
                    f"URL {target!r} is not supported by provider {self.__class__.__name__}"
                )
            item_id = self._extract_id_from_url(target)
            return SearchItem(id=item_id, title=item_id, url=target)
        raise APIProviderError(f"Unsupported target type: {type(target)!r}")

    @abstractmethod
    async def search(self, query: str) -> list[SearchItem[Any]]:
        """Выполняет поиск аниме-тайтлов по текстовому запросу.

        Note:
            Поведение поиска зависит от конкретного источника: некоторые сайты
            поддерживают поиск только на кириллице или требуют минимальную длину
            строки запроса (например, от 3–4 символов).

        Args:
            query: Поисковая подстрока.

        Returns:
            Список найденных карточек :class:`SearchItem`. Если по запросу ничего
            не найдено, возвращается пустой список ``[]``.

        Raises:
            APIProviderError: При сетевом сбое, блокировке или ошибке парсинга ответа.
        """
        pass

    @abstractmethod
    async def ongoing(self) -> list[OngoingItem[Any]]:
        """Возвращает список текущих онгоингов или последних обновлений каталога.

        Note:
            Во многих источниках этот метод парсит ленту недавних обновлений главной
            страницы, поэтому в выдачу могут попадать не только сезонные онгоинги,
            но и свежие релизы переозвучек старых тайтлов.

        Returns:
            Список карточек :class:`OngoingItem`.

        Raises:
            APIProviderError: При сетевом сбое, блокировке или ошибке парсинга ответа.
        """
        pass

    @abstractmethod
    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[Any]:
        """Возвращает полную карточку тайтла :class:`Anime` по элементу каталога или URL.

        Реализация в провайдерах зависит от архитектуры источника:
        - **SSR / гибридные провайдеры** (например, ``AnimeGo``, ``DreamersCast``):
          нормализуют ``target`` через :meth:`_normalize_target` и запрашивают страницу
          тайтла. Если SSR-страница недоступна из-за региональной блокировки (HTTP 403/404),
          но API списка серий работоспособен, провайдер должен вернуть fallback-объект
          :class:`Anime` с минимальными метаданными из ``target`` (graceful degradation).
        - **API-only провайдеры** (например, ``Aniliberty``, ``AnimeVost``):
          формируют :class:`Anime` напрямую из предзагруженных данных в ``target.extra``
          без лишнего HTTP-запроса, либо запрашивают API по извлечённому из URL идентификатору.

        Args:
            target: Карточка :class:`SearchItem`, :class:`OngoingItem` или прямая ссылка
                на страницу тайтла (:data:`HttpUrl`).

        Returns:
            Объект :class:`Anime` с метаданными и контекстом в ``extra``.

        Raises:
            APIProviderError: Если тайтл недоступен, URL не поддерживается провайдером
                или произошла ошибка парсинга.
        """
        pass

    @abstractmethod
    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[Any]]:
        """Возвращает список вышедших серий для указанного тайтла.

        Args:
            anime: Объект :class:`Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список объектов :class:`Episode`, упорядоченных по номеру серии (``ordinal``).
            Если у тайтла ещё нет доступных серий (например, анонс), возвращает ``[]``.

        Raises:
            APIProviderError: При ошибке запроса к API плейлиста или парсинга списка серий.
        """
        pass

    @abstractmethod
    async def get_sources(self, episode: Episode[Any]) -> list[Source[Any]]:
        """Возвращает список вариантов просмотра (озвучек и плееров) для выбранной серии.

        Args:
            episode: Объект :class:`Episode`, полученный из :meth:`get_episodes`.

        Returns:
            Список объектов :class:`Source`:
            - для сторонних видеоплееров ``Source.url`` содержит ссылку на embed-страницу;
            - для встроенных потоков API-only провайдеров ``Source.url`` равен ``None``,
              а данные потоков передаются в ``Source.extra``.

        Raises:
            APIProviderError: При ошибке получения списка плееров/озвучек.
        """
        pass

    @classmethod
    def _find_extractor(cls, url: MaybeUrl) -> type[extractors.VideoExtractor] | None:
        """Находит подходящий класс :class:`~anicli_api2.extractors.base.VideoExtractor` для ``url``.

        Перебирает зарегистрированные в :mod:`anicli_api2.extractors` экстракторы
        и возвращает первый класс, для которого ``suitable(url)`` истинно.

        Args:
            url: HTTP/HTTPS ссылка на embed-страницу плеера или ``None``.

        Returns:
            Подходящий подкласс :class:`~anicli_api2.extractors.base.VideoExtractor`
            или ``None``, если ни один экстрактор не поддерживает данный ``url``.
        """
        if not url:
            return None
        for name in extractors.__all__:
            if name == "VideoExtractor":
                continue
            extractor_cls: type[extractors.VideoExtractor] = getattr(extractors, name)
            if extractor_cls.suitable(url):
                return extractor_cls
        return None

    async def get_videos(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        """Извлекает прямые медиапотоки :class:`Video` из выбранного источника :class:`Source` или URL.

        Базовая реализация предназначена для провайдеров, использующих сторонние
        видеоплееры: она перебирает все зарегистрированные :class:`~anicli_api2.extractors.base.VideoExtractor`
        в пакете :mod:`anicli_api2.extractors`, находит подходящий через :meth:`_find_extractor`
        и делегирует ему вызов ``extract(source)``.

        Провайдеры с собственным внутренним CDN / API (где ``Source.url is None`` и потоки
        лежат в ``Source.extra``) **переопределяют** этот метод у себя.

        Args:
            source: Объект :class:`Source` из :meth:`get_sources` или прямая ссылка
                на embed-страницу стороннего плеера (:data:`HttpUrl`).

        Returns:
            Список доступных видеопотоков :class:`Video` в различных разрешениях и форматах.

        Raises:
            APIExtractorError: Если у ``Source`` отсутствует ``url`` (и провайдер не
                переопределил метод), если не найден подходящий :class:`VideoExtractor`
                или если извлечение видео завершилось ошибкой.
        """
        url = source.url if isinstance(source, Source) else source
        if not url:
            raise APIExtractorError(
                f"Source {source!r} does not contain an external player URL. "
                f"Provider {self.__class__.__name__} must override get_videos() for internal streams."
            )
        extractor_cls = self._find_extractor(url)
        if extractor_cls is not None:
            return await extractor_cls(self.client).extract(source)
        raise APIExtractorError(f"No suitable video extractor found for URL: {url}")

    async def __aenter__(self):
        """Вход в асинхронный контекстный менеджер; возвращает экземпляр провайдера."""
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        """Выход из асинхронного контекстного менеджера.

        Закрывает ``self.client`` только в том случае, если он был создан самим
        провайдером (``self._owns_client is True``). Внешне переданный клиент
        остаётся открытым.
        """
        if self._owns_client:
            await self.client.aclose()
