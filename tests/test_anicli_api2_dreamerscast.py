"""Offline unit tests for DreamersCast provider and embedded PlayerJS cipher."""

from __future__ import annotations

import importlib
import json
from typing import Any
from urllib.parse import parse_qs

import httpx2
import pytest

from anicli_api2 import providers
from anicli_api2.exceptions import APIExtractorError, APIProviderError
from anicli_api2.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api2.providers.dreamerscast import (
     _ABC,
    _SALT_ABC_STRING,
    DreamersCast,
    Salt,
    b64e_url_params,
    decode,
    extract_playlist,
    pepper,
    sugar,
)


def _salt_encode(raw: str) -> str:
    """Helper to encode ASCII string with PlayerJS Salt custom Base64 alphabet."""
    data = raw.encode("utf-8")
    out: list[str] = []
    i = 0
    while i < len(data):
        b0 = data[i]
        b1 = data[i + 1] if i + 1 < len(data) else None
        b2 = data[i + 2] if i + 2 < len(data) else None
        i += 3

        s = b0 >> 2
        o = ((b0 & 3) << 4) | ((b1 >> 4) if b1 is not None else 0)
        u = (((b1 & 15) << 2) | ((b2 >> 6) if b2 is not None else 0)) if b1 is not None else 64
        a = (b2 & 63) if b2 is not None else 64

        out.append(_SALT_ABC_STRING[s])
        out.append(_SALT_ABC_STRING[o])
        out.append(_SALT_ABC_STRING[u])
        out.append(_SALT_ABC_STRING[a])
    return "".join(out)


def _make_packed_playerjs(keys_dict: dict[str, str]) -> str:
    """Builds a packed playerjs script containing #1-encrypted keys_dict."""
    raw_json = json.dumps(keys_dict)
    while len(raw_json.encode("utf-8")) % 3 != 2:
        raw_json += " "
    salted = _salt_encode(raw_json)
    peppered = pepper(salted, 1)
    # Packed template where token '0' unpacks to 'u'
    return (
        "eval(function(p,a,c,k,e,d){while(c--){if(k[c]){p=p.replace(new RegExp('\\\\b'+c+'\\\\b','g'),k[c])}}"
        f"return p}}('var cfg={{0:\\ \"#1{peppered}\\\\\"}};',10,1,'u|'.split('|'),0,{{}}))"
    )


def _make_encoded_playlist(playlist_obj: dict[str, Any], keys_dict: dict[str, str]) -> str:
    """Builds player_js_encoded string with injected bk0..bk4 markers."""
    b64_payload = b64e_url_params(json.dumps(playlist_obj))
    injected = b64_payload
    for k in ("bk0", "bk1", "bk2", "bk3", "bk4"):
        if k in keys_dict and keys_dict[k]:
            injected += "//" + b64e_url_params(keys_dict[k])
    return "#2" + injected


SAMPLE_RELEASE_1: dict[str, Any] = {
    "id": 554,
    "russian": "Re:Zero. Жизнь с нуля в альтернативном мире 4",
    "original": "Re:Zero kara Hajimeru Isekai Seikatsu 4th Season",
    "image": "//cache.dreamerscast.com/releases/554/poster.webp",
    "wall": None,
    "description": "Описание из API",
    "status": "Онгоинг",
    "type": "TV",
    "dateissue": 2026,
    "season": "Весна",
    "genres": "Психологическое, Драма, Фэнтези, Исекай",
    "studio": "White Fox",
    "duration": 24,
    "series": 12,
    "currentSeries": 2,
    "dubbers": "Алина Рин, Airis",
    "timers": "Тяныч",
    "user": None,
    "url": "/home/release/554-re-zero-kara-hajimeru-isekai-seikatsu-4",
    "views": 1000,
    "rating": "4,6",
    "date": None,
    "update": None,
}

SAMPLE_RELEASE_NO_RUSSIAN: dict[str, Any] = {
    **SAMPLE_RELEASE_1,
    "id": 555,
    "russian": None,
    "original": "Eighty Six Part 2",
    "image": "https://cache.dreamerscast.com/releases/555/poster.webp",
    "url": "https://dreamerscast.com/home/release/555-eighty-six-2",
}

SAMPLE_KEYS = {"bk0": "secret_bk0", "bk1": "secret_bk1"}
SAMPLE_PACKED_JS = _make_packed_playerjs(SAMPLE_KEYS)

SAMPLE_PLAYLIST_MULTI: dict[str, Any] = {
    "id": "554",
    "poster": "//cache.dreamerscast.com/releases/554/poster.webp",
    "url": "/home/release/554-re-zero-kara-hajimeru-isekai-seikatsu-4",
    "cuid": "cuid-554",
    "dashsettings": {
        "streaming": {
            "buffer": {
                "fastSwitchEnabled": "true",
                "flushBufferAtTrackSwitch": "true",
            }
        }
    },
    "file": [
        {
            "id": "ep1",
            "title": "Серия 1",
            "label": "1",
            "file": (
                "https://play.dreamerscast.com/dash/554/1/manifest.mpd "
                "or https://play.dreamerscast.com/hls/554/1/master.m3u8"
            ),
            "thumbnails": "",
            "embed": "",
            "vars": {"vlc": "0"},
        },
        {
            "id": "",
            "title": "",
            "label": "2",
            "file": (
                "https://play.dreamerscast.com/dash/554/2/manifest.mpd "
                "or https://play.dreamerscast.com/hls/554/2/master.m3u8"
            ),
            "thumbnails": "",
            "embed": "",
            "vars": {"vlc": "0"},
        },
    ],
}

SAMPLE_ENCODED_MULTI = _make_encoded_playlist(SAMPLE_PLAYLIST_MULTI, SAMPLE_KEYS)

SAMPLE_ANIME_HTML = f"""
<!DOCTYPE html>
<html>
<head><title>Re:Zero 4</title></head>
<body>
  <div class="details_poster">
    <img src="//cache.dreamerscast.com/releases/554/poster.webp" />
  </div>
  <h3>Re:Zero. Жизнь с нуля в альтернативном мире 4</h3>
  <div class="postDesc">Субару вновь сталкивается с испытаниями.</div>
  <script src="/js/playerjs-v19.js"></script>
  <script>
    $(function() {{ new Playerjs("{SAMPLE_ENCODED_MULTI}"); }});
  </script>
</body>
</html>
"""


def test_dreamerscast_exported_in_providers_and_dreamcast_extractor_deleted() -> None:
    assert "DreamersCast" in providers.__all__
    assert getattr(providers, "DreamersCast") is DreamersCast
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("anicli_api2.extractors.dreamcast")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://dreamerscast.com/home/release/554-re-zero-kara-hajimeru-isekai-seikatsu-4", True),
        ("http://www.dreamerscast.com/home/release/2-vosem-desiat-shest-86", True),
        ("https://dreamerscast.com/", False),
        ("https://animego.me/anime/re-zero", False),
        ("", False),
        (None, False),
    ],
)
def test_suitable(url: str | None, expected: bool) -> None:
    assert DreamersCast.suitable(url) is expected


def test_playerjs_cipher_primitives_and_single_episode_playlist() -> None:
    assert sugar("xx???x=xx?x??=") == 14
    original = "HelloWorld123"
    shifted = pepper(original, 1)
    assert shifted != original
    assert pepper(shifted, -1) == original

    salted = _salt_encode('{"hello": "world"}')
    assert decode("#0" + salted) == '{"hello": "world"}'
    assert decode("#1" + pepper(salted, 1)) == '{"hello": "world"}'
    assert decode("plain") == "plain"
    assert len(_ABC) == 52
    assert isinstance(Salt(), Salt)

    single_playlist_obj = {
        **SAMPLE_PLAYLIST_MULTI,
        "file": (
            "https://play.dreamerscast.com/dash/333/1/manifest.mpd "
            "or https://play.dreamerscast.com/hls/333/1/master.m3u8"
        ),
    }
    encoded_single = _make_encoded_playlist(single_playlist_obj, SAMPLE_KEYS)
    unpacked = extract_playlist(SAMPLE_PACKED_JS, encoded_single)
    assert isinstance(unpacked["file"], list)
    assert len(unpacked["file"]) == 1
    assert unpacked["file"][0]["file"].endswith("/master.m3u8")


async def test_search_and_ongoing_normalize_urls_and_thumbnails() -> None:
    seen_requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_requests.append(request)
        assert request.method == "POST"
        assert str(request.url) == "https://dreamerscast.com/"
        return httpx2.Response(
            200,
            json={"releases": [SAMPLE_RELEASE_1, SAMPLE_RELEASE_NO_RUSSIAN], "count": 2},
        )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with DreamersCast(client=client) as provider:
        search_res = await provider.search("Re:Zero")
        ongoing_res = await provider.ongoing()

    assert len(seen_requests) == 2
    search_form = parse_qs(seen_requests[0].content.decode())
    ongoing_form = parse_qs(seen_requests[1].content.decode())
    assert search_form["search"] == ["Re:Zero"]
    assert ongoing_form.get("search", [""]) == [""]

    assert len(search_res) == 2
    assert isinstance(search_res[0], SearchItem)
    assert search_res[0].id == "554"
    assert search_res[0].title == "Re:Zero. Жизнь с нуля в альтернативном мире 4"
    assert search_res[0].url == "https://dreamerscast.com/home/release/554-re-zero-kara-hajimeru-isekai-seikatsu-4"
    assert search_res[0].thumbnail == "https://cache.dreamerscast.com/releases/554/poster.webp"

    assert search_res[1].id == "555"
    assert search_res[1].title == "Eighty Six Part 2"
    assert search_res[1].url == "https://dreamerscast.com/home/release/555-eighty-six-2"
    assert search_res[1].thumbnail == "https://cache.dreamerscast.com/releases/555/poster.webp"

    assert len(ongoing_res) == 2
    assert isinstance(ongoing_res[0], OngoingItem)
    assert ongoing_res[0].url == "https://dreamerscast.com/home/release/554-re-zero-kara-hajimeru-isekai-seikatsu-4"
    assert ongoing_res[0].thumbnail == "https://cache.dreamerscast.com/releases/554/poster.webp"


async def test_search_and_ongoing_raise_on_api_error() -> None:
    client = httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(500, text="Server Error"))
    )
    async with DreamersCast(client=client) as provider:
        with pytest.raises(APIProviderError):
            await provider.search("test")
        with pytest.raises(APIProviderError):
            await provider.ongoing()


async def test_full_pipeline_from_catalog_item_and_direct_url() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/home/release/554-re-zero-kara-hajimeru-isekai-seikatsu-4":
            return httpx2.Response(200, text=SAMPLE_ANIME_HTML)
        if request.url.path == "/js/playerjs-v19.js":
            return httpx2.Response(200, text=SAMPLE_PACKED_JS)
        return httpx2.Response(404)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with DreamersCast(client=client) as provider:
        # 1. get_anime via direct URL
        direct_url = "https://dreamerscast.com/home/release/554-re-zero-kara-hajimeru-isekai-seikatsu-4"
        anime_from_url = await provider.get_anime(direct_url)
        assert isinstance(anime_from_url, Anime)
        assert anime_from_url.id == "554-re-zero-kara-hajimeru-isekai-seikatsu-4"
        assert anime_from_url.title == "Re:Zero. Жизнь с нуля в альтернативном мире 4"
        assert anime_from_url.url == direct_url
        assert anime_from_url.thumbnail == "https://cache.dreamerscast.com/releases/554/poster.webp"
        assert anime_from_url.description == "Субару вновь сталкивается с испытаниями."
        assert anime_from_url.extra["player_js_encoded"] == SAMPLE_ENCODED_MULTI
        assert anime_from_url.extra["player_js_url"] == "https://dreamerscast.com/js/playerjs-v19.js"

        # 2. get_anime via SearchItem
        card = SearchItem(
            id="554",
            title="Re:Zero 4",
            url=direct_url,
            thumbnail="https://cache.dreamerscast.com/releases/554/poster.webp",
        )
        anime = await provider.get_anime(card)
        assert anime.id == "554"

        # 3. get_episodes
        episodes = await provider.get_episodes(anime)
        assert len(episodes) == 2
        assert isinstance(episodes[0], Episode)
        assert episodes[0].ordinal == 1
        assert episodes[0].title == "Серия 1"
        assert episodes[0].id == "ep1"

        assert episodes[1].ordinal == 2
        assert episodes[1].title == "Episode 2"
        assert episodes[1].id == "2"

        # 4. get_sources
        sources = await provider.get_sources(episodes[0])
        assert len(sources) == 1
        source = sources[0]
        assert isinstance(source, Source)
        assert source.title == "DreamersCast"
        assert source.url is None
        assert source.id == "ep1"

        # 5. get_videos (unmocked manifest URLs fall back to 1080p master Video entries)
        videos = await provider.get_videos(source)
        assert len(videos) == 2
        assert all(isinstance(v, Video) for v in videos)
        assert videos[0] == Video(
            format="m3u8",
            quality=1080,
            url="https://play.dreamerscast.com/hls/554/1/master.m3u8",
        )
        assert videos[1] == Video(
            format="mpd",
            quality=1080,
            url="https://play.dreamerscast.com/dash/554/1/manifest.mpd",
        )


async def test_get_videos_expands_hls_and_dash_master_manifests() -> None:
    hls_master = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud-main",NAME="DreamersCast",DEFAULT=YES,URI="audio/rus.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=950000,RESOLUTION=854x480,AUDIO="aud-main"
480p/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2200000,RESOLUTION=1280x720,AUDIO="aud-main"
720p/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=4500000,RESOLUTION=1920x1080,AUDIO="aud-main"
1080p/index.m3u8
"""
    dash_mpd = """<?xml version="1.0" encoding="utf-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <Period id="0">
    <AdaptationSet contentType="video" mimeType="video/mp4">
      <SegmentTemplate media="seg-$RepresentationID$-$Number$.m4s" initialization="init-$RepresentationID$.m4s" />
      <Representation id="v480" width="854" height="480" bandwidth="850000" codecs="avc1.4d401f" />
      <Representation id="v720" width="1280" height="720" bandwidth="2000000" codecs="avc1.4d401f" />
      <Representation id="v1080" width="1920" height="1080" bandwidth="4100000" codecs="avc1.640028" />
    </AdaptationSet>
  </Period>
</MPD>
"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/hls/554/1/master.m3u8":
            return httpx2.Response(200, text=hls_master)
        if request.url.path == "/dash/554/1/manifest.mpd":
            return httpx2.Response(200, text=dash_mpd)
        return httpx2.Response(404)

    source = Source(
        title="DreamersCast",
        url=None,
        id="ep1",
        extra={
            "file": (
                "https://play.dreamerscast.com/dash/554/1/manifest.mpd "
                "or https://play.dreamerscast.com/hls/554/1/master.m3u8"
            )
        },
    )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with DreamersCast(client=client) as provider:
        videos = await provider.get_videos(source)

    assert len(videos) == 4
    hls_videos = videos[:3]
    dash_video = videos[3]

    assert [v.quality for v in hls_videos] == [480, 720, 1080]
    assert [v.url for v in hls_videos] == [
        "https://play.dreamerscast.com/hls/554/1/480p/index.m3u8",
        "https://play.dreamerscast.com/hls/554/1/720p/index.m3u8",
        "https://play.dreamerscast.com/hls/554/1/1080p/index.m3u8",
    ]
    assert all(v.format == "m3u8" for v in hls_videos)
    assert all(
        v.audio_url == "https://play.dreamerscast.com/hls/554/1/audio/rus.m3u8"
        for v in hls_videos
    )

    assert dash_video.format == "mpd"
    assert dash_video.quality == 1080
    assert dash_video.url == "https://play.dreamerscast.com/dash/554/1/manifest.mpd"
    assert dash_video.audio_url is None
    assert [r["height"] for r in dash_video.extra["representations"]] == [480, 720, 1080]


async def test_error_handling_in_get_anime_episodes_and_videos() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/home/release/broken":
            return httpx2.Response(404, text="Not found")
        if request.url.path == "/js/bad-player.js":
            return httpx2.Response(200, text="not a packed script")
        return httpx2.Response(500)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with DreamersCast(client=client) as provider:
        with pytest.raises(APIProviderError, match="not supported"):
            await provider.get_anime("https://other.site.test/anime/1")

        with pytest.raises(APIProviderError, match="Failed to fetch anime"):
            await provider.get_anime("https://dreamerscast.com/home/release/broken")

        bad_anime = Anime(
            id="1",
            title="Broken",
            extra={
                "player_js_url": "https://dreamerscast.com/js/bad-player.js",
                "player_js_encoded": "#2invalid",
            },
        )
        with pytest.raises(APIProviderError, match="Failed to extract playlist"):
            await provider.get_episodes(bad_anime)

        with pytest.raises(APIExtractorError, match="requires a Source object"):
            await provider.get_videos("https://dreamerscast.com/home/release/1")

        empty_source = Source(title="DreamersCast", url=None, extra={"file": ""})
        with pytest.raises(APIExtractorError, match="No video streams found"):
            await provider.get_videos(empty_source)
