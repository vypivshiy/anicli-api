"""Shared fixtures and config for e2e tests.

e2e tests hit REAL network. Skipped by default; enable via
`pytest -m e2e` or `--run-e2e` flag, or run `scripts/tests.{ps1,sh}`.

Configure without touching library code via env:

    ANICLI_PROXY=socks5://user:pass@host:1080   # socks5/http(s) proxy
    ANICLI_TEST_QUERY=lain                       # override default search query
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
import os
import sys
from typing import Any
from urllib.parse import urlparse

import httpx2
import pytest

from anicli_api.http import HEADERS, new_client
from anicli_api.models import Video

PROXY: str | None = os.environ.get("ANICLI_PROXY") or None

VALID_VIDEO_TYPES: tuple[str, ...] = ("mp4", "m3u8", "mpd", "webm")
VALID_QUALITIES: tuple[int, ...] = (144, 240, 360, 480, 720, 1080, 1440, 2048, 2160, 4096)

VIDEO_PROBE_TIMEOUT: float = 15.0

AsyncClientFactory = Callable[[dict[str, str] | None], httpx2.AsyncClient]
VideoChecker = Callable[[Video[Any]], None]


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "e2e: hits real network, opt-in")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    mark_filter = config.getoption("-m") or ""
    if config.getoption("--run-e2e") or "e2e" in mark_filter:
        return

    skip = pytest.mark.skip(reason="e2e test; run via `pytest -m e2e` or --run-e2e")
    for item in items:
        if "e2e" in item.keywords:
            item.add_marker(skip)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-e2e",
        action="store_true",
        default=False,
        help="run e2e tests (hit real network)",
    )


@pytest.fixture
def event_loop_policy() -> asyncio.AbstractEventLoopPolicy:
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


def _merge_headers(extra_headers: dict[str, str] | None = None) -> dict[str, str]:
    merged = HEADERS.copy()
    if extra_headers:
        merged.update(extra_headers)
    return merged


@pytest.fixture
def build_async_client() -> AsyncClientFactory:
    """Factory: build an async httpx2.AsyncClient with env proxy + optional extra headers."""

    def _factory(extra_headers: dict[str, str] | None = None) -> httpx2.AsyncClient:
        return new_client(proxy=PROXY, headers=_merge_headers(extra_headers))

    return _factory


@pytest.fixture
async def async_client(build_async_client: AsyncClientFactory) -> AsyncIterator[httpx2.AsyncClient]:
    """Pre-built httpx2.AsyncClient with env proxy + default headers."""
    client = build_async_client(None)
    try:
        yield client
    finally:
        await client.aclose()


@pytest.fixture(scope="session")
def assert_video_reachable() -> Iterator[VideoChecker]:
    """Assert a Video is structurally valid and reachable via Range: bytes=0-0 GET probe."""
    client = httpx2.Client(
        proxy=PROXY,
        headers=_merge_headers(),
        timeout=VIDEO_PROBE_TIMEOUT,
        follow_redirects=True,
    )

    def _check(video: Video[Any]) -> None:
        parsed = urlparse(video.url)
        assert parsed.scheme in ("http", "https"), f"bad url scheme: {video.url!r}"
        assert parsed.netloc, f"empty netloc: {video.url!r}"
        assert video.format in VALID_VIDEO_TYPES, f"bad video.format: {video.format!r}"
        assert video.quality in VALID_QUALITIES or video.quality > 0, f"bad video.quality: {video.quality!r}"
        assert isinstance(video.headers, dict), "video.headers must be dict"

        probe_headers = {"Range": "bytes=0-0", **video.headers}
        with client.stream("GET", video.url, headers=probe_headers) as resp:
            assert resp.status_code < 400, f"video url returned {resp.status_code} for {video.url}"
            chunk = next(resp.iter_bytes(1), b"")
            assert chunk, f"empty body from {video.url}"

    yield _check
    client.close()
