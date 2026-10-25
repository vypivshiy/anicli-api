"""Offline unit tests for the AnimeLib provider in anicli_api."""

from __future__ import annotations

from base64 import b64encode
from typing import Any

import httpx2
import pytest

from anicli_api.exceptions import APIExtractorError, APIProviderError
from anicli_api.extractors import Kodik
from anicli_api.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api.providers import AnimeLib


def _encode_kodik_rot18_b64(url: str) -> str:
    """Encodes a URL using Kodik's reverse cipher (base64 followed by ROT-18 on letters)."""
    b64 = b64encode(url.encode()).decode().rstrip("=")
    out: list[str] = []
    for ch in b64:
        if ch.isupper():
            out.append(chr((ord(ch) - 65 - 18) % 26 + 65))
        elif ch.islower():
            out.append(chr((ord(ch) - 97 - 18) % 26 + 97))
        else:
            out.append(ch)
    return "".join(out)


KODIK_PLAYER_HTML = """
<!DOCTYPE html>
<html>
<head>
    <script type="text/javascript" src="/assets/js/app.player_single.min.js"></script>
</head>
<body>
    <script>
    var urlParams = '{"d":"kodik.info","d_sign":"ds1","pd":"kodik.info","pd_sign":"pds1","ref":"animelib.org","ref_sign":"rs1","advert_debug":false,"min_age":16,"first_url":false}';
    var domain = "kodik.info";
    var d_sign = "ds1";
    var pd = "kodik.info";
    var pd_sign = "pds1";
    var ref = "animelib.org";
    var ref_sign = "rs1";
    vInfo.type = "seria";
    vInfo.hash = "af405efc5e061f5ac344d4811de3bc16";
    vInfo.id = "1051016";
    </script>
</body>
</html>
"""


def _make_cover(slug: str = "lain") -> dict[str, Any]:
    return {
        "filename": f"{slug}.jpg",
        "thumbnail": f"https://cover.imglib.info/uploads/cover/{slug}/thumb.jpg",
        "default": f"https://cover.imglib.info/uploads/cover/{slug}/default.jpg",
        "md": f"https://cover.imglib.info/uploads/cover/{slug}/md.jpg",
    }


def _make_anime_list_item(
    *,
    anime_id: int = 316,
    slug: str = "serial-experiments-lain-anime",
    slug_url: str = "316--serial-experiments-lain-anime",
    rus_name: str = "Эксперименты Лэйн",
    name: str = "Serial Experiments Lain",
    eng_name: str = "Serial Experiments Lain",
) -> dict[str, Any]:
    return {
        "id": anime_id,
        "name": name,
        "rus_name": rus_name,
        "eng_name": eng_name,
        "model": "anime",
        "slug": slug,
        "slug_url": slug_url,
        "cover": _make_cover(slug),
        "ageRestriction": {"id": 4, "label": "16+"},
        "site": 5,
        "type": {"id": 16, "label": "ТВ"},
        "releaseDate": "1998-07-06",
        "rating": {
            "average": "8.95",
            "averageFormated": "8.95",
            "votes": 4200,
            "votesFormated": "4.2K",
            "user": 0,
        },
        "content_marking": [],
        "status": {"id": 1, "label": "Онгоинг"},
        "releaseDateString": "1998 г.",
        "release_date_string": "1998 г.",
        "shiki_rate": 8.1,
    }


def _make_anime_list_response(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "data": items,
        "links": {
            "first": "https://api.cdnlibs.org/anime?page=1",
            "last": None,
            "prev": None,
            "next": "https://api.cdnlibs.org/anime?page=2",
        },
        "meta": {
            "current_page": 1,
            "from": 1,
            "path": "https://api.cdnlibs.org/anime",
            "per_page": 20,
            "to": len(items),
            "seed": "seed-123",
        },
    }


def _make_anime_detail_response(
    *,
    slug_url: str = "316--serial-experiments-lain-anime",
    rus_name: str = "Эксперименты Лэйн",
    summary: str = "Культовый киберпанк-триллер о Сети.",
) -> dict[str, Any]:
    base = _make_anime_list_item(slug_url=slug_url, rus_name=rus_name)
    detail: dict[str, Any] = {
        **base,
        "otherNames": ["Лэйн"],
        "background": {"filename": "bg.jpg", "url": "https://cover.imglib.info/bg.jpg"},
        "summary": {
            "type": "doc",
            "content": [
                {
                    "type": "paragraph",
                    "content": [{"type": "text", "text": summary}],
                }
            ],
        },
        "close_view": 0,
        "views": {"total": 120000, "short": "120K", "formatted": "120 000"},
        "is_licensed": False,
        "moderated": {"id": 1, "label": "Проверено"},
        "teams": [],
        "genres": [],
        "tags": [],
        "publisher": [],
        "franchise": [],
        "authors": [],
        "user": {
            "id": 1,
            "username": "admin",
            "avatar": {"filename": "av.jpg", "url": "https://cover.imglib.info/av.jpg"},
            "last_online_at": None,
            "premium": {"enabled": False},
        },
        "metadata": {
            "close_comments": 0,
            "comments_disabled": {"media": False, "content": False},
            "count": {
                "branches": 1,
                "characters": {"Main": 1, "Supporting": 5},
                "reviews": {"neutral": 1, "positive": 10, "negative": 0, "all": 11},
                "relations": 0,
                "people": 4,
                "covers": 2,
            },
        },
        "time": {"value": 24, "formatted": "24 мин."},
        "items_count": {"uploaded": 13, "total": 13},
        "episodes_schedule": [],
        "shikimori_href": "https://shikimori.one/animes/339-serial-experiments-lain",
    }
    return {
        "data": detail,
        "meta": {"country": "RU"},
    }


def _make_episode_item(
    *,
    ep_id: int = 101,
    number: str = "1",
    name: str = "Странный шум",
    item_number: int = 1,
) -> dict[str, Any]:
    return {
        "id": ep_id,
        "model": "episodes",
        "name": name,
        "number": number,
        "number_secondary": "",
        "season": "1",
        "status": {"id": "published", "label": "Опубликован", "abbr": None},
        "anime_id": 316,
        "created_at": "2025-01-01T00:00:00Z",
        "item_number": item_number,
        "type": "episode",
    }


def _make_player(
    *,
    player_id: int,
    player_name: str,
    team_name: str,
    src: str = "",
    qualities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": player_id,
        "episode_id": 101,
        "player": player_name,
        "translation_type": {"id": 1, "label": "Озвучка"},
        "team": {
            "id": 10 + player_id,
            "slug": team_name.lower().replace(" ", "-"),
            "slug_url": f"{10 + player_id}--{team_name.lower().replace(' ', '-')}",
            "model": "teams",
            "name": team_name,
            "cover": _make_cover("team"),
            "donate_enabled": None,
            "stats": [],
        },
        "created_at": "2025-01-01T00:00:00Z",
        "views": 500,
        "src": src,
        "video": {
            "id": 900 + player_id,
            "quality": qualities if qualities is not None else [],
        },
    }


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://animelib.org/ru/anime/316--serial-experiments-lain-anime", True),
        ("https://animelib.org/anime/316--serial-experiments-lain-anime", True),
        ("https://v4.animelib.org/ru/anime/316--serial-experiments-lain-anime", True),
        ("https://v3.animelib.org/ru/anime/316--serial-experiments-lain-anime", True),
        ("https://www.animelib.org/ru/anime/12345--solo-leveling?section=info", True),
        ("http://animelib.org/ru/anime/99--test-slug", True),
        ("https://api.cdnlibs.org/anime/316--serial-experiments-lain-anime", False),
        ("https://animego.me/anime/serial-experiments-lain-1114", False),
        ("", False),
        (None, False),
    ],
)
def test_animelib_suitable(url: str | None, expected: bool) -> None:
    assert AnimeLib.suitable(url) is expected


async def test_search_and_ongoing_populate_slug_id_and_canonical_url() -> None:
    seen: list[httpx2.Request] = []
    item_ru = _make_anime_list_item()
    item_fallback_name = _make_anime_list_item(
        anime_id=400,
        slug="lain-ova",
        slug_url="400--lain-ova",
        rus_name="",
        name="Lain OVA",
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=_make_anime_list_response([item_ru, item_fallback_name]))

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeLib(client=client)
        search_items = await provider.search("lain")
        ongoing_items = await provider.ongoing()

    assert len(seen) == 2
    search_req, ongoing_req = seen
    assert search_req.url.host == "api.cdnlibs.org"
    assert search_req.url.path == "/api/anime"
    assert search_req.headers["Referer"] == "https://v4.animelib.org/"
    assert search_req.headers["Site-Id"] == "5"
    assert search_req.url.params.get_list("fields[]") == ["rate", "rate_avg", "releaseDate"]
    assert search_req.url.params.get_list("site_id[]") == ["5"]
    assert search_req.url.params["q"] == "lain"

    assert ongoing_req.url.path == "/api/anime"
    assert ongoing_req.headers["Referer"] == "https://v4.animelib.org/"
    assert ongoing_req.headers["Site-Id"] == "5"
    assert ongoing_req.url.params.get_list("fields[]") == ["rate", "rate_avg", "userBookmark"]
    assert ongoing_req.url.params.get_list("site_id[]") == ["5"]
    assert ongoing_req.url.params.get_list("status[]") == ["1"]
    assert ongoing_req.url.params["sort_by"] == "last_episode_at"

    assert len(search_items) == 2
    assert isinstance(search_items[0], SearchItem)
    assert search_items[0].id == "316--serial-experiments-lain-anime"
    assert search_items[0].title == "Эксперименты Лэйн"
    assert search_items[0].url == "https://v4.animelib.org/ru/anime/316--serial-experiments-lain-anime"
    assert (
        search_items[0].thumbnail == "https://cover.imglib.info/uploads/cover/serial-experiments-lain-anime/default.jpg"
    )
    assert search_items[0].extra["json"]["id"] == 316
    assert search_items[1].title == "Lain OVA"

    assert len(ongoing_items) == 2
    assert isinstance(ongoing_items[0], OngoingItem)
    assert ongoing_items[0].id == "316--serial-experiments-lain-anime"
    assert ongoing_items[0].url == "https://v4.animelib.org/ru/anime/316--serial-experiments-lain-anime"


async def test_search_and_ongoing_raise_api_provider_error_on_failure() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"error": "Not found"})

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeLib(client=client)
        with pytest.raises(APIProviderError, match="HTTP 404"):
            await provider.search("lain")
        with pytest.raises(APIProviderError, match="HTTP 404"):
            await provider.ongoing()


async def test_get_anime_from_catalog_dto_and_direct_url() -> None:
    seen: list[httpx2.Request] = []
    detail_payload = _make_anime_detail_response()

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/api/anime/316--serial-experiments-lain-anime":
            return httpx2.Response(200, json=detail_payload)
        return httpx2.Response(404, json={"error": "Not found"})

    catalog_item: SearchItem[Any] = SearchItem(
        id="316--serial-experiments-lain-anime",
        title="Эксперименты Лэйн",
        url="https://v4.animelib.org/ru/anime/316--serial-experiments-lain-anime",
        thumbnail="https://cover.imglib.info/uploads/cover/serial-experiments-lain-anime/default.jpg",
        extra={"json": _make_anime_list_item()},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeLib(client=client)

        anime_from_dto = await provider.get_anime(catalog_item)
        anime_from_url = await provider.get_anime("https://v4.animelib.org/ru/anime/316--serial-experiments-lain-anime")

        with pytest.raises(APIProviderError, match="not supported by provider AnimeLib"):
            await provider.get_anime("https://animego.me/anime/lain-1114")

    assert len(seen) == 2
    assert seen[0].url.path == "/api/anime/316--serial-experiments-lain-anime"
    assert seen[1].url.path == "/api/anime/316--serial-experiments-lain-anime"
    assert "summary" in seen[0].url.params.get_list("fields[]")

    for anime in (anime_from_dto, anime_from_url):
        assert isinstance(anime, Anime)
        assert anime.id == "316--serial-experiments-lain-anime"
        assert anime.title == "Эксперименты Лэйн"
        assert anime.url == "https://v4.animelib.org/ru/anime/316--serial-experiments-lain-anime"
        assert anime.description == "Культовый киберпанк-триллер о Сети."
        assert anime.extra["json"]["id"] == 316


async def test_get_episodes_parses_episode_list_and_fallback_titles() -> None:
    seen: list[httpx2.Request] = []
    ep1 = _make_episode_item(ep_id=101, number="1", name="Странный шум", item_number=1)
    ep2 = _make_episode_item(ep_id=102, number="2.0", name="", item_number=2)

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/api/episodes":
            return httpx2.Response(200, json={"data": [ep1, ep2]})
        return httpx2.Response(404, json={"error": "Not found"})

    anime: Anime[Any] = Anime(
        id="316--serial-experiments-lain-anime",
        title="Эксперименты Лэйн",
        url="https://v4.animelib.org/ru/anime/316--serial-experiments-lain-anime",
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = AnimeLib(client=client)
        episodes = await provider.get_episodes(anime)

    assert len(seen) == 1
    assert seen[0].url.path == "/api/episodes"
    assert seen[0].url.params["anime_id"] == "316--serial-experiments-lain-anime"

    assert len(episodes) == 2
    assert episodes[0] == Episode(
        id="101",
        ordinal=1,
        title="Странный шум",
        extra={"json": ep1},
    )
    assert episodes[1] == Episode(
        id="102",
        ordinal=2,
        title="Episode 2.0",
        extra={"json": ep2},
    )


async def test_get_sources_and_get_videos_for_animelib_and_kodik(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Kodik, "API_PATH", "/ftor")
    seen: list[httpx2.Request] = []

    kodik_player = _make_player(
        player_id=1,
        player_name="Kodik",
        team_name="AniLibria",
        src="//kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p",
    )
    del kodik_player["video"]
    animelib_player = _make_player(
        player_id=2,
        player_name="Animelib",
        team_name="AnimeLib Dub",
        src="",
        qualities=[
            {"href": "/101/720.mp4", "quality": 720, "bitrate": 2500},
            {"href": "101/1080.mp4", "quality": 1080, "bitrate": 5000},
        ],
    )
    ep_item = _make_episode_item(ep_id=101)
    del ep_item["item_number"]
    ep_detail = {
        "data": {
            **ep_item,
            "players": [kodik_player, animelib_player],
        }
    }

    enc_720 = _encode_kodik_rot18_b64("https://cloud.kodik-storage.com/useruploads/ep1/480.mp4:hls:manifest.m3u8")

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.host == "api.cdnlibs.org" and request.url.path == "/api/episodes/101":
            return httpx2.Response(200, json=ep_detail)
        if request.url.host == "kodik.info" and request.url.path == "/ftor":
            return httpx2.Response(
                200,
                json={"links": {"720": [{"src": enc_720}]}},
            )
        if request.url.host == "kodik.info":
            return httpx2.Response(200, text=KODIK_PLAYER_HTML)
        return httpx2.Response(404)

    episode: Episode[Any] = Episode(
        id="101",
        ordinal=1,
        title="Странный шум",
        extra={"json": _make_episode_item(ep_id=101)},
    )

    async with httpx2.AsyncClient(
        headers={
            "User-Agent": "AnimeLibTestUA/2.0",
            "Authorization": "Bearer test-token-xyz",
        },
        transport=httpx2.MockTransport(handler),
    ) as client:
        provider = AnimeLib(client=client)
        sources = await provider.get_sources(episode)

        assert len(sources) == 2
        src_kodik, src_animelib = sources

        assert src_kodik.title == "AniLibria"
        assert src_kodik.id == "kodik"
        assert src_kodik.url == "https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p"

        assert src_animelib.title == "AnimeLib Dub"
        assert src_animelib.id == "animelib"
        assert src_animelib.url is None

        # 1. Internal "animelib" MP4 streams resolved directly without extra HTTP requests
        seen.clear()
        internal_videos = await provider.get_videos(src_animelib)
        assert seen == []
        assert internal_videos == [
            Video(
                format="mp4",
                quality=720,
                url="https://video1.cdnlibs.org/.%D0%B0s/101/720.mp4",
                headers={
                    "Referer": "https://v4.animelib.org",
                    "User-Agent": "AnimeLibTestUA/2.0",
                },
            ),
            Video(
                format="mp4",
                quality=1080,
                url="https://video1.cdnlibs.org/.%D0%B0s/101/1080.mp4",
                headers={
                    "Referer": "https://v4.animelib.org",
                    "User-Agent": "AnimeLibTestUA/2.0",
                },
            ),
        ]

        # 2. External "kodik" source delegated to super().get_videos() -> Kodik extractor
        kodik_videos = await provider.get_videos(src_kodik)
        assert len(seen) == 2
        assert kodik_videos == [
            Video(
                format="m3u8",
                quality=720,
                url="https://cloud.kodik-storage.com/useruploads/ep1/720.mp4:hls:manifest.m3u8",
            )
        ]


async def test_get_sources_and_get_videos_error_cases() -> None:
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(404, json={"error": "Not found"}))
    ) as client:
        provider = AnimeLib(client=client)

        bad_ep: Episode[Any] = Episode(id="not-an-int", ordinal=1, title="Ep 1", extra={})
        with pytest.raises(APIProviderError, match="Invalid numeric episode ID"):
            await provider.get_sources(bad_ep)

        missing_id_ep: Episode[Any] = Episode(id=None, ordinal=1, title="Ep 1", extra={})
        with pytest.raises(APIProviderError, match="Episode ID is required"):
            await provider.get_sources(missing_id_ep)

        empty_internal_source: Source[Any] = Source(
            title="AnimeLib Dub",
            url=None,
            id="animelib",
            extra={"json": _make_player(player_id=2, player_name="Animelib", team_name="Dub", qualities=[])},
        )
        with pytest.raises(APIExtractorError, match="No internal video streams found"):
            await provider.get_videos(empty_internal_source)
