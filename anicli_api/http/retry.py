"""Асинхронный транспорт `httpx2` с политикой повторных попыток."""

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

IDEMPOTENT_METHODS: frozenset[str] = frozenset(("GET", "HEAD", "OPTIONS", "PUT", "DELETE"))
"""Набор идемпотентных HTTP-методов, безопасных для повторной отправки."""

RETRY_STATUSES: frozenset[int] = frozenset((429, 500, 502, 503, 504))
"""HTTP-статусы по умолчанию, при которых выполняется повторный запрос."""


@dataclass(frozen=True)
class RetryPolicy:
    """Конфигурация политики повторных попыток для `RetryTransport`."""

    max_attempts: int = 5
    """Максимальное общее количество попыток (включая исходный запрос, `>= 1`)."""
    base_delay: float = 0.5
    """Базовая задержка в секундах для расчёта интервала ожидания."""
    max_delay: float = 30.0
    """Верхний предел расчётной задержки ожидания в секундах."""
    max_retry_after: float = 30.0
    """Максимально допустимое время ожидания по заголовку `Retry-After` в секундах."""
    retry_statuses: frozenset[int] = RETRY_STATUSES
    """Множество HTTP статус-кодов, подлежащих повтору для идемпотентных методов."""
    idempotent_methods: frozenset[str] = IDEMPOTENT_METHODS
    """Множество HTTP-методов, считающихся идемпотентными."""

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay < 0 or self.max_delay < 0 or self.max_retry_after < 0:
            raise ValueError("delays must be >= 0")

    def delay(self, retry_number: int) -> float:
        """Вычисляет задержку ожидания перед очередным повтором запроса.

        Args:
            retry_number (int): Порядковый номер повторной попытки (начиная с 1).

        Returns:
            float: Случайная задержка в секундах в пределах экспоненциального окна.
        """
        capped = min(self.base_delay * (2 ** (retry_number - 1)), self.max_delay)
        return random.uniform(0, capped)


def parse_retry_after(value: str | None) -> float | None:
    """Разбирает значение HTTP-заголовка `Retry-After` в количество секунд ожидания.

    Args:
        value (str | None): Строковое значение заголовка `Retry-After` (число секунд или HTTP-date).

    Returns:
        float | None: Время ожидания в секундах (`>= 0.0`) или `None` при некорректном формате.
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
    """Асинхронный HTTP-транспорт, автоматически повторяющий запросы при временных сбоях."""

    def __init__(
        self,
        transport: httpx2.AsyncBaseTransport,
        policy: RetryPolicy | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """Инициализирует транспорт повторных попыток поверх базового транспорта.

        Args:
            transport (httpx2.AsyncBaseTransport): Базовый асинхронный транспорт `httpx2`.
            policy (RetryPolicy | None): Политика повторных попыток, по умолчанию `RetryPolicy()`.
            sleep (Callable[[float], Awaitable[None]]): Асинхронная функция паузы между попытками.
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
        """Выполняет асинхронный HTTP-запрос с автоматическими повторами согласно политике.

        Args:
            request (httpx2.Request): Подготовленный HTTP-запрос.

        Returns:
            httpx2.Response: Полученный HTTP-ответ сервера.

        Raises:
            httpx2.HTTPError: Если сетевая ошибка не подлежит повтору или исчерпаны все попытки.
        """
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
        await self._transport.aclose()
