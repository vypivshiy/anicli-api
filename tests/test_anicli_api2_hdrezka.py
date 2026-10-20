"""Unit tests for the HdRezka provider in anicli_api2."""

from __future__ import annotations

from urllib.parse import parse_qs

import httpx2
import pytest

from anicli_api2 import providers
from anicli_api2.exceptions import APIExtractorError, APIProviderError
from anicli_api2.http import HEADERS, anubis_headers
from anicli_api2.models import SearchItem, Source
from anicli_api2.providers.hdrezka import HdRezka

SEARCH_HTML = """
<html><body>
<div class="b-content__inline_item" data-id="20157"
     data-url="https://hdrezka-home.tv/animation/drama/20157-eksperimenty-leyn-1998.html">
    <div class="b-content__inline_item-cover">
        <a href="https://hdrezka-home.tv/animation/drama/20157-eksperimenty-leyn-1998.html">
            <img src="https://static.hdrezka.ac/i/20157.jpg" />
            <span class="info">1998, Япония, ТВ Сериал</span>
        </a>
    </div>
    <div class="b-content__inline_item-link">
        <a href="https://hdrezka-home.tv/animation/drama/20157-eksperimenty-leyn-1998.html">
            Эксперименты Лэйн
        </a>
    </div>
</div>
<div class="b-content__inline_item" data-id="17924"
     data-url="https://hdrezka-home.tv/animation/drama/17924-tvoyo-imya-2016.html">
    <div class="b-content__inline_item-cover">
        <a href="https://hdrezka-home.tv/animation/drama/17924-tvoyo-imya-2016.html">
            <img src="https://static.hdrezka.ac/i/17924.jpg" />
        </a>
    </div>
    <div class="b-content__inline_item-link">
        <a href="https://hdrezka-home.tv/animation/drama/17924-tvoyo-imya-2016.html">
            Твоё имя
        </a>
    </div>
</div>
<div class="b-content__inline_item" data-id="99999"
     data-url="https://hdrezka-home.tv/films/drama/99999-non-anime.html">
    <div class="b-content__inline_item-cover">
        <a href="https://hdrezka-home.tv/films/drama/99999-non-anime.html">
            <img src="https://static.hdrezka.ac/i/99999.jpg" />
        </a>
    </div>
    <div class="b-content__inline_item-link">
        <a href="https://hdrezka-home.tv/films/drama/99999-non-anime.html">
            Не аниме
        </a>
    </div>
</div>
</body></html>
"""

SERIES_ANIME_HTML = """
<html><body>
<div class="b-post__title"><h1>Эксперименты Лэйн</h1></div>
<div class="b-post__description_text">Киберпанк-сериал о Сети и реальности.</div>
<img data-caption-title="Эксперименты Лэйн" src="https://static.hdrezka.ac/i/20157-full.jpg" />
<input id="ctrl_favs" value="749e494f-5661-4317-9bd5-d55bd3a28c00" />
<ul id="translators-list">
    <li class="b-translator__item" title="MC Entertainment" data-translator_id="56">MC Entertainment</li>
    <li class="b-translator__item" title="Субтитры" data-translator_id="238">Субтитры</li>
</ul>
<ul id="simple-seasons-tabs">
    <li class="b-simple_season__item" data-tab_id="1">Сезон 1</li>
</ul>
<div class="b-simple_episodes__list">
    <li class="b-simple_episode__item" data-id="20157" data-season_id="1" data-episode_id="1">Серия 1</li>
    <li class="b-simple_episode__item" data-id="20157" data-season_id="1" data-episode_id="2">Серия 2</li>
</div>
<script>
    sof.tv.initCDNSeriesEvents(20157, 56, 1, 1, false, 'hdrezka-home.tv', false, false);
</script>
</body></html>
"""

MOVIE_ANIME_HTML = """
<html><body>
<div class="b-post__title"><h1>Твоё имя</h1></div>
<div class="b-post__description_text">Полнометражный фильм Макото Синкая.</div>
<img data-caption-title="Твоё имя" src="https://static.hdrezka.ac/i/17924-full.jpg" />
<input id="ctrl_favs" value="fd5bbb39-b517-4e35-b0f4-e92bd49ba234" />
<script>
    sof.tv.initCDNMoviesEvents(17924, 59, 0, 0, false, 'hdrezka-home.tv', false, false);
</script>
</body></html>
"""

CDN_STREAM_URL = (
    "[360p]https://stream.voidboost.cc/360.mp4:hls:manifest.m3u8 or https://stream.voidboost.cc/360.mp4,"
    "[720p]https://stream.voidboost.cc/720.mp4:hls:manifest.m3u8 or https://stream.voidboost.cc/720.mp4,"
    "[1080p Ultra]https://stream.voidboost.cc/1080u.mp4:hls:manifest.m3u8 or https://stream.voidboost.cc/1080u.mp4"
)


def test_hdrezka_exported_in_providers_registry() -> None:
    assert "HdRezka" in providers.__all__
    assert providers.HdRezka is HdRezka


def test_hdrezka_suitable_matches_only_animation_urls() -> None:
    assert HdRezka.suitable(
        "https://hdrezka-home.tv/animation/drama/20157-eksperimenty-leyn-1998.html"
    )
    assert HdRezka.suitable(
        "https://www.hdrezka.ag/animation/adventures/88408-devushki-i-tanki-ova-2024.html"
    )
    assert not HdRezka.suitable("https://hdrezka-home.tv/films/drama/99999-non-anime.html")
    assert not HdRezka.suitable("https://animego.me/anime/lain-1114")
    assert not HdRezka.suitable(None)
    assert not HdRezka.suitable("")


async def test_hdrezka_series_pipeline_and_anubis_headers_propagation() -> None:
    seen_requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_requests.append(request)
        if request.url.path == "/search/":
            return httpx2.Response(200, text=SEARCH_HTML)
        if request.url.path == "/" and request.url.params.get("genre") == "82":
            return httpx2.Response(200, text=SEARCH_HTML)
        if request.url.path.endswith("20157-eksperimenty-leyn-1998.html"):
            return httpx2.Response(200, text=SERIES_ANIME_HTML)
        if request.url.path == "/ajax/get_cdn_series/":
            form = parse_qs(request.content.decode())
            assert form["action"] == ["get_stream"]
            assert form["id"] == ["20157"]
            assert form["translator_id"] == ["56"]
            assert form["season"] == ["1"]
            assert form["episode"] == ["2"]
            assert form["favs"] == ["749e494f-5661-4317-9bd5-d55bd3a28c00"]
            return httpx2.Response(
                200,
                json={
                    "success": True,
                    "message": "",
                    "premium_content": 0,
                    "url": CDN_STREAM_URL,
                    "quality": "1080p Ultra",
                    "subtitle": False,
                    "subtitle_lns": False,
                    "subtitle_def": False,
                    "thumbnails": "/thumbnails/20157.vtt",
                },
            )
        return httpx2.Response(404)

    client = httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler),
        headers=dict(HEADERS),
    )
    original_ua = client.headers["User-Agent"]
    expected_anubis_ua = anubis_headers(HEADERS)["User-Agent"]
    assert "Mozilla" in original_ua
    assert "Mozilla" not in expected_anubis_ua

    async with client:
        provider = HdRezka(client=client)
        # Verify __init__ does not mutate client.headers
        assert client.headers["User-Agent"] == original_ua

        # 1. search()
        search_items = await provider.search("Эксперименты Лэйн")
        assert len(search_items) == 2
        assert search_items[0].id == "20157-eksperimenty-leyn-1998.html"
        assert search_items[0].title == "Эксперименты Лэйн 1998, Япония, ТВ Сериал"
        assert (
            search_items[0].url
            == "https://hdrezka-home.tv/animation/drama/20157-eksperimenty-leyn-1998.html"
        )
        assert search_items[0].thumbnail == "https://static.hdrezka.ac/i/20157.jpg"
        # Item without span.info should have stripped title without trailing space
        assert search_items[1].title == "Твоё имя"

        # 2. ongoing()
        ongoing_items = await provider.ongoing()
        assert len(ongoing_items) == 3
        assert ongoing_items[0].title == "Эксперименты Лэйн 1998, Япония, ТВ Сериал"
        assert ongoing_items[1].title == "Твоё имя"

        # 3. get_anime()
        anime = await provider.get_anime(search_items[0])
        assert anime.id == "20157"
        assert anime.title == "Эксперименты Лэйн"
        assert anime.description == "Киберпанк-сериал о Сети и реальности."
        assert anime.thumbnail == "https://static.hdrezka.ac/i/20157-full.jpg"

        # 4. get_episodes() for series
        episodes = await provider.get_episodes(anime)
        assert len(episodes) == 2
        assert episodes[0].ordinal == 1
        assert episodes[0].title == "Серия 1"
        assert episodes[0].id == "1"
        assert episodes[0].extra["is_movie"] is False
        assert episodes[1].ordinal == 2
        assert episodes[1].title == "Серия 2"
        assert episodes[1].id == "2"

        # 5. get_sources() for series
        sources = await provider.get_sources(episodes[1])
        assert len(sources) == 2
        assert sources[0].title == "MC Entertainment"
        assert sources[0].url is None
        assert sources[0].id == "56"
        assert sources[0].extra["is_movie"] is False
        assert sources[0].extra["payload"] == {
            "id": "20157",
            "translator_id": "56",
            "season": "1",
            "episode": "2",
            "favs": "749e494f-5661-4317-9bd5-d55bd3a28c00",
        }
        assert sources[1].title == "Субтитры"
        assert sources[1].id == "238"

        # 6. get_videos() for series
        videos = await provider.get_videos(sources[0])
        assert len(videos) == 6
        assert [(v.quality, v.format) for v in videos] == [
            (360, "m3u8"),
            (360, "mp4"),
            (720, "m3u8"),
            (720, "mp4"),
            (1080, "m3u8"),
            (1080, "mp4"),
        ]
        for video in videos:
            assert video.headers == {"Referer": "https://hdrezka-home.tv/"}
            assert "User-Agent" not in video.headers

        # Client headers must remain unmutated after all calls
        assert client.headers["User-Agent"] == original_ua

    # Every provider HTTP call (search, ongoing, get_anime, get_videos) must carry anubis_headers
    assert len(seen_requests) == 4
    for req in seen_requests:
        assert req.headers["User-Agent"] == expected_anubis_ua
        assert "Mozilla" not in req.headers["User-Agent"]


async def test_hdrezka_movie_pipeline_and_default_translation_fallback() -> None:
    seen_requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_requests.append(request)
        if request.url.path.endswith("17924-tvoyo-imya-2016.html"):
            return httpx2.Response(200, text=MOVIE_ANIME_HTML)
        if request.url.path == "/ajax/get_cdn_series/":
            form = parse_qs(request.content.decode())
            assert form["action"] == ["get_movie"]
            assert form["id"] == ["17924"]
            assert form["translator_id"] == ["59"]
            assert form["favs"] == ["fd5bbb39-b517-4e35-b0f4-e92bd49ba234"]
            assert "season" not in form
            assert "episode" not in form
            return httpx2.Response(
                200,
                json={
                    "success": True,
                    "message": "",
                    "premium_content": 0,
                    "url": "[1080p]https://stream.voidboost.cc/movie1080.mp4:hls:manifest.m3u8 or https://stream.voidboost.cc/movie1080.mp4",
                    "quality": "1080p",
                    "subtitle": False,
                    "subtitle_lns": False,
                    "subtitle_def": False,
                    "thumbnails": "",
                },
            )
        return httpx2.Response(404)

    client = httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler),
        headers=dict(HEADERS),
    )
    async with client:
        provider = HdRezka(client=client)
        movie_url = "https://hdrezka-home.tv/animation/drama/17924-tvoyo-imya-2016.html"

        # Resolve directly from URL string via _normalize_target
        anime = await provider.get_anime(movie_url)
        assert anime.id == "17924"
        assert anime.title == "Твоё имя"
        assert anime.url == movie_url

        # Synthesized movie episode
        episodes = await provider.get_episodes(anime)
        assert len(episodes) == 1
        ep = episodes[0]
        assert ep.ordinal == 1
        assert ep.title == "Твоё имя"
        assert ep.id == "17924"
        assert ep.extra["is_movie"] is True

        # Empty translation_list falls back to single "hdrezka" Source with translation_id
        sources = await provider.get_sources(ep)
        assert len(sources) == 1
        src = sources[0]
        assert src.title == "hdrezka"
        assert src.url is None
        assert src.id == "59"
        assert src.extra["is_movie"] is True
        assert src.extra["payload"] == {
            "id": "17924",
            "translator_id": "59",
            "favs": "fd5bbb39-b517-4e35-b0f4-e92bd49ba234",
        }

        videos = await provider.get_videos(src)
        assert len(videos) == 2
        assert videos[0].quality == 1080
        assert videos[0].format == "m3u8"
        assert videos[0].headers == {"Referer": "https://hdrezka-home.tv/"}
        assert videos[1].quality == 1080
        assert videos[1].format == "mp4"
        assert videos[1].headers == {"Referer": "https://hdrezka-home.tv/"}

    assert len(seen_requests) == 2
    expected_anubis_ua = anubis_headers(HEADERS)["User-Agent"]
    for req in seen_requests:
        assert req.headers["User-Agent"] == expected_anubis_ua


async def test_hdrezka_error_handling() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/ajax/get_cdn_series/":
            return httpx2.Response(
                200,
                json={"success": False, "message": "Контент недоступен в вашем регионе"},
            )
        return httpx2.Response(503)

    client = httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler),
        headers=dict(HEADERS),
    )
    async with client:
        provider = HdRezka(client=client)

        with pytest.raises(APIProviderError):
            await provider.search("lain")

        with pytest.raises(APIProviderError):
            await provider.ongoing()

        with pytest.raises(APIProviderError, match="not supported"):
            await provider.get_anime("https://example.com/anime/1")

        with pytest.raises(APIProviderError, match="Full anime URL"):
            await provider.get_anime(SearchItem(id="1", title="No URL", url=None))

        bad_source: Source[ dict[str, object] ] = Source(
            title="MC Entertainment",
            url=None,
            id="56",
            extra={
                "payload": {
                    "id": "20157",
                    "translator_id": "56",
                    "season": "1",
                    "episode": "1",
                    "favs": "abc",
                },
                "is_movie": False,
            },
        )
        with pytest.raises(APIExtractorError):
            await provider.get_videos(bad_source)  # type: ignore[arg-type]

        with pytest.raises(APIExtractorError):
            await provider.get_videos("https://hdrezka-home.tv/")
