"""Хелпер для обнаружения активной блокировки DDoS-защитой (Cloudflare, DDoS-Guard)."""

from __future__ import annotations

import httpx2

__all__ = ("DDOS_SERVICES", "have_ddos_protect")

DDOS_SERVICES: tuple[str, ...] = ("cloudflare", "ddos-guard")
"""Известные значения заголовка ``Server`` систем защиты от DDoS."""


def have_ddos_protect(response: httpx2.Response) -> bool:
    """Проверяет, заблокирован ли HTTP-ответ системой защиты от DDoS.

    Args:
        response (httpx2.Response): Проверяемый HTTP-ответ.

    Returns:
        bool: `True`, если ответ содержит признаки блокировки DDoS-защитой.
    """
    server = response.headers.get("Server", "").lower()
    connection = response.headers.get("Connection", "").lower()
    return server in DDOS_SERVICES and (connection == "close" or response.status_code == 403)
