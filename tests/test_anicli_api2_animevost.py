"""Unit tests for the AnimeVost provider in anicli_api2."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

import httpx2
import pytest

from anicli_api2 import providers
from anicli_api2.exceptions import APIExtractorError, APIProviderError
from anicli_api2.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api2.providers import AnimeVost
from anicli_api2.providers._parsers import animevost_parser as p
from anicli_api2.providers.animevost import T_EpisodeExtra

MOCK_RAW_ITEM: dict[str, Any] = {
    "id": 1234,
    "title": "Эксперименты Лэйн / Serial Experiments Lain [1-13 из 13]",
    "description": "Культовый киберпанк-триллер.",
    "genre": "киберпанк, психология, фантастика",
    "year": "1998",
    "urlImagePreview": "https://static.openni.ru/uploads/posts/1998-07/1234.jpg",
    "screenImage": ["https://static.openni.ru/uploads/posts/1998-07/1234_1.jpg"],
    "isFavorite": 0,
    "isLikes": 0,
    "rating": 9.2,
    "votes": 4200,
    "timer": 0.0,
    "type": "ТВ",
    "director": "Накамура Рютаро",
    "series": "{'1 серия':'2147483647'}",
}

MOCK_SEARCH_RESPONSE: dict[str, Any] = {
    "state": {
        "status": "ok",
        "rek": 0,
        "page": 1,
        "count": 1,
    },
    "data": [MOCK_RAW_ITEM],
}

MOCK_EMPTY_RESPONSE: dict[str, Any] = {
    "state": {
        "status": "ok",
        "rek": 0,
        "page": 1,
        "count": 0,
    },
    "data": [],
}

MOCK_PLAYLIST_RESPONSE: list[p.PlaylistResponseJson] = [
    {
        "name": "1 серия",
        "hd": "https://trn.su/hd/2147483647.mp4",
        "std": "https://trn.su/480/2147483647.mp4",
        "preview": "https://static.openni.ru/preview/2147483647.jpg",
    },
    {
        "name": "2 серия",
        "hd": "https://trn.su/hd/2147483648.mp4",
        "std": "https://trn.su/480/2147483648.mp4",
        "preview": "https://static.openni.ru/preview/2147483648.jpg",
    },
]


def make_client(
    *,
    hd_status: int = 200,
    hd_raise_error: bool = False,
    seen_requests: list[httpx2.Request] | None = None,
) -> httpx2.AsyncClient:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if seen_requests is not None:
            seen_requests.append(request)

        url = str(request.url)
        if request.url.path == "/v1/search":
            form = parse_qs(request.content.decode("utf-8"))
            query = form.get("name", [""])[0]
            if query == "empty":
                return httpx2.Response(200, json=MOCK_EMPTY_RESPONSE)
            if query == "error200":
                return httpx2.Response(200, json={"status": "bad", "error": "Ничего не найдено"})
            if query == "error404":
                return httpx2.Response(404, json={"status": "bad", "error": "Not found"})
            return httpx2.Response(200, json=MOCK_SEARCH_RESPONSE)

        if request.url.path == "/v1/last":
            return httpx2.Response(200, json=MOCK_SEARCH_RESPONSE)

        if request.url.path == "/v1/playlist":
            form = parse_qs(request.content.decode("utf-8"))
            anime_id = form.get("id", [""])[0]
            if anime_id == "9999":
                return httpx2.Response(404, json={"status": "bad", "error": "Playlist not found"})
            return httpx2.Response(200, json=MOCK_PLAYLIST_RESPONSE)

        if request.method == "HEAD" and "/hd/" in url:
            if hd_raise_error:
                raise httpx2.ConnectError("HD server unreachable")
            return httpx2.Response(hd_status)

        return httpx2.Response(404)

    return httpx2.AsyncClient(transport=httpx2.MockTransport(handler))


def test_animevost_exported_in_providers_registry() -> None:
    assert "AnimeVost" in providers.__all__
    assert "AnimeVost" in dir(providers)
    assert getattr(providers, "AnimeVost") is AnimeVost


@pytest.mark.parametrize(
    ("url", "expected_id"),
    [
        (
            "https://animevost.org/tip/tv/1234-serial-experiments-lain.html",
            "1234",
        ),
        (
            "https://www.animevost.org/tip/polnometrazhnyy-film/5678-some-movie.html",
            "5678",
        ),
        (
            "https://v14.vost.pw/tip/tv/2871-podnyatie-urovnya-v-odinochku.html",
            "2871",
        ),
        (
            "http://vost.pw/tip/ova/99-ova-release.html",
            "99",
        ),
    ],
)
def test_animevost_suitable_and_extract_id(url: str, expected_id: str) -> None:
    client = make_client()
    provider = AnimeVost(client=client)

    assert AnimeVost.suitable(url) is True
    assert provider._extract_id_from_url(url) == expected_id


@pytest.mark.parametrize(
    "bad_url",
    [
        None,
        "",
        "https://animego.me/anime/serial-experiments-lain-1114",
        "https://animevost.org/page/2/",
        "https://animevost.org/tip/tv/no-numeric-id.html",
    ],
)
def test_animevost_suitable_rejects_invalid_urls(bad_url: str | None) -> None:
    assert AnimeVost.suitable(bad_url) is False


def test_animevost_extract_id_raises_on_invalid_url() -> None:
    provider = AnimeVost(client=make_client())
    with pytest.raises(APIProviderError, match="Failed to extract anime ID"):
        provider._extract_id_from_url("https://animevost.org/page/2/")


async def test_animevost_search_returns_items_with_none_url() -> None:
    seen: list[httpx2.Request] = []
    async with make_client(seen_requests=seen) as client:
        provider = AnimeVost(client=client)
        items = await provider.search("lain")

    assert len(items) == 1
    item = items[0]
    assert isinstance(item, SearchItem)
    assert item.id == "1234"
    assert item.title == MOCK_RAW_ITEM["title"]
    assert item.thumbnail == MOCK_RAW_ITEM["urlImagePreview"]
    assert item.url is None
    assert item.extra["json"]["id"] == 1234

    assert len(seen) == 1
    assert seen[0].method == "POST"
    assert seen[0].url.path == "/v1/search"


async def test_animevost_search_empty_and_errors() -> None:
    async with make_client() as client:
        provider = AnimeVost(client=client)
        assert await provider.search("empty") == []

        with pytest.raises(APIProviderError):
            await provider.search("error200")

        with pytest.raises(APIProviderError):
            await provider.search("error404")


async def test_animevost_ongoing_returns_items_with_none_url() -> None:
    seen: list[httpx2.Request] = []
    async with make_client(seen_requests=seen) as client:
        provider = AnimeVost(client=client)
        items = await provider.ongoing()

    assert len(items) == 1
    item = items[0]
    assert isinstance(item, OngoingItem)
    assert item.id == "1234"
    assert item.title == MOCK_RAW_ITEM["title"]
    assert item.thumbnail == MOCK_RAW_ITEM["urlImagePreview"]
    assert item.url is None
    assert item.extra["json"]["id"] == 1234

    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert seen[0].url.path == "/v1/last"
    assert seen[0].url.params["page"] == "1"
    assert seen[0].url.params["quantity"] == "30"


async def test_animevost_get_anime_from_catalog_item_makes_zero_http_requests() -> None:
    seen: list[httpx2.Request] = []
    async with make_client(seen_requests=seen) as client:
        provider = AnimeVost(client=client)
        search_items = await provider.search("lain")
        seen.clear()

        anime = await provider.get_anime(search_items[0])

    assert seen == []
    assert isinstance(anime, Anime)
    assert anime.id == "1234"
    assert anime.title == MOCK_RAW_ITEM["title"]
    assert anime.url is None
    assert anime.thumbnail == MOCK_RAW_ITEM["urlImagePreview"]
    assert anime.description == MOCK_RAW_ITEM["description"]
    assert anime.extra["json"]["id"] == 1234


async def test_animevost_get_anime_from_direct_url_and_pipeline() -> None:
    seen: list[httpx2.Request] = []
    direct_url = "https://v14.vost.pw/tip/tv/1234-serial-experiments-lain.html"

    async with make_client(seen_requests=seen) as client:
        provider = AnimeVost(client=client)
        anime = await provider.get_anime(direct_url)
        assert seen == []
        assert anime.id == "1234"
        assert anime.url == direct_url
        assert anime.description is None
        assert anime.extra == {}

        episodes = await provider.get_episodes(anime)
        assert len(episodes) == 2
        assert isinstance(episodes[0], Episode)
        assert episodes[0].id is None
        assert episodes[0].ordinal == 1
        assert episodes[0].title == "1 серия"
        assert episodes[1].id is None
        assert episodes[1].ordinal == 2
        assert episodes[1].title == "2 серия"

        sources = await provider.get_sources(episodes[0])
        assert len(sources) == 1
        src = sources[0]
        assert isinstance(src, Source)
        assert src.title == "AnimeVost"
        assert src.url is None
        assert src.id is None
        assert src.extra["json"] == MOCK_PLAYLIST_RESPONSE[0]


async def test_animevost_get_anime_rejects_unsupported_url() -> None:
    async with make_client() as client:
        provider = AnimeVost(client=client)
        with pytest.raises(APIProviderError, match="not supported by provider AnimeVost"):
            await provider.get_anime("https://example.com/anime/1234")


async def test_animevost_get_episodes_error_handling() -> None:
    async with make_client() as client:
        provider = AnimeVost(client=client)

        with pytest.raises(APIProviderError, match="Invalid numeric anime ID"):
            await provider.get_episodes(Anime(id="not-a-number", title="Bad"))

        with pytest.raises(APIProviderError):
            await provider.get_episodes(Anime(id="9999", title="Missing"))


async def test_animevost_get_videos_includes_720p_when_head_succeeds() -> None:
    seen: list[httpx2.Request] = []
    async with make_client(hd_status=200, seen_requests=seen) as client:
        provider = AnimeVost(client=client)
        source: Source[T_EpisodeExtra] = Source(
            title="AnimeVost",
            url=None,
            id=None,
            headers={"X-Custom": "1"},
            cookies={"sid": "xyz"},
            extra={"json": MOCK_PLAYLIST_RESPONSE[0]},
        )
        videos = await provider.get_videos(source)

    assert videos == [
        Video(format="mp4", quality=480, url="https://trn.su/480/2147483647.mp4"),
        Video(format="mp4", quality=720, url="https://trn.su/hd/2147483647.mp4"),
    ]
    assert len(seen) == 1
    assert seen[0].method == "HEAD"
    assert str(seen[0].url) == "https://trn.su/hd/2147483647.mp4"
    assert seen[0].headers["X-Custom"] == "1"


async def test_animevost_get_videos_omits_720p_when_head_returns_404_or_transport_error() -> None:
    source: Source[T_EpisodeExtra] = Source(
        title="AnimeVost",
        url=None,
        id=None,
        extra={"json": MOCK_PLAYLIST_RESPONSE[0]},
    )
    async with make_client(hd_status=404) as client_404:
        provider_404 = AnimeVost(client=client_404)
        videos_404 = await provider_404.get_videos(source)
        assert videos_404 == [
            Video(format="mp4", quality=480, url="https://trn.su/480/2147483647.mp4"),
        ]

    async with make_client(hd_raise_error=True) as client_err:
        provider_err = AnimeVost(client=client_err)
        videos_err = await provider_err.get_videos(source)
        assert videos_err == [
            Video(format="mp4", quality=480, url="https://trn.su/480/2147483647.mp4"),
        ]


async def test_animevost_get_videos_errors_on_raw_url_or_empty_streams() -> None:
    async with make_client(hd_status=404) as client:
        provider = AnimeVost(client=client)

        with pytest.raises(APIExtractorError, match="requires a Source object"):
            await provider.get_videos("https://trn.su/480/2147483647.mp4")

        empty_source: Source[Any] = Source(title="AnimeVost", url=None, id=None, extra={"json": {}})
        with pytest.raises(APIExtractorError, match="No video streams found"):
            await provider.get_videos(empty_source)
