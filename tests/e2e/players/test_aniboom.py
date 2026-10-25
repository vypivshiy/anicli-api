from __future__ import annotations

import httpx2
import pytest

from anicli_api.extractors.aniboom import Aniboom
from tests.e2e.conftest import VideoChecker

pytestmark = pytest.mark.e2e

URLS: list[str] = ["https://aniboom.one/embed/6BmMbB7MxWO?episode=1&translation=30"]


@pytest.mark.asyncio
@pytest.mark.parametrize("url", URLS)
async def test_a_parse(
    async_client: httpx2.AsyncClient,
    assert_video_reachable: VideoChecker,
    url: str,
) -> None:
    extractor = Aniboom(async_client)
    videos = await extractor.extract(url)
    assert videos, f"no videos parsed from {url}"
    for v in videos:
        assert_video_reachable(v)
