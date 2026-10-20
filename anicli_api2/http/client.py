"""Фабрика и базовые заголовки асинхронного HTTP-клиента ``httpx2``."""

from __future__ import annotations

import httpx2

from .retry import RetryPolicy, RetryTransport

__all__ = ("HEADERS", "new_client")

HEADERS: dict[str, str] = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10.0; Nexus 5 Build/MRA58N) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Mobile Safari/537.36",
    # Многие источники и плееры требуют заголовок XMLHttpRequest для AJAX-запросов
    "x-requested-with": "XMLHttpRequest",
    "Sec-Ch-Ua": '"Not.A/Brand";v="8", "Chromium";v="114"',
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
    """Создаёт настроенный ``httpx2.AsyncClient`` с транспортом повторных попыток :class:`RetryTransport`.

    Нативные ретраи ``httpx2.AsyncHTTPTransport`` отключаются (``retries=0``), чтобы
    вся логика повторных попыток (включая экспоненциальный backoff с full jitter и
    обработку ``Retry-After``) централизованно управлялась через :class:`RetryTransport`.

    Args:
        proxy: URL прокси-сервера (HTTP/HTTPS/SOCKS5) или ``None``.
        cookies: Начальные cookies сессии. Если не указаны, используется пустой словарь.
        headers: Базовые заголовки клиента. По умолчанию используется :data:`HEADERS`.
        follow_redirects: Автоматически следовать HTTP-редиректам (по умолчанию ``True``).
        http2: Включить поддержку протокола HTTP/2 (по умолчанию ``True``).
        verify: Проверять TLS-сертификаты сервера (по умолчанию ``True``).
        policy: Политика повторных попыток :class:`RetryPolicy`. Если ``None``,
            используется конфигурация по умолчанию.

    Returns:
        Готовый к работе экземпляр ``httpx2.AsyncClient``.
    """
    base = httpx2.AsyncHTTPTransport(http2=http2, verify=verify, proxy=proxy, retries=0)
    return httpx2.AsyncClient(
        transport=RetryTransport(base, policy),
        cookies=cookies or {},
        headers=headers or HEADERS,
        follow_redirects=follow_redirects,
    )
