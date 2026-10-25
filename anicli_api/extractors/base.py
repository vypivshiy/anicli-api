"""Базовый класс и контракты экстракторов сторонних видеоплееров."""

from __future__ import annotations

from abc import abstractmethod
import re
from typing import Any, ClassVar
from typing_extensions import TypeVar

from httpx2 import AsyncClient

from ..exceptions import APIExtractorError
from ..models import MaybeUrl, Source, SourceTarget, TExtra, Video
from ._parsers.sscgen_runtime import Err, Ok, TransportErr

_T = TypeVar("_T")


class VideoExtractor:
    """Абстрактный базовый класс экстрактора прямых видеопотоков из стороннего видеоплеера."""

    URL_PATTERN: ClassVar[re.Pattern[str]]
    """Регулярное выражение для определения поддержки URL данного видеоплеера."""

    def __init__(self, client: AsyncClient) -> None:
        """Инициализирует видео-экстрактор с асинхронным HTTP-клиентом.

        Args:
            client (AsyncClient): HTTP-клиент для выполнения запросов к видеоплееру.
        """
        self.client = client

    @classmethod
    def suitable(cls, url: MaybeUrl) -> bool:
        """Проверяет, поддерживается ли указанный URL данным видео-экстрактором.

        Args:
            url (MaybeUrl): HTTP/HTTPS ссылка на страницу видеоплеера или `None`.

        Returns:
            bool: `True`, если URL поддерживается экстрактором, иначе `False`.
        """
        pattern = getattr(cls, "URL_PATTERN", None)
        if not url or pattern is None:
            return False
        if isinstance(pattern, re.Pattern):
            return pattern.search(url) is not None
        return bool(re.search(pattern, url))

    def _unwrap(self, result: Ok[_T] | Err[Any]) -> _T:
        """Возвращает успешное значение ответа парсера или выбрасывает `APIExtractorError`."""
        if result.is_ok:
            return result.value
        if isinstance(result, TransportErr) or hasattr(result, "cause"):
            cause = getattr(result, "cause", "")
            raise APIExtractorError(f"[{self.__class__.__name__}] Transport error: {cause}")
        raise APIExtractorError(
            f"[{self.__class__.__name__}] Extractor API error (HTTP {result.status}): {result.value!r}"
        )

    def _normalize_source(
        self,
        source: SourceTarget[TExtra],
        *,
        require_url: bool = True,
    ) -> Source[TExtra]:
        """Валидирует и приводит входной `source` к объекту `Source`."""
        if isinstance(source, str):
            if not self.suitable(source):
                raise APIExtractorError(f"URL {source!r} is not supported by extractor {self.__class__.__name__}")
            return Source(title=self.__class__.__name__, url=source)
        if isinstance(source, Source):
            if require_url and not source.url:
                raise APIExtractorError(f"[{self.__class__.__name__}] Source {source!r} does not contain a player URL")
            if source.url and not self.suitable(source.url):
                raise APIExtractorError(f"URL {source.url!r} is not supported by extractor {self.__class__.__name__}")
            return source
        raise APIExtractorError(f"Unsupported source type: {type(source)!r}")

    @abstractmethod
    async def extract(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        """Извлекает список прямых видеопотоков из источника или URL страницы плеера.

        Args:
            source (SourceTarget[Any]): Объект `Source` или прямая ссылка на страницу видеоплеера.

        Returns:
            list[Video[Any]]: Список доступных видеопотоков с разрешением и заголовками для плеера.

        Raises:
            APIExtractorError: Если видео недоступно или не удалось извлечь ссылки на поток.
        """
