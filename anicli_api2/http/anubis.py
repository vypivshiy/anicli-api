"""Stateless-хелпер для обхода антибот-защиты Anubis."""

from __future__ import annotations

from collections.abc import Mapping

__all__ = ("anubis_headers",)

USER_AGENT_HEADER = "User-Agent"


def anubis_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Возвращает per-request заголовки с удалённой подстрокой ``"Mozilla"`` из ``User-Agent``.

    Защита Anubis выдаёт JS-challenge клиентам, чей ``User-Agent`` содержит ``"Mozilla"``.
    Результат функции следует передавать в аргумент ``headers=`` конкретного запроса
    к хосту, использующему Anubis::

        await client.get(url, headers=anubis_headers(client.headers))

    Исходный словарь ``headers`` не модифицируется, благодаря чему разделяемый
    ``AsyncClient`` и параллельные запросы к другим хостам остаются нетронутыми.

    Args:
        headers: Исходный mapping заголовков (например, ``client.headers``).

    Returns:
        Новый словарь ``{"User-Agent": ...}`` без первого вхождения ``"Mozilla"``.

    Raises:
        KeyError: Если во входном ``headers`` отсутствует ключ ``"User-Agent"``.
    """
    if USER_AGENT_HEADER not in headers:
        raise KeyError(f"no {USER_AGENT_HEADER!r} header, Anubis bypass cannot be applied")
    user_agent = headers[USER_AGENT_HEADER]
    return {USER_AGENT_HEADER: user_agent.replace("Mozilla", "", 1)}
