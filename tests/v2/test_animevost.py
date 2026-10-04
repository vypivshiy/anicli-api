from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from anicli_api.source.parsers.sscgen_runtime import Err, Ok, TransportErr
from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    ProviderError,
    ProviderNotFoundError,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    OngoingResult,
    SearchResult,
    Source,
)
from anicli_api.v2.source import (
    AnimeVost,
    BaseProvider,
    ProviderRegistry,
    SupportsOngoing,
    SupportsShikimori,
    get_provider,
    list_providers,
    provider_registry,
)

MOCK_RAW_ITEM = {
    "id": 1234,
    "title": "Serial Experiments Lain",
    "description": "Cyberpunk cult classic",
    "genre": "sci-fi, mystery, psychological",
    "year": "1998",
    "urlImagePreview": "https://animevost.org/preview/1234.jpg",
    "screenImage": ["https://animevost.org/screens/1234_1.jpg"],
    "isFavorite": 0,
    "isLikes": 0,
    "rating": 9.2,
    "votes": 4200,
    "timer": 0.0,
    "type": "TV",
    "director": "Ryutaro Nakamura",
    "series": "13",
}

MOCK_SEARCH_PAYLOAD = {
    "state": {
        "status": "success",
        "rek": 0,
        "page": 1,
        "count": 1,
    },
    "data": [MOCK_RAW_ITEM],
}

MOCK_EMPTY_SEARCH_PAYLOAD = {
    "state": {
        "status": "success",
        "rek": 0,
        "page": 1,
        "count": 0,
    },
    "data": [],
}

MOCK_PLAYLIST_PAYLOAD = [
    {
        "name": "1 episode",
        "hd": "https://video.animevost.org/720/ep1.mp4",
        "std": "https://video.animevost.org/480/ep1.mp4",
        "preview": "https://video.animevost.org/preview/ep1.jpg",
    },
    {
        "name": "2 episode",
        "hd": "https://video.animevost.org/720/ep2.mp4",
        "std": "https://video.animevost.org/480/ep2.mp4",
        "preview": "https://video.animevost.org/preview/ep2.jpg",
    },
]


def create_mock_handler(hd_reachable: bool = True) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "v1/search" in url:
            data = request.read().decode("utf-8", errors="ignore")
            if "notfound" in data:
                return httpx.Response(404, json={"error": "not found"})
            if "empty" in data:
                return httpx.Response(200, json=MOCK_EMPTY_SEARCH_PAYLOAD)
            if "error200" in data:
                return httpx.Response(200, json={"error": "Ничего не найдено"})
            return httpx.Response(200, json=MOCK_SEARCH_PAYLOAD)

        if "v1/last" in url:
            if "page=999" in url:
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(200, json=MOCK_SEARCH_PAYLOAD)

        if "v1/playlist" in url:
            data = request.read().decode("utf-8", errors="ignore")
            if "9999" in data:
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(200, json=MOCK_PLAYLIST_PAYLOAD)

        if "720/ep" in url:
            return httpx.Response(200 if hd_reachable else 404)

        return httpx.Response(404)

    return handler


@pytest.fixture
def mock_async_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))


@pytest.fixture
def provider(mock_async_client: httpx.AsyncClient) -> AnimeVost:
    return AnimeVost(http=mock_async_client)


# ---------------------------------------------------------------------------
# Capability Protocols & Hierarchy Tests
# ---------------------------------------------------------------------------


def test_provider_capability_protocols(provider: AnimeVost) -> None:
    assert isinstance(provider, BaseProvider)
    assert isinstance(provider, SupportsOngoing)
    assert not isinstance(provider, SupportsShikimori)


def test_provider_registry_discovery() -> None:
    assert get_provider("animevost") is AnimeVost
    assert get_provider("AnimeVost") is AnimeVost
    assert get_provider("  ANIMEVOST  ") is AnimeVost
    assert "animevost" in list_providers()
    assert "animevost" in provider_registry

    with pytest.raises(ProviderNotFoundError):
        get_provider("nonexistent_provider")

    custom_registry = ProviderRegistry()

    @custom_registry.register(name="custom")
    class CustomProvider(BaseProvider):
        async def search(self, query: str, page: int = 1) -> list[SearchResult]:
            return []

        async def get_anime(self, target: Any) -> Anime:
            return Anime(id="1", title="Custom", url="https://example.com")

        async def get_episodes(self, target: Any) -> list[Episode]:
            return []

        async def get_sources(self, target: Any) -> list[Source]:
            return []

    assert custom_registry.get_provider("custom") is CustomProvider
    assert "custom" in custom_registry.list_providers()


# ---------------------------------------------------------------------------
# BaseProvider Helpers & Unwrap Tests
# ---------------------------------------------------------------------------


def test_base_provider_helpers(provider: AnimeVost) -> None:
    sr = SearchResult(id="1234", title="Lain", url="https://animevost.org/tip/tv/1234-anime.html")
    assert provider.extract_id(sr) == "1234"
    assert provider.extract_url(sr) == "https://animevost.org/tip/tv/1234-anime.html"

    anime = Anime(id="5678", title="Title", url="https://example.com/5678")
    assert provider.extract_id(anime) == "5678"

    ep = Episode(id="1234_1", title="Episode 1", ordinal=1)
    assert provider.extract_id(ep) == "1234_1"

    assert provider.extract_id({"id": 999}) == "999"
    assert provider.extract_id(42) == "42"
    assert provider.extract_id("100") == "100"
    assert provider.extract_id("https://animevost.org/tip/tv/1234-anime.html") == "1234"

    assert provider.extract_url({"url": "https://test.com"}) == "https://test.com"
    assert provider.extract_url("https://direct.com") == "https://direct.com"

    with pytest.raises(TypeError):
        provider.extract_id(None)

    with pytest.raises(TypeError):
        provider.extract_url(None)


def test_base_provider_unwrap(provider: AnimeVost) -> None:
    # 1. Ok result
    ok_res = Ok(status=200, value={"success": True})
    assert provider.unwrap(ok_res) == {"success": True}

    # 2. 404 Err
    err_404 = Err(status=404, value={"error": "not found"})
    with pytest.raises(ContentNotFoundError) as exc_404:
        provider.unwrap(err_404)
    assert exc_404.value.status_code == 404

    # 3. 200 Err with Russian "not found"
    err_200 = Err(status=200, value={"error": "Ничего не найдено"})
    with pytest.raises(ContentNotFoundError):
        provider.unwrap(err_200)

    # 4. TransportErr
    err_transport = TransportErr(cause="Connection reset by peer")
    with pytest.raises(ProviderError) as exc_trans:
        provider.unwrap(err_transport)
    assert "Connection reset" in str(exc_trans.value)

    # 5. Generic 500 Err
    err_500 = Err(status=500, value={"error": "Internal Server Error"})
    with pytest.raises(ProviderError) as exc_500:
        provider.unwrap(err_500)
    assert exc_500.value.status_code == 500

    # 6. Raw passthrough
    raw_dict = {"direct": 123}
    assert provider.unwrap(raw_dict) == raw_dict


# ---------------------------------------------------------------------------
# AnimeVost Async Extraction Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_animevost_search(provider: AnimeVost) -> None:
    results = await provider.search("lain")
    assert len(results) == 1
    item = results[0]
    assert isinstance(item, SearchResult)
    assert item.id == "1234"
    assert item.title == "Serial Experiments Lain"
    assert item.url == "https://animevost.org/tip/tv/1234-anime.html"
    assert item.thumbnail == "https://animevost.org/preview/1234.jpg"
    assert item.extra["rating"] == 9.2

    # Empty result
    assert await provider.search("empty") == []

    # 404 result mapped to empty list
    assert await provider.search("notfound") == []

    # 200 error mapped to empty list
    assert await provider.search("error200") == []


@pytest.mark.asyncio
async def test_animevost_search_transport_error() -> None:
    def err_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Network is down")

    client = httpx.AsyncClient(transport=httpx.MockTransport(err_handler))
    failing_provider = AnimeVost(http=client)
    with pytest.raises(ProviderError):
        await failing_provider.search("lain")


@pytest.mark.asyncio
async def test_animevost_ongoing(provider: AnimeVost) -> None:
    ongoings = await provider.ongoing(page=1, quantity=30)
    assert len(ongoings) == 1
    ong = ongoings[0]
    assert isinstance(ong, OngoingResult)
    assert ong.id == "1234"
    assert ong.title == "Serial Experiments Lain"

    # Out of bounds page returns empty list
    assert await provider.ongoing(page=999) == []


@pytest.mark.asyncio
async def test_animevost_get_anime(provider: AnimeVost) -> None:
    # 1. From SearchResult
    results = await provider.search("lain")
    anime1 = await provider.get_anime(results[0])
    assert isinstance(anime1, Anime)
    assert anime1.id == "1234"
    assert anime1.title == "Serial Experiments Lain"
    assert anime1.genres == ["sci-fi", "mystery", "psychological"]
    assert anime1.extra["director"] == "Ryutaro Nakamura"
    assert anime1.extra["series"] == "13"
    assert anime1.extra["rating"] == 9.2

    # 2. From int ID
    anime2 = await provider.get_anime(1234)
    assert anime2.id == "1234"

    # 3. From string ID
    anime3 = await provider.get_anime("1234")
    assert anime3.id == "1234"

    # 4. From query string
    anime4 = await provider.get_anime("lain")
    assert anime4.id == "1234"

    # 5. Non-existent ID raises ContentNotFoundError
    with pytest.raises(ContentNotFoundError):
        await provider.get_anime(9999)

    # 6. Non-existent query raises ContentNotFoundError
    with pytest.raises(ContentNotFoundError):
        await provider.get_anime("notfound")


@pytest.mark.asyncio
async def test_animevost_get_episodes(provider: AnimeVost) -> None:
    # From Anime
    anime = await provider.get_anime(1234)
    episodes = await provider.get_episodes(anime)
    assert len(episodes) == 2

    ep1 = episodes[0]
    assert isinstance(ep1, Episode)
    assert ep1.id == "1234_1"
    assert ep1.title == "1 episode"
    assert ep1.ordinal == 1
    assert ep1.extra["std"] == "https://video.animevost.org/480/ep1.mp4"
    assert ep1.extra["hd"] == "https://video.animevost.org/720/ep1.mp4"

    # From SearchResult
    results = await provider.search("lain")
    assert len(await provider.get_episodes(results[0])) == 2

    # From int ID
    assert len(await provider.get_episodes(1234)) == 2

    # From URL string
    assert len(await provider.get_episodes("https://animevost.org/tip/tv/1234-anime.html")) == 2

    # Non-existent ID raises ContentNotFoundError
    with pytest.raises(ContentNotFoundError):
        await provider.get_episodes(9999)


@pytest.mark.asyncio
async def test_animevost_get_sources(provider: AnimeVost) -> None:
    episodes = await provider.get_episodes(1234)
    sources = await provider.get_sources(episodes[0])
    assert len(sources) == 1

    src = sources[0]
    assert isinstance(src, Source)
    assert src.title == "AnimeVost"
    assert src.url == "https://video.animevost.org/480/ep1.mp4"
    assert src.extra["hd"] == "https://video.animevost.org/720/ep1.mp4"

    # Composite string "1234_2"
    sources2 = await provider.get_sources("1234_2")
    assert len(sources2) == 1
    assert sources2[0].url == "https://video.animevost.org/480/ep2.mp4"

    # Numeric ID defaults to episode 1
    sources_num = await provider.get_sources(1234)
    assert len(sources_num) == 1
    assert sources_num[0].episode_id == "1234_1"

    # Direct URL
    direct_sources = await provider.get_sources("https://video.example.com/custom.mp4")
    assert len(direct_sources) == 1
    assert direct_sources[0].url == "https://video.example.com/custom.mp4"

    # Out of range episode raises ContentNotFoundError
    with pytest.raises(ContentNotFoundError):
        await provider.get_sources("1234_99")


def test_animevost_via_asyncio_run() -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    provider = AnimeVost(http=client)

    results = asyncio.run(provider.search("lain"))
    assert len(results) == 1
    assert results[0].id == "1234"

    anime = asyncio.run(provider.get_anime(results[0]))
    assert anime.id == "1234"

    episodes = asyncio.run(provider.get_episodes(anime))
    assert len(episodes) == 2

    sources = asyncio.run(provider.get_sources(episodes[0]))
    assert len(sources) == 1
    assert sources[0].url == "https://video.animevost.org/480/ep1.mp4"


@pytest.mark.asyncio
async def test_animevost_context_manager() -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    async with AnimeVost(http=client) as vost:
        assert not vost.http.is_closed
        results = await vost.search("lain")
        assert len(results) == 1
