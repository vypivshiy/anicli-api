from __future__ import annotations

import httpx2
import pytest

from anicli_api.providers.aniliberty import Aniliberty
from tests.e2e.conftest import VideoChecker

pytestmark = pytest.mark.e2e

PARAMS_QUERIES = [("isekai",), ("Виолетта Эвергарден. Фильм",)]


@pytest.mark.asyncio
async def test_ongoiong_pipeline_async(
    async_client: httpx2.AsyncClient,
    assert_video_reachable: VideoChecker,
) -> None:
    provider = Aniliberty(client=async_client)
    ongs = await provider.ongoing()
    assert ongs

    anime = await provider.get_anime(ongs[0])
    assert anime.title
    episodes = await provider.get_episodes(anime)
    assert episodes

    sources = await provider.get_sources(episodes[0])
    assert sources

    videos = await provider.get_videos(sources[0])
    assert videos
    for v in videos:
        assert_video_reachable(v)


@pytest.mark.asyncio
@pytest.mark.parametrize("query", PARAMS_QUERIES)
async def test_search_pipeline_async(
    async_client: httpx2.AsyncClient,
    assert_video_reachable: VideoChecker,
    query: str,
) -> None:
    provider = Aniliberty(client=async_client)
    search_items = await provider.search(query)
    assert search_items
    anime = await provider.get_anime(search_items[0])
    assert anime.title

    episodes = await provider.get_episodes(anime)
    assert episodes

    sources = await provider.get_sources(episodes[0])
    assert sources

    videos = await provider.get_videos(sources[0])
    assert videos
    for v in videos:
        assert_video_reachable(v)
