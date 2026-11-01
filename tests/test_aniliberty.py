"""Unit tests for the Aniliberty provider in anicli_api."""

from __future__ import annotations

from typing import Any

import httpx2
import pytest

from anicli_api.exceptions import APIExtractorError, APIProviderError
from anicli_api.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api.providers import Aniliberty


def _make_poster(slug: str = "aoashi") -> dict[str, Any]:
    return {
        "src": f"https://aniliberty.top/storage/{slug}/src.jpg",
        "preview": f"https://aniliberty.top/storage/{slug}/preview.jpg",
        "thumbnail": f"https://aniliberty.top/storage/{slug}/thumb.jpg",
        "optimized": {
            "src": f"https://aniliberty.top/storage/{slug}/opt_src.webp",
            "preview": f"https://aniliberty.top/storage/{slug}/opt_preview.webp",
            "thumbnail": f"https://aniliberty.top/storage/{slug}/opt_thumb.webp",
        },
    }


def _make_catalog_release(
    release_id: int = 9500,
    alias: str = "aoashi-season-2",
    title: str = "Ао Аси 2",
    description: str = "Продолжение футбольной истории.",
) -> dict[str, Any]:
    return {
        "id": release_id,
        "type": {"value": "TV", "description": "ТВ"},
        "year": 2026,
        "name": {
            "main": title,
            "english": "Aoashi Season 2",
            "alternative": None,
        },
        "alias": alias,
        "season": {"value": "spring", "description": "Весна"},
        "poster": _make_poster(alias),
        "publish_day": {"value": 6, "description": "Суббота"},
        "fresh_at": "2026-04-10T12:00:00Z",
        "created_at": "2026-04-01T12:00:00Z",
        "updated_at": "2026-04-10T12:00:00Z",
        "is_ongoing": True,
        "age_rating": {
            "value": "R12_PLUS",
            "label": "12+",
            "description": "Для зрителей старше 12 лет",
            "is_adult": False,
        },
        "description": description,
        "notification": None,
        "episodes_total": 12,
        "external_player": None,
        "is_in_production": True,
        "is_blocked_by_geo": False,
        "is_blocked_by_copyrights": False,
        "added_in_users_favorites": 100,
        "average_duration_of_episode": 24,
        "added_in_planned_collection": 50,
        "added_in_watched_collection": 10,
        "added_in_watching_collection": 80,
        "added_in_postponed_collection": 5,
        "added_in_abandoned_collection": 2,
        "genres": [],
    }


def _make_catalog_response(releases: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "data": releases,
        "meta": {
            "pagination": {
                "total": len(releases),
                "count": len(releases),
                "per_page": 15,
                "current_page": 1,
                "total_pages": 1,
                "links": {"previous": None, "next": None},
            }
        },
    }


def _make_episode(
    ep_id: str = "ep-uuid-1",
    ordinal: float = 1.0,
    name: str | None = "Первая тренировка",
    hls_480: str = "https://cache.libria.fun/videos/480/1.m3u8",
    hls_720: str = "https://cache.libria.fun/videos/720/1.m3u8",
    hls_1080: str | None = "https://cache.libria.fun/videos/1080/1.m3u8",
) -> dict[str, Any]:
    return {
        "id": ep_id,
        "name": name,
        "ordinal": ordinal,
        "opening": {"start": 60, "stop": 150},
        "ending": {"start": 1300, "stop": 1390},
        "preview": _make_poster("ep1"),
        "hls_480": hls_480,
        "hls_720": hls_720,
        "hls_1080": hls_1080,
        "duration": 1440,
        "sort_order": int(ordinal),
        "release_id": 9500,
        "name_english": None,
        "updated_at": "2026-04-10T12:00:00Z",
        "rutube_id": None,
        "youtube_id": None,
    }


def _make_release_detail(
    release_id: int = 9500,
    alias: str = "aoashi-season-2",
    title: str = "Ао Аси 2",
    episodes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    base = _make_catalog_release(release_id=release_id, alias=alias, title=title)
    return {
        **base,
        "members": [],
        "episodes": episodes if episodes is not None else [_make_episode()],
        "sponsors": [],
    }


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://aniliberty.top/anime/releases/release/aoashi-season-2", True),
        ("https://www.aniliberty.top/anime/releases/release/oshi-no-ko", True),
        ("http://aniliberty.top/anime/releases/release/solo-leveling", True),
        ("https://aniliberty.top/api/v1/anime/releases/9500", False),
        ("https://animego.me/anime/aoashi-season-2", False),
        ("", False),
        (None, False),
    ],
)
def test_aniliberty_suitable(url: str | None, expected: bool) -> None:
    assert Aniliberty.suitable(url) is expected


async def test_search_and_ongoing_build_canonical_urls_and_unwrap() -> None:
    seen: list[httpx2.Request] = []
    release = _make_catalog_release()

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=_make_catalog_response([release]))

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = Aniliberty(client=client)
        search_results = await provider.search("Ао Аси")
        ongoing_results = await provider.ongoing()

    assert len(seen) == 2
    assert seen[0].url.path == "/api/v1/anime/catalog/releases"
    assert seen[0].url.params["f[search]"] == "Ао Аси"
    assert seen[1].url.path == "/api/v1/anime/catalog/releases"
    assert "f[search]" not in seen[1].url.params

    assert len(search_results) == 1
    s_item = search_results[0]
    assert isinstance(s_item, SearchItem)
    assert s_item.id == "9500"
    assert s_item.title == "Ао Аси 2"
    assert s_item.url == "https://aniliberty.top/anime/releases/release/aoashi-season-2"
    assert s_item.thumbnail == "https://aniliberty.top/storage/aoashi-season-2/thumb.jpg"
    assert s_item.extra["json"]["alias"] == "aoashi-season-2"

    assert len(ongoing_results) == 1
    o_item = ongoing_results[0]
    assert isinstance(o_item, OngoingItem)
    assert o_item.id == "9500"
    assert o_item.title == "Ао Аси 2"
    assert o_item.url == "https://aniliberty.top/anime/releases/release/aoashi-season-2"


async def test_search_and_ongoing_raise_api_provider_error_on_failure() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "Not found"})

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = Aniliberty(client=client)
        with pytest.raises(APIProviderError, match="HTTP 404"):
            await provider.search("missing")
        with pytest.raises(APIProviderError, match="HTTP 404"):
            await provider.ongoing()


async def test_get_anime_from_catalog_item_makes_zero_http_requests() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(500)

    release = _make_catalog_release()
    search_item: SearchItem[Any] = SearchItem(
        id="9500",
        title="Ао Аси 2",
        url="https://aniliberty.top/anime/releases/release/aoashi-season-2",
        thumbnail="https://aniliberty.top/storage/aoashi-season-2/thumb.jpg",
        extra={"json": release},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = Aniliberty(client=client)
        anime = await provider.get_anime(search_item)

    assert seen == []
    assert isinstance(anime, Anime)
    assert anime.id == "9500"
    assert anime.title == "Ао Аси 2"
    assert anime.url == "https://aniliberty.top/anime/releases/release/aoashi-season-2"
    assert anime.thumbnail == "https://aniliberty.top/storage/aoashi-season-2/thumb.jpg"
    assert anime.description == "Продолжение футбольной истории."
    assert anime.extra["json"]["id"] == 9500
    assert "episodes" not in anime.extra


async def test_get_anime_from_direct_url_fetches_release_and_caches_episodes() -> None:
    seen: list[httpx2.Request] = []
    ep1 = _make_episode(ep_id="ep-1", ordinal=1, name="Серия 1")
    ep2 = _make_episode(ep_id="ep-2", ordinal=2, name=None)
    detail = _make_release_detail(episodes=[ep1, ep2])

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=detail)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = Aniliberty(client=client)
        anime = await provider.get_anime("https://aniliberty.top/anime/releases/release/aoashi-season-2")
        episodes = await provider.get_episodes(anime)

    # Only 1 HTTP call total: get_episodes reused cached episodes from anime.extra
    assert len(seen) == 1
    assert seen[0].url.path == "/api/v1/anime/releases/aoashi-season-2"

    assert anime.id == "9500"
    assert anime.title == "Ао Аси 2"
    assert anime.url == "https://aniliberty.top/anime/releases/release/aoashi-season-2"
    assert anime.description == "Продолжение футбольной истории."
    assert len(anime.extra.get("episodes", [])) == 2

    assert [e.id for e in episodes] == ["ep-1", "ep-2"]
    assert [e.ordinal for e in episodes] == [1, 2]
    assert [e.title for e in episodes] == ["Серия 1", "Episode"]


async def test_get_anime_rejects_unsupported_url() -> None:
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda req: httpx2.Response(200))) as client:
        provider = Aniliberty(client=client)
        with pytest.raises(APIProviderError, match="not supported by provider Aniliberty"):
            await provider.get_anime("https://animego.me/anime/some-slug")


async def test_get_episodes_fetches_release_when_not_cached_in_extra() -> None:
    seen: list[httpx2.Request] = []
    ep1 = _make_episode(ep_id="ep-10", ordinal=1, name="Пилот")
    detail = _make_release_detail(episodes=[ep1])

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=detail)

    anime: Anime[Any] = Anime(
        id="9500",
        title="Ао Аси 2",
        url="https://aniliberty.top/anime/releases/release/aoashi-season-2",
        extra={"json": _make_catalog_release()},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = Aniliberty(client=client)
        episodes = await provider.get_episodes(anime)

    assert len(seen) == 1
    assert seen[0].url.path == "/api/v1/anime/releases/9500"
    assert len(episodes) == 1
    assert episodes[0] == Episode(
        id="ep-10",
        title="Пилот",
        ordinal=1,
        extra={"json": ep1},
    )


async def test_get_sources_and_get_videos_with_all_resolutions_and_optional_1080() -> None:
    ep_full_raw = _make_episode(
        ep_id="ep-full",
        hls_480="https://cdn.example.test/480.m3u8",
        hls_720="https://cdn.example.test/720.m3u8",
        hls_1080="https://cdn.example.test/1080.m3u8",
    )
    ep_no_1080_raw = _make_episode(
        ep_id="ep-hd",
        hls_480="https://cdn.example.test/480.m3u8",
        hls_720="https://cdn.example.test/720.m3u8",
        hls_1080=None,
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda req: httpx2.Response(200))) as client:
        provider = Aniliberty(client=client)
        ep_full: Episode[Any] = Episode(id="ep-full", title="Full HD", ordinal=1, extra={"json": ep_full_raw})
        sources_full = await provider.get_sources(ep_full)
        assert len(sources_full) == 1
        src_full = sources_full[0]
        assert src_full.title == "Aniliberty"
        assert src_full.url is None
        assert src_full.id == "ep-full"

        videos_full = await provider.get_videos(src_full)
        assert videos_full == [
            Video(format="m3u8", quality=480, url="https://cdn.example.test/480.m3u8"),
            Video(format="m3u8", quality=720, url="https://cdn.example.test/720.m3u8"),
            Video(format="m3u8", quality=1080, url="https://cdn.example.test/1080.m3u8"),
        ]

        ep_no_1080: Episode[Any] = Episode(id="ep-hd", title="HD Only", ordinal=2, extra={"json": ep_no_1080_raw})
        sources_hd = await provider.get_sources(ep_no_1080)
        videos_hd = await provider.get_videos(sources_hd[0])
        assert videos_hd == [
            Video(format="m3u8", quality=480, url="https://cdn.example.test/480.m3u8"),
            Video(format="m3u8", quality=720, url="https://cdn.example.test/720.m3u8"),
        ]


async def test_get_videos_raises_extractor_error_when_streams_missing_or_invalid_source() -> None:
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda req: httpx2.Response(200))) as client:
        provider = Aniliberty(client=client)
        empty_source: Source[Any] = Source(
            title="Aniliberty",
            url=None,
            id="ep-empty",
            extra={"hls_480": "", "hls_720": None, "hls_1080": None},
        )
        with pytest.raises(APIExtractorError, match="No HLS streams available"):
            await provider.get_videos(empty_source)

        with pytest.raises(APIExtractorError, match="Expected a Source instance"):
            await provider.get_videos("https://aniliberty.top/anime/releases/release/aoashi")


async def test_ongoing_and_release_detail_accept_nullable_swagger_v1_fields() -> None:
    release = _make_catalog_release(release_id=10324, alias="tempal-item-no-chikara", title="Во всеоружии")
    release.update(
        {
            "episodes_total": None,
            "average_duration_of_episode": None,
            "fresh_at": None,
            "created_at": None,
            "description": None,
            "shikimori": {"id": 55000, "url": "https://shikimori.one/animes/55000", "votes": None, "rating": None},
            "mal": {"id": None, "url": None, "votes": None, "rating": None},
            "rating": {"average": None, "votes": 0, "distribution": {"1": 0, "10": 0}},
            "is_comments_closed": False,
            "comments_count": 4,
        }
    )
    ep = _make_episode(ep_id="ep-null-preview", ordinal=1, name=None)
    ep["preview"] = {
        "src": None,
        "preview": None,
        "thumbnail": None,
        "optimized": {"src": None, "preview": None, "thumbnail": None},
    }
    detail = {
        **release,
        "members": [
            {
                "id": "member-1",
                "role": {"value": "voicing", "description": "Озвучка"},
                "nickname": "Lupin",
                "user": None,
            },
            {
                "id": "member-2",
                "role": {"value": "timing", "description": "Тайминг"},
                "nickname": "Timer",
                "user": {
                    "id": 42,
                    "avatar": {
                        "preview": None,
                        "thumbnail": None,
                        "optimized": {"preview": None, "thumbnail": None},
                    },
                },
            },
        ],
        "episodes": [ep],
        "torrents": [],
        "sponsors": [],
        "background_covers": [],
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/api/v1/anime/catalog/releases":
            return httpx2.Response(200, json=_make_catalog_response([release]))
        return httpx2.Response(200, json=detail)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = Aniliberty(client=client)
        ongoing_items = await provider.ongoing()
        assert len(ongoing_items) == 1
        assert ongoing_items[0].extra["json"]["episodes_total"] is None
        assert ongoing_items[0].extra["json"]["average_duration_of_episode"] is None
        assert ongoing_items[0].extra["json"]["shikimori"] == {
            "id": 55000,
            "url": "https://shikimori.one/animes/55000",
            "votes": None,
            "rating": None,
        }

        anime = await provider.get_anime(ongoing_items[0].url)
        assert anime.description is None
        episodes = await provider.get_episodes(anime)
        assert len(episodes) == 1
        assert episodes[0].id == "ep-null-preview"
