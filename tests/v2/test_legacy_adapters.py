from __future__ import annotations

from typing import Any

import httpx
import pytest

from anicli_api.base import (
    BaseAnime,
    BaseEpisode,
    BaseExtractor,
    BaseOngoing,
    BaseSearch,
    BaseSource,
)
from anicli_api.player.base import Video
from anicli_api.source.animego import (
    Anime as AnimeGoAnime,
    Episode as AnimeGoEpisode,
    Extractor as AnimeGoExtractor,
    Ongoing as AnimeGoOngoing,
    Search as AnimeGoSearch,
    Source as AnimeGoSource,
)
from anicli_api.source.animevost import (
    Anime as AnimeVostAnime,
    Episode as AnimeVostEpisode,
    Extractor as AnimeVostExtractor,
    Ongoing as AnimeVostOngoing,
    Search as AnimeVostSearch,
    Source as AnimeVostSource,
)
from anicli_api.v2.adapter import (
    LegacyAdapter,
    LegacyAnime,
    LegacyEpisode,
    LegacyOngoing,
    LegacySearch,
    LegacySource,
)
from anicli_api.v2.models import (
    Anime as V2Anime,
    Episode as V2Episode,
    SearchResult as V2SearchResult,
    Source as V2Source,
)
from anicli_api.v2.source.animego import AnimeGo
from anicli_api.v2.source.animevost import AnimeVost
from anicli_api.v2.source.base import BaseProvider
from tests.v2.test_animego import make_animego_mock_handler
from tests.v2.test_animevost import create_mock_handler as make_animevost_mock_handler


# ============================================================================
# AnimeVost Legacy Adapter Tests
# ============================================================================


def test_animevost_adapter_sync_pipeline_mocked():
    handler = make_animevost_mock_handler(hd_reachable=True)
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    extractor = AnimeVostExtractor(http_client=sync_client, http_async_client=async_client)
    assert isinstance(extractor, BaseExtractor)
    assert extractor.http is sync_client
    assert extractor.http_async is async_client

    # Search
    searches = extractor.search("lain")
    assert searches
    search_item = searches[0]
    assert isinstance(search_item, BaseSearch)
    assert isinstance(search_item, AnimeVostSearch)
    assert search_item.http is sync_client
    assert search_item.http_async is async_client

    # Get Anime
    anime = search_item.get_anime()
    assert isinstance(anime, BaseAnime)
    assert isinstance(anime, AnimeVostAnime)
    assert anime.title
    assert anime.http is sync_client

    # Get Episodes
    episodes = anime.get_episodes()
    assert episodes
    ep = episodes[0]
    assert isinstance(ep, BaseEpisode)
    assert isinstance(ep, AnimeVostEpisode)
    assert ep.title
    assert ep.ordinal == 1
    assert ep.http is sync_client

    # Get Sources
    sources = ep.get_sources()
    assert sources
    source = sources[0]
    assert isinstance(source, BaseSource)
    assert isinstance(source, AnimeVostSource)
    assert source.http is sync_client

    # Get Videos -> list[Video]
    videos = source.get_videos()
    assert videos
    for v in videos:
        assert isinstance(v, Video)
        assert v.type == "mp4"
        assert v.url.startswith("http")
    assert any(v.quality == 720 for v in videos)
    assert any(v.quality == 480 for v in videos)

    # Ongoing
    ongoings = extractor.ongoing()
    assert ongoings
    ong = ongoings[0]
    assert isinstance(ong, BaseOngoing)
    assert isinstance(ong, AnimeVostOngoing)
    assert ong.http is sync_client


@pytest.mark.asyncio
async def test_animevost_adapter_async_pipeline_mocked():
    handler = make_animevost_mock_handler(hd_reachable=True)
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    extractor = AnimeVostExtractor(http_client=sync_client, http_async_client=async_client)

    # Async Search
    searches = await extractor.a_search("lain")
    assert searches
    search_item = searches[0]
    assert search_item.http_async is async_client

    # Async Get Anime
    anime = await search_item.a_get_anime()
    assert isinstance(anime, AnimeVostAnime)
    assert anime.title
    assert anime.http_async is async_client

    # Async Get Episodes
    episodes = await anime.a_get_episodes()
    assert episodes
    ep = episodes[0]
    assert ep.http_async is async_client

    # Async Get Sources
    sources = await ep.a_get_sources()
    assert sources
    source = sources[0]
    assert source.http_async is async_client

    # Async Get Videos
    videos = await source.a_get_videos()
    assert videos
    for v in videos:
        assert isinstance(v, Video)
    assert any(v.quality == 720 for v in videos)

    # Async Ongoing
    ongoings = await extractor.a_ongoing()
    assert ongoings
    ong = ongoings[0]
    assert isinstance(ong, AnimeVostOngoing)
    assert ong.http_async is async_client


# ============================================================================
# AnimeGo Legacy Adapter Tests
# ============================================================================


def test_animego_adapter_sync_pipeline_mocked():
    handler = make_animego_mock_handler()
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    extractor = AnimeGoExtractor(http_client=sync_client, http_async_client=async_client)
    assert isinstance(extractor, BaseExtractor)
    assert extractor.http is sync_client
    assert extractor.http_async is async_client

    # Search
    searches = extractor.search("lain")
    assert searches
    search_item = searches[0]
    assert isinstance(search_item, BaseSearch)
    assert isinstance(search_item, AnimeGoSearch)
    assert search_item.title == "Эксперименты Лэйн"
    assert search_item.url == "/anime/eksperimenty-leyn-1114"
    assert search_item.http is sync_client
    assert search_item.http_async is async_client

    # Get Anime
    anime = search_item.get_anime()
    assert isinstance(anime, BaseAnime)
    assert isinstance(anime, AnimeGoAnime)
    assert anime.id == "1114"
    assert anime.title == "Эксперименты Лэйн"
    assert anime.http is sync_client

    # Get Episodes
    episodes = anime.get_episodes()
    assert episodes
    ep = episodes[0]
    assert isinstance(ep, BaseEpisode)
    assert isinstance(ep, AnimeGoEpisode)
    assert ep.ordinal == 1
    assert ep.title == "Weird"
    assert ep.http is sync_client

    # Get Sources
    sources = ep.get_sources()
    assert sources
    source = sources[0]
    assert isinstance(source, BaseSource)
    assert isinstance(source, AnimeGoSource)
    assert source.title == "AniLibria"
    assert "kodikplayer.com" in source.url
    assert source.http is sync_client

    # Get Videos -> list[Video] (mock handler handles Kodik embed)
    videos = source.get_videos()
    assert videos
    for v in videos:
        assert isinstance(v, Video)
        assert v.type == "m3u8"
        assert "manifest.m3u8" in v.url
    assert any(v.quality == 360 for v in videos)
    assert any(v.quality == 720 for v in videos)

    # Ongoing
    ongoings = extractor.ongoing()
    assert ongoings
    ong = ongoings[0]
    assert isinstance(ong, BaseOngoing)
    assert isinstance(ong, AnimeGoOngoing)
    assert ong.http is sync_client
    assert ong.episode == "1"


@pytest.mark.asyncio
async def test_animego_adapter_async_pipeline_mocked():
    handler = make_animego_mock_handler()
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    extractor = AnimeGoExtractor(http_client=sync_client, http_async_client=async_client)

    # Async Search
    searches = await extractor.a_search("lain")
    assert searches
    search_item = searches[0]
    assert search_item.http_async is async_client

    # Async Get Anime
    anime = await search_item.a_get_anime()
    assert isinstance(anime, AnimeGoAnime)
    assert anime.id == "1114"
    assert anime.http_async is async_client

    # Async Get Episodes
    episodes = await anime.a_get_episodes()
    assert episodes
    ep = episodes[0]
    assert ep.http_async is async_client

    # Async Get Sources
    sources = await ep.a_get_sources()
    assert sources
    source = sources[0]
    assert source.http_async is async_client

    # Async Get Videos
    videos = await source.a_get_videos()
    assert videos
    for v in videos:
        assert isinstance(v, Video)
    assert any(v.quality == 360 for v in videos)
    assert any(v.quality == 720 for v in videos)

    # Async Ongoing
    ongoings = await extractor.a_ongoing()
    assert ongoings
    ong = ongoings[0]
    assert isinstance(ong, AnimeGoOngoing)
    assert ong.http_async is async_client


def test_animevost_manual_entity_instantiation_without_v2_cache():
    handler = make_animevost_mock_handler(hd_reachable=True)
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    # Manually constructed Search without _v2_result
    search = AnimeVostSearch(
        title="Lain",
        thumbnail="https://example.com/thumb.jpg",
        url="_",
        data={"id": 1234, "title": "Lain", "description": "desc", "urlImagePreview": "thumb.jpg"},
        http=sync_client,
        http_async=async_client,
    )
    anime = search.get_anime()
    assert anime.title == "Lain"
    assert anime.http is sync_client

    # Manually constructed Anime without _v2_anime
    anime_manual = AnimeVostAnime(
        title="Lain",
        thumbnail="thumb.jpg",
        description="desc",
        data={"id": 1234},
        http=sync_client,
        http_async=async_client,
    )
    episodes = anime_manual.get_episodes()
    assert len(episodes) == 2

    # Manually constructed Episode without _v2_episode
    ep_manual = AnimeVostEpisode(
        title="1 ep",
        ordinal=1,
        data={
            "id": 1234,
            "std": "https://video.animevost.org/480/ep1.mp4",
            "hd": "https://video.animevost.org/720/ep1.mp4",
            "name": "1 ep",
        },
        http=sync_client,
        http_async=async_client,
    )
    sources = ep_manual.get_sources()
    assert len(sources) == 1
    videos = sources[0].get_videos()
    assert len(videos) == 2


def test_animego_manual_entity_instantiation_without_v2_cache():
    handler = make_animego_mock_handler()
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    # Manually constructed Search without _v2_result
    search = AnimeGoSearch(
        title="Эксперименты Лэйн",
        thumbnail="thumb.jpg",
        url="/anime/eksperimenty-leyn-1114",
        http=sync_client,
        http_async=async_client,
    )
    anime = search.get_anime()
    assert anime.id == "1114"
    assert anime.http is sync_client

    # Manually constructed Anime without _v2_anime
    anime_manual = AnimeGoAnime(
        title="Эксперименты Лэйн",
        thumbnail="thumb.jpg",
        description="desc",
        id="1114",
        raw_json={},
        http=sync_client,
        http_async=async_client,
    )
    episodes = anime_manual.get_episodes()
    assert len(episodes) == 2

    # Manually constructed Episode without _v2_episode
    ep_manual = AnimeGoEpisode(
        title="Weird",
        ordinal=1,
        id="42782",
        dubbers={"1": "AniLibria"},
        videos=[],
        http=sync_client,
        http_async=async_client,
    )
    sources = ep_manual.get_sources()
    assert len(sources) == 1
    videos = sources[0].get_videos()
    assert len(videos) == 3


def test_animego_source_per_call_kwargs_forwarding():
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "player.min.js" in url:
            return httpx.Response(200, text=MOCK_KODIK_JS)
        if "/ftor" in url:
            return httpx.Response(
                200,
                json={
                    "links": {
                        "360": [{"src": "https://cdn.example.com/360.mp4:hls:manifest.m3u8"}],
                        "480": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}],
                        "720": [{"src": "https://cdn.example.com/720.mp4:hls:manifest.m3u8"}],
                    }
                },
            )
        if "kodik" in url:
            captured_headers.update(dict(request.headers))
            return httpx.Response(200, text=MOCK_KODIK_HTML)
        return httpx.Response(404)

    from tests.v2.test_animego import MOCK_KODIK_HTML, MOCK_KODIK_JS

    client = httpx.Client(transport=httpx.MockTransport(handler))
    source = AnimeGoSource(
        title="AniLibria",
        url="https://kodikplayer.com/seria/123/hash/720p",
        http=client,
        http_async=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    videos = source.get_videos(
        headers={"x-custom-header": "test-val"},
        cookies={"test_cookie": "cookie_val"},
        timeout=10.0,
    )
    assert videos
    assert captured_headers.get("x-custom-header") == "test-val"
    assert "test_cookie=cookie_val" in (captured_headers.get("cookie") or "")


# ============================================================================
# Generic LegacyAdapter Tests
# ============================================================================


def test_generic_legacy_adapter_animevost_sync_pipeline_mocked():
    handler = make_animevost_mock_handler(hd_reachable=True)
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    adapter = LegacyAdapter.from_provider("animevost", http_client=sync_client, http_async_client=async_client)
    assert isinstance(adapter, BaseExtractor)
    assert adapter.http is sync_client
    assert adapter.http_async is async_client
    assert "animevost" in adapter.source_name

    searches = adapter.search("lain")
    assert searches
    search_item = searches[0]
    assert isinstance(search_item, BaseSearch)
    assert isinstance(search_item, LegacySearch)
    assert search_item.title
    assert search_item.id

    anime = search_item.get_anime()
    assert isinstance(anime, BaseAnime)
    assert isinstance(anime, LegacyAnime)
    assert anime.title
    assert anime.id

    episodes = anime.get_episodes()
    assert episodes
    ep = episodes[0]
    assert isinstance(ep, BaseEpisode)
    assert isinstance(ep, LegacyEpisode)
    assert ep.title
    assert ep.ordinal == 1
    assert ep.num == "1"

    sources = ep.get_sources()
    assert sources
    source = sources[0]
    assert isinstance(source, BaseSource)
    assert isinstance(source, LegacySource)
    assert source.hd or source.std

    videos = source.get_videos()
    assert videos
    for v in videos:
        assert isinstance(v, Video)
        assert v.type == "mp4"
    assert any(v.quality == 720 for v in videos)

    ongoings = adapter.ongoing()
    assert ongoings
    ong = ongoings[0]
    assert isinstance(ong, BaseOngoing)
    assert isinstance(ong, LegacyOngoing)
    assert ong.title

    adapter.close()


@pytest.mark.asyncio
async def test_generic_legacy_adapter_animevost_async_pipeline_mocked():
    handler = make_animevost_mock_handler(hd_reachable=True)
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    provider = AnimeVost(http=async_client)
    adapter = LegacyAdapter(provider, http_client=sync_client)
    assert adapter.http_async is async_client

    searches = await adapter.a_search("lain")
    assert searches
    search_item = searches[0]
    assert isinstance(search_item, LegacySearch)

    anime = await search_item.a_get_anime()
    assert isinstance(anime, LegacyAnime)
    assert anime.title

    episodes = await anime.a_get_episodes()
    assert episodes
    ep = episodes[0]
    assert isinstance(ep, LegacyEpisode)

    sources = await ep.a_get_sources()
    assert sources
    source = sources[0]
    assert isinstance(source, LegacySource)

    videos = await source.a_get_videos()
    assert videos
    for v in videos:
        assert isinstance(v, Video)
    assert any(v.quality == 720 for v in videos)

    ongoings = await adapter.a_ongoing()
    assert ongoings
    assert isinstance(ongoings[0], LegacyOngoing)

    await adapter.aclose()


def test_generic_legacy_adapter_animego_pipeline_mocked():
    handler = make_animego_mock_handler()
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    with LegacyAdapter(AnimeGo, http_client=sync_client, http_async_client=async_client) as adapter:
        searches = adapter.search("lain")
        assert searches
        search_item = searches[0]
        assert isinstance(search_item, LegacySearch)
        assert search_item.title == "Эксперименты Лэйн"

        anime = search_item.get_anime()
        assert isinstance(anime, LegacyAnime)
        assert anime.id == "1114"

        episodes = anime.get_episodes()
        assert episodes
        ep = episodes[0]
        assert isinstance(ep, LegacyEpisode)
        assert ep.ordinal == 1

        sources = ep.get_sources()
        assert sources
        source = sources[0]
        assert isinstance(source, LegacySource)
        assert "kodikplayer.com" in source.url

        videos = source.get_videos()
        assert videos
        for v in videos:
            assert isinstance(v, Video)
            assert v.type == "m3u8"
        assert any(v.quality == 720 for v in videos)

        ongoings = adapter.ongoing()
        assert ongoings
        assert isinstance(ongoings[0], LegacyOngoing)


def test_generic_legacy_adapter_direct_video_fallback():
    class DirectProvider(BaseProvider):
        name = "direct"
        BASE_URL = "https://direct.example.com"

        async def search(self, query: str, page: int = 1) -> list[V2SearchResult]:
            return [V2SearchResult(id="1", title="Direct Movie", url="https://direct.example.com/1")]

        async def get_anime(self, target: Any) -> V2Anime:
            return V2Anime(id="1", title="Direct Movie", url="https://direct.example.com/1")

        async def get_episodes(self, target: Any) -> list[V2Episode]:
            return [V2Episode(id="1", title="Episode 1", ordinal=1)]

        async def get_sources(self, target: Any) -> list[V2Source]:
            return [
                V2Source(
                    id="s1",
                    title="Direct MP4",
                    url="https://video.example.com/stream.mp4",
                    extra={"std": "https://video.example.com/std.mp4"},
                )
            ]

    sync_client = httpx.Client()
    async_client = httpx.AsyncClient()
    adapter = LegacyAdapter(DirectProvider(http=async_client), http_client=sync_client)

    searches = adapter.search("movie")
    assert len(searches) == 1
    anime = searches[0].get_anime()
    episodes = anime.get_episodes()
    sources = episodes[0].get_sources()
    videos = sources[0].get_videos()

    assert videos
    assert all(isinstance(v, Video) for v in videos)
    assert any("stream.mp4" in v.url or "std.mp4" in v.url for v in videos)

    # Provider does not support ongoing
    assert adapter.ongoing() == []

    adapter.close()


def test_generic_legacy_adapter_errors_and_setters():
    with pytest.raises(TypeError):
        LegacyAdapter(12345)  # type: ignore[arg-type]

    sync_client = httpx.Client()
    async_client = httpx.AsyncClient()

    adapter = LegacyAdapter("animevost", http_client=sync_client, http_async_client=async_client)
    assert adapter.http is sync_client
    assert adapter.http_async is async_client

    new_sync = httpx.Client()
    new_async = httpx.AsyncClient()

    adapter.http = new_sync
    assert adapter.http is new_sync

    adapter.http_async = new_async
    assert adapter.http_async is new_async
    assert adapter.provider.http is new_async

    adapter.close()


