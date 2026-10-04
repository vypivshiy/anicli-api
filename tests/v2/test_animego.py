from __future__ import annotations

import asyncio
import json
import os
import socket
from typing import Any

import httpx
import pytest

from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    GeoblockedError,
    ProtectionBlockError,
    ProviderError,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    OngoingResult,
    SearchResult,
    Source,
)
from anicli_api.v2.source import (
    AnimeGo,
    BaseProvider,
    SupportsOngoing,
    SupportsShikimori,
    SyncAnimeGo,
    get_provider,
    list_providers,
    provider_registry,
)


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

MOCK_SHIKIMORI_FALLBACK_JSON = {
    "id": 777,
    "name": "Serial Experiments Lain",
    "russian": "Ненайденное Русское Название",
    "score": "8.06",
}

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
# Helper mock handler & Fixtures
# ============================================================================


def make_animego_mock_handler() -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)

        # Shikimori API
        if "shikimori" in url:
            if "999999" in url:
                return httpx.Response(404, text='{"error": "Not found"}')
            if "777" in url:
                return httpx.Response(200, json=MOCK_SHIKIMORI_FALLBACK_JSON)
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
                        "480": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}],
                        "720": [{"src": "https://cdn.example.com/720.mp4:hls:manifest.m3u8"}],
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
            if "9999" in url:
                return httpx.Response(404, text="Not found")
            return httpx.Response(200, json=MOCK_SOURCE_JSON)

        if "/player/" in url:
            if "9999" in url:
                return httpx.Response(404, text="Not found")
            if "film" in url or "555" in url:
                return httpx.Response(200, json=MOCK_FILM_EPISODE_JSON)
            return httpx.Response(200, json=MOCK_EPISODE_JSON)

        if "/anime/broken-title-999" in url:
            return httpx.Response(200, text=MOCK_BROKEN_ANIME_HTML)

        if "/anime/404-title" in url:
            return httpx.Response(404, text="Not Found")

        if "/anime/" in url:
            return httpx.Response(200, text=MOCK_ANIME_HTML)

        # Main page for ongoings
        if url.rstrip("/") == "https://animego.me":
            if "page=999" in str(request.url):
                return httpx.Response(404, text="Not Found")
            return httpx.Response(200, text=MOCK_ONGOING_HTML)

        return httpx.Response(404, text="Unknown route")

    return handler


@pytest.fixture
def mock_async_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(make_animego_mock_handler()))


@pytest.fixture
def provider(mock_async_client: httpx.AsyncClient) -> AnimeGo:
    return AnimeGo(http=mock_async_client)


# ============================================================================
# 1. Capability Protocols & Registration Tests
# ============================================================================


def test_animego_capability_protocols(provider: AnimeGo) -> None:
    assert isinstance(provider, BaseProvider)
    assert isinstance(provider, SupportsOngoing)
    assert isinstance(provider, SupportsShikimori)
    assert provider.name == "animego"
    assert provider.title == "AnimeGo"
    assert provider.BASE_URL == "https://animego.me"
    assert provider.supports_ongoing is True
    assert provider.supports_shikimori is True
    assert provider.CAN_RESOLVE_SHIKIMORI is True


def test_animego_registry_discovery() -> None:
    assert get_provider("animego") is AnimeGo
    assert get_provider("AnimeGo") is AnimeGo
    assert get_provider("  ANIMEGO  ") is AnimeGo
    assert "animego" in list_providers()
    assert "animego" in provider_registry


# ============================================================================
# 2. Search Tests
# ============================================================================


@pytest.mark.asyncio
async def test_animego_search_success(provider: AnimeGo) -> None:
    results = await provider.search("lain")
    assert len(results) == 1
    sr = results[0]
    assert isinstance(sr, SearchResult)
    assert sr.id == "1114"
    assert sr.title == "Эксперименты Лэйн"
    assert sr.url == "https://animego.me/anime/eksperimenty-leyn-1114"
    assert sr.thumbnail == "https://img.example.com/lain.jpg"
    assert sr.extra["url_path"] == "/anime/eksperimenty-leyn-1114"


@pytest.mark.asyncio
async def test_animego_search_pagination(provider: AnimeGo) -> None:
    results = await provider.search("lain", page=2)
    assert len(results) == 1
    assert results[0].id == "1114"


@pytest.mark.asyncio
async def test_animego_search_empty_and_404(provider: AnimeGo) -> None:
    assert await provider.search("empty_query") == []
    assert await provider.search("404_query") == []


@pytest.mark.asyncio
async def test_animego_search_geoblocked(provider: AnimeGo) -> None:
    with pytest.raises(GeoblockedError) as exc_info:
        await provider.search("geoblocked")
    assert exc_info.value.status_code == 451


@pytest.mark.asyncio
async def test_animego_search_protection_block(provider: AnimeGo) -> None:
    with pytest.raises(ProtectionBlockError) as exc_info:
        await provider.search("cloudflare_block")
    assert exc_info.value.status_code == 403
    assert exc_info.value.service == "cloudflare"


@pytest.mark.asyncio
async def test_animego_search_transport_error() -> None:
    def fail_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Network unreachable")

    client = httpx.AsyncClient(transport=httpx.MockTransport(fail_handler))
    failing_provider = AnimeGo(http=client)
    with pytest.raises(ProviderError):
        await failing_provider.search("lain")


# ============================================================================
# 3. Ongoing Tests & Deduplication
# ============================================================================


@pytest.mark.asyncio
async def test_animego_ongoing_deduplication(provider: AnimeGo) -> None:
    ongoings = await provider.ongoing()
    assert len(ongoings) == 1
    ong = ongoings[0]
    assert isinstance(ong, OngoingResult)
    assert ong.id == "1114"
    assert ong.title == "Эксперименты Лэйн"
    assert ong.url == "https://animego.me/anime/eksperimenty-leyn-1114"
    assert ong.thumbnail == "https://img.example.com/lain.jpg"
    assert ong.extra["episode"] == "1"
    # Deduplication merged AniLibria and SHIZA Project
    assert "AniLibria" in ong.extra["dub"]
    assert "Project" in ong.extra["dub"]


@pytest.mark.asyncio
async def test_animego_ongoing_pagination_and_404(provider: AnimeGo) -> None:
    ongoings = await provider.ongoing(page=999)
    assert ongoings == []


# ============================================================================
# 4. Get Anime Tests
# ============================================================================


@pytest.mark.asyncio
async def test_animego_get_anime_from_search_result(provider: AnimeGo) -> None:
    results = await provider.search("lain")
    anime = await provider.get_anime(results[0])
    assert isinstance(anime, Anime)
    assert anime.id == "1114"
    assert anime.title == "Эксперименты Лэйн"
    assert anime.url == "https://animego.me/anime/eksperimenty-leyn-1114"
    assert anime.thumbnail == "https://img.example.com/poster.jpg"
    assert anime.description == "Lain description"
    assert "Sci-Fi" in anime.genres
    assert "Psychological" in anime.genres
    assert anime.extra["year"] == "1998"
    assert anime.extra["rating"] == 8.5
    assert anime.extra["votes"] == 1200
    assert anime.extra["alias"] == "Эксперименты Лэйн"


@pytest.mark.asyncio
async def test_animego_get_anime_by_slug_and_url(provider: AnimeGo) -> None:
    # 1. By slug
    anime_slug = await provider.get_anime("eksperimenty-leyn-1114")
    assert anime_slug.id == "1114"
    assert anime_slug.title == "Эксперименты Лэйн"

    # 2. By full URL
    anime_url = await provider.get_anime("https://animego.me/anime/eksperimenty-leyn-1114")
    assert anime_url.id == "1114"

    # 3. Already Anime object returns as is
    assert await provider.get_anime(anime_slug) is anime_slug


@pytest.mark.asyncio
async def test_animego_get_anime_by_query_fallback(provider: AnimeGo) -> None:
    anime = await provider.get_anime("lain")
    assert anime.id == "1114"
    assert anime.title == "Эксперименты Лэйн"

    with pytest.raises(ContentNotFoundError):
        await provider.get_anime("nonexistent_anime_query_xyz")


@pytest.mark.asyncio
async def test_animego_get_anime_missing_optional_fields(provider: AnimeGo) -> None:
    # Broken title missing 'keywords' and 'datePublished'
    anime = await provider.get_anime("broken-title-999")
    assert anime.id == "999"
    assert anime.title == "Broken Title"
    assert anime.description == "Broken description"
    assert anime.genres == ["Action"]
    assert anime.extra.get("rating") == 7.0
    assert "year" not in anime.extra


@pytest.mark.asyncio
async def test_animego_get_anime_404(provider: AnimeGo) -> None:
    with pytest.raises(ContentNotFoundError):
        await provider.get_anime("404-title")


# ============================================================================
# 5. Get Episodes Tests (Series vs Movie)
# ============================================================================


@pytest.mark.asyncio
async def test_animego_get_episodes_series(provider: AnimeGo) -> None:
    anime = await provider.get_anime("eksperimenty-leyn-1114")
    episodes = await provider.get_episodes(anime)

    assert len(episodes) == 2
    ep1 = episodes[0]
    assert isinstance(ep1, Episode)
    assert ep1.id == "42782"
    assert ep1.ordinal == 1
    assert ep1.title == "Weird"
    assert ep1.anime_id == "1114"
    assert ep1.extra["dubbers"]["1"] == "AniLibria"
    assert ep1.extra["dubbers"]["2"] == "SHIZA Project"

    ep2 = episodes[1]
    assert ep2.id == "42783"
    assert ep2.ordinal == 2
    assert ep2.title == "Girls"


@pytest.mark.asyncio
async def test_animego_get_episodes_movie(provider: AnimeGo) -> None:
    # Movie title (single episode with direct player embeds)
    episodes = await provider.get_episodes("film-555")
    assert len(episodes) == 1
    movie_ep = episodes[0]
    assert isinstance(movie_ep, Episode)
    assert movie_ep.id == "555"
    assert movie_ep.ordinal == 1
    assert movie_ep.extra.get("is_film") is True
    assert len(movie_ep.extra.get("videos", [])) == 1
    assert movie_ep.extra["dubbers"]["1"] == "Дубляж"


@pytest.mark.asyncio
async def test_animego_get_episodes_404(provider: AnimeGo) -> None:
    assert await provider.get_episodes("9999") == []


# ============================================================================
# 6. Get Sources Tests (Series vs Movie, Direct URL, Context)
# ============================================================================


@pytest.mark.asyncio
async def test_animego_get_sources_series(provider: AnimeGo) -> None:
    episodes = await provider.get_episodes("eksperimenty-leyn-1114")
    sources = await provider.get_sources(episodes[0])

    assert len(sources) == 1
    src = sources[0]
    assert isinstance(src, Source)
    assert src.title == "AniLibria"
    assert src.url == "https://kodikplayer.com/seria/123/abc/720p"
    assert src.episode_id == "42782"
    assert src.context == {
        "referer": "https://animego.me/",
        "headers": {"referer": "https://animego.me/"},
    }

    # Querying by raw episode ID string
    sources_by_id = await provider.get_sources("42782")
    assert len(sources_by_id) == 1
    assert sources_by_id[0].url == src.url


@pytest.mark.asyncio
async def test_animego_get_sources_movie(provider: AnimeGo) -> None:
    episodes = await provider.get_episodes("film-555")
    movie_ep = episodes[0]

    # Film episode sources extracted directly from extra["videos"]
    sources = await provider.get_sources(movie_ep)
    assert len(sources) == 1
    src = sources[0]
    assert src.title == "Дубляж"
    assert src.url == "https://kodikplayer.com/video/555/abc/720p"
    assert src.episode_id == "555"
    assert src.context == {
        "referer": "https://animego.me/",
        "headers": {"referer": "https://animego.me/"},
    }


@pytest.mark.asyncio
async def test_animego_get_sources_direct_url(provider: AnimeGo) -> None:
    direct_sources = await provider.get_sources("https://kodikplayer.com/video/999/xyz/720p")
    assert len(direct_sources) == 1
    assert direct_sources[0].url == "https://kodikplayer.com/video/999/xyz/720p"
    assert direct_sources[0].context == {
        "referer": "https://animego.me/",
        "headers": {"referer": "https://animego.me/"},
    }


@pytest.mark.asyncio
async def test_animego_get_sources_404(provider: AnimeGo) -> None:
    assert await provider.get_sources("9999") == []


# ============================================================================
# 7. Shikimori Resolution Tests
# ============================================================================


@pytest.mark.asyncio
async def test_animego_get_by_shikimori_id_success(provider: AnimeGo) -> None:
    # 1. By int ID
    anime = await provider.get_by_shikimori_id(1114)
    assert isinstance(anime, Anime)
    assert anime.id == "1114"
    assert anime.title == "Эксперименты Лэйн"
    assert anime.extra["shikimori_id"] == 1114

    # 2. By str ID
    anime_str = await provider.get_by_shikimori_id("1114")
    assert anime_str.id == "1114"
    assert anime_str.extra["shikimori_id"] == 1114


@pytest.mark.asyncio
async def test_animego_get_by_shikimori_id_fallback(provider: AnimeGo) -> None:
    # ID 777 has russian="Ненайденное Русское Название" (returns empty)
    # and name="Serial Experiments Lain" (finds anime)
    anime = await provider.get_by_shikimori_id(777)
    assert anime.id == "1114"
    assert anime.title == "Эксперименты Лэйн"
    assert anime.extra["shikimori_id"] == 777


@pytest.mark.asyncio
async def test_animego_get_by_shikimori_id_not_found(provider: AnimeGo) -> None:
    # 404 from Shikimori
    with pytest.raises(ContentNotFoundError) as exc_info:
        await provider.get_by_shikimori_id(999999)
    assert "999999" in str(exc_info.value)


@pytest.mark.asyncio
async def test_animego_get_by_shikimori_id_no_catalog_match() -> None:
    def handler_missing(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "shikimori" in url:
            return httpx.Response(200, json={"id": 888, "name": "Unknown Anime", "russian": "Неизвестное"})
        return httpx.Response(200, text='<div class="grid ani-list"></div>')

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler_missing))
    p = AnimeGo(http=client)
    with pytest.raises(ContentNotFoundError) as exc_info:
        await p.get_by_shikimori_id(888)
    assert "888" in str(exc_info.value)


# ============================================================================
# 8. Synchronous Execution & Adapter Tests
# ============================================================================


def test_animego_via_asyncio_run(mock_async_client: httpx.AsyncClient) -> None:
    p = AnimeGo(http=mock_async_client)

    results = asyncio.run(p.search("lain"))
    assert len(results) == 1
    assert results[0].id == "1114"

    ongoings = asyncio.run(p.ongoing())
    assert len(ongoings) == 1

    anime = asyncio.run(p.get_anime("eksperimenty-leyn-1114"))
    assert anime.id == "1114"

    episodes = asyncio.run(p.get_episodes(anime))
    assert len(episodes) == 2

    sources = asyncio.run(p.get_sources(episodes[0]))
    assert len(sources) == 1

    shiki_anime = asyncio.run(p.get_by_shikimori_id(1114))
    assert shiki_anime.id == "1114"


def test_sync_animego_adapter() -> None:
    handler = make_animego_mock_handler()
    sync_http = httpx.Client(transport=httpx.MockTransport(handler))
    sync_provider = SyncAnimeGo(client=sync_http)

    assert sync_provider.name == "animego"
    assert sync_provider.title == "AnimeGo"
    assert sync_provider.supports_ongoing is True
    assert sync_provider.supports_shikimori is True
    assert sync_provider.CAN_RESOLVE_SHIKIMORI is True

    # 1. Search
    results = sync_provider.search("lain")
    assert len(results) == 1
    assert results[0].id == "1114"

    # 2. Ongoing
    ongoings = sync_provider.ongoing()
    assert len(ongoings) == 1

    # 3. Get Anime
    anime = sync_provider.get_anime(results[0])
    assert anime.id == "1114"

    # 4. Get Episodes
    episodes = sync_provider.get_episodes(anime)
    assert len(episodes) == 2

    # 5. Get Sources
    sources = sync_provider.get_sources(episodes[0])
    assert len(sources) == 1
    assert sources[0].title == "AniLibria"

    # 6. Shikimori resolution
    shiki_anime = sync_provider.get_by_shikimori_id(1114)
    assert shiki_anime.id == "1114"

    sync_provider.close()


@pytest.mark.asyncio
async def test_animego_context_manager(mock_async_client: httpx.AsyncClient) -> None:
    async with AnimeGo(http=mock_async_client) as p:
        assert not p.http.is_closed
        results = await p.search("lain")
        assert len(results) == 1


# ============================================================================
# 9. Proxy Configuration Tests (SOCKS5 10.1.1.16:1080)
# ============================================================================


def test_animego_proxy_configuration() -> None:
    proxy_url = "socks5://10.1.1.16:1080"

    p = AnimeGo(proxy=proxy_url)
    assert p.proxy == proxy_url
    assert p.session is p.http
    assert p.client is p.http

    sync_p = SyncAnimeGo(proxy=proxy_url)
    assert sync_p.proxy == proxy_url
    sync_p.close()


def _is_proxy_reachable(host: str = "10.1.1.16", port: int = 1080, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_async_animego_live_e2e_proxy() -> None:
    proxy = os.environ.get("ANICLI_PROXY", "socks5://10.1.1.16:1080")
    if not _is_proxy_reachable("10.1.1.16", 1080) and "ANICLI_PROXY" not in os.environ:
        pytest.skip("Local test proxy (10.1.1.16:1080) is not reachable")

    async with AnimeGo(proxy=proxy, timeout=20.0) as client:
        # 1. Search
        results = await client.search("lain")
        assert len(results) > 0
        sr = results[0]

        # 2. Get Anime
        anime = await client.get_anime(sr)
        assert anime.id is not None

        # 3. Get Episodes
        episodes = await client.get_episodes(anime)
        assert len(episodes) > 0
        ep = episodes[0]

        # 4. Get Sources
        sources = await client.get_sources(ep)
        assert len(sources) > 0
        src = sources[0]
        assert src.context.get("referer") == "https://animego.me/"

        # 5. Shikimori ID lookup
        shiki_anime = await client.get_by_shikimori_id(356)
        assert shiki_anime.id is not None
