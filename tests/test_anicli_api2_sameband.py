"""Offline unit tests for the SameBand provider using httpx2.MockTransport."""

from __future__ import annotations

import httpx2
import pytest

from anicli_api2 import providers
from anicli_api2.exceptions import APIExtractorError, APIProviderError
from anicli_api2.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api2.providers.sameband import SameBand

SEARCH_HTML = """
<div class="row">
  <div class="col-auto">
    <div class="poster" title="Госпожа Кагуя 3">
      <a class="image" href="https://sameband.studio/anime/20-kaguya-3.html">
        <img class="swiper-lazy" src="/uploads/posts/kaguya3.jpg" />
      </a>
    </div>
  </div>
  <div class="col-auto">
    <div class="poster" title="Магия и мускулы 2">
      <a class="image" href="/anime/45-mashle-2.html">
        <img class="swiper-lazy" src="/uploads/posts/mashle2.jpg" />
      </a>
    </div>
  </div>
</div>
"""

ONGOING_HTML = """
<div class="row">
  <div class="col-auto">
    <div class="poster" title="Магия и мускулы 2">
      <a href="https://sameband.studio/anime/45-mashle-2.html">
        <img class="swiper-lazy" src="/uploads/posts/mashle2.jpg" />
      </a>
    </div>
  </div>
</div>
"""

ANIME_HTML = """
<html>
  <body>
    <h1 class="p-0 m-0">Госпожа Кагуя: в любви как на войне 3</h1>
    <div class="image">
      <img src="/uploads/posts/kaguya3_full.jpg" />
    </div>
    <div class="limiter">
      <p>Описание первой части.</p>
      <p>Описание второй части.</p>
    </div>
    <div class="player">
      <div class="player-content">
        <iframe src="/pl/a/Kaguya_3rd_Season.html"></iframe>
      </div>
    </div>
  </body>
</html>
"""

PLAYER_IFRAME_HTML = """
<html>
  <body>
    <div id="player"></div>
    <script>var player = new Playerjs({id:"player",file:"/v/list/kaguya_s3.txt"});</script>
  </body>
</html>
"""

PLAYLIST_JSON = [
    {
        "title": "<img src='/v/anime/01_snapshot.jpg' class=playlist_poster>01",
        "file": (
            "[480p]/v/anime/kaguya/01_480p/01_r480p.m3u8,"
            "[720p]/v/anime/kaguya/01_720p/01_r720p.m3u8,"
            "[1080p]/v/anime/kaguya/01_1080p/01_r1080p.m3u8"
        ),
        "thumbnails": "/v/anime/kaguya/thumbnails/01.txt",
    },
    {
        "title": "<img src='/v/anime/02_snapshot.jpg' class=playlist_poster>02",
        "file": "[720p]/v/anime/kaguya/02_720p/02_r720p.m3u8",
        "thumbnails": "/v/anime/kaguya/thumbnails/02.txt",
    },
]


def test_sameband_exported_in_providers_registry() -> None:
    assert "SameBand" in providers.__all__
    assert providers.SameBand is SameBand


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://sameband.studio/anime/20-kaguya-3.html", True),
        ("http://www.sameband.studio/anime/45-mashle-2.html", True),
        ("https://sameband.studio/novinki", False),
        ("https://sameband.studio/anime/20-kaguya-3", False),
        ("https://animego.me/anime/kaguya", False),
        (None, False),
        ("", False),
    ],
)
def test_sameband_suitable(url: str | None, expected: bool) -> None:
    assert SameBand.suitable(url) is expected


async def test_sameband_search_and_ongoing() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.method == "POST" and request.url.path == "/index.php":
            return httpx2.Response(200, text=SEARCH_HTML)
        if request.method == "GET" and request.url.path == "/novinki":
            return httpx2.Response(200, text=ONGOING_HTML)
        return httpx2.Response(404)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with SameBand(client=client) as provider:
        search_items = await provider.search("Кагуя")
        ongoing_items = await provider.ongoing()

    assert len(seen) == 2
    assert seen[0].url.params["do"] == "search"
    assert "story=" in seen[0].content.decode("utf-8")

    assert search_items == [
        SearchItem(
            id="20-kaguya-3",
            title="Госпожа Кагуя 3",
            url="https://sameband.studio/anime/20-kaguya-3.html",
            thumbnail="https://sameband.studio/uploads/posts/kaguya3.jpg",
        ),
        SearchItem(
            id="45-mashle-2",
            title="Магия и мускулы 2",
            url="https://sameband.studio/anime/45-mashle-2.html",
            thumbnail="https://sameband.studio/uploads/posts/mashle2.jpg",
        ),
    ]

    assert ongoing_items == [
        OngoingItem(
            id="45-mashle-2",
            title="Магия и мускулы 2",
            url="https://sameband.studio/anime/45-mashle-2.html",
            thumbnail="https://sameband.studio/uploads/posts/mashle2.jpg",
        ),
    ]


async def test_sameband_full_pipeline() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/anime/20-kaguya-3.html":
            return httpx2.Response(200, text=ANIME_HTML)
        if request.url.path == "/pl/a/Kaguya_3rd_Season.html":
            return httpx2.Response(200, text=PLAYER_IFRAME_HTML)
        if request.url.path == "/v/list/kaguya_s3.txt":
            return httpx2.Response(200, json=PLAYLIST_JSON)
        return httpx2.Response(404)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with SameBand(client=client) as provider:
        anime = await provider.get_anime("https://sameband.studio/anime/20-kaguya-3.html")
        assert anime == Anime(
            id="20-kaguya-3",
            title="Госпожа Кагуя: в любви как на войне 3",
            url="https://sameband.studio/anime/20-kaguya-3.html",
            thumbnail="https://sameband.studio/uploads/posts/kaguya3_full.jpg",
            description="Описание первой части. Описание второй части.",
            extra={"player_url": "https://sameband.studio/pl/a/Kaguya_3rd_Season.html"},
        )

        # Also works when given a SearchItem without url
        anime_from_item = await provider.get_anime(
            SearchItem(id="20-kaguya-3", title="Госпожа Кагуя 3", url=None)
        )
        assert anime_from_item.id == "20-kaguya-3"
        assert anime_from_item.url == "https://sameband.studio/anime/20-kaguya-3.html"

        episodes = await provider.get_episodes(anime)
        assert len(episodes) == 2
        assert isinstance(episodes[0], Episode)
        assert episodes[0].ordinal == 1
        assert episodes[0].title == "Серия 1"
        assert episodes[0].id == "1"

        sources = await provider.get_sources(episodes[0])
        assert len(sources) == 1
        source = sources[0]
        assert isinstance(source, Source)
        assert source.title == "SameBand"
        assert source.url is None
        assert source.id == "1"

        videos = await provider.get_videos(source)
        assert videos == [
            Video(
                format="m3u8",
                quality=480,
                url="https://sameband.studio/v/anime/kaguya/01_480p/01_r480p.m3u8",
            ),
            Video(
                format="m3u8",
                quality=720,
                url="https://sameband.studio/v/anime/kaguya/01_720p/01_r720p.m3u8",
            ),
            Video(
                format="m3u8",
                quality=1080,
                url="https://sameband.studio/v/anime/kaguya/01_1080p/01_r1080p.m3u8",
            ),
        ]


async def test_sameband_error_handling() -> None:
    def failing_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, text="Internal Server Error")

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(failing_handler))
    provider = SameBand(client=client)

    with pytest.raises(APIProviderError):
        await provider.search("Кагуя")

    with pytest.raises(APIProviderError):
        await provider.ongoing()

    with pytest.raises(APIProviderError, match="not supported"):
        await provider.get_anime("https://other.example.test/anime/1.html")

    with pytest.raises(APIProviderError):
        await provider.get_anime("https://sameband.studio/anime/20-kaguya-3.html")

    anime_broken = Anime(
        id="20-kaguya-3",
        title="Test",
        url="https://sameband.studio/anime/20-kaguya-3.html",
        extra={"player_url": "https://sameband.studio/pl/a/Kaguya_3rd_Season.html"},
    )
    with pytest.raises(APIProviderError):
        await provider.get_episodes(anime_broken)

    with pytest.raises(APIExtractorError, match="requires a Source object"):
        await provider.get_videos("https://sameband.studio/v/anime/01.m3u8")

    empty_source: Source = Source(title="SameBand", url=None, extra={"streams": [], "raw": {}})
    with pytest.raises(APIExtractorError, match="No video streams found"):
        await provider.get_videos(empty_source)

    await client.aclose()


async def test_sameband_playlist_api_error_raises_provider_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/pl/a/Kaguya_3rd_Season.html":
            return httpx2.Response(200, text=PLAYER_IFRAME_HTML)
        return httpx2.Response(404, text="Not Found")

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with SameBand(client=client) as provider:
        anime = Anime(
            id="20-kaguya-3",
            title="Test",
            url="https://sameband.studio/anime/20-kaguya-3.html",
            extra={"player_url": "https://sameband.studio/pl/a/Kaguya_3rd_Season.html"},
        )
        with pytest.raises(APIProviderError):
            await provider.get_episodes(anime)
