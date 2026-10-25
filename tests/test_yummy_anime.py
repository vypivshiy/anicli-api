"""Offline unit tests for the YummyAnime provider in anicli_api using httpx2.MockTransport."""

from __future__ import annotations

from typing import Any

import httpx2
import pytest

from anicli_api.exceptions import APIExtractorError, APIProviderError
from anicli_api.models import Anime, OngoingItem, SearchItem
from anicli_api.providers._parsers.yummy_anime import AnimeItemJson, VideoItemJson
from anicli_api.providers.yummy_anime import YummyAnime


def _make_anime_item(
    *,
    anime_id: int = 339,
    anime_url: str = "eksperimenty-leyn",
    title: str = "Эксперименты Лэйн",
    description: str = "Культовый киберпанк-сериал о Сети.",
    poster_medium: str = "//static.yani.tv/posters/medium/339.jpg",
) -> dict[str, Any]:
    return {
        "anime_id": anime_id,
        "anime_url": anime_url,
        "title": title,
        "description": description,
        "poster": {
            "fullsize": "//static.yani.tv/posters/fullsize/339.jpg",
            "big": "//static.yani.tv/posters/big/339.jpg",
            "small": "//static.yani.tv/posters/small/339.jpg",
            "medium": poster_medium,
            "huge": "//static.yani.tv/posters/huge/339.jpg",
            "mega": "//static.yani.tv/posters/mega/339.jpg",
        },
        "rating": {
            "average": 8.7,
            "counters": 1520,
            "kp_rating": 8.1,
            "anidub_rating": 0,
            "myanimelist_rating": 8.09,
            "worldart_rating": 8.4,
            "shikimori_rating": 8.09,
        },
        "genres": [
            {
                "title": "Киберпанк",
                "url": "/catalog/genre/cyberpunk",
                "id": 15,
                "alias": "cyberpunk",
            }
        ],
        "year": 1998,
        "min_age": {
            "value": 16,
            "title_long": "От 16 лет",
            "title": "16+",
        },
        "views": 125000,
        "season": 3,
        "anime_status": {
            "value": 0,
            "title": "Вышел",
            "alias": "released",
            "class": "released",
        },
        "type": {
            "name": "Сериал",
            "value": 1,
            "shortname": "ТВ",
            "alias": "tv",
        },
        "remote_ids": {
            "worldart_id": 2595,
            "shikimori_id": 339,
            "anidub_id": 0,
            "anilibria_alias": "serial-experiments-lain",
            "myanimelist_id": 339,
            "kp_id": 408720,
            "worldart_type": "animation",
            "sr_id": 0,
        },
        "top": {
            "category": 42,
            "global": 115,
        },
        "blocked_in": [],
    }


def _make_expected_anime_item(raw: dict[str, Any]) -> AnimeItemJson:
    return {
        **raw,
        "anime_status": {
            "value": raw["anime_status"]["value"],
            "title": raw["anime_status"]["title"],
            "alias": raw["anime_status"]["alias"],
            "class_name": raw["anime_status"]["class"],
        },
        "top": {
            "category": raw["top"]["category"],
            "global_rank": raw["top"]["global"],
        },
    }  # type: ignore[return-value]


def _make_video_item(
    *,
    video_id: int,
    number: str,
    iframe_url: str,
    player: str,
    dubbing: str,
    player_id: int = 1,
) -> VideoItemJson:
    return {
        "video_id": video_id,
        "data": {
            "player": player,
            "dubbing": dubbing,
            "player_id": player_id,
        },
        "number": number,
        "date": 1700000000,
        "iframe_url": iframe_url,
        "index": 0,
        "skips": {},
        "views": 450,
        "duration": 1440,
    }


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://site.yummyani.me/catalog/item/eksperimenty-leyn", True),
        ("https://ru.yummyani.me/catalog/item/339", True),
        ("https://yummyani.me/catalog/item/bleach-tybw", True),
        ("https://yummy-anime.ru/catalog/item/eksperimenty-leyn", True),
        ("https://site.yummyani.me/catalog", False),
        ("https://ru.yummyani.me/iframeCVH.html?anime_id=339", False),
        ("https://animego.me/anime/eksperimenty-leyn-1114", False),
        (None, False),
        ("", False),
    ],
)
def test_yummyanime_suitable(url: str | None, expected: bool) -> None:
    assert YummyAnime.suitable(url) is expected


async def test_yummyanime_search_and_ongoing_localization_and_poster_normalization() -> None:
    seen: list[httpx2.Request] = []
    lain_item = _make_anime_item()
    ongoing_item = _make_anime_item(
        anime_id=501,
        anime_url="solo-leveling-2",
        title="Поднятие уровня в одиночку 2",
        poster_medium="https://static.yani.tv/posters/medium/501.jpg",
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/anime" and "q" in request.url.params:
            return httpx2.Response(200, json={"response": [lain_item]})
        if request.url.path == "/anime" and request.url.params.get("status") == "ongoing":
            return httpx2.Response(200, json={"response": [ongoing_item]})
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = YummyAnime(client=client)
        search_results = await provider.search("Лэйн")
        ongoing_results = await provider.ongoing()

    assert len(seen) == 2

    search_req, ongoing_req = seen
    assert search_req.headers["Lang"] == "ru"
    assert search_req.headers["Accept"] == "application/json"
    assert dict(search_req.url.params) == {"q": "Лэйн", "offset": "0", "limit": "20"}

    assert ongoing_req.headers["Lang"] == "ru"
    assert ongoing_req.headers["Accept"] == "application/json"
    assert dict(ongoing_req.url.params) == {
        "status": "ongoing",
        "ep_from": "1",
        "offset": "0",
        "limit": "20",
    }

    assert len(search_results) == 1
    assert search_results[0] == SearchItem(
        id="339",
        title="Эксперименты Лэйн",
        thumbnail="https://static.yani.tv/posters/medium/339.jpg",
        url="https://site.yummyani.me/catalog/item/eksperimenty-leyn",
        extra={"json": _make_expected_anime_item(lain_item)},
    )

    assert len(ongoing_results) == 1
    assert ongoing_results[0] == OngoingItem(
        id="501",
        title="Поднятие уровня в одиночку 2",
        thumbnail="https://static.yani.tv/posters/medium/501.jpg",
        url="https://site.yummyani.me/catalog/item/solo-leveling-2",
        extra={"json": _make_expected_anime_item(ongoing_item)},
    )


async def test_yummyanime_get_anime_zero_network_from_catalog_item_and_direct_url() -> None:
    seen: list[httpx2.Request] = []
    lain_item = _make_anime_item()
    expected_lain = _make_expected_anime_item(lain_item)

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/anime/eksperimenty-leyn":
            return httpx2.Response(200, json={"response": lain_item})
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = YummyAnime(client=client)

        # 1. From SearchItem: zero extra network calls
        card = SearchItem(
            id="339",
            title="Эксперименты Лэйн",
            thumbnail="https://static.yani.tv/posters/medium/339.jpg",
            url="https://site.yummyani.me/catalog/item/eksperimenty-leyn",
            extra={"json": expected_lain},
        )
        anime_from_card = await provider.get_anime(card)
        assert len(seen) == 0
        assert anime_from_card == Anime(
            id="339",
            title="Эксперименты Лэйн",
            url="https://site.yummyani.me/catalog/item/eksperimenty-leyn",
            thumbnail="https://static.yani.tv/posters/medium/339.jpg",
            description="Культовый киберпанк-сериал о Сети.",
            extra={"json": expected_lain},
        )

        # 2. From direct web URL: resolves via GET /anime/{id_or_alias}
        anime_from_url = await provider.get_anime("https://ru.yummyani.me/catalog/item/eksperimenty-leyn")
        assert len(seen) == 1
        assert seen[0].url.path == "/anime/eksperimenty-leyn"
        assert seen[0].headers["Lang"] == "ru"
        assert anime_from_url == Anime(
            id="339",
            title="Эксперименты Лэйн",
            url="https://site.yummyani.me/catalog/item/eksperimenty-leyn",
            thumbnail="https://static.yani.tv/posters/medium/339.jpg",
            description="Культовый киберпанк-сериал о Сети.",
            extra={"json": expected_lain},
        )


async def test_yummyanime_get_episodes_filters_unsupported_players_and_get_sources() -> None:
    videos_payload = {
        "response": [
            _make_video_item(
                video_id=101,
                number="1",
                iframe_url="//kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p",
                player="Плеер Kodik",
                dubbing="Озвучка Anilibria",
            ),
            _make_video_item(
                video_id=102,
                number="1",
                iframe_url=(
                    "//ru.yummyani.me/iframeCVH.html"
                    "?dubbing_code=Sanae&anime_id=339&episode=1&dubbing=%D0%9E%D0%B7%D0%B2%D1%83%D1%87%D0%BA%D0%B0+Sanae"
                ),
                player="Плеер CdnVideoHub",
                dubbing="Озвучка Sanae",
            ),
            _make_video_item(
                video_id=103,
                number="1",
                iframe_url="//yani.allarknow.online/?token_movie=abc123&translation=alloha",
                player="Плеер Alloha",
                dubbing="Озвучка Alloha",
            ),
            _make_video_item(
                video_id=104,
                number="1",
                iframe_url="//unsupported.example.test/player/104",
                player="Неизвестный плеер",
                dubbing="Озвучка Unknown",
            ),
            _make_video_item(
                video_id=201,
                number="2",
                iframe_url="//video.sibnet.ru/shell.php?videoid=123456",
                player="Плеер Sibnet",
                dubbing="Озвучка SHIZA Project",
            ),
            _make_video_item(
                video_id=301,
                number="3",
                iframe_url="https://alloha.tv/iframe/999",
                player="Плеер Alloha",
                dubbing="Озвучка Alloha",
            ),
        ]
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/anime/339/videos":
            assert request.headers["Lang"] == "ru"
            return httpx2.Response(200, json=videos_payload)
        return httpx2.Response(404)

    lain_item = _make_anime_item()
    anime = Anime(
        id="339",
        title="Эксперименты Лэйн",
        url="https://site.yummyani.me/catalog/item/eksperimenty-leyn",
        thumbnail="https://static.yani.tv/posters/medium/339.jpg",
        description="Культовый киберпанк-сериал о Сети.",
        extra={"json": lain_item},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = YummyAnime(client=client)
        episodes = await provider.get_episodes(anime)

        # Episode 3 had only an invalid/unsupported URL and must be excluded completely
        assert len(episodes) == 2
        assert [(ep.ordinal, ep.title, ep.id) for ep in episodes] == [
            (1, "Episode 1", "1"),
            (2, "Episode 2", "2"),
        ]

        ep1_sources = await provider.get_sources(episodes[0])
        assert len(ep1_sources) == 3
        assert ep1_sources[0].title == "Озвучка Anilibria"
        assert ep1_sources[0].id == "101"
        assert ep1_sources[0].url == "https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p"
        assert ep1_sources[1].title == "Озвучка Sanae"
        assert ep1_sources[1].id == "102"
        assert ep1_sources[1].url == (
            "https://ru.yummyani.me/iframeCVH.html"
            "?dubbing_code=Sanae&anime_id=339&episode=1&dubbing=%D0%9E%D0%B7%D0%B2%D1%83%D1%87%D0%BA%D0%B0+Sanae"
        )
        assert ep1_sources[2].title == "Озвучка Alloha"
        assert ep1_sources[2].id == "103"
        assert ep1_sources[2].url == "https://yani.allarknow.online/?token_movie=abc123&translation=alloha"

        ep2_sources = await provider.get_sources(episodes[1])
        assert len(ep2_sources) == 1
        assert ep2_sources[0].title == "Озвучка SHIZA Project"
        assert ep2_sources[0].id == "201"
        assert ep2_sources[0].url == "https://video.sibnet.ru/shell.php?videoid=123456"


async def test_yummyanime_error_handling() -> None:
    api_err_200 = {
        "error": "Anime not found",
        "error_title": "Not Found",
        "error_code": 404,
        "error_name": "not_found",
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/anime/missing":
            return httpx2.Response(200, json=api_err_200)
        return httpx2.Response(503, text="Service Unavailable")

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = YummyAnime(client=client)

        with pytest.raises(APIProviderError):
            await provider.search("lain")

        with pytest.raises(APIProviderError):
            await provider.ongoing()

        with pytest.raises(APIProviderError, match="not supported"):
            await provider.get_anime("https://example.com/catalog/item/lain")

        # HTTP 200 error envelope from YummyAnimeApi
        with pytest.raises(APIProviderError, match="Anime not found"):
            await provider.get_anime("https://site.yummyani.me/catalog/item/missing")

        # Non-numeric anime.id without extra['json']
        with pytest.raises(APIProviderError, match="Numeric anime_id is required"):
            await provider.get_episodes(Anime(id="non-numeric-slug", title="Broken", extra={}))

        with pytest.raises(APIProviderError):
            await provider.get_episodes(Anime(id="339", title="Lain", extra={}))

        with pytest.raises(APIExtractorError, match="No suitable video extractor"):
            await provider.get_videos("https://alloha.tv/iframe/999")
