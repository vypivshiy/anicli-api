from __future__ import annotations

import httpx2
import pytest

from anicli_api.exceptions import APIExtractorError
from anicli_api.providers.yummy_anime import YummyAnime
from tests.e2e.conftest import VideoChecker

pytestmark = pytest.mark.e2e

PARAMS_QUERIES = [("lain",), ("Кланнад — Фильм",)]


@pytest.mark.asyncio
async def test_ongoiong_pipeline_async(
    async_client: httpx2.AsyncClient,
    assert_video_reachable: VideoChecker,
) -> None:
    provider = YummyAnime(client=async_client)
    ongs = await provider.ongoing()
    assert ongs
    worked = 0
    for ong in ongs:
        anime = await provider.get_anime(ong)
        assert anime.title
        episodes = await provider.get_episodes(anime)
        if not episodes:
            continue

        sources = await provider.get_sources(episodes[0])
        assert sources

        videos = []
        for src in sources:
            try:
                videos = await provider.get_videos(src)
            except APIExtractorError:
                continue
            if videos:
                break
        assert videos, f"no working source for {anime.title!r}"
        for v in videos:
            assert_video_reachable(v)
        worked += 1
        break
    assert worked >= 1, "no ongoing produced working videos"


@pytest.mark.asyncio
@pytest.mark.parametrize("query", PARAMS_QUERIES)
async def test_search_pipeline_async(
    async_client: httpx2.AsyncClient,
    assert_video_reachable: VideoChecker,
    query: str,
) -> None:
    provider = YummyAnime(client=async_client)
    search_items = await provider.search(query)
    assert search_items
    anime = await provider.get_anime(search_items[0])
    assert anime.title

    episodes = await provider.get_episodes(anime)
    assert episodes

    sources = await provider.get_sources(episodes[0])
    assert sources

    videos = []
    for src in sources:
        try:
            videos = await provider.get_videos(src)
        except APIExtractorError:
            continue
        if videos:
            break
    assert videos
    for v in videos:
        assert_video_reachable(v)
