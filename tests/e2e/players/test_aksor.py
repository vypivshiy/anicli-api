from __future__ import annotations

import httpx2
import pytest

from anicli_api.extractors.aksor import Aksor
from tests.e2e.conftest import VideoChecker

pytestmark = pytest.mark.e2e

URLS: list[str] = ["https://player.aksor.tv/video/be348c0423c77acd06f24bcbee51c5fc"]


@pytest.mark.asyncio
@pytest.mark.parametrize("url", URLS)
async def test_a_parse(
    async_client: httpx2.AsyncClient,
    assert_video_reachable: VideoChecker,
    url: str,
) -> None:
    extractor = Aksor(async_client)
    videos = await extractor.extract(url)
    assert videos, f"no videos parsed from {url}"
    for v in videos:
        assert_video_reachable(v)
