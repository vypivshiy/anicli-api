"""Unit tests for anicli_api2.tools.manifest."""

from __future__ import annotations

import httpx2
import pytest

from anicli_api2.models import Video
from anicli_api2.tools import (
    expand_video,
    expand_videos,
    parse_dash_mpd,
    parse_hls_master,
)
from anicli_api2.tools.manifest import parse_m3u8_attributes


# ---------- parse_m3u8_attributes ----------


def test_parse_m3u8_attributes_handles_quoted_commas_and_unquoted_values() -> None:
    raw = (
        'BANDWIDTH=2800000,AVERAGE-BANDWIDTH=2500000,RESOLUTION=1920x1080,'
        'FRAME-RATE=23.976,CODECS="avc1.640028,mp4a.40.2",AUDIO="audio-aac"'
    )
    attrs = parse_m3u8_attributes(raw)
    assert attrs == {
        "BANDWIDTH": "2800000",
        "AVERAGE-BANDWIDTH": "2500000",
        "RESOLUTION": "1920x1080",
        "FRAME-RATE": "23.976",
        "CODECS": "avc1.640028,mp4a.40.2",
        "AUDIO": "audio-aac",
    }


# ---------- parse_hls_master ----------


def test_parse_hls_master_muxed_playlist_sorts_by_quality_and_populates_extra() -> None:
    manifest = "\n".join(
        [
            "#EXTM3U",
            "#EXT-X-VERSION:3",
            '#EXT-X-STREAM-INF:BANDWIDTH=4500000,AVERAGE-BANDWIDTH=4100000,RESOLUTION=1920x1080,FRAME-RATE=23.976,CODECS="avc1.640028,mp4a.40.2"',
            "1080p/index.m3u8",
            '#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=854x480,CODECS="avc1.4d401f,mp4a.40.2"',
            "https://cdn2.example.test/hls/480p.m3u8",
            '#EXT-X-STREAM-INF:BANDWIDTH=2400000,RESOLUTION=1280x720,FRAME-RATE=60.0',
            "../shared/720p.m3u8",
        ]
    )
    headers = {"Referer": "https://player.example.test/"}
    videos = parse_hls_master(
        manifest,
        "https://cdn.example.test/anime/ep1/master.m3u8",
        headers=headers,
        base_extra={"source": "aniboom"},
    )

    assert [v.quality for v in videos] == [480, 720, 1080]
    assert all(v.format == "m3u8" for v in videos)
    assert all(v.audio_url is None for v in videos)
    assert all(v.headers == headers for v in videos)

    v480, v720, v1080 = videos
    assert v480.url == "https://cdn2.example.test/hls/480p.m3u8"
    assert v480.extra == {
        "source": "aniboom",
        "width": 854,
        "height": 480,
        "bandwidth": 1200000,
        "codecs": "avc1.4d401f,mp4a.40.2",
    }

    assert v720.url == "https://cdn.example.test/anime/shared/720p.m3u8"
    assert v720.extra == {
        "source": "aniboom",
        "width": 1280,
        "height": 720,
        "bandwidth": 2400000,
        "fps": 60.0,
    }

    assert v1080.url == "https://cdn.example.test/anime/ep1/1080p/index.m3u8"
    assert v1080.extra == {
        "source": "aniboom",
        "width": 1920,
        "height": 1080,
        "bandwidth": 4100000,
        "fps": 23.976,
        "codecs": "avc1.640028,mp4a.40.2",
    }


def test_parse_hls_master_demuxed_audio_tracks_ranking_and_reversed_tag_order() -> None:
    # #EXT-X-MEDIA tags appear AFTER #EXT-X-STREAM-INF tags; DEFAULT=YES must win over AUTOSELECT=YES and first
    manifest = "\n".join(
        [
            "#EXTM3U",
            "#EXT-X-INDEPENDENT-SEGMENTS",
            '#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2",AUDIO="aud-high"',
            "video/1080p.m3u8",
            '#EXT-X-STREAM-INF:BANDWIDTH=1500000,RESOLUTION=1280x720,CODECS="avc1.4d401f,mp4a.40.2",AUDIO="aud-high"',
            "video/720p.m3u8",
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud-high",NAME="English",LANGUAGE="en",DEFAULT=NO,AUTOSELECT=NO,URI="audio/en.m3u8"',
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud-high",NAME="Japanese",LANGUAGE="ja",DEFAULT=NO,AUTOSELECT=YES,URI="audio/ja.m3u8"',
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud-high",NAME="Russian",LANGUAGE="ru",DEFAULT=YES,AUTOSELECT=YES,CHANNELS="2",URI="audio/ru.m3u8"',
        ]
    )

    videos = parse_hls_master(manifest, "https://cdn.example.test/hls/master.m3u8")
    assert [v.quality for v in videos] == [720, 1080]

    for video in videos:
        assert video.audio_url == "https://cdn.example.test/hls/audio/ru.m3u8"
        tracks = video.extra["audio_tracks"]
        assert [t["language"] for t in tracks] == ["ru", "ja", "en"]
        assert tracks[0]["default"] is True
        assert tracks[0]["channels"] == "2"


def test_parse_hls_master_muxed_audio_media_tag_without_uri_keeps_audio_url_none() -> None:
    manifest = "\n".join(
        [
            "#EXTM3U",
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="muxed-a",NAME="Main",DEFAULT=YES,AUTOSELECT=YES',
            '#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720,AUDIO="muxed-a"',
            "720p/index.m3u8",
        ]
    )
    videos = parse_hls_master(manifest, "https://cdn.example.test/master.m3u8")
    assert len(videos) == 1
    assert videos[0].audio_url is None
    assert "audio_tracks" not in videos[0].extra


def test_parse_hls_master_skips_audio_only_stream_inf_and_handles_cropped_resolution() -> None:
    manifest = "\n".join(
        [
            "#EXTM3U",
            '#EXT-X-STREAM-INF:BANDWIDTH=128000,CODECS="mp4a.40.2"',
            "audio_only_no_res.m3u8",
            '#EXT-X-STREAM-INF:BANDWIDTH=192000,RESOLUTION=1920x1080,CODECS="mp4a.40.2,opus"',
            "audio_only_codecs.m3u8",
            '#EXT-X-STREAM-INF:BANDWIDTH=3200000,RESOLUTION=1920x804,CODECS="avc1.640028,mp4a.40.2"',
            "cinema_1080p_cropped.m3u8",
        ]
    )

    videos = parse_hls_master(manifest, "https://cdn.example.test/movies/master.m3u8")
    assert len(videos) == 1
    assert videos[0].quality == 804
    assert videos[0].url == "https://cdn.example.test/movies/cinema_1080p_cropped.m3u8"
    assert videos[0].extra["width"] == 1920
    assert videos[0].extra["height"] == 804


@pytest.mark.parametrize(
    "manifest",
    [
        "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:6\n#EXTINF:6.0,\nseg-01.ts\n",
        "not an m3u8 file at all",
        "",
    ],
)
def test_parse_hls_master_returns_empty_list_on_media_playlist_or_invalid_header(
    manifest: str,
) -> None:
    assert parse_hls_master(manifest, "https://cdn.example.test/playlist.m3u8") == []


# ---------- parse_dash_mpd ----------


def test_parse_dash_mpd_single_file_baseurl_pairs_best_audio_and_resolves_hierarchy() -> None:
    mpd_xml = """<?xml version="1.0" encoding="utf-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <BaseURL>https://edge.cdn.example.test/streams/</BaseURL>
  <Period id="p0">
    <BaseURL>ep12/</BaseURL>
    <AdaptationSet contentType="video" mimeType="video/mp4" frameRate="24">
      <BaseURL>video/</BaseURL>
      <Representation id="v1080" width="1920" height="1080" bandwidth="4200000" codecs="avc1.640028">
        <BaseURL>1080p.mp4</BaseURL>
      </Representation>
      <Representation id="v480" width="854" height="480" bandwidth="1100000" codecs="avc1.4d401f">
        <BaseURL>480p.mp4</BaseURL>
      </Representation>
    </AdaptationSet>
    <AdaptationSet contentType="audio" mimeType="audio/mp4" lang="ru">
      <BaseURL>audio/</BaseURL>
      <Representation id="a1" bandwidth="96000" audioSamplingRate="44100" codecs="mp4a.40.2">
        <BaseURL>aac_96k.m4a</BaseURL>
      </Representation>
      <Representation id="a2" bandwidth="192000" audioSamplingRate="48000" codecs="mp4a.40.2">
        <BaseURL>aac_192k.m4a</BaseURL>
      </Representation>
    </AdaptationSet>
  </Period>
</MPD>"""

    headers = {"Referer": "https://vk.com/"}
    videos = parse_dash_mpd(
        mpd_xml,
        "https://origin.example.test/dash/manifest.mpd",
        headers=headers,
        base_extra={"provider": "cvh"},
    )

    assert [v.quality for v in videos] == [480, 1080]
    assert all(v.format == "mpd" for v in videos)
    assert all(v.headers == headers for v in videos)
    assert all(
        v.audio_url == "https://edge.cdn.example.test/streams/ep12/audio/aac_192k.m4a"
        for v in videos
    )

    v480, v1080 = videos
    assert v480.url == "https://edge.cdn.example.test/streams/ep12/video/480p.mp4"
    assert v480.extra["provider"] == "cvh"
    assert v480.extra["representation_id"] == "v480"
    assert v480.extra["width"] == 854
    assert v480.extra["height"] == 480
    assert v480.extra["bandwidth"] == 1100000
    assert v480.extra["fps"] == 24.0
    assert len(v480.extra["audio_tracks"]) == 2

    assert v1080.url == "https://edge.cdn.example.test/streams/ep12/video/1080p.mp4"
    assert v1080.extra["representation_id"] == "v1080"
    assert v1080.extra["width"] == 1920
    assert v1080.extra["height"] == 1080
    assert v1080.extra["bandwidth"] == 4200000


def test_parse_dash_mpd_segment_template_emits_single_video_with_representations() -> None:
    mpd_xml = """<?xml version="1.0" encoding="utf-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <Period>
    <AdaptationSet mimeType="video/mp4" frameRate="24000/1001">
      <SegmentTemplate initialization="init-$RepresentationID$.m4s" media="chunk-$RepresentationID$-$Number$.m4s" />
      <Representation id="720p" width="1280" height="720" bandwidth="2200000" codecs="avc1.4d401f" />
      <Representation id="1080p" width="1920" height="1080" bandwidth="4500000" codecs="avc1.640028" />
      <Representation id="360p" width="640" height="360" bandwidth="700000" codecs="avc1.42c01e" />
    </AdaptationSet>
    <AdaptationSet mimeType="audio/mp4" lang="ja">
      <SegmentTemplate initialization="init-audio.m4s" media="chunk-audio-$Number$.m4s" />
      <Representation id="audio_0" bandwidth="128000" audioSamplingRate="48000" codecs="mp4a.40.2" />
    </AdaptationSet>
  </Period>
</MPD>"""

    base_url = "https://aniboom.example.test/dash/manifest.mpd"
    videos = parse_dash_mpd(
        mpd_xml.encode("utf-8"),
        base_url,
        headers={"Origin": "https://aniboom.one"},
    )

    assert len(videos) == 1
    video = videos[0]
    assert video.url == base_url
    assert video.quality == 1080
    assert video.format == "mpd"
    assert video.audio_url is None
    assert video.headers == {"Origin": "https://aniboom.one"}

    reps = video.extra["representations"]
    assert [r["height"] for r in reps] == [360, 720, 1080]
    assert reps[2]["id"] == "1080p"
    assert reps[2]["width"] == 1920
    assert reps[2]["bandwidth"] == 4500000
    assert reps[2]["codecs"] == "avc1.640028"
    assert reps[2]["fps"] == pytest.approx(24000 / 1001)
    assert "audio_tracks" not in video.extra


def test_parse_dash_mpd_resolves_root_relative_parent_and_absolute_base_urls() -> None:
    mpd_xml = """<?xml version="1.0" encoding="utf-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <BaseURL>https://edge.cdn.example.test/root/sub/</BaseURL>
  <Period id="p0">
    <AdaptationSet contentType="video" mimeType="video/mp4">
      <BaseURL>video/</BaseURL>
      <Representation id="v1080" width="1920" height="1080" bandwidth="4000000">
        <BaseURL>/stream/1080.mp4</BaseURL>
      </Representation>
      <Representation id="v720" width="1280" height="720" bandwidth="2500000">
        <BaseURL>../shared/720.mp4</BaseURL>
      </Representation>
      <Representation id="v480" width="854" height="480" bandwidth="1200000">
        <BaseURL>https://mirror.cdn.example.test/direct/480.mp4</BaseURL>
      </Representation>
    </AdaptationSet>
  </Period>
</MPD>"""

    videos = parse_dash_mpd(mpd_xml, "https://origin.example.test/dash/manifest.mpd")
    assert [v.quality for v in videos] == [480, 720, 1080]
    assert videos[0].url == "https://mirror.cdn.example.test/direct/480.mp4"
    assert videos[1].url == "https://edge.cdn.example.test/root/sub/shared/720.mp4"
    assert videos[2].url == "https://edge.cdn.example.test/stream/1080.mp4"


def test_parse_dash_mpd_adaptation_set_folder_baseurl_without_rep_baseurl_is_not_direct() -> None:
    mpd_xml = """<?xml version="1.0" encoding="utf-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <Period>
    <AdaptationSet contentType="video" mimeType="video/mp4">
      <BaseURL>video/</BaseURL>
      <Representation id="v720" width="1280" height="720" bandwidth="2000000" />
      <Representation id="v1080" width="1920" height="1080" bandwidth="4000000" />
    </AdaptationSet>
  </Period>
</MPD>"""

    base_url = "https://cdn.example.test/dash/manifest.mpd"
    videos = parse_dash_mpd(mpd_xml, base_url)
    assert len(videos) == 1
    assert videos[0].url == base_url
    assert videos[0].quality == 1080
    assert [r["height"] for r in videos[0].extra["representations"]] == [720, 1080]


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"<MPD><Period><AdaptationSet>unclosed",
        b"<html lang='en'><body>Not MPD</body></html>",
    ],
)
def test_parse_dash_mpd_returns_empty_list_on_invalid_or_non_mpd_xml(payload: bytes) -> None:
    assert parse_dash_mpd(payload, "https://cdn.example.test/manifest.mpd") == []


# ---------- expand_video & expand_videos ----------


async def test_expand_video_resolves_relative_urls_against_post_redirect_url() -> None:
    hls_master = "\n".join(
        [
            "#EXTM3U",
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a1",NAME="Rus",DEFAULT=YES,URI="audio/rus.m3u8"',
            '#EXT-X-STREAM-INF:BANDWIDTH=1500000,RESOLUTION=1280x720,AUDIO="a1"',
            "720p/index.m3u8",
            '#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080,AUDIO="a1"',
            "1080p/index.m3u8",
        ]
    )
    seen_headers: dict[str, str] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_headers.update(dict(request.headers))
        if str(request.url) == "https://origin.example.test/hls/master.m3u8":
            return httpx2.Response(
                302,
                headers={"Location": "https://edge-9.cdn.example.test/anime/42/master.m3u8"},
            )
        return httpx2.Response(200, text=hls_master)

    source_video = Video(
        url="https://origin.example.test/hls/master.m3u8",
        quality=1080,
        format="m3u8",
        headers={"Referer": "https://embed.example.test/"},
        extra={"dub": "AniLibria"},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        expanded = await expand_video(source_video, client)

    assert seen_headers.get("referer") == "https://embed.example.test/"
    assert [v.quality for v in expanded] == [720, 1080]
    assert expanded[0].url == "https://edge-9.cdn.example.test/anime/42/720p/index.m3u8"
    assert expanded[1].url == "https://edge-9.cdn.example.test/anime/42/1080p/index.m3u8"
    assert all(
        v.audio_url == "https://edge-9.cdn.example.test/anime/42/audio/rus.m3u8"
        for v in expanded
    )
    assert all("audio_tracks" not in v.extra for v in expanded)
    assert all(v.extra["dub"] == "AniLibria" for v in expanded)


async def test_expand_videos_passes_mp4_through_without_network_and_falls_back_on_errors() -> None:
    requested_urls: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        requested_urls.append(url)
        if url.endswith("media_only.m3u8"):
            return httpx2.Response(
                200,
                text="#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10.0,\nseg1.ts\n",
            )
        if url.endswith("forbidden.m3u8"):
            return httpx2.Response(403, text="Forbidden")
        if url.endswith("network_err.mpd"):
            raise httpx2.ConnectError("Connection refused")
        return httpx2.Response(500)

    mp4_video = Video(url="https://cdn.example.test/direct/720p.mp4", quality=720, format="mp4")
    media_m3u8 = Video(
        url="https://cdn.example.test/hls/media_only.m3u8",
        quality=720,
        format="m3u8",
    )
    forbidden_m3u8 = Video(
        url="https://cdn.example.test/hls/forbidden.m3u8",
        quality=1080,
        format="m3u8",
    )
    broken_mpd = Video(
        url="https://cdn.example.test/dash/network_err.mpd",
        quality=1080,
        format="mpd",
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        result = await expand_videos(
            [mp4_video, media_m3u8, forbidden_m3u8, broken_mpd],
            client,
        )

    assert result == [mp4_video, media_m3u8, forbidden_m3u8, broken_mpd]
    assert "https://cdn.example.test/direct/720p.mp4" not in requested_urls
    assert len(requested_urls) == 3
