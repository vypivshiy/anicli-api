"""Offline unit tests for the AnimeGo provider using httpx2.MockTransport."""

from __future__ import annotations

import json
from typing import Any

import httpx2
import pytest

from anicli_api.exceptions import APIExtractorError, APIProviderError
from anicli_api.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api.providers.animego import AnimeGo

SEARCH_HTML = """
<div class="grid ani-list">
  <div class="ani-grid__item">
    <a class="ani-grid__item-picture">
      <img alt="Эксперименты Лэйн" class="image__img" src="https://animego.me/upload/lain.jpg" />
    </a>
    <div class="ani-grid__item-title">
      <a href="/anime/eksperimenty-leyn-1114">Эксперименты Лэйн</a>
    </div>
  </div>
  <div class="ani-grid__item">
    <a class="ani-grid__item-picture">
      <img alt="Твоё имя" class="image__img" src="https://animego.me/upload/kimi.jpg" />
    </a>
    <div class="ani-grid__item-title">
      <a href="/anime/tvoe-imya-555">Твоё имя</a>
    </div>
  </div>
</div>
"""

ONGOING_HTML = """
<div class="updates-body">
  <div class="d-grid">
    <a class="aw-item" href="/anime/eksperimenty-leyn-1114">
      <img class="image__img" alt="Эксперименты Лэйн" src="https://animego.me/upload/lain.jpg" />
      <div class="aw-meta"> 1  AniLibria —</div>
    </a>
    <a class="aw-item" href="/anime/eksperimenty-leyn-1114">
      <img class="image__img" alt="Эксперименты Лэйн" src="https://animego.me/upload/lain.jpg" />
      <div class="aw-meta"> 1  DreamCast —</div>
    </a>
    <a class="aw-item" href="/anime/eksperimenty-leyn-1114">
      <img class="image__img" alt="Эксперименты Лэйн" src="https://animego.me/upload/lain.jpg" />
      <div class="aw-meta"> 2  AniLibria —</div>
    </a>
    <a class="aw-item" href="/anime/chelovek-muskul-2589#player">
      <img class="image__img" alt="Человек-мускул" src="https://animego.me/upload/kinniku.jpg" />
      <div class="aw-meta"> 5  AniDub —</div>
    </a>
  </div>
</div>
"""

LD_JSON: dict[str, Any] = {
    "@context": "https://schema.org",
    "@type": "TVSeries",
    "url": "https://animego.me/anime/eksperimenty-leyn-1114",
    "name": "Serial Experiments Lain",
    "alternateName": "Эксперименты Лэйн",
    "image": "https://animego.me/upload/lain_full.jpg",
    "description": "Киберпанк-история о Сети и сознании.",
    "genre": ["Фантастика", "Психологическое"],
    "contentRating": "16+",
    "datePublished": "1998",
    "keywords": "lain, wired",
    "creator": [{"@type": "Person", "name": "Рютаро Накамура"}],
    "aggregateRating": {
        "@type": "AggregateRating",
        "ratingValue": 8.5,
        "ratingCount": 1200,
    },
}

ANIME_HTML = f"""
<html>
<head>
  <link rel="canonical" href="https://animego.me/anime/eksperimenty-leyn-1114" />
  <script type="application/ld+json">{json.dumps(LD_JSON)}</script>
</head>
<body>
  <div class="entity__title"><h1>Эксперименты Лэйн</h1></div>
  <div class="description">Киберпанк-история о Сети и сознании.</div>
  <div class="d-sm-flex">
    <div class="image__picture">
      <img class="image__img" src="https://animego.me/upload/lain_full.jpg" />
    </div>
  </div>
</body>
</html>
"""

SERIES_EPISODES_JSON = {
    "status": "success",
    "data": {
        "content": (
            '<div class="player-video-bar__item" data-episode-number="1" '
            'data-episode-title="Weird" data-episode-type="1" '
            'data-episode-released="6 июля 1998" data-episode="42782"></div>'
            '<div class="player-video-bar__item" data-episode-number="2" '
            'data-episode-title="Girls" data-episode-type="1" '
            'data-episode-released="13 июля 1998" data-episode="42783"></div>'
            '<button data-translation="1"><span>AniLibria</span></button>'
            '<button data-translation="2"><span>DreamCast</span></button>'
        )
    },
}

FILM_EPISODES_JSON = {
    "status": "success",
    "data": {
        "content": (
            '<button data-player="//video.sibnet.ru/shell.php?videoid=555001" '
            'data-provider="sibnet" data-ptranslation="10"></button>'
            '<button data-player="//animego.me/cdn-iframe/555?dubbing=Дубляж" '
            'data-provider="cvh" data-ptranslation="10"></button>'
            '<button data-translation="10"><span>Дубляж</span></button>'
        )
    },
}

SERIES_SOURCES_JSON = {
    "status": "success",
    "data": {
        "content": (
            '<button data-player="//video.sibnet.ru/shell.php?videoid=42782" '
            'data-provider="sibnet" data-ptranslation="1" '
            'data-translation-title="AniLibria"><span>AniLibria</span></button>'
            '<button data-player="//animego.me/cdn-iframe/1114/Dream%20Cast/1/1" '
            'data-provider="cvh" data-ptranslation="99" '
            'data-translation-title="DreamCast Fallback"><span>DreamCast</span></button>'
            '<button data-translation="1"><span>AniLibria</span></button>'
        )
    },
}


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://animego.me/anime/eksperimenty-leyn-1114", True),
        ("https://www.animego.org/anime/tvoe-imya-555", True),
        ("https://animego.site/anime/chelovek-muskul-2589", True),
        ("https://animego.one/anime/lain-1114", True),
        ("https://animego.club/anime/lain-1114", True),
        ("https://animego.me/search/anime?q=lain", False),
        ("https://animego.me/cdn-iframe/1114/1/1", False),
        ("https://animego.me/anime/", False),
        ("https://sameband.studio/anime/20-kaguya-3.html", False),
        (None, False),
        ("", False),
    ],
)
def test_animego_suitable(url: str | None, expected: bool) -> None:
    assert AnimeGo.suitable(url) is expected


async def test_animego_search_and_deduplicated_ongoing() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/search/anime":
            assert request.url.params["q"] == "Эксперименты"
            return httpx2.Response(200, text=SEARCH_HTML)
        if request.url.path in ("", "/"):
            return httpx2.Response(200, text=ONGOING_HTML)
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeGo(client=client)
        search_items = await provider.search("Эксперименты")
        ongoing_items = await provider.ongoing()

    assert len(seen) == 2

    assert search_items == [
        SearchItem(
            id="eksperimenty-leyn-1114",
            title="Эксперименты Лэйн",
            url="https://animego.me/anime/eksperimenty-leyn-1114",
            thumbnail="https://animego.me/upload/lain.jpg",
        ),
        SearchItem(
            id="tvoe-imya-555",
            title="Твоё имя",
            url="https://animego.me/anime/tvoe-imya-555",
            thumbnail="https://animego.me/upload/kimi.jpg",
        ),
    ]

    # 4 ongoing DOM nodes: two for Lain ep 1 (AniLibria + DreamCast), one for Lain ep 2, one for Kinnikuman ep 5
    assert ongoing_items == [
        OngoingItem(
            id="eksperimenty-leyn-1114",
            title="Эксперименты Лэйн",
            url="https://animego.me/anime/eksperimenty-leyn-1114",
            thumbnail="https://animego.me/upload/lain.jpg",
            extra={"episode": "1", "dub": "AniLibria, DreamCast"},
        ),
        OngoingItem(
            id="eksperimenty-leyn-1114",
            title="Эксперименты Лэйн",
            url="https://animego.me/anime/eksperimenty-leyn-1114",
            thumbnail="https://animego.me/upload/lain.jpg",
            extra={"episode": "2", "dub": "AniLibria"},
        ),
        OngoingItem(
            id="chelovek-muskul-2589",
            title="Человек-мускул",
            url="https://animego.me/anime/chelovek-muskul-2589",
            thumbnail="https://animego.me/upload/kinniku.jpg",
            extra={"episode": "5", "dub": "AniDub"},
        ),
    ]


@pytest.mark.parametrize("blocked_status", [403, 404])
async def test_animego_get_anime_normal_direct_url_and_403_404_fallback(
    blocked_status: int,
) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/anime/eksperimenty-leyn-1114":
            return httpx2.Response(200, text=ANIME_HTML)
        if request.url.path == "/anime/blocked-serial-2589":
            return httpx2.Response(blocked_status, text="Blocked in your region")
        return httpx2.Response(500)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeGo(client=client)
        # 1. Normal SSR page from SearchItem
        card = SearchItem(
            id="eksperimenty-leyn-1114",
            title="Эксперименты Лэйн",
            url="https://animego.me/anime/eksperimenty-leyn-1114",
            thumbnail="https://animego.me/upload/lain.jpg",
        )
        anime = await provider.get_anime(card)
        assert isinstance(anime, Anime)
        assert anime.id == "1114"
        assert anime.title == "Эксперименты Лэйн"
        assert anime.url == "https://animego.me/anime/eksperimenty-leyn-1114"
        assert anime.thumbnail == "https://animego.me/upload/lain_full.jpg"
        assert anime.description == "Киберпанк-история о Сети и сознании."
        assert anime.extra["raw_json"]["name"] == "Serial Experiments Lain"

        # 2. Direct URL string via _normalize_target
        anime_from_url = await provider.get_anime("https://animego.me/anime/eksperimenty-leyn-1114")
        assert anime_from_url.id == "1114"
        assert anime_from_url.title == "Эксперименты Лэйн"

        # 3. Graceful fallback on HTTP 403 / 404 from SearchItem
        blocked_card = SearchItem(
            id="blocked-serial-2589",
            title="Заблокированный тайтл",
            url="https://animego.me/anime/blocked-serial-2589",
            thumbnail="https://animego.me/upload/blocked.jpg",
        )
        fallback_anime = await provider.get_anime(blocked_card)
        assert fallback_anime == Anime(
            id="2589",
            title="Заблокированный тайтл",
            url="https://animego.me/anime/blocked-serial-2589",
            thumbnail="https://animego.me/upload/blocked.jpg",
            description=None,
            extra={"raw_json": {}},  # type: ignore[typeddict-item]
        )

        # 4. Graceful fallback on HTTP 403 / 404 from direct URL
        fallback_from_url = await provider.get_anime("https://animego.me/anime/blocked-serial-2589")
        assert fallback_from_url.id == "2589"
        assert fallback_from_url.title == "blocked-serial-2589"
        assert fallback_from_url.description is None


@pytest.mark.parametrize(
    ("canonical_url", "expected_id"),
    [
        ("https://animego.me/anime/gospozha-umnica-2017-1218", "1218"),
        ("https://animego.me/anime/gospozha-umnica-2018-1217", "1217"),
        ("https://animego.me/anime/van-pis-film-11-z-88", "88"),
        ("https://animego.me/anime/van-pis-s1-65", "65"),
    ],
)
async def test_animego_get_anime_extracts_trailing_id_when_slug_contains_numbers(
    canonical_url: str,
    expected_id: str,
) -> None:
    html_doc = ANIME_HTML.replace(
        "https://animego.me/anime/eksperimenty-leyn-1114",
        canonical_url,
    )
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda _req: httpx2.Response(200, text=html_doc))
    ) as client:
        provider = AnimeGo(client=client)
        anime = await provider.get_anime(canonical_url)
    assert anime.id == expected_id


async def test_animego_series_and_film_pipeline_with_get_videos() -> None:
    seen_player_reqs: list[httpx2.Request] = []

    cvh_iframe_html = (
        '<html><body><video-player id="vp" data-title-id="555" '
        'data-publisher-id="12" ident="id1" data-aggregator="animego">'
        "</video-player></body></html>"
    )
    cvh_playlist_json = {
        "titleName": "Your Name",
        "isSerial": False,
        "items": [
            {
                "cvhId": "cvh-555",
                "name": "Film",
                "vkId": "-100_555",
                "voiceStudio": "Дубляж",
                "voiceType": "dub",
            }
        ],
        "trailers": None,
        "vast": {"preroll": [], "prerolls": [], "pauseroll": [], "pauserolls": []},
    }
    cvh_video_json = {
        "unitedVideoId": 555,
        "duration": 6300,
        "failoverHost": "cdn.example.test",
        "thumbUrl": "https://cdn.example.test/thumb.jpg",
        "sources": {
            "hlsUrl": "https://cdn.example.test/hls/master.m3u8",
            "dashUrl": "",
            "mpegQhdUrl": "",
            "mpeg2kUrl": "",
            "mpeg4kUrl": "",
            "mpegHighUrl": "https://cdn.example.test/mp4/720.mp4",
            "mpegFullHdUrl": "",
            "mpegMediumUrl": "",
            "mpegLowUrl": "",
            "mpegLowestUrl": "",
            "mpegTinyUrl": "",
        },
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/player/1114":
            return httpx2.Response(200, json=SERIES_EPISODES_JSON)
        if request.url.path == "/player/555":
            return httpx2.Response(200, json=FILM_EPISODES_JSON)
        if request.url.path == "/player/777":
            return httpx2.Response(200, json={"status": "success", "data": {"content": "<div></div>"}})
        if request.url.path == "/player/videos/42782":
            return httpx2.Response(200, json=SERIES_SOURCES_JSON)
        if request.url.host == "video.sibnet.ru":
            seen_player_reqs.append(request)
            return httpx2.Response(
                200,
                text='player.src([{src: "/v/hash123/42782.mp4", type: "video/mp4"}]);',
            )
        if "/cdn-iframe/" in request.url.path:
            seen_player_reqs.append(request)
            return httpx2.Response(200, text=cvh_iframe_html)
        if request.url.path == "/api/v1/player/sv/playlist":
            return httpx2.Response(200, json=cvh_playlist_json)
        if request.url.path == "/api/v1/player/sv/video/-100_555":
            return httpx2.Response(200, json=cvh_video_json)
        return httpx2.Response(404)

    async with httpx2.AsyncClient(
        headers={"User-Agent": "AnimeGoTestUA/1.0"},
        transport=httpx2.MockTransport(handler),
    ) as client:
        provider = AnimeGo(client=client)
        # --- Series pipeline ---
        series_anime = Anime(
            id="1114",
            title="Эксперименты Лэйн",
            url="https://animego.me/anime/eksperimenty-leyn-1114",
        )
        episodes = await provider.get_episodes(series_anime)
        assert len(episodes) == 2
        assert episodes[0] == Episode(
            id="42782",
            ordinal=1,
            title="Weird",
            extra={
                "dubbers": {"1": "AniLibria", "2": "DreamCast"},
                "videos": [],
            },
        )
        assert episodes[1].id == "42783"
        assert episodes[1].ordinal == 2
        assert episodes[1].title == "Girls"

        series_sources = await provider.get_sources(episodes[0])
        assert series_sources == [
            Source(
                title="AniLibria",
                url="https://video.sibnet.ru/shell.php?videoid=42782",
                id="sibnet",
                headers={"Referer": "https://animego.me/"},
            ),
            Source(
                title="DreamCast Fallback",
                url="https://animego.me/cdn-iframe/1114/Dream%20Cast/1/1",
                id="cvh",
                headers={"Referer": "https://animego.me/"},
            ),
        ]

        sibnet_videos = await provider.get_videos(series_sources[0])
        assert sibnet_videos == [
            Video(
                url="https://video.sibnet.ru/v/hash123/42782.mp4",
                quality=480,
                format="mp4",
                headers={"Referer": "https://video.sibnet.ru/shell.php?videoid=42782"},
            )
        ]
        assert seen_player_reqs[0].headers["Referer"] == "https://animego.me/"

        # --- Feature film pipeline ---
        film_anime = Anime(
            id="555",
            title="Твоё имя",
            url="https://animego.me/anime/tvoe-imya-555",
        )
        film_episodes = await provider.get_episodes(film_anime)
        assert len(film_episodes) == 1
        film_ep = film_episodes[0]
        assert film_ep.ordinal == 1
        assert film_ep.id == "555"
        assert film_ep.title == "Твоё имя"
        assert len(film_ep.extra["videos"]) == 2

        film_sources = await provider.get_sources(film_ep)
        assert film_sources == [
            Source(
                title="Дубляж",
                url="https://video.sibnet.ru/shell.php?videoid=555001",
                id="sibnet",
                headers={"Referer": "https://animego.me/"},
            ),
            Source(
                title="Дубляж",
                url="https://animego.me/cdn-iframe/555?dubbing=Дубляж",
                id="cvh",
                headers={"Referer": "https://animego.me/"},
            ),
        ]

        cvh_videos = await provider.get_videos(film_sources[1])
        assert [(v.format, v.quality) for v in cvh_videos] == [
            ("mp4", 720),
            ("m3u8", 720),
        ]
        assert seen_player_reqs[1].headers["Referer"] == "https://animego.me/"

        # --- Empty / unreleased anime ---
        empty_anime = Anime(id="777", title="Анонс")
        assert await provider.get_episodes(empty_anime) == []


async def test_animego_error_handling() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/anime/no-numeric-id":
            return httpx2.Response(404, text="Not Found")
        return httpx2.Response(500, text="Internal Server Error")

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeGo(client=client)
        with pytest.raises(APIProviderError):
            await provider.search("lain")

        with pytest.raises(APIProviderError):
            await provider.ongoing()

        with pytest.raises(APIProviderError, match="not supported"):
            await provider.get_anime("https://other.example.test/anime/lain-1114")

        with pytest.raises(APIProviderError, match="numeric ID could not be extracted"):
            await provider.get_anime("https://animego.me/anime/no-numeric-id")

        with pytest.raises(APIProviderError, match="HTTP 500"):
            await provider.get_anime("https://animego.me/anime/server-error-1114")

        with pytest.raises(APIProviderError):
            await provider.get_episodes(Anime(id="1114", title="Lain"))

        with pytest.raises(APIProviderError, match="Episode id is required"):
            await provider.get_sources(Episode(ordinal=1, title="Ep 1", id=None, extra={"dubbers": {}, "videos": []}))

        with pytest.raises(APIProviderError):
            await provider.get_sources(
                Episode(ordinal=1, title="Ep 1", id="42782", extra={"dubbers": {}, "videos": []})
            )

        with pytest.raises(APIExtractorError):
            await provider.get_videos("https://unsupported-player.example.test/embed/1")


async def test_provider_async_with_warns_when_external_client_passed() -> None:
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda _req: httpx2.Response(200))) as client:
        with pytest.warns(UserWarning, match="initialized with an external AsyncClient"):
            async with AnimeGo(client=client) as provider:
                assert provider.client is client
        assert not client.is_closed
