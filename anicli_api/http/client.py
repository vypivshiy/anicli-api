"""Фабрика и базовые заголовки асинхронного HTTP-клиента ``httpx2``."""

from __future__ import annotations

import httpx2

from .retry import RetryPolicy, RetryTransport

__all__ = ("HEADERS", "new_client")

HEADERS: dict[str, str] = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Mobile Safari/537.36",
    # Многие источники и плееры требуют заголовок XMLHttpRequest для AJAX-запросов
    "x-requested-with": "XMLHttpRequest",
    "Sec-Ch-Ua": '"Google Chrome";v="135", "Not-A.Brand";v="8", "Chromium";v="135"',
    "Sec-Ch-Ua-Mobile": "?1",
    "Sec-Ch-Ua-Platform": '"Android"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
}
"""Дефолтные HTTP-заголовки клиента, имитирующие мобильный браузер Chromium."""


def new_client(
    *,
    proxy: str | None = None,
    cookies: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    follow_redirects: bool = True,
    http2: bool = True,
    verify: bool = True,
    policy: RetryPolicy | None = None,
) -> httpx2.AsyncClient:
    """Создаёт настроенный асинхронный HTTP-клиент с поддержкой автоматических повторов.

    Args:
        proxy (str | None): URL прокси-сервера (HTTP, HTTPS или SOCKS5).
        cookies (dict[str, str] | None): Начальные cookies сессии.
        headers (dict[str, str] | None): Базовые заголовки клиента, по умолчанию `HEADERS`.
        follow_redirects (bool): Автоматически следовать HTTP-редиректам, по умолчанию `True`.
        http2 (bool): Включить поддержку протокола HTTP/2, по умолчанию `True`.
        verify (bool): Проверять TLS-сертификаты сервера, по умолчанию `True`.
        policy (RetryPolicy | None): Политика повторных попыток при сетевых сбоях.

    Returns:
        httpx2.AsyncClient: Готовый к работе экземпляр асинхронного HTTP-клиента.
    """
    base = httpx2.AsyncHTTPTransport(http2=http2, verify=verify, proxy=proxy, retries=0)
    return httpx2.AsyncClient(
        transport=RetryTransport(base, policy),
        cookies=cookies or {},
        headers=headers or HEADERS,
        follow_redirects=follow_redirects,
    )
