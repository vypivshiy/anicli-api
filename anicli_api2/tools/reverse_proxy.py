"""Инструменты реверс-проксирования медиапотоков (HLS, DASH и бинарных файлов).

Модуль предоставляет функции для потокового проксирования видео и манифестов через
:class:`httpx2.AsyncClient` с автоматическим переписыванием относительных ссылок
внутри плейлистов HLS (``.m3u8``) и манифестов DASH (``.mpd``), а также поддержкой
поблочной передачи бинарных данных (``.mp4``, ``.ts``, ``.m4s``) и HTTP ``Range``
запросов.
"""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, TypeAlias
from urllib.parse import urljoin

from httpx2 import AsyncClient
from lxml import etree

from anicli_api2.models import HttpUrl, Video

__all__ = [
    "DEFAULT_CHUNK_SIZE",
    "ProxyResponse",
    "StreamMode",
    "StreamTarget",
    "UrlRewriter",
    "resolve_stream_mode",
    "reverse_stream_binary",
    "reverse_stream_dash",
    "reverse_stream_hls",
    "stream",
]

DEFAULT_CHUNK_SIZE: int = 65536
"""Размер блока по умолчанию (64 КиБ) при потоковом чтении бинарных данных."""

StreamMode: TypeAlias = Literal["auto", "hls", "dash", "binary"]
"""Режим проксирования медиапотока."""

UrlRewriter: TypeAlias = Callable[[str], str]
"""Функция переписывания абсолютного URL сегмента или вложенного манифеста."""

StreamTarget: TypeAlias = Video[Any] | HttpUrl
"""Допустимая цель для :func:`stream` — объект :class:`Video` или строка :data:`HttpUrl`."""

_HLS_URI_RE = re.compile(r'URI="([^"]+)"')

_FORWARDED_BINARY_HEADERS: tuple[str, ...] = (
    "Content-Type",
    "Content-Length",
    "Content-Range",
    "Accept-Ranges",
    "Last-Modified",
    "ETag",
)


@dataclass(slots=True)
class ProxyResponse:
    """Контейнер ответа реверс-прокси, готовый для передачи в веб-фреймворк (ASGI/FastAPI/aiohttp).

    Attributes:
        content: Асинхронный генератор байтовых чанков тела ответа.
        headers: Словарь HTTP-заголовков для отправки клиенту.
        status_code: HTTP-код состояния ответа источника.
    """

    content: AsyncGenerator[bytes, None]
    headers: dict[str, str]
    status_code: int


async def _empty_gen() -> AsyncGenerator[bytes, None]:
    """Пустой асинхронный генератор для ответов с ошибочным HTTP-статусом."""
    if False:  # pragma: no cover
        yield b""


def _build_manifest_response(payload: bytes, content_type: str, status_code: int) -> ProxyResponse:
    """Сформировать :class:`ProxyResponse` для перезаписанного манифеста (HLS/DASH)."""

    async def _gen() -> AsyncGenerator[bytes, None]:
        yield payload

    resp_headers = {
        "Content-Type": content_type,
        "Cache-Control": "no-cache",
        "Access-Control-Allow-Origin": "*",
    }
    return ProxyResponse(content=_gen(), headers=resp_headers, status_code=status_code)


def resolve_stream_mode(format_or_url: str) -> Literal["hls", "dash", "binary"]:
    """Определить режим проксирования по названию формата или URL-адресу.

    Распознаёт идентификаторы форматов (``"m3u8"``, ``"hls"``, ``"mpd"``, ``"dash"``)
    и расширения путей в URL (``.m3u8``, ``.mpd`` без учёта query-параметров и якорей).
    Все остальные значения классифицируются как ``"binary"``.

    Args:
        format_or_url: Поле :attr:`Video.format` или строка URL.

    Returns:
        Один из режимов: ``"hls"``, ``"dash"`` или ``"binary"``.
    """
    val = format_or_url.strip().lower()
    if val in ("m3u8", "hls"):
        return "hls"
    if val in ("mpd", "dash"):
        return "dash"

    clean_path = val.split("?", 1)[0].split("#", 1)[0]
    if clean_path.endswith(".m3u8"):
        return "hls"
    if clean_path.endswith(".mpd"):
        return "dash"
    return "binary"


async def reverse_stream_hls(
    url: HttpUrl,
    client: AsyncClient,
    url_rewriter: UrlRewriter,
    headers: Mapping[str, str] | None = None,
) -> ProxyResponse:
    """Проксировать HLS-манифест (``.m3u8``) с переписыванием ссылок на сегменты и плейлисты.

    Относительные ссылки внутри манифеста и значения атрибутов ``URI="..."`` в директивах
    (например, ``#EXT-X-KEY``, ``#EXT-X-MAP``, ``#EXT-X-MEDIA``, ``#EXT-X-I-FRAME-STREAM-INF``)
    разрешаются относительно финального URL ответа после редиректов (``str(resp.url)``)
    и преобразуются через ``url_rewriter``.

    Args:
        url: URL исходного HLS-манифеста.
        client: Асинхронный HTTP-клиент :class:`httpx2.AsyncClient`.
        url_rewriter: Функция для замены абсолютных URL на проксируемые ссылки.
        headers: Дополнительные HTTP-заголовки запроса (например, ``Referer``, ``User-Agent``).

    Returns:
        Объект :class:`ProxyResponse` с переписанным манифестом и заголовками CORS.
    """
    resp = await client.get(
        url,
        headers=dict(headers) if headers else None,
        follow_redirects=True,
    )
    if resp.status_code >= 400:
        return ProxyResponse(content=_empty_gen(), headers={}, status_code=resp.status_code)

    base_url = str(resp.url)
    out_lines: list[str] = []

    for line in resp.text.splitlines():
        stripped = line.strip()
        if not stripped:
            out_lines.append("")
        elif stripped.startswith("#"):
            rewritten_line = _HLS_URI_RE.sub(
                lambda m: f'URI="{url_rewriter(urljoin(base_url, m.group(1)))}"',
                line,
            )
            out_lines.append(rewritten_line)
        else:
            abs_url = urljoin(base_url, stripped)
            out_lines.append(url_rewriter(abs_url))

    payload = "\n".join(out_lines).encode("utf-8")
    return _build_manifest_response(
        payload,
        content_type="application/vnd.apple.mpegurl",
        status_code=resp.status_code,
    )


async def reverse_stream_dash(
    url: HttpUrl,
    client: AsyncClient,
    url_rewriter: UrlRewriter,
    headers: Mapping[str, str] | None = None,
) -> ProxyResponse:
    """Проксировать DASH-манифест (``.mpd``) с переписыванием ссылок в XML-узлах.

    Переписывает содержимое узлов ``<BaseURL>``, атрибуты ``initialization`` и ``media``
    у элементов ``<SegmentTemplate>``, а также атрибут ``media`` у элементов ``<SegmentURL>``
    относительно финального URL после редиректов (``str(resp.url)``). При ошибке разбора XML
    возвращает исходное тело ответа без модификации.

    Args:
        url: URL исходного DASH-манифеста.
        client: Асинхронный HTTP-клиент :class:`httpx2.AsyncClient`.
        url_rewriter: Функция для замены абсолютных URL на проксируемые ссылки.
        headers: Дополнительные HTTP-заголовки запроса.

    Returns:
        Объект :class:`ProxyResponse` с модифицированным XML-манифестом и заголовками CORS.
    """
    resp = await client.get(
        url,
        headers=dict(headers) if headers else None,
        follow_redirects=True,
    )
    if resp.status_code >= 400:
        return ProxyResponse(content=_empty_gen(), headers={}, status_code=resp.status_code)

    base_url = str(resp.url)
    raw_content = resp.content

    try:
        root = etree.fromstring(raw_content)
        for elem in root.iter():
            if not isinstance(elem.tag, str):
                continue
            local_name = elem.tag.rsplit("}", 1)[-1]
            if local_name == "BaseURL":
                if elem.text and elem.text.strip():
                    abs_url = urljoin(base_url, elem.text.strip())
                    elem.text = url_rewriter(abs_url)
            elif local_name == "SegmentTemplate":
                for attr in ("initialization", "media"):
                    val = elem.get(attr)
                    if val:
                        elem.set(attr, url_rewriter(urljoin(base_url, val)))
            elif local_name == "SegmentURL":
                val = elem.get("media")
                if val:
                    elem.set("media", url_rewriter(urljoin(base_url, val)))

        payload: bytes = etree.tostring(root, encoding="utf-8", xml_declaration=True)
    except (etree.XMLSyntaxError, ValueError):
        payload = raw_content

    return _build_manifest_response(
        payload,
        content_type="application/dash+xml",
        status_code=resp.status_code,
    )


async def reverse_stream_binary(
    url: HttpUrl,
    client: AsyncClient,
    headers: Mapping[str, str] | None = None,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> ProxyResponse:
    """Потоково проксировать бинарный медиафайл или сегмент (``.mp4``, ``.ts``, ``.m4s``).

    Выполняет потоковый запрос через ``client.send(req, stream=True, follow_redirects=True)``,
    пробрасывает заголовки диапазонов и кеширования (``Content-Type``, ``Content-Length``,
    ``Content-Range``, ``Accept-Ranges``, ``Last-Modified``, ``ETag``) и гарантированно
    закрывает соединение при завершении генератора или при ошибочном статусе ``>= 400``.

    Args:
        url: URL бинарного ресурса.
        client: Асинхронный HTTP-клиент :class:`httpx2.AsyncClient`.
        headers: Заголовки запроса (включая ``Range``, ``Referer``, ``User-Agent``).
        chunk_size: Размер чанка в байтах (по умолчанию :data:`DEFAULT_CHUNK_SIZE`).

    Returns:
        Объект :class:`ProxyResponse` с потоковым генератором байтов.
    """
    req = client.build_request("GET", url, headers=dict(headers) if headers else None)
    resp = await client.send(req, stream=True, follow_redirects=True)

    if resp.status_code >= 400:
        await resp.aclose()
        return ProxyResponse(content=_empty_gen(), headers={}, status_code=resp.status_code)

    resp_headers: dict[str, str] = {}
    for header_name in _FORWARDED_BINARY_HEADERS:
        if header_name in resp.headers:
            resp_headers[header_name] = resp.headers[header_name]
    resp_headers["Access-Control-Allow-Origin"] = "*"

    async def _stream_gen() -> AsyncGenerator[bytes, None]:
        try:
            async for chunk in resp.aiter_bytes(chunk_size=chunk_size):
                yield chunk
        finally:
            await resp.aclose()

    return ProxyResponse(content=_stream_gen(), headers=resp_headers, status_code=resp.status_code)


async def stream(
    target: StreamTarget,
    client: AsyncClient,
    url_rewriter: UrlRewriter | None = None,
    *,
    mode: StreamMode = "auto",
    headers: Mapping[str, str] | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> ProxyResponse:
    """Единая точка входа для реверс-проксирования объекта :class:`Video` или URL-строки.

    При передаче :class:`Video`:
      - автоматически объединяет ``target.headers`` с пользовательскими ``headers``
        (значения из ``headers`` имеют приоритет и позволяют добавить, например, ``Range``);
      - при ``mode="auto"`` определяет режим по полю ``target.format``.

    При передаче строки :data:`HttpUrl`:
      - использует переданные ``headers``;
      - при ``mode="auto"`` определяет режим по расширению пути URL.

    Args:
        target: Объект :class:`Video` или строка :data:`HttpUrl`.
        client: Асинхронный HTTP-клиент :class:`httpx2.AsyncClient`.
        url_rewriter: Функция переписывания ссылок внутри манифестов (обязательна для
            режимов ``"hls"`` и ``"dash"``).
        mode: Режим проксирования (``"auto"``, ``"hls"``, ``"dash"`` или ``"binary"``).
        headers: Дополнительные HTTP-заголовки запроса (например, ``Range`` от клиента).
        chunk_size: Размер блока для бинарного стриминга (по умолчанию 64 КиБ).

    Returns:
        Объект :class:`ProxyResponse` с потоком данных, заголовками и кодом ответа.

    Raises:
        ValueError: Если выбран или автоматически определён режим ``"hls"`` или ``"dash"``,
            но ``url_rewriter`` не передан (равен ``None``).
    """
    if isinstance(target, Video):
        target_url = target.url
        merged_headers: dict[str, str] = {
            **target.headers,
            **(dict(headers) if headers else {}),
        }
        resolved_mode: Literal["hls", "dash", "binary"] = (
            resolve_stream_mode(target.format) if mode == "auto" else mode
        )
    else:
        target_url = target
        merged_headers = dict(headers) if headers else {}
        resolved_mode = resolve_stream_mode(target_url) if mode == "auto" else mode

    effective_headers: Mapping[str, str] | None = merged_headers if merged_headers else None

    if resolved_mode in ("hls", "dash"):
        if url_rewriter is None:
            raise ValueError(f"url_rewriter is required when stream mode is '{resolved_mode}'")
        if resolved_mode == "hls":
            return await reverse_stream_hls(
                target_url,
                client,
                url_rewriter,
                headers=effective_headers,
            )
        return await reverse_stream_dash(
            target_url,
            client,
            url_rewriter,
            headers=effective_headers,
        )

    return await reverse_stream_binary(
        target_url,
        client,
        headers=effective_headers,
        chunk_size=chunk_size,
    )
