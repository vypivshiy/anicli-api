"""Хелпер для обнаружения активной блокировки DDoS-защитой (Cloudflare, DDoS-Guard)."""

from __future__ import annotations

import httpx2

__all__ = ("DDOS_SERVICES", "have_ddos_protect")

DDOS_SERVICES: tuple[str, ...] = ("cloudflare", "ddos-guard")
"""Известные значения заголовка ``Server`` систем защиты от DDoS."""


def have_ddos_protect(response: httpx2.Response) -> bool:
    """Определяет по заголовкам и статусу ответа, заблокирован ли запрос DDoS-защитой.

    Args:
        response: HTTP-ответ ``httpx2.Response``.

    Returns:
        ``True``, если заголовок ``Server`` принадлежит известному сервису из
        :data:`DDOS_SERVICES` и при этом либо выставлен ``Connection: close``,
        либо статус ответа равен ``403``.
    """
    server = response.headers.get("Server", "").lower()
    connection = response.headers.get("Connection", "").lower()
    return server in DDOS_SERVICES and (connection == "close" or response.status_code == 403)
