"""Базовый класс и контракты экстракторов сторонних видеоплееров."""

from __future__ import annotations

from abc import abstractmethod
import re
from re import Pattern
from typing import Any, ClassVar
from typing_extensions import TypeVar

from httpx2 import AsyncClient

from ..exceptions import APIExtractorError
from ..models import MaybeUrl, Source, SourceTarget, TExtra, Video
from ._parsers.sscgen_runtime import Err, Ok, TransportErr

_T = TypeVar("_T")


class VideoExtractor:
    """Абстрактный базовый класс декодера стороннего видеоплеера (Kodik, Aniboom, Sibnet и др.).

    Отвечает за разрешение embed-ссылки плеера или объекта :class:`~anicli_api2.models.Source`
    в список прямых потоков :class:`~anicli_api2.models.Video` (HLS ``.m3u8``, DASH ``.mpd``,
    ``.mp4``) с необходимыми для воспроизведения HTTP-заголовками.

    Экземпляр ``VideoExtractor`` не владеет жизненным циклом ``AsyncClient`` — он принимает
    клиент от вызывающего :class:`~anicli_api2.providers.base.BaseProvider` (или внешнего кода)
    и выполняет все запросы с per-request заголовками и cookies из ``Source``, не мутируя
    состояние самого клиента.

    Attributes:
        URL_PATTERN: Регулярное выражение (скомпилированный ``Pattern[str]`` или строка)
            для сопоставления URL embed-страницы плеера в методе :meth:`suitable`.
    """

    URL_PATTERN: ClassVar[str | Pattern[str]]
    """Регулярное выражение для определения поддержки URL данного видеоплеера."""

    def __init__(self, client: AsyncClient) -> None:
        """Инициализирует видео-экстрактор с существующим асинхронным HTTP-клиентом.

        Args:
            client: Экземпляр ``httpx2.AsyncClient``, через который будут выполняться
                запросы к страницам и внутреннему API видеоплеера.
        """
        self.client = client

    @classmethod
    def suitable(cls, url: MaybeUrl) -> bool:
        """Проверяет, поддерживается ли указанный URL данным видео-экстрактором.

        Безопасно обрабатывает ``None`` и пустые строки (возвращает ``False``).

        Args:
            url: HTTP/HTTPS ссылка на страницу плеера или ``None``.

        Returns:
            ``True``, если ``url`` соответствует :attr:`URL_PATTERN`, иначе ``False``.
        """
        if not url:
            return False
        if isinstance(cls.URL_PATTERN, Pattern):
            return cls.URL_PATTERN.search(url) is not None
        return bool(re.search(cls.URL_PATTERN, url))

    def _unwrap(self, result: Ok[_T] | Err[Any]) -> _T:
        """Распаковывает результат вызова сгенерированного ``sscgen`` REST-парсера плеера.

        При успешном ответе (``result.is_ok``) возвращает типизированное значение
        ``result.value``. При ошибке автоматически формирует диагностическое сообщение
        и выбрасывает :class:`~anicli_api2.exceptions.APIExtractorError`.

        Args:
            result: Объект ``Ok[T]`` или ``Err`` (включая ``TransportErr`` и ``UnknownErr``)
                из сгенерированного модуля ``extractors._parsers``.

        Returns:
            Распакованное значение ``result.value`` типа ``T``.

        Raises:
            APIExtractorError: Если запрос к API плеера завершился транспортной
                ошибкой или неуспешным HTTP-статусом.
        """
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
        """Приводит входной ``source`` к валидированному объекту :class:`~anicli_api2.models.Source`.

        Избавляет реализации :meth:`extract` от написания однотипных веток
        ``isinstance(source, Source)``:
        - если передана строка :data:`~anicli_api2.models.HttpUrl`, проверяет её через
          :meth:`suitable` и оборачивает в :class:`~anicli_api2.models.Source` с
          ``title=self.__class__.__name__`` и ``url=source``;
        - если передан объект :class:`~anicli_api2.models.Source`, проверяет наличие ``url``
          (когда ``require_url=True``) и, если ``source.url`` присутствует, валидирует его
          через :meth:`suitable`.

        Args:
            source: Объект :class:`~anicli_api2.models.Source` или прямая HTTP/HTTPS
                ссылка на страницу видеоплеера (:data:`~anicli_api2.models.HttpUrl`).
            require_url: Требовать ли непустое поле ``source.url`` при передаче объекта
                :class:`~anicli_api2.models.Source`. Может быть установлено в ``False``
                для экстракторов, извлекающих потоки напрямую из ``source.extra``
                (например, по ``vk_id`` в CdnVideoHub).

        Returns:
            Проверенный объект :class:`~anicli_api2.models.Source`, у которого
            гарантированно доступны поля ``url``, ``headers``, ``cookies``, ``extra``.

        Raises:
            APIExtractorError: Если URL не проходит проверку :meth:`suitable`, если
                ``require_url=True`` и у переданного ``Source`` отсутствует ``url``,
                либо если передан объект неподдерживаемого типа.
        """
        if isinstance(source, str):
            if not self.suitable(source):
                raise APIExtractorError(
                    f"URL {source!r} is not supported by extractor {self.__class__.__name__}"
                )
            return Source(title=self.__class__.__name__, url=source)
        if isinstance(source, Source):
            if require_url and not source.url:
                raise APIExtractorError(
                    f"[{self.__class__.__name__}] Source {source!r} does not contain a player URL"
                )
            if source.url and not self.suitable(source.url):
                raise APIExtractorError(
                    f"URL {source.url!r} is not supported by extractor {self.__class__.__name__}"
                )
            return source
        raise APIExtractorError(f"Unsupported source type: {type(source)!r}")

    @abstractmethod
    async def extract(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        """Извлекает список прямых видеопотоков из :class:`~anicli_api2.models.Source` или URL плеера.

        Если передан объект :class:`~anicli_api2.models.Source`, экстрактор должен
        использовать его ``source.headers``, ``source.cookies`` и дополнительные
        параметры из ``source.extra`` (например, ``vk_id`` в CdnVideoHub) при выполнении
        HTTP-запросов.

        Args:
            source: Объект :class:`~anicli_api2.models.Source` или прямая HTTP/HTTPS
                ссылка на страницу видеоплеера (:data:`~anicli_api2.models.HttpUrl`).

        Returns:
            Список объектов :class:`~anicli_api2.models.Video` с прямыми ссылками на потоки,
            разрешением и заголовками для медиаплеера.

        Raises:
            APIExtractorError: Если видео удалено, недоступно в регионе, сервер плеера
                вернул ошибку (404/500) или не удалось декодировать ссылки на поток.
        """
        pass


# Алиас на случай импорта под именем BaseVideoExtractor
BaseVideoExtractor = VideoExtractor
