"""Асинхронный транспорт ``httpx2`` с повторными попытками и экспоненциальным backoff.

Правила повторных попыток (retry):
- Ошибки на этапе установки соединения (``ConnectError``, ``ConnectTimeout``) повторяются
  для **любого** HTTP-метода, так как запрос гарантированно не дошёл до сервера.
- Остальные сетевые ошибки (``NetworkError``) и таймауты (``TimeoutException``) повторяются
  **только для идемпотентных методов** (:data:`IDEMPOTENT_METHODS`).
- Ответы со статус-кодами из ``retry_statuses`` (:data:`RETRY_STATUSES`) повторяются
  **только для идемпотентных методов**. Заголовок ``Retry-After`` учитывается и
  ограничивается сверху значением ``max_retry_after``.

``max_attempts`` задаёт общее число попыток (включая первую). Если все попытки
исчерпаны, пробрасывается последнее исключение или возвращается последний HTTP-ответ.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx2

__all__ = ("RetryPolicy", "RetryTransport")

logger = logging.getLogger(__name__)

IDEMPOTENT_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})
"""Набор идемпотентных HTTP-методов, безопасных для повторной отправки после чтения/таймаута."""

RETRY_STATUSES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
"""HTTP-статусы по умолчанию, при которых выполняется повторный запрос."""


@dataclass(frozen=True)
class RetryPolicy:
    """Конфигурация политики повторных попыток для :class:`RetryTransport`.

    Задержка перед повторной попыткой ``n`` (нумерация с 1) выбирается случайно
    из диапазона ``[0, min(base_delay * 2 ** (n - 1), max_delay)]`` (алгоритм full jitter).

    Attributes:
        max_attempts: Максимальное общее количество попыток (включая исходный запрос).
            Должно быть ``>= 1``.
        base_delay: Базовая задержка в секундах для экспоненциального роста.
        max_delay: Верхний предел расчётной задержки backoff в секундах.
        max_retry_after: Максимально допустимое время ожидания по заголовку
            ``Retry-After`` в секундах.
        retry_statuses: Множество HTTP статус-кодов, подлежащих повтору для
            идемпотентных методов.
        idempotent_methods: Множество HTTP-методов, считающихся идемпотентными.
    """

    max_attempts: int = 5
    base_delay: float = 0.5
    max_delay: float = 30.0
    max_retry_after: float = 30.0
    retry_statuses: frozenset[int] = RETRY_STATUSES
    idempotent_methods: frozenset[str] = IDEMPOTENT_METHODS

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay < 0 or self.max_delay < 0 or self.max_retry_after < 0:
            raise ValueError("delays must be >= 0")

    def delay(self, retry_number: int) -> float:
        """Вычисляет задержку в секундах перед повтором с номером ``retry_number`` (1-based)."""
        capped = min(self.base_delay * (2 ** (retry_number - 1)), self.max_delay)
        return random.uniform(0, capped)


def parse_retry_after(value: str | None) -> float | None:
    """Парсит значение HTTP-заголовка ``Retry-After`` (число секунд или HTTP-date).

    Args:
        value: Строковое значение заголовка ``Retry-After`` или ``None``.

    Returns:
        Количество секунд ожидания (``>= 0.0``) или ``None``, если заголовок
        отсутствует либо имеет некорректный формат.
    """
    if not value:
        return None
    value = value.strip()
    try:
        seconds = float(value)
    except ValueError:
        pass
    else:
        return seconds if seconds >= 0 else None
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max((when - datetime.now(timezone.utc)).total_seconds(), 0.0)


class RetryTransport(httpx2.AsyncBaseTransport):
    """Обёртка над ``httpx2.AsyncBaseTransport``, выполняющая ретраи согласно :class:`RetryPolicy`.

    Note:
        Оборачиваемый базовый транспорт должен создаваться с ``retries=0``, иначе
        ошибки подключения будут повторяться дважды (нативным транспортом и этой обёрткой).
        При повторе запроса его тело отправляется заново, поэтому оно должно быть
        переитерируемым (``bytes``, ``json=``, ``data=``).
    """

    def __init__(
        self,
        transport: httpx2.AsyncBaseTransport,
        policy: RetryPolicy | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """Инициализирует транспорт повторных попыток.

        Args:
            transport: Базовый асинхронный транспорт ``httpx2``.
            policy: Политика повторных попыток. Если ``None``, создаётся дефолтная :class:`RetryPolicy`.
            sleep: Асинхронная функция ожидания (по умолчанию ``asyncio.sleep``;
                может подменяться в тестах).
        """
        self._transport = transport
        self.policy = policy or RetryPolicy()
        self._sleep = sleep

    def _may_retry_exception(self, request: httpx2.Request, exc: Exception) -> bool:
        if isinstance(exc, (httpx2.ConnectError, httpx2.ConnectTimeout)):
            return True
        return request.method in self.policy.idempotent_methods and isinstance(
            exc, (httpx2.NetworkError, httpx2.TimeoutException)
        )

    def _may_retry_response(self, request: httpx2.Request, response: httpx2.Response) -> bool:
        return request.method in self.policy.idempotent_methods and response.status_code in self.policy.retry_statuses

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        """Выполняет асинхронный HTTP-запрос с автоматическими повторами по политике."""
        attempt = 1
        while True:
            try:
                response = await self._transport.handle_async_request(request)
            except (httpx2.NetworkError, httpx2.TimeoutException) as exc:
                if attempt >= self.policy.max_attempts or not self._may_retry_exception(request, exc):
                    raise
                delay = self.policy.delay(attempt)
                logger.warning(
                    "[%d/%d] %s %s: %s, retrying in %.2fs",
                    attempt,
                    self.policy.max_attempts,
                    request.method,
                    request.url,
                    exc.__class__.__name__,
                    delay,
                )
            else:
                if attempt >= self.policy.max_attempts or not self._may_retry_response(request, response):
                    return response
                retry_after = parse_retry_after(response.headers.get("Retry-After"))
                if retry_after is None:
                    delay = self.policy.delay(attempt)
                else:
                    delay = min(retry_after, self.policy.max_retry_after)
                logger.warning(
                    "[%d/%d] %s %s: HTTP %d, retrying in %.2fs",
                    attempt,
                    self.policy.max_attempts,
                    request.method,
                    request.url,
                    response.status_code,
                    delay,
                )
                await response.aclose()
            await self._sleep(delay)
            attempt += 1

    async def aclose(self) -> None:
        """Закрывает базовый асинхронный транспорт."""
        await self._transport.aclose()
