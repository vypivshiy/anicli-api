"""Базовый класс и контракты провайдеров каталогов аниме."""

from __future__ import annotations

from abc import abstractmethod
import re
from typing import Any, ClassVar
from urllib.parse import urlsplit
import warnings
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


class BaseProvider:
    """Абстрактный базовый класс провайдера аниме-каталога."""

    URL_PATTERN: ClassVar[re.Pattern[str]]
    """Регулярное выражение для валидации URL страницы тайтла в `suitable()`."""

    BASE_URL: ClassVar[str] = ""
    """Базовый URL сайта или API провайдера."""

    def __init__(
        self,
        client: AsyncClient | None = None,
        proxy: str | None = None,
        headers: dict[str, str] | None = None,
        cookies: dict[str, str] | None = None,
        verify: bool = True,
    ) -> None:
        """Инициализирует провайдер с переданным или новым асинхронным HTTP-клиентом.

        Args:
            client (AsyncClient | None): Внешний экземпляр HTTP-клиента (не закрывается при выходе из контекста).
            proxy (str | None): URL прокси-сервера (HTTP или SOCKS5) для нового клиента.
            headers (dict[str, str] | None): Пользовательские HTTP-заголовки для нового клиента.
            cookies (dict[str, str] | None): Начальные cookies для нового клиента.
            verify (bool): Проверять ли TLS-сертификаты при создании нового клиента.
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
        """Проверяет, относится ли переданный URL страницы тайтла к данному провайдеру.

        Args:
            url (MaybeUrl): HTTP/HTTPS ссылка для проверки или `None`.

        Returns:
            bool: `True`, если URL принадлежит данному провайдеру, иначе `False`.
        """
        pattern = getattr(cls, "URL_PATTERN", None)
        if not url or pattern is None:
            return False
        if isinstance(pattern, re.Pattern):
            return pattern.search(url) is not None
        return re.search(pattern, url) is not None

    def _unwrap(self, result: Ok[_T] | Err[Any]) -> _T:
        """Возвращает успешное значение ответа парсера или выбрасывает `APIProviderError`."""
        if result.is_ok:
            return result.value
        if isinstance(result, TransportErr) or hasattr(result, "cause"):
            cause = getattr(result, "cause", "")
            raise APIProviderError(f"[{self.__class__.__name__}] Transport error: {cause}")
        raise APIProviderError(f"[{self.__class__.__name__}] API error (HTTP {result.status}): {result.value!r}")

    def _extract_id_from_url(self, url: HttpUrl) -> str:
        """Извлекает строковый идентификатор или slug тайтла из URL страницы."""
        path = urlsplit(url).path.rstrip("/")
        return path.rsplit("/", 1)[-1] if path else url

    def _normalize_target(self, target: AnimeTarget[TExtra]) -> SearchItem[TExtra] | OngoingItem[TExtra]:
        """Валидирует и приводит входной `target` к объекту карточки каталога."""
        if isinstance(target, (SearchItem, OngoingItem)):
            return target
        if isinstance(target, str):
            if not self.suitable(target):
                raise APIProviderError(f"URL {target!r} is not supported by provider {self.__class__.__name__}")
            item_id = self._extract_id_from_url(target)
            return SearchItem(id=item_id, title=item_id, url=target)
        raise APIProviderError(f"Unsupported target type: {type(target)!r}")

    @abstractmethod
    async def search(self, query: str) -> list[SearchItem[Any]]:
        """Выполняет поиск аниме-тайтлов по текстовому запросу.

        Args:
            query (str): Поисковая подстрока.

        Returns:
            list[SearchItem[Any]]: Список найденных карточек тайтлов (пустой список, если ничего не найдено).

        Raises:
            APIProviderError: При сетевом сбое, блокировке или ошибке разбора ответа.
        """

    @abstractmethod
    async def ongoing(self) -> list[OngoingItem[Any]]:
        """Возвращает список текущих онгоингов или последних обновлений каталога.

        Returns:
            list[OngoingItem[Any]]: Список карточек недавно обновлённых релизов.

        Raises:
            APIProviderError: При сетевом сбое, блокировке или ошибке разбора ответа.
        """

    @abstractmethod
    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[Any]:
        """Возвращает полную карточку аниме-тайтла по элементу каталога или прямой ссылке.

        Args:
            target (AnimeTarget[Any]): Карточка `SearchItem`, `OngoingItem` или URL страницы тайтла.

        Returns:
            Anime[Any]: Полная карточка тайтла с метаданными релиза.

        Raises:
            APIProviderError: Если тайтл недоступен, URL не поддерживается или произошла ошибка разбора.
        """

    @abstractmethod
    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[Any]]:
        """Возвращает список вышедших серий для указанного аниме-тайтла.

        Args:
            anime (Anime[Any]): Объект тайтла, полученный из `get_anime()`.

        Returns:
            list[Episode[Any]]: Список доступных серий, упорядоченных по номеру (пустой список для анонсов).

        Raises:
            APIProviderError: При ошибке получения или разбора списка серий.
        """

    @abstractmethod
    async def get_sources(self, episode: Episode[Any]) -> list[Source[Any]]:
        """Возвращает список вариантов просмотра (озвучек и плееров) для выбранной серии.

        Args:
            episode (Episode[Any]): Объект серии, полученный из `get_episodes()`.

        Returns:
            list[Source[Any]]: Список доступных источников видео для данной серии.

        Raises:
            APIProviderError: При ошибке получения списка озвучек или видеоплееров.
        """

    @classmethod
    def _find_extractor(cls, url: MaybeUrl) -> type[extractors.VideoExtractor] | None:
        """Возвращает подходящий класс `VideoExtractor` для указанного URL или `None`."""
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
        """Извлекает прямые медиапотоки из выбранного источника или URL плеера.

        Args:
            source (SourceTarget[Any]): Объект `Source` из `get_sources()` или URL страницы плеера.

        Returns:
            list[Video[Any]]: Список прямых видеопотоков в доступных разрешениях и форматах.

        Raises:
            APIExtractorError: Если не найден подходящий экстрактор или извлечение потоков завершилось ошибкой.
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
        if not self._owns_client:
            warnings.warn(
                f"{self.__class__.__name__} was initialized with an external AsyncClient; "
                "using 'async with' on the provider will not close the client on exit. "
                "Manage the client lifecycle with 'async with client:' instead.",
                UserWarning,
                stacklevel=2,
            )
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._owns_client:
            await self.client.aclose()
