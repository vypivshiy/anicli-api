from __future__ import annotations

import json
import os
import socket
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    DetachedEntityError,
    GeoblockedError,
    ProtectionBlockError,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    Media,
    OngoingResult,
    SearchResult,
    Source,
)
from anicli_api.v2.source import AnimeGo, SyncAnimeGo


# ============================================================================
# Mock HTML / JSON payloads
# ============================================================================

MOCK_SEARCH_HTML = """
<div class="grid ani-list">
  <div class="ani-grid__item">
    <a class="ani-grid__item-picture"><img alt="Эксперименты Лэйн" class="image__img" src="https://img.example.com/lain.jpg"></a>
    <div class="ani-grid__item-title"><a href="/anime/eksperimenty-leyn-1114">Эксперименты Лэйн</a></div>
  </div>
</div>
"""

MOCK_ONGOING_HTML = """
<div class="updates-body">
  <div class="d-grid">
    <a class="aw-item" href="/anime/eksperimenty-leyn-1114">
      <img class="image__img" alt="Эксперименты Лэйн" src="https://img.example.com/lain.jpg">
      <div class="aw-meta"> 1  AniLibria —</div>
    </a>
    <a class="aw-item" href="/anime/eksperimenty-leyn-1114">
      <img class="image__img" alt="Эксперименты Лэйн" src="https://img.example.com/lain.jpg">
      <div class="aw-meta"> 1  SHIZA Project —</div>
    </a>
  </div>
</div>
"""

MOCK_VALID_LD_JSON = {
    "@context": "https://schema.org",
    "@type": "TVSeries",
    "url": "https://animego.me/anime/eksperimenty-leyn-1114",
    "name": "Serial Experiments Lain",
    "alternateName": "Эксперименты Лэйн",
    "image": "https://img.example.com/poster.jpg",
    "description": "Lain description",
    "genre": ["Sci-Fi", "Psychological"],
    "contentRating": "16+",
    "datePublished": "1998",
    "keywords": "lain, cyber",
    "creator": [{"@type": "Person", "name": "Ryutaro Nakamura"}],
    "aggregateRating": {
        "@type": "AggregateRating",
        "ratingValue": 8.5,
        "ratingCount": 1200,
    },
}

MOCK_ANIME_HTML = f"""
<html>
<head>
  <link rel="canonical" href="https://animego.me/anime/eksperimenty-leyn-1114">
  <script type="application/ld+json">{json.dumps(MOCK_VALID_LD_JSON)}</script>
</head>
<body>
  <div class="entity__title"><h1>Эксперименты Лэйн</h1></div>
  <div class="description">Lain description</div>
  <div class="d-sm-flex"><div class="image__picture"><img class="image__img" src="https://img.example.com/poster.jpg"></div></div>
</body>
</html>
"""

# Upstream schema missing 'keywords' and 'datePublished'
MOCK_BROKEN_LD_JSON = {
    "@context": "https://schema.org",
    "@type": "Movie",
    "url": "https://animego.me/anime/broken-title-999",
    "name": "Broken Title",
    "image": "https://img.example.com/broken.jpg",
    "description": "Broken description",
    "genre": ["Action"],
    "creator": [{"@type": "Person", "name": "Unknown"}],
    "aggregateRating": {
        "@type": "AggregateRating",
        "ratingValue": 7.0,
        "ratingCount": 50,
    },
}

MOCK_BROKEN_ANIME_HTML = f"""
<html>
<head>
  <link rel="canonical" href="https://animego.me/anime/broken-title-999">
  <script type="application/ld+json">{json.dumps(MOCK_BROKEN_LD_JSON)}</script>
</head>
<body>
  <div class="entity__title"><h1>Broken Title</h1></div>
  <div class="description">Broken description</div>
  <div class="d-sm-flex"><div class="image__picture"><img class="image__img" src="https://img.example.com/broken.jpg"></div></div>
</body>
</html>
"""

MOCK_EPISODE_JSON = {
    "status": "success",
    "data": {
        "content": (
            '<div class="player-video-bar__item" data-episode-number="1" data-episode-title="Weird" '
            'data-episode-type="1" data-episode-released="1998" data-episode="42782"></div>'
            '<div class="player-video-bar__item" data-episode-number="2" data-episode-title="Girls" '
            'data-episode-type="1" data-episode-released="1998" data-episode="42783"></div>'
            '<button data-translation="1"><span>AniLibria</span></button>'
            '<button data-translation="2"><span>SHIZA Project</span></button>'
        )
    },
}

MOCK_FILM_EPISODE_JSON = {
    "status": "success",
    "data": {
        "content": (
            '<button data-player="//kodikplayer.com/video/555/abc/720p" data-provider="kodik" '
            'data-ptranslation="1"></button>'
            '<button data-translation="1"><span>Дубляж</span></button>'
        )
    },
}

MOCK_SOURCE_JSON = {
    "status": "success",
    "data": {
        "content": (
            '<button data-player="//kodikplayer.com/seria/123/abc/720p" data-provider="kodik" '
            'data-ptranslation="1" data-translation-title="AniLibria"><span>AniLibria</span></button>'
            '<button data-translation="1"><span>AniLibria</span></button>'
        )
    },
}

MOCK_SHIKIMORI_JSON = {
    "id": 1114,
    "name": "Serial Experiments Lain",
    "russian": "Эксперименты Лэйн",
    "score": "8.06",
}

# Kodik mocks for get_media
MOCK_KODIK_HTML = """
<html>
<head>
    <script type="text/javascript" src="/assets/js/player.min.js"></script>
</head>
<body>
    <script>
    var urlParams = '{"d": "kodikplayer.com", "d_sign": "ds", "pd": "pd", "pd_sign": "pds", "ref": "ref", "ref_sign": "refs", "advert_debug": false, "min_age": 18, "first_url": false}';
    var domain = "kodikplayer.com";
    var d_sign = "ds";
    var pd = "pd";
    var pd_sign = "pds";
    var ref = "ref";
    var ref_sign = "refs";
    vInfo.type = "seria";
    vInfo.hash = "hash123";
    vInfo.id = "123";
    </script>
</body>
</html>
"""

MOCK_KODIK_JS = """
$.ajax({type: 'POST', url: atob('L2Z0b3I='), cache: false});
"""


# ============================================================================
# Helper mock handler
# ============================================================================

def make_animego_mock_handler():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)

        # Shikimori API
        if "shikimori" in url:
            if "999999" in url:
                return httpx.Response(404, text='{"error": "Not found"}')
            return httpx.Response(200, json=MOCK_SHIKIMORI_JSON)

        # Kodik player endpoints
        if "player.min.js" in url:
            return httpx.Response(200, text=MOCK_KODIK_JS)
        if "/ftor" in url:
            return httpx.Response(
                200,
                json={
                    "links": {
                        "360": [{"src": "https://cdn.example.com/360.mp4:hls:manifest.m3u8"}],
                        "720": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}],
                    }
                },
            )
        if "kodik" in url:
            return httpx.Response(200, text=MOCK_KODIK_HTML)

        # AnimeGo endpoints
        if "/search/anime" in url:
            query = request.url.params.get("q", "")
            if query in ("lain", "Эксперименты Лэйн", "Serial Experiments Lain"):
                return httpx.Response(200, text=MOCK_SEARCH_HTML)
            if query == "empty_query":
                return httpx.Response(200, text='<div class="grid ani-list"></div>')
            if query == "404_query":
                return httpx.Response(404, text="Not Found")
            if query == "geoblocked":
                return httpx.Response(451, text="Unavailable in your country")
            if query == "cloudflare_block":
                return httpx.Response(403, headers={"Server": "cloudflare"}, text="Forbidden")
            return httpx.Response(200, text='<div class="grid ani-list"></div>')

        if "/player/videos/" in url:
            return httpx.Response(200, json=MOCK_SOURCE_JSON)

        if "/player/" in url:
            if "film" in url or "555" in url:
                return httpx.Response(200, json=MOCK_FILM_EPISODE_JSON)
            return httpx.Response(200, json=MOCK_EPISODE_JSON)

        if "/anime/broken-title-999" in url:
            return httpx.Response(200, text=MOCK_BROKEN_ANIME_HTML)

        if "/anime/" in url:
            return httpx.Response(200, text=MOCK_ANIME_HTML)

        # Main page for ongoings
        if url.rstrip("/") == "https://animego.me":
            return httpx.Response(200, text=MOCK_ONGOING_HTML)

        return httpx.Response(404, text="Unknown route")

    return handler


# ============================================================================
# 1. DTO Serialization and Detachment Tests
# ============================================================================

def test_dto_serialization_and_deserialization():
    # 1. SearchResult
    sr = SearchResult(
        id="1114",
        title="Lain",
        url="https://animego.me/anime/eksperimenty-leyn-1114",
        thumbnail="https://img.example.com/lain.jpg",
        description="Cyberpunk classic",
        extra={"url_path": "/anime/eksperimenty-leyn-1114"},
    )
    sr_dict = sr.to_dict()
    assert "_client" not in sr_dict
    assert sr_dict["id"] == "1114"
    assert sr_dict["title"] == "Lain"

    sr_json = sr.to_json()
    assert json.loads(sr_json) == sr_dict

    sr_restored = SearchResult.from_dict(sr_dict)
    assert sr_restored.id == sr.id
    assert sr_restored._client is None
    assert SearchResult.from_json(sr_json) == sr_restored

    # 2. OngoingResult
    ong = OngoingResult(
        id="1114",
        title="Lain",
        url="https://animego.me/anime/eksperimenty-leyn-1114",
        thumbnail="https://img.example.com/lain.jpg",
        extra={"episode": "1", "dub": "AniLibria"},
    )
    ong_dict = ong.to_dict()
    assert "_client" not in ong_dict
    assert OngoingResult.from_dict(ong_dict) == ong
    assert OngoingResult.from_json(ong.to_json()) == ong

    # 3. Anime
    anime = Anime(
        id="1114",
        title="Serial Experiments Lain",
        url="https://animego.me/anime/eksperimenty-leyn-1114",
        genres=["Sci-Fi", "Psychological"],
        extra={"shikimori_id": 1114, "year": "1998", "rating": 8.5},
    )
    anime_dict = anime.to_dict()
    assert "_client" not in anime_dict
    assert anime_dict["genres"] == ["Sci-Fi", "Psychological"]
    assert anime_dict["extra"]["rating"] == 8.5
    assert Anime.from_dict(anime_dict) == anime
    assert Anime.from_json(anime.to_json()) == anime

    # 4. Episode
    ep = Episode(
        id="42782",
        title="Weird",
        ordinal=1,
        anime_id="1114",
        extra={"type": "TV"},
    )
    ep_dict = ep.to_dict()
    assert "_client" not in ep_dict
    assert ep_dict["ordinal"] == 1
    assert Episode.from_dict(ep_dict) == ep
    assert Episode.from_json(ep.to_json()) == ep

    # 5. Source
    source = Source(
        id="42782_0",
        title="AniLibria",
        url="https://kodikplayer.com/seria/123/abc/720p",
        episode_id="42782",
        context={"referer": "https://animego.me/", "cookies": {"foo": "bar"}},
    )
    src_dict = source.to_dict()
    assert "_client" not in src_dict
    assert src_dict["context"]["referer"] == "https://animego.me/"
    assert Source.from_dict(src_dict) == source
    assert Source.from_json(source.to_json()) == source


def test_dto_detached_errors():
    sr = SearchResult(id="1", title="T", url="https://example.com")
    with pytest.raises(DetachedEntityError) as exc:
        sr.get_anime()
    assert "detached" in str(exc.value).lower()
    assert "client.get_anime(entity)" in str(exc.value)

    ong = OngoingResult(id="1", title="T", url="https://example.com")
    with pytest.raises(DetachedEntityError) as exc:
        ong.get_anime()
    assert "client.get_anime(entity)" in str(exc.value)

    anime = Anime(id="1", title="T", url="https://example.com")
    with pytest.raises(DetachedEntityError) as exc:
        anime.get_episodes()
    assert "client.get_episodes(entity)" in str(exc.value)

    ep = Episode(id="1", title="T", ordinal=1)
    with pytest.raises(DetachedEntityError) as exc:
        ep.get_sources()
    assert "client.get_sources(entity)" in str(exc.value)

    source = Source(id="1", title="T", url="https://example.com")
    with pytest.raises(DetachedEntityError) as exc:
        source.get_media()
    assert "client.get_media(entity)" in str(exc.value)


def test_dto_bound_delegation():
    # Sync mock delegation
    mock_sync_client = MagicMock()
    mock_sync_client.get_anime.return_value = "mock_anime"
    mock_sync_client.get_episodes.return_value = ["mock_ep"]
    mock_sync_client.get_sources.return_value = ["mock_src"]
    mock_sync_client.get_media.return_value = "mock_media"

    sr = SearchResult(id="1", title="T", url="https://example.com", _client=mock_sync_client)
    assert sr.get_anime() == "mock_anime"
    mock_sync_client.get_anime.assert_called_once_with(sr)

    anime = Anime(id="1", title="T", url="https://example.com", _client=mock_sync_client)
    assert anime.get_episodes() == ["mock_ep"]
    mock_sync_client.get_episodes.assert_called_once_with(anime)

    ep = Episode(id="1", title="T", ordinal=1, _client=mock_sync_client)
    assert ep.get_sources() == ["mock_src"]
    mock_sync_client.get_sources.assert_called_once_with(ep)

    src = Source(id="1", title="T", url="https://example.com", _client=mock_sync_client)
    assert src.get_media() == "mock_media"
    mock_sync_client.get_media.assert_called_once_with(src)


@pytest.mark.asyncio
async def test_dto_bound_delegation_async():
    mock_async_client = MagicMock()
    mock_async_client.get_anime = AsyncMock(return_value="mock_anime_async")
    mock_async_client.get_episodes = AsyncMock(return_value=["mock_ep_async"])
    mock_async_client.get_sources = AsyncMock(return_value=["mock_src_async"])
    mock_async_client.get_media = AsyncMock(return_value="mock_media_async")

    sr = SearchResult(id="1", title="T", url="https://example.com", _client=mock_async_client)
    res_anime = await sr.get_anime()
    assert res_anime == "mock_anime_async"

    anime = Anime(id="1", title="T", url="https://example.com", _client=mock_async_client)
    res_eps = await anime.get_episodes()
    assert res_eps == ["mock_ep_async"]

    ep = Episode(id="1", title="T", ordinal=1, _client=mock_async_client)
    res_srcs = await ep.get_sources()
    assert res_srcs == ["mock_src_async"]

    src = Source(id="1", title="T", url="https://example.com", _client=mock_async_client)
    res_media = await src.get_media()
    assert res_media == "mock_media_async"


# ============================================================================
# 2. Sync & Async Unit Tests (MockTransport)
# ============================================================================

def test_sync_animego_metadata_and_pipeline_mocked():
    handler = make_animego_mock_handler()
    raw_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = SyncAnimeGo(client=raw_client)

    assert client.CAN_RESOLVE_SHIKIMORI is True
    assert client.supports_shikimori is True
    assert client.supports_ongoing is True
    assert client.name == "animego"
    assert client.title == "AnimeGo"

    # 1. Search
    results = client.search("lain")
    assert len(results) == 1
    sr = results[0]
    assert sr.id == "1114"
    assert sr.title == "Эксперименты Лэйн"
    assert sr.url == "https://animego.me/anime/eksperimenty-leyn-1114"
    assert sr._client is client

    # 2. Get Anime via SearchResult
    anime = sr.get_anime()
    assert anime.id == "1114"
    assert anime.title == "Эксперименты Лэйн"
    assert anime.url == "https://animego.me/anime/eksperimenty-leyn-1114"
    assert "Sci-Fi" in anime.genres
    assert anime.extra.get("rating") == 8.5
    assert anime._client is client

    # 3. Direct lookup by slug / URL string
    anime_direct = client.get_anime("https://animego.me/anime/eksperimenty-leyn-1114")
    assert anime_direct.id == "1114"

    # 4. Get Episodes
    episodes = anime.get_episodes()
    assert len(episodes) == 2
    ep1 = episodes[0]
    assert ep1.id == "42782"
    assert ep1.ordinal == 1
    assert ep1.title == "Weird"
    assert ep1.extra["dubbers"]["1"] == "AniLibria"
    assert ep1._client is client

    # 5. Get Sources
    sources = ep1.get_sources()
    assert len(sources) == 1
    src = sources[0]
    assert src.title == "AniLibria"
    assert "kodikplayer.com" in src.url
    assert src.context["referer"] == "https://animego.me/"
    assert src._client is client

    # 6. Get Media via Source bound method
    media = src.get_media()
    assert isinstance(media, Media)
    assert len(media.streams) == 2
    best = media.best
    assert best is not None
    assert best.quality == 720
    assert best.format == "m3u8"

    # 7. Ongoing listing with deduplication
    ongoings = client.ongoing()
    assert len(ongoings) == 1
    ong = ongoings[0]
    assert "AniLibria" in ong.extra["dub"]
    assert "Project" in ong.extra["dub"]

    # 8. Shikimori lookup
    anime_shiki = client.get_by_shikimori_id(1114)
    assert anime_shiki.id == "1114"
    assert anime_shiki.title == "Эксперименты Лэйн"
    assert anime_shiki.extra["shikimori_id"] == 1114


@pytest.mark.asyncio
async def test_async_animego_metadata_and_pipeline_mocked():
    handler = make_animego_mock_handler()
    raw_async = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = AnimeGo(client=raw_async)

    assert client.CAN_RESOLVE_SHIKIMORI is True
    assert client.supports_shikimori is True
    assert client.supports_ongoing is True
    assert client.name == "animego"
    assert client.title == "AnimeGo"

    # 1. Search
    results = await client.search("lain")
    assert len(results) == 1
    sr = results[0]
    assert sr.id == "1114"
    assert sr._client is client

    # 2. Get Anime via SearchResult bound method
    anime = await sr.get_anime()
    assert anime.id == "1114"
    assert "Sci-Fi" in anime.genres
    assert anime._client is client

    # 3. Direct lookup by slug
    anime_direct = await client.get_anime("eksperimenty-leyn-1114")
    assert anime_direct.id == "1114"

    # 4. Get Episodes
    episodes = await anime.get_episodes()
    assert len(episodes) == 2
    ep1 = episodes[0]

    # 5. Get Sources
    sources = await ep1.get_sources()
    assert len(sources) == 1
    src = sources[0]
    assert src.context["referer"] == "https://animego.me/"

    # 6. Get Media
    media = await src.get_media()
    assert isinstance(media, Media)
    assert media.best is not None
    assert media.best.quality == 720

    # 7. Ongoing
    ongoings = await client.ongoing()
    assert len(ongoings) == 1

    # 8. Shikimori ID lookup
    shiki_anime = await client.get_by_shikimori_id("1114")
    assert shiki_anime.id == "1114"
    assert shiki_anime.extra["shikimori_id"] == 1114


def test_animego_film_handling():
    handler = make_animego_mock_handler()
    raw_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = SyncAnimeGo(client=raw_client)

    # Anime ID 555 is handled as a film in mock
    episodes = client.get_episodes("film-555")
    assert len(episodes) == 1
    film_ep = episodes[0]
    assert film_ep.ordinal == 1
    assert film_ep.extra.get("is_film") is True

    # Calling get_sources on film episode extracts from embedded videos without PageSource
    sources = film_ep.get_sources()
    assert len(sources) == 1
    assert sources[0].title == "Дубляж"
    assert "kodikplayer.com/video/555" in sources[0].url


def test_animego_missing_ld_json_fields_fallback():
    handler = make_animego_mock_handler()
    raw_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = SyncAnimeGo(client=raw_client)

    # Fetch broken anime missing 'keywords' and 'datePublished'
    anime = client.get_anime("broken-title-999")
    assert anime.id == "999"
    assert anime.title == "Broken Title"
    assert anime.description == "Broken description"
    assert "Action" in anime.genres
    assert anime.extra.get("rating") == 7.0


def test_animego_error_scenarios():
    handler = make_animego_mock_handler()
    raw_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = SyncAnimeGo(client=raw_client)

    # 1. Empty search query
    assert client.search("empty_query") == []

    # 2. 404 search query translates to empty list
    assert client.search("404_query") == []

    # 3. Geoblocked error
    with pytest.raises(GeoblockedError):
        client.search("geoblocked")

    # 4. Protection block error (Cloudflare 403)
    with pytest.raises(ProtectionBlockError) as exc_cf:
        client.search("cloudflare_block")
    assert exc_cf.value.service == "cloudflare"

    # 5. Shikimori ID not found on Shikimori
    with pytest.raises(ContentNotFoundError) as exc_shiki:
        client.get_by_shikimori_id(999999)
    assert "999999" in str(exc_shiki.value)

    # 6. Shikimori title not found on AnimeGo
    def handler_shiki_not_found(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "shikimori" in url:
            return httpx.Response(200, json={"id": 888, "name": "Unknown Anime Title", "russian": "Неизвестное аниме"})
        return httpx.Response(200, text='<div class="grid ani-list"></div>')

    client_missing = SyncAnimeGo(client=httpx.Client(transport=httpx.MockTransport(handler_shiki_not_found)))
    with pytest.raises(ContentNotFoundError) as exc_m:
        client_missing.get_by_shikimori_id(888)
    assert "888" in str(exc_m.value)


# ============================================================================
# 3. Proxy Configuration Instantiation Tests
# ============================================================================

def test_animego_proxy_configuration():
    proxy_url = "socks5://10.1.1.16:1080"

    sync_client = SyncAnimeGo(proxy=proxy_url)
    assert sync_client.proxy == proxy_url
    assert sync_client.session._owns_client is True
    sync_client.close()

    async_client = AnimeGo(proxy=proxy_url)
    assert async_client.proxy == proxy_url
    assert async_client.session._owns_client is True


# ============================================================================
# 4. Live E2E Tests (with SOCKS5 Proxy)
# ============================================================================

def _is_proxy_reachable(host: str = "10.1.1.16", port: int = 1080, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@pytest.mark.e2e
def test_sync_animego_live_e2e_proxy():
    proxy = os.environ.get("ANICLI_PROXY", "socks5://10.1.1.16:1080")
    if not _is_proxy_reachable("10.1.1.16", 1080) and "ANICLI_PROXY" not in os.environ:
        pytest.skip("Local test proxy (10.1.1.16:1080) is not reachable")

    with SyncAnimeGo(proxy=proxy, timeout=20.0) as client:
        # 1. Search
        results = client.search("lain")
        assert len(results) > 0, "Expected search results for 'lain'"
        sr = results[0]
        assert "leyn" in sr.url.lower() or "1114" in sr.url or "lain" in sr.title.lower()

        # 2. Get Anime
        anime = sr.get_anime()
        assert anime.id is not None
        assert anime.title

        # 3. Get Episodes
        episodes = anime.get_episodes()
        assert len(episodes) > 0, "Expected episodes for 'lain'"
        ep = episodes[0]

        # 4. Get Sources
        sources = ep.get_sources()
        assert len(sources) > 0, "Expected sources for episode 1"
        src = sources[0]
        assert "kodik" in src.url.lower()
        assert src.context.get("referer") == "https://animego.me/"

        # 5. Extract Media
        media = src.get_media()
        assert len(media.streams) > 0, "Expected playable media streams"
        best = media.best
        assert best is not None
        assert best.quality >= 360

        # 6. Shikimori ID lookup
        shiki_anime = client.get_by_shikimori_id(356)
        assert shiki_anime.id is not None
        assert shiki_anime.title


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_async_animego_live_e2e_proxy():
    proxy = os.environ.get("ANICLI_PROXY", "socks5://10.1.1.16:1080")
    if not _is_proxy_reachable("10.1.1.16", 1080) and "ANICLI_PROXY" not in os.environ:
        pytest.skip("Local test proxy (10.1.1.16:1080) is not reachable")

    async with AnimeGo(proxy=proxy, timeout=20.0) as client:
        # 1. Search
        results = await client.search("lain")
        assert len(results) > 0
        sr = results[0]
        assert "leyn" in sr.url.lower() or "1114" in sr.url or "lain" in sr.title.lower()

        # 2. Get Anime
        anime = await sr.get_anime()
        assert anime.id is not None

        # 3. Get Episodes
        episodes = await anime.get_episodes()
        assert len(episodes) > 0
        ep = episodes[0]

        # 4. Get Sources
        sources = await ep.get_sources()
        assert len(sources) > 0
        src = sources[0]
        assert src.context.get("referer") == "https://animego.me/"

        # 5. Extract Media
        media = await src.get_media()
        assert len(media.streams) > 0
        assert media.best is not None
