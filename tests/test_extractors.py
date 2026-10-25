"""Unit tests for the anicli_api VideoExtractor suite (Kodik, Aniboom, Sibnet, Aksor, Alloha, CdnVideoHub)."""

from __future__ import annotations

from base64 import b64decode, b64encode
import json
from typing import Any

import httpx2
import pytest

from anicli_api import extractors
from anicli_api.exceptions import APIExtractorError
from anicli_api.extractors import (
    Aksor,
    Alloha,
    Aniboom,
    CdnVideoHub,
    Kodik,
    Sibnet,
    VideoExtractor,
)
from anicli_api.models import AnimeTarget, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api.providers.base import BaseProvider


def _encode_kodik_rot18_b64(url: str) -> str:
    """Encodes a URL using Kodik's reverse cipher (base64 followed by ROT-8 on letters)."""
    b64 = b64encode(url.encode()).decode().rstrip("=")
    out = []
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
    var urlParams = '{"d":"kodik.info","d_sign":"ds1","pd":"kodik.info","pd_sign":"pds1","ref":"animego.me","ref_sign":"rs1","advert_debug":false,"min_age":16,"first_url":false}';
    var domain = "kodik.info";
    var d_sign = "ds1";
    var pd = "kodik.info";
    var pd_sign = "pds1";
    var ref = "animego.me";
    var ref_sign = "rs1";
    vInfo.type = "seria";
    vInfo.hash = "af405efc5e061f5ac344d4811de3bc16";
    vInfo.id = "1051016";
    </script>
</body>
</html>
"""


def _build_aniboom_html(
    *,
    hls_src: str = "https://s1.aniboom.one/stream/master_device.m3u8",
    dash_src: str | None = "https://s1.aniboom.one/stream/manifest.mpd",
    double_encoded: bool = True,
) -> str:
    payload: dict[str, Any] = {
        "id": "6BmMbB7MxWO",
        "error": "",
        "domain": "aniboom.one",
        "cdn": "s1",
        "counter": "0",
        "duration": "1420",
        "poster": "https://aniboom.one/poster.jpg",
        "thumbnails": "https://aniboom.one/thumbs.vtt",
        "quality": True,
        "qualityVideo": 1080,
        "vast": False,
        "country": "RU",
        "city": None,
        "platform": "desktop",
        "rating": "16+",
        "nshowbl": False,
        "limitRate": False,
        "aBlocklimitRate": False,
    }
    hls_obj = {"src": hls_src, "type": "application/x-mpegURL"}
    payload["hls"] = json.dumps(hls_obj) if double_encoded else hls_obj
    if dash_src is not None:
        dash_obj = {"src": dash_src, "type": "application/dash+xml"}
        payload["dash"] = json.dumps(dash_obj) if double_encoded else dash_obj

    attr_val = json.dumps(payload).replace('"', "&quot;")
    return f'<html><body><div id="video" data-parameters="{attr_val}"></div></body></html>'


CVH_VIDEO_SOURCES_JSON: dict[str, Any] = {
    "unitedVideoId": 999,
    "duration": 1440,
    "failoverHost": "cdn.example.test",
    "thumbUrl": "https://cdn.example.test/thumb.jpg",
    "sources": {
        "hlsUrl": "https://cdn.example.test/hls/master.m3u8",
        "dashUrl": "https://cdn.example.test/dash/manifest.mpd",
        "mpegQhdUrl": "",
        "mpeg2kUrl": "",
        "mpeg4kUrl": "",
        "mpegHighUrl": "https://cdn.example.test/mp4/720.mp4",
        "mpegFullHdUrl": "https://cdn.example.test/mp4/1080.mp4",
        "mpegMediumUrl": "https://cdn.example.test/mp4/480.mp4",
        "mpegLowUrl": "",
        "mpegLowestUrl": "",
        "mpegTinyUrl": "",
        "mpegUnknownUrl": "https://cdn.example.test/mp4/unknown.mp4",
    },
}

CVH_PLAYLIST_JSON: dict[str, Any] = {
    "titleName": "Lain",
    "isSerial": True,
    "items": [
        {
            "cvhId": "cvh-1",
            "name": "Ep 1",
            "vkId": "-220118987_456241520",
            "voiceStudio": "Dream Cast",
            "voiceType": "dub",
            "season": 1,
            "episode": 3,
        },
        {
            "cvhId": "cvh-2",
            "vkId": "-220118987_456241999",
            "voiceStudio": "Sanae",
            "voiceType": "dub",
            "season": 2,
            "episode": 1,
        },
        {
            "cvhId": "cvh-3",
            "vkId": "-220118987_456242000",
            "voiceType": "Субтитры",
            "season": 1,
            "episode": 1,
        },
    ],
    "trailers": None,
    "vast": {
        "preroll": ["https://ads.example.test/vast.xml"],
        "prerolls": [{"url": "https://ads.example.test/vast.xml", "priority": 0}],
        "pauseroll": [],
        "pauserolls": [],
    },
}


# ---------- Package Registry ----------


def test_extractors_registry_exports_all_extractors() -> None:
    expected = ("Aksor", "Alloha", "Aniboom", "CdnVideoHub", "Kodik", "Sibnet", "VideoExtractor")
    assert extractors.__all__ == expected
    assert dir(extractors) == sorted(expected)

    for name in expected:
        cls = getattr(extractors, name)
        assert issubclass(cls, VideoExtractor)

    with pytest.raises(AttributeError):
        _ = extractors.NonExistentExtractor  # type: ignore[attr-defined]


# ---------- Kodik ----------


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p", True),
        ("https://kodikplayer.com/serial/64218/890744b309ec026d43742995d0d49cd7/720p?season=1&episode=1", True),
        ("https://aniqit.com/video/72755/dc966c03a7cb719dac577d8004a9b091/720p", True),
        ("https://anivod.ru/film/12345/abcdef12345/1080p", True),
        ("https://kodik.info/season/12345/abcdef12345/480p", True),
        ("https://aniboom.one/embed/6BmMbB7MxWO", False),
        ("https://animego.me/cdn-iframe/56854/AniLiberty/1/1", False),
        (None, False),
        ("", False),
    ],
)
def test_kodik_suitable(url: str | None, expected: bool) -> None:
    assert Kodik.suitable(url) is expected


async def test_kodik_extract_decodes_links_and_forwards_headers_and_cookies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Kodik, "API_PATH", "/ftor")
    seen: list[httpx2.Request] = []

    enc_360 = _encode_kodik_rot18_b64("//cloud.kodik-storage.com/useruploads/ep1/360.mp4:hls:manifest.m3u8")
    enc_480 = "//cloud.kodik-storage.com/useruploads/ep1/480.mp4:hls:manifest.m3u8"
    enc_720 = _encode_kodik_rot18_b64("https://cloud.kodik-storage.com/useruploads/ep1/480.mp4:hls:manifest.m3u8")

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/ftor":
            return httpx2.Response(
                200,
                json={
                    "links": {
                        "360": [{"src": enc_360}],
                        "480": [{"src": enc_480}],
                        "720": [{"src": enc_720}],
                    }
                },
            )
        return httpx2.Response(200, text=KODIK_PLAYER_HTML)

    source = Source(
        title="Anilibria",
        url="https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p",
        headers={"Referer": "https://animego.me/", "X-Custom": "kodik-test"},
        cookies={"k_session": "secret123"},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        videos = await Kodik(client).extract(source)

    assert [v.quality for v in videos] == [360, 480, 720]
    assert all(v.format == "m3u8" for v in videos)
    assert videos[0].url == "https://cloud.kodik-storage.com/useruploads/ep1/360.mp4:hls:manifest.m3u8"
    assert videos[1].url == "https://cloud.kodik-storage.com/useruploads/ep1/480.mp4:hls:manifest.m3u8"
    assert videos[2].url == "https://cloud.kodik-storage.com/useruploads/ep1/720.mp4:hls:manifest.m3u8"

    assert len(seen) == 2
    page_req, api_req = seen
    assert page_req.headers["Referer"] == "https://animego.me/"
    assert page_req.headers["X-Custom"] == "kodik-test"
    assert "k_session=secret123" in page_req.headers["cookie"]

    assert api_req.method == "POST"
    assert api_req.headers["origin"] == "https://kodik.info"
    assert api_req.headers["referer"] == source.url
    assert "k_session=secret123" in api_req.headers["cookie"]


async def test_kodik_extract_dynamic_resolutions_single_720p_and_refreshes_api_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Kodik, "API_PATH", "/expired_endpoint")
    seen_paths: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_paths.append(request.url.path)
        if request.url.path == "/expired_endpoint":
            return httpx2.Response(404, text="Not Found")
        if request.url.path == "/assets/js/app.player_single.min.js":
            # b64encode(b"/kor") == b"L2tvcg=="
            return httpx2.Response(200, text='$.ajax({type:"POST",url:atob("L2tvcg==")});')
        if request.url.path == "/kor":
            return httpx2.Response(
                200,
                json={
                    "links": {
                        "720": [{"src": "https://cdn.example.test/480.mp4:hls:manifest.m3u8"}],
                    }
                },
            )
        return httpx2.Response(200, text=KODIK_PLAYER_HTML)

    url = "https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p"
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        videos = await Kodik(client).extract(url)

    assert seen_paths == [
        "/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p",
        "/expired_endpoint",
        "/assets/js/app.player_single.min.js",
        "/kor",
    ]
    assert len(videos) == 1
    assert videos[0] == Video(
        url="https://cdn.example.test/720.mp4:hls:manifest.m3u8",
        quality=720,
        format="m3u8",
    )


@pytest.mark.parametrize(
    "page_status, page_text, post_status, post_headers, post_text, match_msg",
    [
        (500, "An unhandled lowlevel error occurred", 200, {}, "{}", "unhandled lowlevel error"),
        (200, '<div class="message">Видео не найдено</div>', 200, {}, "{}", "video deleted"),
        (404, "Not found", 200, {}, "{}", "HTTP 404"),
        (200, "<html><body>broken</body></html>", 200, {}, "{}", "Failed to parse"),
        (
            200,
            KODIK_PLAYER_HTML,
            500,
            {"content-type": "text/html"},
            '<div class="message">Кэш: Ошибка манифеста</div>',
            "Кэш: Ошибка манифеста",
        ),
        (200, KODIK_PLAYER_HTML, 200, {"content-type": "application/json"}, '{"links": {}}', "No playable"),
    ],
)
async def test_kodik_extract_raises_on_errors(
    monkeypatch: pytest.MonkeyPatch,
    page_status: int,
    page_text: str,
    post_status: int,
    post_headers: dict[str, str],
    post_text: str,
    match_msg: str,
) -> None:
    monkeypatch.setattr(Kodik, "API_PATH", "/ftor")

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/ftor":
            return httpx2.Response(post_status, headers=post_headers, text=post_text)
        if request.url.path.endswith(".js"):
            return httpx2.Response(200, text='$.ajax({url:atob("L2Z0b3I=")});')
        return httpx2.Response(page_status, text=page_text)

    url = "https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p"
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        with pytest.raises(APIExtractorError, match=match_msg):
            await Kodik(client).extract(url)


# ---------- Aniboom ----------


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://aniboom.one/embed/6BmMbB7MxWO?episode=1&translation=30", True),
        ("https://www.aniboom.one/embed/AbC_123-xyz", True),
        ("https://aniboom.one/video/123", False),
        ("https://kodik.info/seria/1/a/720p", False),
        (None, False),
        ("", False),
    ],
)
def test_aniboom_suitable(url: str | None, expected: bool) -> None:
    assert Aniboom.suitable(url) is expected


@pytest.mark.parametrize("double_encoded", [True, False])
async def test_aniboom_extract_mpd_and_hls_with_headers_and_cookies(double_encoded: bool) -> None:
    seen: list[httpx2.Request] = []
    html_body = _build_aniboom_html(double_encoded=double_encoded)

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, text=html_body)

    source = Source(
        title="Aniboom",
        url="https://aniboom.one/embed/6BmMbB7MxWO?episode=1&translation=30",
        headers={"X-Custom": "boom"},
        cookies={"ab_sid": "val1"},
    )
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        videos = await Aniboom(client).extract(source)

    assert len(seen) == 3
    assert seen[0].headers["Referer"] == "https://animego.me/"
    assert seen[0].headers["X-Custom"] == "boom"
    assert "ab_sid=val1" in seen[0].headers["cookie"]
    assert [r.url.path for r in seen[1:]] == ["/stream/manifest.mpd", "/stream/master_device.m3u8"]
    for manifest_req in seen[1:]:
        assert manifest_req.headers["Referer"] == Aniboom.VIDEO_HEADERS["Referer"]
        assert manifest_req.headers["Accept-Language"] == Aniboom.VIDEO_HEADERS["Accept-Language"]
        assert manifest_req.headers["Origin"] == Aniboom.VIDEO_HEADERS["Origin"]

    assert len(videos) == 2
    assert videos[0] == Video(
        url="https://s1.aniboom.one/stream/manifest.mpd",
        quality=1080,
        format="mpd",
        headers=dict(Aniboom.VIDEO_HEADERS),
    )
    assert videos[1] == Video(
        url="https://s1.aniboom.one/stream/master_device.m3u8",
        quality=1080,
        format="m3u8",
        headers=dict(Aniboom.VIDEO_HEADERS),
    )


async def test_aniboom_extract_expands_master_hls_and_dash_manifests() -> None:
    html_body = _build_aniboom_html(
        hls_src="https://s1.aniboom.one/stream/master_device.m3u8",
        dash_src="https://s1.aniboom.one/stream/manifest.mpd",
    )
    hls_master = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio",NAME="Russian",DEFAULT=YES,AUTOSELECT=YES,URI="audio/ru/index.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=854x480,CODECS="avc1.4d401f,mp4a.40.2",AUDIO="audio"
480/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2100000,RESOLUTION=1280x720,CODECS="avc1.4d401f,mp4a.40.2",AUDIO="audio"
720/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=4200000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2",AUDIO="audio"
1080/index.m3u8
"""
    dash_mpd = """<?xml version="1.0" encoding="utf-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <Period id="0">
    <AdaptationSet contentType="video" mimeType="video/mp4">
      <SegmentTemplate media="chunk-$RepresentationID$-$Number$.m4s" initialization="init-$RepresentationID$.m4s" />
      <Representation id="v480" width="854" height="480" bandwidth="800000" codecs="avc1.4d401f" />
      <Representation id="v720" width="1280" height="720" bandwidth="1900000" codecs="avc1.4d401f" />
      <Representation id="v1080" width="1920" height="1080" bandwidth="3800000" codecs="avc1.640028" />
    </AdaptationSet>
    <AdaptationSet contentType="audio" mimeType="audio/mp4" lang="ru">
      <SegmentTemplate media="chunk-$RepresentationID$-$Number$.m4s" initialization="init-$RepresentationID$.m4s" />
      <Representation id="a1" bandwidth="192000" audioSamplingRate="48000" codecs="mp4a.40.2" />
    </AdaptationSet>
  </Period>
</MPD>
"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "aniboom.one":
            return httpx2.Response(200, text=html_body)
        if request.url.path == "/stream/manifest.mpd":
            return httpx2.Response(200, text=dash_mpd)
        if request.url.path == "/stream/master_device.m3u8":
            return httpx2.Response(200, text=hls_master)
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        videos = await Aniboom(client).extract("https://aniboom.one/embed/6BmMbB7MxWO")

    assert len(videos) == 4
    dash_video = videos[0]
    hls_videos = videos[1:]

    assert dash_video.format == "mpd"
    assert dash_video.quality == 1080
    assert dash_video.url == "https://s1.aniboom.one/stream/manifest.mpd"
    assert dash_video.audio_url is None
    assert dash_video.headers == dict(Aniboom.VIDEO_HEADERS)
    assert [r["height"] for r in dash_video.extra["representations"]] == [480, 720, 1080]

    assert [v.quality for v in hls_videos] == [480, 720, 1080]
    assert [v.url for v in hls_videos] == [
        "https://s1.aniboom.one/stream/480/index.m3u8",
        "https://s1.aniboom.one/stream/720/index.m3u8",
        "https://s1.aniboom.one/stream/1080/index.m3u8",
    ]
    for v in hls_videos:
        assert v.format == "m3u8"
        assert v.audio_url == "https://s1.aniboom.one/stream/audio/ru/index.m3u8"
        assert v.headers == dict(Aniboom.VIDEO_HEADERS)


async def test_aniboom_extract_handles_m3u8_in_dash_quirk() -> None:
    html_body = _build_aniboom_html(
        hls_src="https://s1.aniboom.one/stream/master_device.m3u8",
        dash_src="https://s1.aniboom.one/stream/master_device.m3u8",
    )

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(200, text=html_body))
    ) as client:
        videos = await Aniboom(client).extract("https://aniboom.one/embed/6BmMbB7MxWO")

    assert len(videos) == 1
    assert videos[0].format == "m3u8"
    assert videos[0].quality == 1080
    assert videos[0].url == "https://s1.aniboom.one/stream/master_device.m3u8"


@pytest.mark.parametrize(
    "status_code, html_body, match_msg",
    [
        (404, "<html><head><title>Video Not Found</title></head></html>", "Video Not Found"),
        (500, "Internal Error", "HTTP 500"),
        (200, "<html><body>no video tag</body></html>", "Failed to parse"),
        (200, _build_aniboom_html(hls_src="", dash_src=None, double_encoded=False), "No playable"),
    ],
)
async def test_aniboom_extract_raises_on_errors(status_code: int, html_body: str, match_msg: str) -> None:
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(status_code, text=html_body))
    ) as client:
        with pytest.raises(APIExtractorError, match=match_msg):
            await Aniboom(client).extract("https://aniboom.one/embed/6BmMbB7MxWO")


# ---------- Sibnet ----------


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://video.sibnet.ru/shell.php?videoid=4567890", True),
        ("http://www.video.sibnet.ru/shell.php?videoid=123", True),
        ("https://sibnet.ru/video/123", False),
        (None, False),
        ("", False),
    ],
)
def test_sibnet_suitable(url: str | None, expected: bool) -> None:
    assert Sibnet.suitable(url) is expected


async def test_sibnet_extract_forwards_headers_cookies_and_sets_referer() -> None:
    seen: list[httpx2.Request] = []
    html_body = 'player.src([{src: "/v/39d2a1b4c5/123456.mp4", type: "video/mp4"}]);'

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, text=html_body)

    url = "https://video.sibnet.ru/shell.php?videoid=123456"
    source = Source(
        title="Sibnet",
        url=url,
        headers={"X-Sib": "test"},
        cookies={"sib_cookie": "1"},
    )
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        videos = await Sibnet(client).extract(source)

    assert len(seen) == 1
    assert seen[0].headers["X-Sib"] == "test"
    assert "sib_cookie=1" in seen[0].headers["cookie"]

    assert videos == [
        Video(
            url="https://video.sibnet.ru/v/39d2a1b4c5/123456.mp4",
            quality=480,
            format="mp4",
            headers={"Referer": url},
        )
    ]


@pytest.mark.parametrize(
    "status_code, html_body, match_msg",
    [
        (404, "Not found", "HTTP 404"),
        (200, "<html><body>Removed video</body></html>", "Failed to extract mp4"),
    ],
)
async def test_sibnet_extract_raises_on_errors(status_code: int, html_body: str, match_msg: str) -> None:
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(status_code, text=html_body))
    ) as client:
        with pytest.raises(APIExtractorError, match=match_msg):
            await Sibnet(client).extract("https://video.sibnet.ru/shell.php?videoid=123456")


# ---------- Aksor ----------


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://player.aksor.tv/video/be348c0423c77acd06f24bcbee51c5fc", True),
        ("https://player.aksor.yani.tv/video/6e497a9db21b99162350c5153bd25a48?autoplay=1", True),
        ("https://aksor.tv/video/12345", True),
        ("https://player.aksor.tv/embed/12345", False),
        (None, False),
        ("", False),
    ],
)
def test_aksor_suitable(url: str | None, expected: bool) -> None:
    assert Aksor.suitable(url) is expected


def _build_aksor_payload(qualities: dict[str, str | None]) -> dict[str, Any]:
    base_qualities: dict[str, str | None] = {
        "q1080": None,
        "q360": None,
        "q480": None,
        "q720": None,
        "q2k": None,
        "q4k": None,
    }
    base_qualities.update(qualities)
    return {
        "id": "be348c0423c77acd06f24bcbee51c5fc",
        "anime_id": 10,
        "episode": "1",
        "studio_name": "AniLibria",
        "is_subtitle": False,
        "language": "ru",
        "opening_start": 0,
        "opening_length": 90,
        "ending_start": 1300,
        "ending_length": 90,
        "date": 1700000000,
        "qualities": base_qualities,
        "next_ep_id": None,
    }


async def test_aksor_extract_maps_qualities_and_forwards_headers_and_cookies() -> None:
    seen: list[httpx2.Request] = []
    payload = _build_aksor_payload(
        {
            "q480": "https://cdn.aksor.tv/v/480.mp4",
            "q1080": "https://cdn.aksor.tv/v/1080.mp4",
            "q2k": "https://cdn.aksor.tv/v/2k.m3u8",
            "q_unknown": "https://cdn.aksor.tv/v/unknown.mp4",
        }
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.host == "player.aksor.tv":
            return httpx2.Response(200, json=payload)
        return httpx2.Response(404)

    source = Source(
        title="Aksor",
        url="https://player.aksor.tv/video/be348c0423c77acd06f24bcbee51c5fc?token=1",
        headers={"X-Aksor": "custom"},
        cookies={"ak_sid": "abc"},
    )
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        videos = await Aksor(client).extract(source)

    assert len(seen) == 2
    assert seen[0].url.path == "/api/video/be348c0423c77acd06f24bcbee51c5fc"
    assert seen[0].headers["Accept"] == "application/json"
    assert seen[0].headers["Referer"] == "https://old.yummyani.me/"
    assert seen[0].headers["X-Aksor"] == "custom"
    assert "ak_sid=abc" in seen[0].headers["cookie"]
    assert seen[1].url == httpx2.URL("https://cdn.aksor.tv/v/2k.m3u8")

    by_quality = {v.quality: v for v in videos}
    assert set(by_quality) == {480, 1080, 2048}
    assert 0 not in by_quality
    assert by_quality[480].format == "mp4"
    assert by_quality[1080].format == "mp4"
    assert by_quality[2048].format == "m3u8"


async def test_aksor_extract_raises_on_api_error_or_empty_qualities() -> None:
    # 1. HTTP 404 error from Aksor API
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(404, json={"detail": "Not found"}))
    ) as client:
        with pytest.raises(APIExtractorError, match="HTTP 404"):
            await Aksor(client).extract("https://player.aksor.tv/video/missing123")

    # 2. All qualities are None
    empty_payload = _build_aksor_payload({})
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(200, json=empty_payload))
    ) as client:
        with pytest.raises(APIExtractorError, match="No playable video streams"):
            await Aksor(client).extract("https://player.aksor.tv/video/empty123")


# ---------- CdnVideoHub ----------


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://animego.me/cdn-iframe/56854/AniLiberty/1/1", True),
        ("https://animego.org/cdn-iframe/47158/Dream Cast/1/1", True),
        ("https://animego.me/cdn-iframe/63489/1/3?dubbing=Dream%20Cast", True),
        ("https://animego.me/cdn-iframe/1723?dubbing=AniDUB", True),
        ("https://animego.me/cdn-iframe/1723/AniDUB", True),
        (
            "https://ru.yummyani.me/iframeCVH.html?dubbing_code=Sanae&anime_id=339&episode=1&dubbing=%D0%9E%D0%B7%D0%B2%D1%83%D1%87%D0%BA%D0%B0+Sanae",
            True,
        ),
        ("https://site.yummyani.me/iframeCVH.html?dubbing_code=Sanae&anime_id=339&episode=1", True),
        # Must NOT match non-CVH URLs (replacing the old (?:) stub)
        ("https://animego.me/anime/eksperimenty-leyn-1114", False),
        ("https://site.yummyani.me/catalog/item/lain", False),
        ("https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p", False),
        ("https://aniboom.one/embed/6BmMbB7MxWO", False),
        ("https://video.sibnet.ru/shell.php?videoid=123", False),
        ("https://player.aksor.tv/video/be348c0423c77acd06f24bcbee51c5fc", False),
        ("https://example.com/unrelated", False),
        (None, False),
        ("", False),
    ],
)
def test_cdnvideohub_suitable_strict_matching(url: str | None, expected: bool) -> None:
    assert CdnVideoHub.suitable(url) is expected


async def test_cdnvideohub_extract_from_vk_id_extra_uses_per_source_user_agent() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=CVH_VIDEO_SOURCES_JSON)

    source = Source(
        title="Dream Cast",
        url=None,
        headers={"User-Agent": "PerSourceUA/2.0", "X-CVH": "1"},
        cookies={"cvh_sid": "token"},
        extra={"cdnvideohub": {"vk_id": "-220118987_456241520"}},
    )
    async with httpx2.AsyncClient(
        headers={"User-Agent": "ClientDefaultUA/1.0"},
        transport=httpx2.MockTransport(handler),
    ) as client:
        videos = await CdnVideoHub(client).extract(source)

    assert len(seen) == 3
    assert seen[0].url.path == "/api/v1/player/sv/video/-220118987_456241520"
    assert seen[0].headers["X-CVH"] == "1"
    assert "cvh_sid=token" in seen[0].headers["cookie"]
    assert [r.url.path for r in seen[1:]] == ["/hls/master.m3u8", "/dash/manifest.mpd"]
    assert all(r.headers["user-agent"] == "PerSourceUA/2.0" for r in seen[1:])

    assert [(v.format, v.quality) for v in videos] == [
        ("mp4", 480),
        ("mp4", 720),
        ("mp4", 1080),
        ("m3u8", 1080),
        ("mpd", 1080),
    ]
    assert all(v.headers == {"User-Agent": "PerSourceUA/2.0"} for v in videos)


async def test_cdnvideohub_playlist_from_vk_id_expands_hls_and_dash_manifests() -> None:
    seen_paths: list[str] = []
    hls_master = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Dream Cast",DEFAULT=YES,URI="audio/dc.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=854x480,AUDIO="aud"
v480/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1800000,RESOLUTION=1280x720,AUDIO="aud"
v720/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=3500000,RESOLUTION=1920x1080,AUDIO="aud"
v1080/index.m3u8
"""
    dash_mpd = """<?xml version="1.0" encoding="utf-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <Period id="0">
    <AdaptationSet contentType="video" mimeType="video/mp4">
      <Representation id="480p" width="854" height="480" bandwidth="750000">
        <BaseURL>video/480.mp4</BaseURL>
      </Representation>
      <Representation id="720p" width="1280" height="720" bandwidth="1700000">
        <BaseURL>video/720.mp4</BaseURL>
      </Representation>
      <Representation id="1080p" width="1920" height="1080" bandwidth="3300000">
        <BaseURL>video/1080.mp4</BaseURL>
      </Representation>
    </AdaptationSet>
    <AdaptationSet contentType="audio" mimeType="audio/mp4">
      <Representation id="aud_hi" bandwidth="192000" audioSamplingRate="48000">
        <BaseURL>audio/dc_192k.m4a</BaseURL>
      </Representation>
    </AdaptationSet>
  </Period>
</MPD>
"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_paths.append(request.url.path)
        if request.url.path == "/api/v1/player/sv/video/-220118987_456241520":
            return httpx2.Response(200, json=CVH_VIDEO_SOURCES_JSON)
        if request.url.path == "/hls/master.m3u8":
            return httpx2.Response(200, text=hls_master)
        if request.url.path == "/dash/manifest.mpd":
            return httpx2.Response(200, text=dash_mpd)
        return httpx2.Response(404)

    async with httpx2.AsyncClient(
        headers={"User-Agent": "CVHClient/2.0"},
        transport=httpx2.MockTransport(handler),
    ) as client:
        videos = await CdnVideoHub(client).playlist_from_vk_id("-220118987_456241520")

    # Direct mp4 streams must not trigger network requests during expand_videos
    assert seen_paths == [
        "/api/v1/player/sv/video/-220118987_456241520",
        "/hls/master.m3u8",
        "/dash/manifest.mpd",
    ]

    mp4_videos = [v for v in videos if v.format == "mp4"]
    hls_videos = [v for v in videos if v.format == "m3u8"]
    dash_videos = [v for v in videos if v.format == "mpd"]

    assert [v.quality for v in mp4_videos] == [480, 720, 1080]
    assert all(v.audio_url is None for v in mp4_videos)

    assert [v.quality for v in hls_videos] == [480, 720, 1080]
    assert [v.url for v in hls_videos] == [
        "https://cdn.example.test/hls/v480/index.m3u8",
        "https://cdn.example.test/hls/v720/index.m3u8",
        "https://cdn.example.test/hls/v1080/index.m3u8",
    ]
    assert all(v.audio_url == "https://cdn.example.test/hls/audio/dc.m3u8" for v in hls_videos)

    assert [v.quality for v in dash_videos] == [480, 720, 1080]
    assert [v.url for v in dash_videos] == [
        "https://cdn.example.test/dash/video/480.mp4",
        "https://cdn.example.test/dash/video/720.mp4",
        "https://cdn.example.test/dash/video/1080.mp4",
    ]
    assert all(v.audio_url == "https://cdn.example.test/dash/audio/dc_192k.m4a" for v in dash_videos)
    assert all(v.headers == {"User-Agent": "CVHClient/2.0"} for v in videos)


async def test_cdnvideohub_extract_from_page_params_extra() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/api/v1/player/sv/playlist":
            assert dict(request.url.params) == {"pub": "745", "aggr": "mali", "id": "339"}
            return httpx2.Response(200, json=CVH_PLAYLIST_JSON)
        if request.url.path == "/api/v1/player/sv/video/-220118987_456241999":
            return httpx2.Response(200, json=CVH_VIDEO_SOURCES_JSON)
        return httpx2.Response(404)

    source = Source(
        title="Sanae",
        url=None,
        extra={
            "cdnvideohub": {
                "pub": "745",
                "aggr": "mali",
                "id": "339",
                "episode": 1,
                "dubber": "Sanae",
                # season omitted -> wildcard match against season=2 item
            }
        },
    )
    async with httpx2.AsyncClient(
        headers={"User-Agent": "ClientUA/1.0"},
        transport=httpx2.MockTransport(handler),
    ) as client:
        videos = await CdnVideoHub(client).extract(source)

    assert len(videos) == 5
    assert all(v.headers == {"User-Agent": "ClientUA/1.0"} for v in videos)


@pytest.mark.parametrize(
    "iframe_url",
    [
        "https://animego.me/cdn-iframe/63489/1/3?dubbing=Dream%20Cast",
        "https://animego.me/cdn-iframe/63489/Dream%20Cast/1/3",
    ],
)
async def test_cdnvideohub_extract_from_animego_iframe_urls(iframe_url: str) -> None:
    iframe_html = (
        '<html><body><video-player id="vp" data-title-id="63489" '
        'data-publisher-id="12" ident="id1" data-aggregator="animego">'
        "</video-player></body></html>"
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        if "/cdn-iframe/" in request.url.path:
            return httpx2.Response(200, text=iframe_html)
        if request.url.path == "/api/v1/player/sv/playlist":
            assert dict(request.url.params) == {"pub": "12", "aggr": "animego", "id": "63489"}
            return httpx2.Response(200, json=CVH_PLAYLIST_JSON)
        if request.url.path == "/api/v1/player/sv/video/-220118987_456241520":
            return httpx2.Response(200, json=CVH_VIDEO_SOURCES_JSON)
        return httpx2.Response(404)

    source = Source(
        title="Dream Cast",
        url=iframe_url,
        headers={"Referer": "https://animego.me/"},
    )
    async with httpx2.AsyncClient(
        headers={"User-Agent": "AnimeGoUA/1.0"},
        transport=httpx2.MockTransport(handler),
    ) as client:
        videos = await CdnVideoHub(client).extract(source)

    assert len(videos) == 5
    assert videos[-2].format == "m3u8"
    assert videos[-1].format == "mpd"


@pytest.mark.parametrize(
    "iframe_url",
    [
        "https://animego.me/cdn-iframe/1723?dubbing=AniDUB",
        "https://animego.me/cdn-iframe/1723/AniDUB",
    ],
)
async def test_cdnvideohub_extract_from_animego_film_iframe_urls(iframe_url: str) -> None:
    iframe_html = (
        '<html><body><video-player id="pcvh" data-title-id="1723" '
        'data-publisher-id="747" ident="cvh" data-aggregator="mali">'
        "</video-player></body></html>"
    )
    film_playlist_json = {
        "titleName": "Кланнад: Фильм",
        "isSerial": False,
        "items": [
            {
                "cvhId": "0191ebee-4c0c-7dbf-b765-cf00793ac0e0",
                "vkId": "7681087855210",
                "voiceStudio": "AniDUB",
                "voiceType": "Неизвестный",
            }
        ],
        "trailers": None,
        "vast": {"preroll": [], "prerolls": [], "pauseroll": [], "pauserolls": []},
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        if "/cdn-iframe/" in request.url.path:
            return httpx2.Response(200, text=iframe_html)
        if request.url.path == "/api/v1/player/sv/playlist":
            assert dict(request.url.params) == {"pub": "747", "aggr": "mali", "id": "1723"}
            return httpx2.Response(200, json=film_playlist_json)
        if request.url.path == "/api/v1/player/sv/video/7681087855210":
            return httpx2.Response(200, json=CVH_VIDEO_SOURCES_JSON)
        return httpx2.Response(404)

    source = Source(
        title="AniDUB",
        url=iframe_url,
        headers={"Referer": "https://animego.me/"},
    )
    async with httpx2.AsyncClient(
        headers={"User-Agent": "AnimeGoUA/1.0"},
        transport=httpx2.MockTransport(handler),
    ) as client:
        videos = await CdnVideoHub(client).extract(source)

    assert len(videos) == 5
    assert videos[-2].format == "m3u8"
    assert videos[-1].format == "mpd"


async def test_cdnvideohub_extract_from_yummyanime_iframe_url() -> None:
    iframe_html = '<html><head><script type="module" crossorigin src="/assets/cvh-index.js"></script></head></html>'
    js_body = 'const cfg = {"data-publisher-id": 745, "data-aggregator": "mali"};'

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/iframeCVH.html":
            return httpx2.Response(200, text=iframe_html)
        if request.url.path == "/assets/cvh-index.js":
            assert request.url.host == "ru.yummyani.me"
            return httpx2.Response(200, text=js_body)
        if request.url.path == "/api/v1/player/sv/playlist":
            assert dict(request.url.params) == {"pub": "745", "aggr": "mali", "id": "339"}
            return httpx2.Response(200, json=CVH_PLAYLIST_JSON)
        if request.url.path == "/api/v1/player/sv/video/-220118987_456241999":
            return httpx2.Response(200, json=CVH_VIDEO_SOURCES_JSON)
        return httpx2.Response(404)

    url = (
        "https://ru.yummyani.me/iframeCVH.html"
        "?dubbing_code=Sanae&anime_id=339&episode=1&dubbing=%D0%9E%D0%B7%D0%B2%D1%83%D1%87%D0%BA%D0%B0+Sanae"
    )
    async with httpx2.AsyncClient(
        headers={"User-Agent": "YummyUA/1.0"},
        transport=httpx2.MockTransport(handler),
    ) as client:
        videos = await CdnVideoHub(client).extract(url)

    assert len(videos) == 5
    assert videos[0].quality == 480
    assert videos[-1].quality == 1080


async def test_cdnvideohub_raises_when_episode_not_found_or_api_fails() -> None:
    # 1. Episode/dubber not in playlist
    async with httpx2.AsyncClient(
        headers={"User-Agent": "TestUA"},
        transport=httpx2.MockTransport(lambda req: httpx2.Response(200, json=CVH_PLAYLIST_JSON)),
    ) as client:
        with pytest.raises(APIExtractorError, match="No matching stream found"):
            await CdnVideoHub(client).playlist_from_page_params(
                "745", "mali", "339", episode=99, dubber="UnknownDub", season=1
            )

    # 2. HTTP 400 error from CdnVideoHubAPI
    async with httpx2.AsyncClient(
        headers={"User-Agent": "TestUA"},
        transport=httpx2.MockTransport(lambda req: httpx2.Response(400, json={"error": "bad request"})),
    ) as client:
        with pytest.raises(APIExtractorError, match="HTTP 400"):
            await CdnVideoHub(client).playlist_from_vk_id("invalid_vk")


# ---------- Alloha ----------

ALLOHA_VIEWPORTI = "4wJg5NFE5h2pkcQJ26JBPZvBkGmGTWEDFVEYJFcx5k8VpFwF8xqawxWHNTZcbVE1FTjjnnGEUUVecbcRMNNaOMbN"


def _build_alloha_html(
    *,
    viewporti: str = ALLOHA_VIEWPORTI,
    token: str = "8b5512267a2a52e9de06d67d342e0c",
    movie_id: int = 1776471,
    media_type: str = "serial",
) -> str:
    file_list_json = json.dumps(
        {
            "type": media_type,
            "active": {
                "id": movie_id,
                "seasons": 3,
                "episode": 2,
                "translation": "Anilibria",
                "id_translation": 10,
                "quality": "WEBRip",
                "id_quality": 8,
                "uhd": 0,
            },
        }
    )
    return (
        "<!DOCTYPE html><html><head>"
        f'<meta name="viewporti" content="{viewporti}">'
        "</head><body>"
        f"<script>const userParam = {{ token: '{token}' }};</script>"
        f"<script>const fileList = JSON.parse('{file_list_json}');</script>"
        "</body></html>"
    )


@pytest.mark.parametrize(
    "url, expected",
    [
        (
            "https://alloha.yani.tv/?token_movie=ac5411085dc087390246a67ff703ff"
            "&translation=10&season=3&episode=2&token=8b5512267a2a52e9de06d67d342e0c",
            True,
        ),
        ("https://yani.allarknow.online/?token_movie=abc123&translation=alloha", True),
        ("https://alloha.tv/iframe/999", False),
        ("https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p", False),
        (None, False),
        ("", False),
    ],
)
def test_alloha_suitable(url: str | None, expected: bool) -> None:
    assert Alloha.suitable(url) is expected


def test_alloha_decode_viewporti_and_build_borth() -> None:
    b64_part = Alloha.decode_viewporti(ALLOHA_VIEWPORTI)
    decoded = b64decode(b64_part).decode("ascii")
    assert decoded == "aPD4BEoRA8Q|1792716866|jjraPnZPNoVI0xd6ro1lczq5VEfi4JGL1OdQxqRdlL0"

    fp_hash, borth_header = Alloha.build_borth(ALLOHA_VIEWPORTI, seed="test-seed")
    assert len(fp_hash) == 64
    assert borth_header == f"{fp_hash}|{b64_part}"


async def test_alloha_extract_parses_default_track_and_sets_cdn_headers() -> None:
    bnsi_payload = {
        "skipTime": "0-87,1340-1440",
        "hlsSource": [
            {
                "label": "(Russian) Dream Cast",
                "quality": {
                    "720": "https://mirror1.vkvideo.cloud/1/dc720/master.m3u8 or https://mirror2.vkvideo.cloud/1/dc720/master.m3u8",
                },
                "audioId": "2",
                "default": False,
            },
            {
                "label": "(Russian) AniLibria",
                "quality": {
                    "1080": "https://mirror1.vkvideo.cloud/1/al1080/master.m3u8 or https://mirror2.vkvideo.cloud/1/al1080/master.m3u8",
                    "360": "https://mirror1.vkvideo.cloud/1/al360/master.m3u8 or https://mirror2.vkvideo.cloud/1/al360/master.m3u8",
                    "720": "https://mirror1.vkvideo.cloud/1/al720/master.m3u8",
                },
                "audioId": "1",
                "default": True,
            },
        ],
        "pnr": "wss://alloha.yani.tv/ws/",
        "pnk": "sid-token",
    }

    captured_requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured_requests.append(request)
        if request.method == "GET" and request.url.host == "alloha.yani.tv":
            assert request.headers["Referer"] == "https://custom.yummy.test/"
            return httpx2.Response(200, text=_build_alloha_html())
        if request.method == "POST" and request.url.path == "/bnsi/movies/1776471":
            assert "Borth" in request.headers
            fp_part, b64_part = request.headers["Borth"].split("|", 1)
            assert len(fp_part) == 64
            assert b64decode(b64_part).decode("ascii").startswith("aPD4BEoRA8Q|1792716866|")
            assert "token=8b5512267a2a52e9de06d67d342e0c" in request.content.decode()
            return httpx2.Response(200, json=bnsi_payload)
        return httpx2.Response(404)

    iframe_url = (
        "https://alloha.yani.tv/?token_movie=ac5411085dc087390246a67ff703ff"
        "&translation=10&season=3&episode=2&token=8b5512267a2a52e9de06d67d342e0c"
    )
    source = Source(
        title="Озвучка AniLibria",
        url=iframe_url,
        headers={"Referer": "https://custom.yummy.test/"},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        videos = await Alloha(client).extract(source)

    assert [v.quality for v in videos] == [360, 720, 1080]
    assert [v.url for v in videos] == [
        "https://mirror1.vkvideo.cloud/1/al360/master.m3u8",
        "https://mirror1.vkvideo.cloud/1/al720/master.m3u8",
        "https://mirror1.vkvideo.cloud/1/al1080/master.m3u8",
    ]
    for v in videos:
        assert v.format == "m3u8"
        assert v.headers["Origin"] == "https://alloha.yani.tv"
        assert v.headers["Referer"] == "https://alloha.yani.tv/"
        assert v.headers["Authorizations"] == f"Bearer {Alloha.GUARD_TOKEN}"
        assert len(v.headers["Accepts-Controls"]) == 64


async def test_alloha_extract_trailer_and_error_cases() -> None:
    bnsi_trailer_payload = {
        "hlsSource": [
            {
                "label": "Trailer",
                "quality": {"480": "https://mirror1.vkvideo.cloud/1/tr480/master.m3u8"},
                "audioId": "1",
            }
        ]
    }

    def trailer_handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            return httpx2.Response(200, text=_build_alloha_html(movie_id=555, media_type="trailer"))
        if request.method == "POST" and request.url.path == "/bnsi/trailers/555":
            return httpx2.Response(200, json=bnsi_trailer_payload)
        return httpx2.Response(404)

    url = "https://alloha.yani.tv/?token_movie=abc123&token=tok1"
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(trailer_handler)) as client:
        videos = await Alloha(client).extract(url)
        assert len(videos) == 1
        assert videos[0].quality == 480

    # HTTP 404 on player page
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda req: httpx2.Response(404))) as client:
        with pytest.raises(APIExtractorError, match="HTTP 404"):
            await Alloha(client).extract(url)

    # HTTP 403 on POST /bnsi/
    def fail_bnsi(request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            return httpx2.Response(200, text=_build_alloha_html())
        return httpx2.Response(403, text="Forbidden")

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(fail_bnsi)) as client:
        with pytest.raises(APIExtractorError, match="HTTP 403"):
            await Alloha(client).extract(url)


# ---------- BaseProvider.get_videos Routing ----------


class _StubProvider(BaseProvider):
    async def search(self, query: str) -> list[SearchItem[Any]]:
        return []

    async def ongoing(self) -> list[OngoingItem[Any]]:
        return []

    async def get_anime(self, target: AnimeTarget[Any]):
        raise NotImplementedError

    async def get_episodes(self, anime: Any) -> list[Episode[Any]]:
        return []

    async def get_sources(self, episode: Episode[Any]) -> list[Source[Any]]:
        return []


async def test_base_provider_get_videos_routes_to_exact_extractor_and_rejects_unknown() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "video.sibnet.ru":
            return httpx2.Response(200, text='player.src([{src: "/v/abc/1.mp4"}]);')
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = _StubProvider(client=client)
        videos = await provider.get_videos("https://video.sibnet.ru/shell.php?videoid=1")
        assert len(videos) == 1
        assert videos[0].url == "https://video.sibnet.ru/v/abc/1.mp4"

        with pytest.raises(APIExtractorError, match="No suitable video extractor found"):
            await provider.get_videos("https://alloha.example.test/iframe/123")
