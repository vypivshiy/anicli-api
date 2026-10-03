from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest

from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    DetachedEntityError,
    SourceError,
    UnsupportedFeatureError,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    Media,
    MediaStream,
    OngoingResult,
    SearchResult,
    Source,
    asdict,
)
from anicli_api.v2.source.animevost import AnimeVost, SyncAnimeVost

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


# ---------------------------------------------------------------------------
# DTO Contract, Serialization & Detachment Tests
# ---------------------------------------------------------------------------


def test_dto_serialization_and_deserialization():
    client_mock = MagicMock()

    # SearchResult
    sr = SearchResult(
        id="1234",
        title="Lain",
        url="https://animevost.org/1234",
        thumbnail="https://example.com/thumb.jpg",
        description="Desc",
        extra={"rating": 9.2},
        _client=client_mock,
    )
    sr_dict = sr.to_dict()
    assert "_client" not in sr_dict
    assert sr_dict["id"] == "1234"
    assert asdict(sr) == sr_dict

    sr_json = sr.to_json()
    assert "_client" not in sr_json
    assert json.loads(sr_json) == sr_dict

    sr_recreated = SearchResult.from_dict(sr_dict)
    assert sr_recreated == sr
    assert sr_recreated._client is None
    assert SearchResult.from_json(sr_json) == sr

    # OngoingResult
    ong = OngoingResult(
        id="5678",
        title="Ongoing Title",
        url="https://animevost.org/5678",
        extra={"year": "2024"},
        _client=client_mock,
    )
    ong_dict = ong.to_dict()
    assert "_client" not in ong_dict
    assert asdict(ong) == ong_dict
    ong_recreated = OngoingResult.from_dict(ong_dict)
    assert ong_recreated == ong
    assert ong_recreated._client is None

    # Anime
    anime = Anime(
        id="1234",
        title="Lain",
        url="https://animevost.org/1234",
        genres=["sci-fi", "psychological"],
        extra={"rating": 9.2, "director": "Ryutaro Nakamura"},
        _client=client_mock,
    )
    anime_dict = anime.to_dict()
    assert "_client" not in anime_dict
    assert anime_dict["genres"] == ["sci-fi", "psychological"]
    assert asdict(anime) == anime_dict
    anime_recreated = Anime.from_dict(anime_dict)
    assert anime_recreated == anime
    assert anime_recreated._client is None
    assert str(anime) == "Lain"

    # Episode
    ep = Episode(
        id="1234_1",
        title="Weird",
        ordinal=1,
        anime_id="1234",
        extra={"std": "https://example.com/480.mp4"},
        _client=client_mock,
    )
    ep_dict = ep.to_dict()
    assert "_client" not in ep_dict
    assert ep_dict["ordinal"] == 1
    assert asdict(ep) == ep_dict
    ep_recreated = Episode.from_dict(ep_dict)
    assert ep_recreated == ep
    assert ep_recreated._client is None
    assert str(ep) == "[1] Weird"

    # Source
    src = Source(
        id="1234_1_animevost",
        title="AnimeVost",
        url="https://example.com/480.mp4",
        episode_id="1234_1",
        context={"referer": "https://animevost.org"},
        extra={"std": "https://example.com/480.mp4", "hd": "https://example.com/720.mp4"},
        _client=client_mock,
    )
    src_dict = src.to_dict()
    assert "_client" not in src_dict
    assert src_dict["context"] == {"referer": "https://animevost.org"}
    assert asdict(src) == src_dict
    src_recreated = Source.from_dict(src_dict)
    assert src_recreated == src
    assert src_recreated._client is None
    assert str(src) == "[AnimeVost] https://example.com/480.mp4"


def test_dto_detachment_raises_error():
    sr = SearchResult(id="1", title="T", url="U")
    with pytest.raises(DetachedEntityError) as exc_sr:
        sr.get_anime()
    assert "detached" in str(exc_sr.value).lower()
    assert "get_anime" in str(exc_sr.value)

    ong = OngoingResult(id="1", title="T", url="U")
    with pytest.raises(DetachedEntityError) as exc_ong:
        ong.get_anime()
    assert "detached" in str(exc_ong.value).lower()

    anime = Anime(id="1", title="T", url="U")
    with pytest.raises(DetachedEntityError) as exc_anime:
        anime.get_episodes()
    assert "get_episodes" in str(exc_anime.value)

    ep = Episode(id="1", title="T", ordinal=1)
    with pytest.raises(DetachedEntityError) as exc_ep:
        ep.get_sources()
    assert "get_sources" in str(exc_ep.value)

    src = Source(id="1", title="T", url="U")
    with pytest.raises(DetachedEntityError) as exc_src:
        src.get_media()
    assert "get_media" in str(exc_src.value)


# ---------------------------------------------------------------------------
# SyncAnimeVost Unit Tests
# ---------------------------------------------------------------------------


def test_sync_animevost_search():
    client = httpx.Client(transport=httpx.MockTransport(create_mock_handler()))
    vost = SyncAnimeVost(client=client)

    # 1. Successful search
    results = vost.search("lain")
    assert len(results) == 1
    assert results[0].id == "1234"
    assert results[0].title == "Serial Experiments Lain"
    assert results[0].url == "https://animevost.org/tip/tv/1234-anime.html"
    assert results[0].thumbnail == "https://animevost.org/preview/1234.jpg"
    assert results[0]._client is vost

    # 2. Empty search results
    empty = vost.search("empty")
    assert empty == []

    # 3. 404 response mapped to empty list
    notfound = vost.search("notfound")
    assert notfound == []

    # 4. 200 response with error message
    err200 = vost.search("error200")
    assert err200 == []


def test_sync_animevost_transport_error():
    def err_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Network down")

    vost = SyncAnimeVost(client=httpx.Client(transport=httpx.MockTransport(err_handler)))
    with pytest.raises(SourceError):
        vost.search("lain")


def test_sync_animevost_ongoing():
    client = httpx.Client(transport=httpx.MockTransport(create_mock_handler()))
    vost = SyncAnimeVost(client=client)

    ongoings = vost.ongoing(page=1, quantity=30)
    assert len(ongoings) == 1
    assert ongoings[0].id == "1234"
    assert ongoings[0]._client is vost

    empty = vost.ongoing(page=999)
    assert empty == []


def test_sync_animevost_get_anime():
    client = httpx.Client(transport=httpx.MockTransport(create_mock_handler()))
    vost = SyncAnimeVost(client=client)

    # From SearchResult
    results = vost.search("lain")
    anime1 = vost.get_anime(results[0])
    assert anime1.id == "1234"
    assert anime1.title == "Serial Experiments Lain"
    assert anime1.genres == ["sci-fi", "mystery", "psychological"]
    assert anime1.extra["director"] == "Ryutaro Nakamura"
    assert anime1.extra["series"] == "13"
    assert anime1.extra["rating"] == 9.2
    assert anime1._client is vost

    # Direct ID addressing
    anime2 = vost.get_anime(1234)
    assert anime2.id == "1234"
    assert anime2._client is vost

    # Direct string ID
    anime3 = vost.get_anime("1234")
    assert anime3.id == "1234"

    # Direct query string addressing
    anime4 = vost.get_anime("lain")
    assert anime4.id == "1234"

    # Non-existent ID raises ContentNotFoundError
    with pytest.raises(ContentNotFoundError):
        vost.get_anime(9999)


def test_sync_animevost_get_episodes():
    client = httpx.Client(transport=httpx.MockTransport(create_mock_handler()))
    vost = SyncAnimeVost(client=client)

    # Via Anime
    anime = vost.get_anime(1234)
    episodes = vost.get_episodes(anime)
    assert len(episodes) == 2
    assert episodes[0].id == "1234_1"
    assert episodes[0].title == "1 episode"
    assert episodes[0].ordinal == 1
    assert episodes[0].extra["std"] == "https://video.animevost.org/480/ep1.mp4"
    assert episodes[0].extra["hd"] == "https://video.animevost.org/720/ep1.mp4"
    assert episodes[0]._client is vost

    # Via SearchResult
    results = vost.search("lain")
    assert len(vost.get_episodes(results[0])) == 2

    # Via direct int ID
    assert len(vost.get_episodes(1234)) == 2

    # Via direct URL string
    assert len(vost.get_episodes("https://animevost.org/tip/tv/1234-anime.html")) == 2

    # Non-existent ID raises ContentNotFoundError
    with pytest.raises(ContentNotFoundError):
        vost.get_episodes(9999)


def test_sync_animevost_get_sources():
    client = httpx.Client(transport=httpx.MockTransport(create_mock_handler()))
    vost = SyncAnimeVost(client=client)

    episodes = vost.get_episodes(1234)
    sources = vost.get_sources(episodes[0])
    assert len(sources) == 1
    src = sources[0]
    assert src.title == "AnimeVost"
    assert src.url == "https://video.animevost.org/480/ep1.mp4"
    assert src.extra["hd"] == "https://video.animevost.org/720/ep1.mp4"
    assert src._client is vost

    # Direct episode identifier "1234_2"
    sources2 = vost.get_sources("1234_2")
    assert len(sources2) == 1
    assert sources2[0].url == "https://video.animevost.org/480/ep2.mp4"

    # Out of range episode
    with pytest.raises(ContentNotFoundError):
        vost.get_sources("1234_99")


def test_sync_animevost_get_media():
    # 1. HD reachable
    client_hd_ok = httpx.Client(transport=httpx.MockTransport(create_mock_handler(hd_reachable=True)))
    vost_hd_ok = SyncAnimeVost(client=client_hd_ok)

    sources = vost_hd_ok.get_sources("1234_1")
    media = vost_hd_ok.get_media(sources[0])
    assert isinstance(media, Media)
    assert len(media.streams) == 2
    assert isinstance(media.streams[0], MediaStream)
    assert media.get_stream(480) is not None
    assert media.get_stream(720) is not None
    assert media.best.quality == 720
    assert media.best.url == "https://video.animevost.org/720/ep1.mp4"

    # 2. HD unreachable (404)
    client_hd_fail = httpx.Client(transport=httpx.MockTransport(create_mock_handler(hd_reachable=False)))
    vost_hd_fail = SyncAnimeVost(client=client_hd_fail)

    media_sd_only = vost_hd_fail.get_media(sources[0])
    assert len(media_sd_only.streams) == 1
    assert media_sd_only.streams[0].quality == 480

    # 3. Direct URL string
    direct_media = vost_hd_ok.get_media("https://video.example.com/480/direct.mp4")
    assert len(direct_media.streams) == 1
    assert direct_media.streams[0].quality == 480


def test_sync_animevost_in_process_chaining():
    client = httpx.Client(transport=httpx.MockTransport(create_mock_handler(hd_reachable=True)))
    vost = SyncAnimeVost(client=client)

    # In-process chaining without passing client manually
    results = vost.search("lain")
    anime = results[0].get_anime()
    episodes = anime.get_episodes()
    sources = episodes[0].get_sources()
    media = sources[0].get_media()

    assert len(media.streams) == 2
    assert media.best.quality == 720


def test_sync_animevost_lifecycle_and_client_ownership():
    raw_client = httpx.Client(transport=httpx.MockTransport(create_mock_handler()))
    vost = SyncAnimeVost(client=raw_client)
    vost.close()
    assert not raw_client.is_closed  # Borrowed client must not be closed
    raw_client.close()

    with SyncAnimeVost() as owned_vost:
        assert not owned_vost.session.is_closed
    assert owned_vost.session.is_closed


# ---------------------------------------------------------------------------
# Async AnimeVost Unit Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_async_animevost_search():
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    vost = AnimeVost(client=client)

    results = await vost.search("lain")
    assert len(results) == 1
    assert results[0].id == "1234"
    assert results[0]._client is vost

    empty = await vost.search("empty")
    assert empty == []

    notfound = await vost.search("notfound")
    assert notfound == []


@pytest.mark.asyncio
async def test_async_animevost_ongoing():
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    vost = AnimeVost(client=client)

    ongoings = await vost.ongoing(page=1, quantity=30)
    assert len(ongoings) == 1
    assert ongoings[0].id == "1234"
    assert ongoings[0]._client is vost


@pytest.mark.asyncio
async def test_async_animevost_get_anime():
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    vost = AnimeVost(client=client)

    results = await vost.search("lain")
    anime = await vost.get_anime(results[0])
    assert anime.id == "1234"
    assert anime.genres == ["sci-fi", "mystery", "psychological"]
    assert anime._client is vost

    # Direct ID
    anime_by_id = await vost.get_anime(1234)
    assert anime_by_id.id == "1234"

    # Non-existent ID
    with pytest.raises(ContentNotFoundError):
        await vost.get_anime(9999)


@pytest.mark.asyncio
async def test_async_animevost_get_episodes():
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    vost = AnimeVost(client=client)

    anime = await vost.get_anime(1234)
    episodes = await vost.get_episodes(anime)
    assert len(episodes) == 2
    assert episodes[0].id == "1234_1"
    assert episodes[0]._client is vost


@pytest.mark.asyncio
async def test_async_animevost_get_sources():
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    vost = AnimeVost(client=client)

    episodes = await vost.get_episodes(1234)
    sources = await vost.get_sources(episodes[0])
    assert len(sources) == 1
    assert sources[0].url == "https://video.animevost.org/480/ep1.mp4"
    assert sources[0]._client is vost


@pytest.mark.asyncio
async def test_async_animevost_get_media():
    client_hd_ok = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler(hd_reachable=True)))
    vost = AnimeVost(client=client_hd_ok)

    sources = await vost.get_sources("1234_1")
    media = await vost.get_media(sources[0])
    assert len(media.streams) == 2
    assert media.best.quality == 720


@pytest.mark.asyncio
async def test_async_animevost_in_process_chaining():
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler(hd_reachable=True)))
    vost = AnimeVost(client=client)

    # In-process async chaining
    results = await vost.search("lain")
    anime = await results[0].get_anime()
    episodes = await anime.get_episodes()
    sources = await episodes[0].get_sources()
    media = await sources[0].get_media()

    assert len(media.streams) == 2
    assert media.best.quality == 720


@pytest.mark.asyncio
async def test_async_animevost_lifecycle_and_client_ownership():
    raw_async = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    vost = AnimeVost(client=raw_async)
    await vost.aclose()
    assert not raw_async.is_closed
    await raw_async.aclose()

    async with AnimeVost() as owned:
        assert not owned.session.is_closed
    assert owned.session.is_closed


def test_sync_animevost_shikimori_and_get_sources_numeric():
    assert SyncAnimeVost.CAN_RESOLVE_SHIKIMORI is False
    assert AnimeVost.CAN_RESOLVE_SHIKIMORI is False

    client = httpx.Client(transport=httpx.MockTransport(create_mock_handler()))
    vost = SyncAnimeVost(client=client)

    with pytest.raises(UnsupportedFeatureError) as exc_info:
        vost.get_by_shikimori_id(1234)
    assert "Shikimori" in str(exc_info.value)

    # get_sources with int (defaults to episode 1)
    sources_int = vost.get_sources(1234)
    assert len(sources_int) == 1
    assert sources_int[0].episode_id == "1234_1"
    assert sources_int[0].url == "https://video.animevost.org/480/ep1.mp4"

    # get_sources with numeric string (defaults to episode 1)
    sources_str = vost.get_sources("1234")
    assert len(sources_str) == 1
    assert sources_str[0].episode_id == "1234_1"

    # get_sources with composite string
    sources_comp = vost.get_sources("1234_2")
    assert len(sources_comp) == 1
    assert sources_comp[0].episode_id == "1234_2"


@pytest.mark.asyncio
async def test_async_animevost_shikimori_and_get_sources_numeric():
    client = httpx.AsyncClient(transport=httpx.MockTransport(create_mock_handler()))
    vost = AnimeVost(client=client)

    with pytest.raises(UnsupportedFeatureError) as exc_info:
        await vost.get_by_shikimori_id(1234)
    assert "Shikimori" in str(exc_info.value)

    # get_sources with int
    sources_int = await vost.get_sources(1234)
    assert len(sources_int) == 1
    assert sources_int[0].episode_id == "1234_1"

    # get_sources with numeric string
    sources_str = await vost.get_sources("1234")
    assert len(sources_str) == 1
    assert sources_str[0].episode_id == "1234_1"

    # get_sources with composite string
    sources_comp = await vost.get_sources("1234_2")
    assert len(sources_comp) == 1
    assert sources_comp[0].episode_id == "1234_2"


# ---------------------------------------------------------------------------
# End-to-End Live Integration Tests (@pytest.mark.e2e)
# ---------------------------------------------------------------------------


@pytest.mark.e2e
def test_animevost_live_e2e_sync():
    """Verify the full extraction pipeline against live api.animevost.org synchronously."""
    with SyncAnimeVost() as vost:
        # 1. Search pipeline
        search_results = vost.search("lain")
        assert len(search_results) > 0
        first_search = search_results[0]
        assert first_search.id
        assert first_search.title

        anime = first_search.get_anime()
        assert anime.id == first_search.id
        assert anime.genres

        episodes = anime.get_episodes()
        assert len(episodes) > 0
        first_ep = episodes[0]
        assert first_ep.title
        assert first_ep.ordinal == 1

        sources = first_ep.get_sources()
        assert len(sources) > 0
        first_source = sources[0]

        media = first_source.get_media()
        assert len(media.streams) > 0
        assert media.best is not None
        assert media.best.quality in (480, 720)

        # 2. Ongoing pipeline
        ongoings = vost.ongoing(page=1, quantity=10)
        assert len(ongoings) > 0
        ong_anime = ongoings[0].get_anime()
        assert ong_anime.title


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_animevost_live_e2e_async():
    """Verify the full extraction pipeline against live api.animevost.org asynchronously."""
    async with AnimeVost() as vost:
        search_results = await vost.search("lain")
        assert len(search_results) > 0

        anime = await search_results[0].get_anime()
        assert anime.id
        assert anime.genres

        episodes = await anime.get_episodes()
        assert len(episodes) > 0

        sources = await episodes[0].get_sources()
        assert len(sources) > 0

        media = await sources[0].get_media()
        assert len(media.streams) > 0
        assert media.best is not None
        assert media.best.quality in (480, 720)
