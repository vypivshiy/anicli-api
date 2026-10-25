"""Offline unit tests for the AnimeOn provider in anicli_api using httpx2.MockTransport."""

from __future__ import annotations

from typing import Any

import httpx2
import pytest

from anicli_api.exceptions import APIExtractorError, APIProviderError
from anicli_api.models import Anime, OngoingItem, SearchItem
from anicli_api.providers import AnimeOn
from anicli_api.providers._parsers import animeon as p


def _make_search_item(
    *,
    item_id: str = "69a8108af44266de3e1007e8",
    anime_url: str = "tetrad-smerti-1535",
    shikimori_id: str = "1535",
    title: str = "Тетрадь смерти [ТВ]",
    anime_poster: str = "/media/anime/poster/1535_shiki.jpg",
    poster: str = "/media/anime/poster/1535.jpg",
) -> dict[str, Any]:
    return {
        "anime_poster": anime_poster,
        "anime_url": anime_url,
        "id": item_id,
        "kind": "tv",
        "material_data": {
            "anime_genres": ["Психологическое", "Сверхъестественное", "Триллер"],
            "anime_poster": anime_poster,
            "episodes_aired": 37,
            "episodes_total": 37,
            "poster_url": "https://shikimori.io/uploads/poster/animes/1535/1535.jpg",
            "shikimori_rating": 8.62,
        },
        "news_count": 4,
        "poster": poster,
        "rating": 8.62,
        "shikimori_id": shikimori_id,
        "status": "released",
        "title": title,
        "title_orig": "Death Note",
        "votes_count": 178029,
        "year": 2006,
    }


def _make_anime_response(
    *,
    anime_url: str = "tetrad-smerti-1535",
    shikimori_id: str = "1535",
    title: str = "Тетрадь смерти [ТВ]",
    description: str = "Интеллектуальная дуэль между Лайтом Ягами и детективом L.",
    translations: dict[str, Any] | None = None,
    franchise: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if translations is None:
        translations = {
            "Мега-Аниме": {
                "episodes": {
                    "2": {
                        "link": "//kodikplayer.com/seria/208037/5de96ef6baa1818de67b24ac5ad430f7/720p",
                        "screenshots": None,
                    },
                    "1": {
                        "link": "//kodikplayer.com/seria/208036/30e0debac887bfa80643c54b25ba6e21/720p",
                        "screenshots": None,
                    },
                    "10": {
                        "link": "//kodikplayer.com/seria/208045/868f3db4f105c3e438ef2c48605c1467/720p",
                        "screenshots": None,
                    },
                },
                "is_active": True,
                "season": 1,
                "type": "",
                "viewers": 4400,
                "watch_seconds": 68828571,
            },
            "СВ-Дубль": {
                "episodes": {
                    "1": {
                        "link": "https://kodikplayer.com/seria/208100/aaaaaaaa000000000000000000000001/720p",
                        "screenshots": None,
                    },
                },
                "is_active": True,
                "season": 1,
                "type": "voice",
            },
        }
    return {
        "anime_poster": "/media/anime/poster/1535_shiki.jpg",
        "anime_url": anime_url,
        "blocked_in_by": False,
        "blocked_in_ru": False,
        "description": description,
        "disabled": False,
        "episode_screenshots": {"1": ["/media/anime/screenshot/1535/1_0.jpg"]},
        "episodes_available": 37,
        "franchise": franchise,
        "franchise_key": 1535,
        "franchise_titles": 3,
        "genres": ["Психологическое", "Сверхъестественное", "Триллер"],
        "has_self_hosted": True,
        "id": "69a8108af44266de3e1007e8",
        "imdb_id": "tt0877057",
        "kind": "tv",
        "kinopoisk_id": "406148",
        "kodik_id": "serial-1535",
        "material_data": {
            "aired_at": "2006-10-04",
            "aired_precision": None,
            "anime_description": description,
            "anime_genres": ["Психологическое", "Сверхъестественное", "Триллер"],
            "anime_kind": "tv",
            "anime_poster": "/media/anime/poster/1535_shiki.jpg",
            "anime_status": "released",
            "anime_studios": ["Madhouse"],
            "anime_title": "Тетрадь смерти",
            "description": description,
            "duration": 23,
            "episodes_aired": 37,
            "episodes_total": 37,
            "imdb_rating": 8.9,
            "kinopoisk_rating": 8.6,
            "next_episode_at": None,
            "poster_url": "https://shikimori.io/uploads/poster/animes/1535/1535.jpg",
            "rating_mpaa": "R",
            "screenshots": ["https://shikimori.io/system/screenshots/original/1.jpg"],
            "shikimori_rating": 8.62,
            "shikimori_votes": 178029,
            "title_en": "Death Note",
            "year": 2006,
        },
        "news_count": 4,
        "other_title": "",
        "poster": "/media/anime/poster/1535.jpg",
        "rating": 8.62,
        "related": None,
        "self_hosted": {
            "available": False,
        },
        "seo_data": {},
        "shikimori_id": shikimori_id,
        "status": "released",
        "title": title,
        "title_orig": "Death Note",
        "trailer_id": "",
        "trailer_published_at": "",
        "translations": translations,
        "use_seo_data": True,
        "votes_count": 178029,
        "year": 2006,
    }


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://animeon.cc/anime/tetrad-smerti-1535", True),
        ("https://www.animeon.cc/anime/1535", True),
        ("https://animeon.fun/anime/belaya-molniya-2-64653", True),
        ("https://animeon.su/anime/naruto-20", True),
        ("https://animeon.pro/anime/naruto-20", True),
        ("https://animeon.cloud/anime/naruto-20", True),
        ("https://animeon.cc/catalog", False),
        ("https://animeon.cc/anime/", False),
        ("https://animego.me/anime/tetrad-smerti-1535", False),
        (None, False),
        ("", False),
    ],
)
def test_animeon_suitable(url: str | None, expected: bool) -> None:
    assert AnimeOn.suitable(url) is expected


async def test_animeon_search_and_ongoing() -> None:
    seen: list[httpx2.Request] = []
    search_raw = _make_search_item()
    ongoing_raw = _make_search_item(
        item_id="6a591593b281752df3638984",
        anime_url="nekiy-item-temnoy-storony-61014",
        shikimori_id="61014",
        title="Некий ITEM тёмной стороны",
        anime_poster="https://shikimori.io/uploads/poster/animes/61014/poster.jpeg",
    )
    ongoing_raw["description"] = "Описание онгоинга."

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/api/search":
            return httpx2.Response(200, json={"results": [search_raw], "total_count": 1})
        if request.url.path == "/api/anime":
            return httpx2.Response(
                200,
                json={"items": [ongoing_raw], "page": 1, "total_count": 1, "total_pages": 1},
            )
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeOn(client=client)
        search_results = await provider.search("Тетрадь")
        ongoing_results = await provider.ongoing()

    assert len(seen) == 2
    assert seen[0].url.path == "/api/search"
    assert dict(seen[0].url.params) == {"q": "Тетрадь", "limit": "50"}
    assert seen[1].url.path == "/api/anime"
    assert dict(seen[1].url.params) == {"status": "ongoing", "sort": "updated", "limit": "50"}

    assert search_results == [
        SearchItem(
            id="tetrad-smerti-1535",
            title="Тетрадь смерти [ТВ]",
            url="https://animeon.cc/anime/tetrad-smerti-1535",
            thumbnail="https://animeon.cc/media/anime/poster/1535_shiki.jpg",
            extra={"json": p._project_search_response([search_raw])[0]},
        )
    ]

    assert ongoing_results == [
        OngoingItem(
            id="nekiy-item-temnoy-storony-61014",
            title="Некий ITEM тёмной стороны",
            url="https://animeon.cc/anime/nekiy-item-temnoy-storony-61014",
            thumbnail="https://shikimori.io/uploads/poster/animes/61014/poster.jpeg",
            extra={"json": p._project_search_response([ongoing_raw])[0]},
        )
    ]


async def test_animeon_full_pipeline_and_episode_sorting() -> None:
    seen: list[httpx2.Request] = []
    anime_payload = _make_anime_response()
    # Add an unsupported player URL to verify filtering
    anime_payload["translations"]["UnknownDub"] = {
        "episodes": {
            "1": {"link": "//unsupported.example.test/embed/1"},
            "99": {"link": "//unsupported.example.test/embed/99"},
        },
        "is_active": True,
        "season": 1,
        "type": "",
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/api/anime/tetrad-smerti-1535":
            return httpx2.Response(200, json=anime_payload)
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeOn(client=client)

        anime = await provider.get_anime("https://animeon.cc/anime/tetrad-smerti-1535")
        assert len(seen) == 1
        assert anime == Anime(
            id="tetrad-smerti-1535",
            title="Тетрадь смерти [ТВ]",
            url="https://animeon.cc/anime/tetrad-smerti-1535",
            thumbnail="https://animeon.cc/media/anime/poster/1535_shiki.jpg",
            description="Интеллектуальная дуэль между Лайтом Ягами и детективом L.",
            extra={"json": p._project_anime_response(anime_payload)},
        )

        # get_episodes reuses cached anime.extra["json"] with zero extra HTTP requests
        episodes = await provider.get_episodes(anime)
        assert len(seen) == 1
        # Episode 99 had only an unsupported player and must be excluded; episodes 1, 2, 10 sorted numerically
        assert [(ep.ordinal, ep.title, ep.id) for ep in episodes] == [
            (1, "Episode 1", "1"),
            (2, "Episode 2", "2"),
            (10, "Episode 10", "10"),
        ]

        ep1_sources = await provider.get_sources(episodes[0])
        assert len(ep1_sources) == 2
        assert ep1_sources[0].title == "Мега-Аниме"
        assert ep1_sources[0].id == "Мега-Аниме"
        assert ep1_sources[0].url == "https://kodikplayer.com/seria/208036/30e0debac887bfa80643c54b25ba6e21/720p"
        assert ep1_sources[0].headers == {"Referer": "https://animeon.cc/"}

        assert ep1_sources[1].title == "СВ-Дубль"
        assert ep1_sources[1].id == "СВ-Дубль"
        assert ep1_sources[1].url == "https://kodikplayer.com/seria/208100/aaaaaaaa000000000000000000000001/720p"

        ep10_sources = await provider.get_sources(episodes[2])
        assert len(ep10_sources) == 1
        assert ep10_sources[0].title == "Мега-Аниме"
        assert ep10_sources[0].url == "https://kodikplayer.com/seria/208045/868f3db4f105c3e438ef2c48605c1467/720p"


async def test_animeon_get_episodes_fetches_when_extra_not_cached() -> None:
    seen: list[httpx2.Request] = []
    anime_payload = _make_anime_response()

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/api/anime/tetrad-smerti-1535":
            return httpx2.Response(200, json=anime_payload)
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeOn(client=client)
        bare_anime = Anime(id="tetrad-smerti-1535", title="Тетрадь смерти [ТВ]")
        episodes = await provider.get_episodes(bare_anime)

    assert len(seen) == 1
    assert [ep.ordinal for ep in episodes] == [1, 2, 10]


async def test_animeon_error_handling() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"error": "Anime not found"})

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeOn(client=client)

        with pytest.raises(APIProviderError):
            await provider.search("naruto")

        with pytest.raises(APIProviderError):
            await provider.ongoing()

        with pytest.raises(APIProviderError, match="not supported"):
            await provider.get_anime("https://example.com/anime/tetrad-smerti-1535")

        with pytest.raises(APIProviderError):
            await provider.get_anime("https://animeon.cc/anime/missing-999999")

        with pytest.raises(APIExtractorError, match="No suitable video extractor"):
            await provider.get_videos("https://unsupported.example.test/embed/1")
