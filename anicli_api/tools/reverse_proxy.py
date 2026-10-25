"""Инструменты реверс-проксирования медиапотоков (HLS, DASH и бинарных файлов)."""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, TypeAlias
from urllib.parse import urljoin

from httpx2 import AsyncClient
from lxml import etree

from anicli_api.models import HttpUrl, Video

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
    """Контейнер потокового HTTP-ответа реверс-прокси."""

    content: AsyncGenerator[bytes, None]
    """Асинхронный генератор байтовых блоков тела ответа."""
    headers: dict[str, str]
    status_code: int


async def _empty_gen() -> AsyncGenerator[bytes, None]:
    if False:  # pragma: no cover
        yield b""


def _build_manifest_response(payload: bytes, content_type: str, status_code: int) -> ProxyResponse:
    async def _gen() -> AsyncGenerator[bytes, None]:
        yield payload

    resp_headers = {
        "Content-Type": content_type,
        "Cache-Control": "no-cache",
        "Access-Control-Allow-Origin": "*",
    }
    return ProxyResponse(content=_gen(), headers=resp_headers, status_code=status_code)


def resolve_stream_mode(format_or_url: str) -> Literal["hls", "dash", "binary"]:
    """Определяет режим проксирования по названию формата или URL-адресу.

    Args:
        format_or_url (str): Значение `Video.format` или строка URL медиапотока.

    Returns:
        Literal["hls", "dash", "binary"]: Выбранный режим проксирования (`'hls'`, `'dash'` или `'binary'`).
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
    """Проксирует HLS-манифест (`.m3u8`) с переписыванием ссылок на сегменты и вложенные плейлисты.

    Args:
        url (HttpUrl): URL исходного HLS-манифеста.
        client (AsyncClient): Асинхронный HTTP-клиент.
        url_rewriter (UrlRewriter): Функция преобразования абсолютных URL в проксируемые ссылки.
        headers (Mapping[str, str] | None): Дополнительные HTTP-заголовки запроса.

    Returns:
        ProxyResponse: Ответ с переписанным манифестом и CORS-заголовками.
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
    """Проксирует DASH-манифест (`.mpd`) с переписыванием ссылок на медиасегменты и инициализацию.

    Args:
        url (HttpUrl): URL исходного DASH-манифеста.
        client (AsyncClient): Асинхронный HTTP-клиент.
        url_rewriter (UrlRewriter): Функция преобразования абсолютных URL в проксируемые ссылки.
        headers (Mapping[str, str] | None): Дополнительные HTTP-заголовки запроса.

    Returns:
        ProxyResponse: Ответ с переписанным XML-манифестом и CORS-заголовками.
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
    """Потоково проксирует бинарный медиафайл или сегмент (`.mp4`, `.ts`, `.m4s`).

    Args:
        url (HttpUrl): URL бинарного медиаресурса.
        client (AsyncClient): Асинхронный HTTP-клиент.
        headers (Mapping[str, str] | None): HTTP-заголовки запроса (включая `Range`, `Referer`).
        chunk_size (int): Размер читаемого чанка в байтах, по умолчанию `DEFAULT_CHUNK_SIZE`.

    Returns:
        ProxyResponse: Ответ с потоковым генератором байтов и заголовками диапазонов.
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
    """Проксирует медиапоток объекта `Video` или URL-строки в режиме HLS, DASH или бинарного потока.

    Args:
        target (StreamTarget): Объект `Video` или строка `HttpUrl`.
        client (AsyncClient): Асинхронный HTTP-клиент.
        url_rewriter (UrlRewriter | None): Функция переписывания ссылок внутри манифестов HLS и DASH.
        mode (StreamMode): Режим проксирования (`'auto'`, `'hls'`, `'dash'` или `'binary'`).
        headers (Mapping[str, str] | None): Дополнительные HTTP-заголовки запроса (например, `Range`).
        chunk_size (int): Размер блока для бинарного стриминга в байтах.

    Returns:
        ProxyResponse: Потоковый ответ с переписанным манифестом или бинарными чанками.

    Raises:
        ValueError: Если выбран режим `'hls'` или `'dash'`, но `url_rewriter` не передан.
    """
    if isinstance(target, Video):
        target_url = target.url
        merged_headers: dict[str, str] = {
            **target.headers,
            **(dict(headers) if headers else {}),
        }
        resolved_mode: Literal["hls", "dash", "binary"] = resolve_stream_mode(target.format) if mode == "auto" else mode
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
