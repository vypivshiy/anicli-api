from __future__ import annotations

import asyncio
import concurrent.futures
from typing import Any

import httpx
import pytest

from anicli_api.v2.client import (
    BoundProvider,
    Client,
    SyncBoundProvider,
    SyncClient,
)
from anicli_api.v2.exceptions import (
    PlayerError,
    ProviderNotFoundError,
    UnsupportedFeatureError,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    OngoingResult,
    SearchResult,
    Source,
    Videos,
)
from anicli_api.v2.adapter import LegacyAdapter
from anicli_api.v2.player import DirectStreamPlayer, player_registry
from anicli_api.v2.runner import BackgroundRunner
from anicli_api.v2.source.animego import AnimeGo, SyncAnimeGo
from anicli_api.v2.source.animevost import AnimeVost, SyncAnimeVost
from anicli_api.v2.source.base import SupportsOngoing, SupportsShikimori
from tests.v2.test_animego import make_animego_mock_handler
from tests.v2.test_animevost import create_mock_handler as make_animevost_mock_handler
from tests.v2.test_kodik import MOCK_HTML_PAGE, MOCK_JS_SCRIPT


def make_combined_mock_handler() -> Any:
    """Create a mock transport handler combining AnimeGo, AnimeVost, and Kodik endpoints."""
    animego_handler = make_animego_mock_handler()
    animevost_handler = make_animevost_mock_handler()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)

        # Kodik endpoints
        if "kodik" in url or "kodikplayer.com" in url:
            if "player.min.js" in url:
                return httpx.Response(200, text=MOCK_JS_SCRIPT)
            if "/ftor" in url:
                return httpx.Response(
                    200,
                    json={
                        "links": {
                            "360": [{"src": "https://cdn.example.com/360.mp4:hls:manifest.m3u8"}],
                            "480": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}],
                            "720": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}],
                        }
                    },
                )
            return httpx.Response(200, text=MOCK_HTML_PAGE)

        # AnimeVost endpoints
        if "animevost" in url:
            return animevost_handler(request)

        # AnimeGo & Shikimori endpoints
        return animego_handler(request)

    return handler


# ============================================================================
# 1. BackgroundRunner Tests
# ============================================================================


def test_runner_basic_execution() -> None:
    runner = BackgroundRunner()
    try:
        assert runner.is_running
        assert not runner.is_closed

        async def add(a: int, b: int) -> int:
            await asyncio.sleep(0.01)
            return a + b

        result = runner.run(add(2, 3))
        assert result == 5
    finally:
        runner.close()
    assert runner.is_closed
    assert not runner.is_running


def test_runner_sequential_execution() -> None:
    with BackgroundRunner() as runner:

        async def work(n: int) -> int:
            return n * 2

        results = [runner.run(work(i)) for i in range(5)]
        assert results == [0, 2, 4, 6, 8]


def test_runner_concurrent_threads() -> None:
    with BackgroundRunner() as runner:

        async def worker(tid: int) -> int:
            await asyncio.sleep(0.02)
            return tid * 10

        def thread_fn(tid: int) -> int:
            return runner.run(worker(tid))

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(thread_fn, i) for i in range(10)]
            results = [f.result() for f in futures]

        assert sorted(results) == [i * 10 for i in range(10)]


def test_runner_exception_propagation() -> None:
    with BackgroundRunner() as runner:

        async def faulty() -> None:
            await asyncio.sleep(0.01)
            raise ValueError("Something broke inside coroutine")

        with pytest.raises(ValueError, match="Something broke inside coroutine"):
            runner.run(faulty())


def test_runner_timeout() -> None:
    with BackgroundRunner() as runner:

        async def slow() -> None:
            await asyncio.sleep(1.0)

        with pytest.raises(concurrent.futures.TimeoutError):
            runner.run(slow(), timeout=0.05)


def test_runner_close_clean_shutdown() -> None:
    runner = BackgroundRunner()

    async def sleep_long() -> None:
        await asyncio.sleep(10.0)

    # Schedule long task without awaiting result directly
    _ = asyncio.run_coroutine_threadsafe(sleep_long(), runner._loop)
    # Now close runner - should cancel the task
    runner.close()

    assert runner.is_closed
    assert not runner.is_running

    # Subsequent run calls must raise RuntimeError
    async def dummy() -> int:
        return 42

    with pytest.raises(RuntimeError, match="BackgroundRunner is closed"):
        runner.run(dummy())


def test_runner_idempotent_close() -> None:
    runner = BackgroundRunner()
    runner.close()
    # Second close should be safe and not error
    runner.close()
    assert runner.is_closed


# ============================================================================
# 2. Client Lifecycle & Configuration Tests
# ============================================================================


@pytest.mark.asyncio
async def test_client_defaults() -> None:
    client = Client(
        headers={"X-Test-App": "AnicliTest"},
        proxy="http://default-proxy:8080",
        timeout=12.5,
    )
    try:
        assert client.http.headers.get("X-Test-App") == "AnicliTest"
        assert client.client is client.http
        assert not client.is_closed
    finally:
        await client.aclose()
    assert client.is_closed


@pytest.mark.asyncio
async def test_client_async_context_manager() -> None:
    async with Client() as c:
        assert not c.is_closed
    assert c.is_closed


@pytest.mark.asyncio
async def test_client_aclose_idempotent() -> None:
    c = Client()
    await c.aclose()
    await c.aclose()
    assert c.is_closed


@pytest.mark.asyncio
async def test_client_borrowed_http() -> None:
    raw_http = httpx.AsyncClient()
    try:
        c = Client(http=raw_http)
        assert c.http is raw_http
        await c.aclose()
        # Closing wrapper does not close borrowed client
        assert not raw_http.is_closed
    finally:
        await raw_http.aclose()


# ============================================================================
# 3. Cascading Overrides in Client.provider
# ============================================================================


@pytest.mark.asyncio
async def test_provider_inherits_client_defaults() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(
        headers={"User-Agent": "GlobalClient/1.0"},
        transport=mock_trans,
    ) as c:
        bound = c.provider("animego")
        assert isinstance(bound, BoundProvider)
        # Without overrides, shares client.http
        assert bound.http is c.http
        assert bound.name == "animego"
        assert bound.title == "AnimeGo"


@pytest.mark.asyncio
async def test_provider_scoped_proxy_override() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(
        headers={"User-Agent": "GlobalClient/1.0"},
        proxy="http://global-proxy:8080",
        transport=mock_trans,
    ) as c:
        bound = c.provider("animego", proxy="socks5://scoped-proxy:1080")
        assert bound.http is not c.http
        # Headers inherited
        assert bound.http.headers.get("User-Agent") == "GlobalClient/1.0"
        # Scoped client tracked and closed on aclose
        assert bound.http in c._scoped_clients


@pytest.mark.asyncio
async def test_provider_scoped_proxy_none_override() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(
        proxy="http://global-proxy:8080",
        transport=mock_trans,
    ) as c:
        bound = c.provider("animevost", proxy=None)
        assert bound.http is not c.http
        assert bound.http in c._scoped_clients


@pytest.mark.asyncio
async def test_provider_scoped_headers_merge() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(
        headers={"Global-Header": "g1", "Shared": "base"},
        transport=mock_trans,
    ) as c:
        bound = c.provider("animego", headers={"Provider-Header": "p1", "Shared": "override"})
        assert bound.http is not c.http
        assert bound.http.headers.get("Global-Header") == "g1"
        assert bound.http.headers.get("Provider-Header") == "p1"
        assert bound.http.headers.get("Shared") == "override"


@pytest.mark.asyncio
async def test_provider_scoped_timeout_override() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(timeout=10.0, transport=mock_trans) as c:
        bound = c.provider("animego", timeout=45.0)
        assert bound.http.timeout.read == 45.0


@pytest.mark.asyncio
async def test_scoped_clients_closed_on_client_aclose() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    c = Client(transport=mock_trans)
    bound1 = c.provider("animego", proxy="socks5://proxy1:1080")
    bound2 = c.provider("animevost", headers={"X-Scoped": "1"})
    scoped1 = bound1.http
    scoped2 = bound2.http

    assert not scoped1.is_closed
    assert not scoped2.is_closed

    await c.aclose()

    assert scoped1.is_closed
    assert scoped2.is_closed
    assert c.is_closed


@pytest.mark.asyncio
async def test_unknown_provider_raises_not_found() -> None:
    async with Client() as c:
        with pytest.raises(ProviderNotFoundError, match="nonexistent_provider"):
            c.provider("nonexistent_provider")


@pytest.mark.asyncio
async def test_provider_by_class_and_shortcuts() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as c:
        bound_go = c.provider(AnimeGo)
        assert isinstance(bound_go, BoundProvider)
        assert bound_go.name == "animego"

        bound_vost = c.provider(AnimeVost)
        assert isinstance(bound_vost, BoundProvider)
        assert bound_vost.name == "animevost"

        shortcut_go = c.animego()
        assert isinstance(shortcut_go, BoundProvider)
        assert shortcut_go.name == "animego"

        shortcut_vost = c.animevost()
        assert isinstance(shortcut_vost, BoundProvider)
        assert shortcut_vost.name == "animevost"


# ============================================================================
# 4. BoundProvider Polymorphic Navigation & Capabilities Tests
# ============================================================================


@pytest.mark.asyncio
async def test_bound_provider_metadata() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as c:
        go = c.animego()
        assert go.name == "animego"
        assert go.title == "AnimeGo"
        assert go.supports_ongoing is True
        assert go.supports_shikimori is True
        assert "BoundProvider" in repr(go)

        vost = c.animevost()
        assert vost.name == "animevost"
        assert vost.title == "AnimeVost"
        assert vost.supports_ongoing is True
        assert vost.supports_shikimori is False


@pytest.mark.asyncio
async def test_bound_provider_capabilities() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as c:
        go = c.animego()
        ongoings = await go.ongoing(page=1)
        assert isinstance(ongoings, list)
        assert len(ongoings) > 0
        assert isinstance(ongoings[0], OngoingResult)

        shiki_anime = await go.get_by_shikimori_id(1114)
        assert isinstance(shiki_anime, Anime)
        assert shiki_anime.title == "Эксперименты Лэйн"

        # AnimeVost does NOT support shikimori resolution
        vost = c.animevost()
        with pytest.raises(UnsupportedFeatureError, match="does not support Shikimori"):
            await vost.get_by_shikimori_id(1114)


@pytest.mark.asyncio
async def test_bound_provider_polymorphic_navigation() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as c:
        go = c.animego()

        # 1. Search
        results = await go.search("lain")
        assert len(results) > 0
        sr = results[0]
        assert isinstance(sr, SearchResult)

        # 2. Get Anime via SearchResult, raw string slug, or id
        anime_from_sr = await go.get_anime(sr)
        assert isinstance(anime_from_sr, Anime)
        assert anime_from_sr.id == "1114"

        anime_from_str = await go.get_anime("/anime/eksperimenty-leyn-1114")
        assert isinstance(anime_from_str, Anime)

        # 3. Get Episodes via Anime, SearchResult, or raw string/int ID
        episodes_from_anime = await go.get_episodes(anime_from_sr)
        assert len(episodes_from_anime) > 0
        ep = episodes_from_anime[0]
        assert isinstance(ep, Episode)

        episodes_from_sr = await go.get_episodes(sr)
        assert len(episodes_from_sr) == len(episodes_from_anime)

        episodes_from_id = await go.get_episodes("1114")
        assert len(episodes_from_id) == len(episodes_from_anime)

        # 4. Get Sources via Episode or raw ID
        sources_from_ep = await go.get_sources(ep)
        assert len(sources_from_ep) > 0
        src = sources_from_ep[0]
        assert isinstance(src, Source)

        sources_from_id = await go.get_sources(ep.id)
        assert len(sources_from_id) == len(sources_from_ep)


@pytest.mark.asyncio
async def test_bound_provider_video_extraction() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as c:
        go = c.animego()
        episodes = await go.get_episodes("1114")
        sources = await go.get_sources(episodes[0])
        assert len(sources) > 0

        # Video extraction via Source instance
        videos = await go.extract_video(sources[0])
        assert isinstance(videos, Videos)
        assert len(videos) == 3
        assert [v.quality for v in videos] == [360, 480, 720]
        assert videos.best is not None
        assert videos.best.quality == 720

        # Video extraction via direct string URL
        videos_str = await go.extract_video("https://kodikplayer.com/seria/123/abc/720p")
        assert isinstance(videos_str, Videos)
        assert len(videos_str) == 3

        # Extraction via Client directly
        videos_via_client = await c.extract_video(sources[0])
        assert isinstance(videos_via_client, Videos)
        assert len(videos_via_client) == 3


@pytest.mark.asyncio
async def test_bound_provider_animevost_direct_video_extraction() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as c:
        vost = c.animevost()
        episodes = await vost.get_episodes(1234)
        sources = await vost.get_sources(episodes[0])
        assert len(sources) == 1

        videos = await vost.extract_video(sources[0])
        assert isinstance(videos, Videos)
        assert len(videos) == 2
        assert [v.quality for v in videos] == [480, 720]


@pytest.mark.asyncio
async def test_bound_provider_unsupported_player_raises() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as c:
        go = c.animego()
        unknown_source = Source(
            id="unknown_1",
            title="UnknownPlayer",
            url="https://unknown-streaming-site.com/embed/999",
        )
        with pytest.raises(PlayerError, match="No player extractor found"):
            await go.extract_video(unknown_source)


# ============================================================================
# 5. SyncClient and SyncBoundProvider Tests
# ============================================================================


def test_sync_client_context_manager() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    with SyncClient(transport=mock_trans) as c:
        assert not c.is_closed
        assert c.runner.is_running
    assert c.is_closed
    assert c.runner.is_closed


def test_sync_client_provider_navigation() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    with SyncClient(transport=mock_trans) as c:
        p = c.provider("animego")
        assert isinstance(p, SyncBoundProvider)
        assert p.name == "animego"
        assert p.title == "AnimeGo"
        assert p.supports_ongoing is True
        assert p.supports_shikimori is True
        assert "SyncBoundProvider" in repr(p)

        # Synchronous search
        results = p.search("lain")
        assert len(results) > 0
        assert isinstance(results[0], SearchResult)

        # Synchronous get_anime
        anime = p.get_anime(results[0])
        assert isinstance(anime, Anime)
        assert anime.id == "1114"

        # Synchronous get_episodes
        episodes = p.get_episodes(anime)
        assert len(episodes) > 0
        assert isinstance(episodes[0], Episode)

        # Synchronous get_sources
        sources = p.get_sources(episodes[0])
        assert len(sources) > 0
        assert isinstance(sources[0], Source)

        # Synchronous extract_video
        videos = p.extract_video(sources[0])
        assert isinstance(videos, Videos)
        assert len(videos) == 3
        assert videos.best is not None
        assert videos.best.quality == 720

        # Synchronous capability calls
        ongoings = p.ongoing(page=1)
        assert len(ongoings) > 0
        assert isinstance(ongoings[0], OngoingResult)

        shiki = p.get_by_shikimori_id(1114)
        assert isinstance(shiki, Anime)

        # Extraction via SyncClient directly
        client_videos = c.extract_video(sources[0])
        assert isinstance(client_videos, Videos)
        assert len(client_videos) == 3


def test_sync_client_cascading_overrides() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    with SyncClient(
        headers={"Default-Header": "def"},
        proxy="http://global-proxy:8080",
        transport=mock_trans,
    ) as c:
        # Default provider inherits
        p1 = c.provider("animego")
        assert p1.http is c.http

        # Scoped provider gets new client with merged headers
        p2 = c.provider("animego", headers={"Custom-Header": "c1"}, proxy="socks5://p2:1080")
        assert p2.http is not c.http
        assert p2.http.headers.get("Default-Header") == "def"
        assert p2.http.headers.get("Custom-Header") == "c1"


def test_sync_client_shortcuts() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    with SyncClient(transport=mock_trans) as c:
        go = c.animego()
        assert isinstance(go, SyncBoundProvider)
        assert go.name == "animego"

        vost = c.animevost()
        assert isinstance(vost, SyncBoundProvider)
        assert vost.name == "animevost"

        # AnimeVost unsupported shikimori in sync mode
        with pytest.raises(UnsupportedFeatureError):
            vost.get_by_shikimori_id(1234)


def test_sync_bound_provider_getattr_coroutine() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    with SyncClient(transport=mock_trans) as c:
        go = c.animego()
        # Direct access to underlying provider's extract_id
        extracted_id = go.extract_id("https://animego.me/anime/eksperimenty-leyn-1114")
        assert extracted_id == "1114"


# ============================================================================
# 6. End-to-End Pipeline Traversal Tests
# ============================================================================


@pytest.mark.asyncio
async def test_e2e_animego_async_pipeline() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as client:
        provider = client.provider("animego")

        # Step 1: Search
        search_results = await provider.search("lain")
        assert len(search_results) >= 1
        first_result = search_results[0]
        assert first_result.id == "1114"
        assert "Лэйн" in first_result.title

        # Step 2: Get Anime metadata
        anime = await provider.get_anime(first_result)
        assert anime.id == "1114"
        assert len(anime.genres) > 0

        # Step 3: Get Episodes
        episodes = await provider.get_episodes(anime)
        assert len(episodes) >= 1
        first_episode = episodes[0]
        assert first_episode.ordinal == 1

        # Step 4: Get Sources
        sources = await provider.get_sources(first_episode)
        assert len(sources) >= 1
        source = sources[0]
        assert "kodik" in source.url.lower()

        # Step 5: Extract Videos
        videos = await provider.extract_video(source)
        assert isinstance(videos, Videos)
        assert len(videos) == 3
        best = videos.best
        assert best is not None
        assert best.quality == 720
        assert best.format == "m3u8"
        assert "https://cdn.example.com" in best.url


def test_e2e_animego_sync_pipeline() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    with SyncClient(transport=mock_trans) as client:
        provider = client.provider("animego")

        # Step 1: Search
        search_results = provider.search("lain")
        assert len(search_results) >= 1
        first_result = search_results[0]
        assert first_result.id == "1114"

        # Step 2: Get Anime
        anime = provider.get_anime(first_result)
        assert anime.id == "1114"

        # Step 3: Get Episodes
        episodes = provider.get_episodes(anime)
        assert len(episodes) >= 1
        first_episode = episodes[0]

        # Step 4: Get Sources
        sources = provider.get_sources(first_episode)
        assert len(sources) >= 1

        # Step 5: Extract Videos
        videos = provider.extract_video(sources[0])
        assert isinstance(videos, Videos)
        assert len(videos) == 3
        assert videos.best is not None
        assert videos.best.quality == 720


@pytest.mark.asyncio
async def test_e2e_animevost_async_pipeline() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    async with Client(transport=mock_trans) as client:
        provider = client.provider("animevost")

        # Step 1: Search
        search_results = await provider.search("lain")
        assert len(search_results) >= 1

        # Step 2: Get Anime
        anime = await provider.get_anime(search_results[0])
        assert anime.id == "1234"

        # Step 3: Get Episodes
        episodes = await provider.get_episodes(anime)
        assert len(episodes) >= 1

        # Step 4: Get Sources
        sources = await provider.get_sources(episodes[0])
        assert len(sources) == 1
        assert sources[0].url.startswith("https://video.animevost.org")

        # Step 5: Extract Videos
        videos = await provider.extract_video(sources[0])
        assert isinstance(videos, Videos)
        assert len(videos) == 2
        assert videos.best is not None
        assert videos.best.quality == 720
        assert videos.worst is not None
        assert videos.worst.quality == 480


def test_e2e_animevost_sync_pipeline() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    with SyncClient(transport=mock_trans) as client:
        provider = client.provider("animevost")

        search_results = provider.search("lain")
        assert len(search_results) >= 1

        anime = provider.get_anime(search_results[0])
        assert anime.id == "1234"

        episodes = provider.get_episodes(anime)
        assert len(episodes) >= 1

        sources = provider.get_sources(episodes[0])
        assert len(sources) == 1

        videos = provider.extract_video(sources[0])
        assert isinstance(videos, Videos)
        assert len(videos) == 2
        assert videos.best is not None
        assert videos.best.quality == 720


def test_spec_requirement_18_capability_protocols() -> None:
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    client = Client(transport=mock_trans)
    vost = client.provider("animevost")
    go = client.provider("animego")

    assert not isinstance(vost, SupportsShikimori)
    assert isinstance(go, SupportsShikimori)
    assert isinstance(vost, SupportsOngoing)
    assert isinstance(go, SupportsOngoing)

    sync_client = SyncClient(transport=mock_trans)
    try:
        s_vost = sync_client.provider("animevost")
        s_go = sync_client.provider("animego")

        assert not isinstance(s_vost, SupportsShikimori)
        assert isinstance(s_go, SupportsShikimori)
        assert isinstance(s_vost, SupportsOngoing)
        assert isinstance(s_go, SupportsOngoing)
    finally:
        sync_client.close()


@pytest.mark.asyncio
async def test_direct_stream_player_resolution_and_extraction() -> None:
    # 1. Direct stream player resolution
    assert player_registry.resolve("https://cdn.example.com/video.mp4") is DirectStreamPlayer
    assert player_registry.resolve("https://cdn.example.com/stream.m3u8?token=xyz") is DirectStreamPlayer

    # 2. Extract direct stream
    async with httpx.AsyncClient() as http:
        res = await player_registry.extract("https://cdn.example.com/video_720p.mp4", http=http)
        assert isinstance(res, Videos)
        assert len(res) == 1
        assert res[0].format == "mp4"
        assert res[0].quality == 720

        # With extra std and hd
        res_extra = await player_registry.extract(
            "https://cdn.example.com/video.mp4",
            http=http,
            extra={"std": "https://cdn.example.com/480.mp4", "hd": "https://cdn.example.com/720.mp4"},
        )
        assert len(res_extra) == 2
        assert [v.quality for v in res_extra] == [480, 720]


@pytest.mark.asyncio
async def test_safe_synchronous_execution_from_running_event_loop() -> None:
    # Running inside an active asyncio loop: bare asyncio.run() would raise RuntimeError
    mock_trans = httpx.MockTransport(make_combined_mock_handler())
    sync_http = httpx.Client(transport=mock_trans)

    # 1. SyncAnimeGo
    sync_go = SyncAnimeGo(client=sync_http)
    try:
        res_go = sync_go.search("lain")
        assert len(res_go) > 0
        anime_go = sync_go.get_anime(res_go[0])
        assert anime_go.id == "1114"
        episodes_go = sync_go.get_episodes(anime_go)
        assert len(episodes_go) > 0
        sources_go = sync_go.get_sources(episodes_go[0])
        assert len(sources_go) > 0
        shiki_go = sync_go.get_by_shikimori_id(1114)
        assert shiki_go.id == "1114"
    finally:
        sync_go.close()

    # 2. SyncAnimeVost
    sync_vost = SyncAnimeVost(client=sync_http)
    try:
        res_vost = sync_vost.search("lain")
        assert len(res_vost) > 0
        anime_vost = sync_vost.get_anime(res_vost[0])
        assert anime_vost.id == "1234"
        episodes_vost = sync_vost.get_episodes(anime_vost)
        assert len(episodes_vost) > 0
        sources_vost = sync_vost.get_sources(episodes_vost[0])
        assert len(sources_vost) > 0
    finally:
        sync_vost.close()

    # 3. LegacyAdapter entities
    async_http = httpx.AsyncClient(transport=mock_trans)
    adapter = LegacyAdapter.from_provider("animego", http_client=sync_http, http_async_client=async_http)
    try:
        searches = adapter.search("lain")
        assert len(searches) > 0
        # Calling get_anime on LegacySearch inside running event loop:
        legacy_anime = searches[0].get_anime()
        assert legacy_anime.title
        legacy_episodes = legacy_anime.get_episodes()
        assert len(legacy_episodes) > 0
        legacy_sources = legacy_episodes[0].get_sources()
        assert len(legacy_sources) > 0
    finally:
        adapter.close()
