"""Stateless-хелпер для обхода антибот-защиты Anubis.

Позаимстована реализация из https://git.stupid.fish/teidesu/fuck-anubis

USAGE:

```
import httpx2

client = httpx2.Client()
clinet.get("https://example.com/", headers=anubis_headers(client.headers))
```
"""

from collections.abc import Mapping

__all__ = ("anubis_headers",)

USER_AGENT_HEADER = "User-Agent"


def anubis_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Формирует HTTP-заголовки запроса для обхода антибот-защиты Anubis.

    Args:
        headers (Mapping[str, str]): Исходный словарь HTTP-заголовков клиента или запроса.

    Returns:
        dict[str, str]: Словарь с заголовком `User-Agent`, очищенным от маркера браузера.

    Raises:
        KeyError: Если во входном словаре отсутствует ключ `User-Agent`.
    """
    if USER_AGENT_HEADER not in headers:
        raise KeyError(f"no {USER_AGENT_HEADER!r} header, Anubis bypass cannot be applied")
    user_agent = headers[USER_AGENT_HEADER]
    return {USER_AGENT_HEADER: user_agent.replace("Mozilla", "", 1)}
