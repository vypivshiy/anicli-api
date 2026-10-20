"""Транспортный HTTP-уровень ``anicli_api2`` на базе ``httpx2``.

Экспортирует фабрику клиента :func:`new_client`, транспорт с экспоненциальным
backoff и full jitter (:class:`RetryTransport`, :class:`RetryPolicy`), а также
stateless-хелперы для обхода Anubis (:func:`anubis_headers`) и детекта DDoS-защит
(:func:`have_ddos_protect`).
"""

from .anubis import anubis_headers
from .client import HEADERS, new_client
from .ddos import have_ddos_protect
from .retry import RetryPolicy, RetryTransport

__all__ = (
    "HEADERS",
    "RetryPolicy",
    "RetryTransport",
    "anubis_headers",
    "have_ddos_protect",
    "new_client",
)
