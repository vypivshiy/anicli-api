"""Unit tests for anicli_api2.tools.reverse_proxy."""

from __future__ import annotations

from urllib.parse import quote

import httpx2
import pytest
from lxml import etree

from anicli_api2.models import Video
from anicli_api2.tools.reverse_proxy import (
    DEFAULT_CHUNK_SIZE,
    ProxyResponse,
    resolve_stream_mode,
    reverse_stream_binary,
    reverse_stream_dash,
    reverse_stream_hls,
    stream,
)


def _proxy_rewriter(url: str) -> str:
    return f"https://proxy.local/stream?url={quote(url, safe='')}"


async def _collect_bytes(resp: ProxyResponse) -> bytes:
    chunks: list[bytes] = []
    async for chunk in resp.content:
        chunks.append(chunk)
    return b"".join(chunks)


# ---------- resolve_stream_mode ----------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("m3u8", "hls"),
        ("hls", "hls"),
        ("M3U8", "hls"),
        ("  HLS  ", "hls"),
        ("https://cdn.example.test/hls/master.m3u8", "hls"),
        ("https://cdn.example.test/hls/index.m3u8?token=abc&exp=1#frag", "hls"),
        ("mpd", "dash"),
        ("dash", "dash"),
        ("MPD", "dash"),
        ("https://cdn.example.test/dash/manifest.mpd", "dash"),
        ("https://cdn.example.test/dash/manifest.mpd?sig=xyz", "dash"),
        ("mp4", "binary"),
        ("webm", "binary"),
        ("audio", "binary"),
        ("https://cdn.example.test/video/ep1.mp4", "binary"),
        ("https://cdn.example.test/hls/seg-001.ts?m3u8=1", "binary"),
        ("https://cdn.example.test/dash/chunk-001.m4s", "binary"),
    ],
)
def test_resolve_stream_mode(value: str, expected: str) -> None:
    assert resolve_stream_mode(value) == expected


def test_default_chunk_size_constant() -> None:
    assert DEFAULT_CHUNK_SIZE == 65536


# ---------- reverse_stream_hls ----------


async def test_reverse_stream_hls_rewrites_segments_and_directive_uris() -> None:
    manifest = "\n".join(
        [
            "#EXTM3U",
            "#EXT-X-VERSION:6",
            '#EXT-X-KEY:METHOD=AES-128,URI="keys/key.bin",IV=0x1234',
            '#EXT-X-MAP:URI="init.mp4"',
            '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aac",NAME="Rus",URI="audio/rus/index.m3u8"',
            '#EXT-X-I-FRAME-STREAM-INF:BANDWIDTH=86000,URI="iframes.m3u8"',
            "",
            "#EXT-X- INF:6.000,",
            "segments/seg-001.ts",
            "https://other-cdn.example.test/abs/seg-002.ts",
        ]
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.headers.get("Referer") == "https://player.example.test/"
        return httpx2.Response(
            200,
            text=manifest,
            headers={"Content-Type": "text/plain"},
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await reverse_stream_hls(
            "https://cdn.example.test/anime/ep1/master.m3u8",
            client,
            _proxy_rewriter,
            headers={"Referer": "https://player.example.test/"},
        )
        body = (await _collect_bytes(proxy_resp)).decode("utf-8")

    assert proxy_resp.status_code == 200
    assert proxy_resp.headers == {
        "Content-Type": "application/vnd.apple.mpegurl",
        "Cache-Control": "no-cache",
        "Access-Control-Allow-Origin": "*",
    }

    lines = body.splitlines()
    assert lines[0] == "#EXTM3U"
    assert lines[1] == "#EXT-X-VERSION:6"
    assert (
        lines[2]
        == f'#EXT-X-KEY:METHOD=AES-128,URI="{_proxy_rewriter("https://cdn.example.test/anime/ep1/keys/key.bin")}",IV=0x1234'
    )
    assert lines[3] == f'#EXT-X-MAP:URI="{_proxy_rewriter("https://cdn.example.test/anime/ep1/init.mp4")}"'
    assert (
        lines[4]
        == f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aac",NAME="Rus",URI="{_proxy_rewriter("https://cdn.example.test/anime/ep1/audio/rus/index.m3u8")}"'
    )
    assert (
        lines[5]
        == f'#EXT-X-I-FRAME-STREAM-INF:BANDWIDTH=86000,URI="{_proxy_rewriter("https://cdn.example.test/anime/ep1/iframes.m3u8")}"'
    )
    assert lines[6] == ""
    assert lines[7] == "#EXT-X- INF:6.000,"
    assert lines[8] == _proxy_rewriter("https://cdn.example.test/anime/ep1/segments/seg-001.ts")
    assert lines[9] == _proxy_rewriter("https://other-cdn.example.test/abs/seg-002.ts")


async def test_reverse_stream_hls_resolves_relative_urls_against_post_redirect_url() -> None:
    manifest = "#EXTM3U\n#EXT-X-MAP:URI=\"init.mp4\"\nchunk-01.ts\n"

    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == "https://origin.example.test/redirect/playlist.m3u8":
            return httpx2.Response(
                302,
                headers={"Location": "https://edge-2.cdn.example.test/streams/ep5/720p/index.m3u8"},
            )
        assert str(request.url) == "https://edge-2.cdn.example.test/streams/ep5/720p/index.m3u8"
        return httpx2.Response(200, text=manifest)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await reverse_stream_hls(
            "https://origin.example.test/redirect/playlist.m3u8",
            client,
            _proxy_rewriter,
        )
        body = (await _collect_bytes(proxy_resp)).decode("utf-8")

    lines = body.splitlines()
    assert lines[1] == (
        f'#EXT-X-MAP:URI="{_proxy_rewriter("https://edge-2.cdn.example.test/streams/ep5/720p/init.mp4")}"'
    )
    assert lines[2] == _proxy_rewriter("https://edge-2.cdn.example.test/streams/ep5/720p/chunk-01.ts")


async def test_reverse_stream_hls_returns_empty_response_on_upstream_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(403, text="Forbidden")

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await reverse_stream_hls(
            "https://cdn.example.test/anime/master.m3u8",
            client,
            _proxy_rewriter,
        )
        body = await _collect_bytes(proxy_resp)

    assert proxy_resp.status_code == 403
    assert proxy_resp.headers == {}
    assert body == b""


# ---------- reverse_stream_dash ----------


async def test_reverse_stream_dash_rewrites_baseurl_segment_template_and_segment_url() -> None:
    mpd_xml = """<?xml version="1.0" encoding="utf-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static">
  <Period>
    <BaseURL>video/</BaseURL>
    <AdaptationSet mimeType="video/mp4">
      <SegmentTemplate initialization="init-$RepresentationID$.m4s" media="chunk-$RepresentationID$-$Number$.m4s" />
      <Representation id="1080p" bandwidth="4000000">
        <SegmentList>
          <SegmentURL media="part-01.m4s" />
          <SegmentURL media="https://cdn2.example.test/part-02.m4s" />
        </SegmentList>
      </Representation>
    </AdaptationSet>
  </Period>
</MPD>"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == "https://origin.example.test/manifest.mpd":
            return httpx2.Response(
                302,
                headers={"Location": "https://dash-edge.example.test/anime/12/manifest.mpd"},
            )
        return httpx2.Response(200, content=mpd_xml.encode("utf-8"))

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await reverse_stream_dash(
            "https://origin.example.test/manifest.mpd",
            client,
            _proxy_rewriter,
        )
        raw_out = await _collect_bytes(proxy_resp)

    assert proxy_resp.status_code == 200
    assert proxy_resp.headers == {
        "Content-Type": "application/dash+xml",
        "Cache-Control": "no-cache",
        "Access-Control-Allow-Origin": "*",
    }

    root = etree.fromstring(raw_out)
    ns = {"d": "urn:mpeg:dash:schema:mpd:2011"}
    base_el = root.find(".//d:BaseURL", namespaces=ns)
    assert base_el is not None
    assert base_el.text == _proxy_rewriter("https://dash-edge.example.test/anime/12/video/")

    seg_tpl = root.find(".//d:SegmentTemplate", namespaces=ns)
    assert seg_tpl is not None
    assert seg_tpl.get("initialization") == _proxy_rewriter(
        "https://dash-edge.example.test/anime/12/init-$RepresentationID$.m4s"
    )
    assert seg_tpl.get("media") == _proxy_rewriter(
        "https://dash-edge.example.test/anime/12/chunk-$RepresentationID$-$Number$.m4s"
    )

    seg_urls = root.findall(".//d:SegmentURL", namespaces=ns)
    assert len(seg_urls) == 2
    assert seg_urls[0].get("media") == _proxy_rewriter("https://dash-edge.example.test/anime/12/part-01.m4s")
    assert seg_urls[1].get("media") == _proxy_rewriter("https://cdn2.example.test/part-02.m4s")


async def test_reverse_stream_dash_falls_back_to_raw_bytes_on_malformed_xml() -> None:
    corrupted_xml = b"<MPD><Period><BaseURL>unclosed"

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=corrupted_xml)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await reverse_stream_dash(
            "https://cdn.example.test/broken.mpd",
            client,
            _proxy_rewriter,
        )
        body = await _collect_bytes(proxy_resp)

    assert proxy_resp.status_code == 200
    assert proxy_resp.headers["Content-Type"] == "application/dash+xml"
    assert body == corrupted_xml


async def test_reverse_stream_dash_returns_empty_response_on_upstream_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, content=b"Not Found")

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await reverse_stream_dash(
            "https://cdn.example.test/missing.mpd",
            client,
            _proxy_rewriter,
        )
        body = await _collect_bytes(proxy_resp)

    assert proxy_resp.status_code == 404
    assert proxy_resp.headers == {}
    assert body == b""


# ---------- reverse_stream_binary ----------


class _TrackingStream(httpx2.AsyncByteStream):
    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self.closed = False

    async def __aiter__(self):
        yield self._payload

    async def aclose(self) -> None:
        self.closed = True


async def test_reverse_stream_binary_forwards_range_headers_and_chunks() -> None:
    payload = b"0123456789abcdefghij"  # 20 bytes
    tracking_stream = _TrackingStream(payload)
    seen_headers: dict[str, str] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_headers.update(dict(request.headers))
        return httpx2.Response(
            206,
            headers={
                "content-type": "video/mp4",
                "content-length": "20",
                "content-range": "bytes 0-19/100",
                "accept-ranges": "bytes",
                "last-modified": "Wed, 21 Oct 2026 07:28:00 GMT",
                "etag": '"abc-123"',
                "server": "upstream-nginx",
                "set-cookie": "secret=1",
            },
            stream=tracking_stream,
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await reverse_stream_binary(
            "https://cdn.example.test/video.mp4",
            client,
            headers={"Range": "bytes=0-19", "Referer": "https://anime.example.test/"},
            chunk_size=6,
        )

        assert proxy_resp.status_code == 206
        assert proxy_resp.headers == {
            "Content-Type": "video/mp4",
            "Content-Length": "20",
            "Content-Range": "bytes 0-19/100",
            "Accept-Ranges": "bytes",
            "Last-Modified": "Wed, 21 Oct 2026 07:28:00 GMT",
            "ETag": '"abc-123"',
            "Access-Control-Allow-Origin": "*",
        }
        assert seen_headers.get("range") == "bytes=0-19"
        assert seen_headers.get("referer") == "https://anime.example.test/"

        chunks = [chunk async for chunk in proxy_resp.content]

    assert chunks == [b"012345", b"6789ab", b"cdefgh", b"ij"]
    assert tracking_stream.closed is True


async def test_reverse_stream_binary_closes_upstream_immediately_on_error_status() -> None:
    tracking_stream = _TrackingStream(b"error body")

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            500,
            headers={"Content-Type": "text/plain"},
            stream=tracking_stream,
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await reverse_stream_binary(
            "https://cdn.example.test/broken.mp4",
            client,
        )
        # Stream should already be closed before iterating proxy_resp.content
        assert tracking_stream.closed is True
        body = await _collect_bytes(proxy_resp)

    assert proxy_resp.status_code == 500
    assert proxy_resp.headers == {}
    assert body == b""


# ---------- Unified stream() entry point ----------


async def test_stream_with_video_dto_merges_headers_and_infers_hls_mode() -> None:
    seen_headers: dict[str, str] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_headers.update(dict(request.headers))
        return httpx2.Response(200, text="#EXTM3U\nseg-1.ts\n")

    video = Video(
        url="https://cdn.example.test/hls/playlist",
        quality=1080,
        format="m3u8",
        headers={
            "Referer": "https://embed.example.test/",
            "User-Agent": "VideoExtractorUA/1.0",
        },
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await stream(
            video,
            client,
            _proxy_rewriter,
            headers={"Range": "bytes=0-1024", "User-Agent": "CustomClientUA/2.0"},
        )
        body = (await _collect_bytes(proxy_resp)).decode("utf-8")

    assert proxy_resp.status_code == 200
    assert proxy_resp.headers["Content-Type"] == "application/vnd.apple.mpegurl"
    assert seen_headers.get("referer") == "https://embed.example.test/"
    assert seen_headers.get("range") == "bytes=0-1024"
    assert seen_headers.get("user-agent") == "CustomClientUA/2.0"
    assert body == f"#EXTM3U\n{_proxy_rewriter('https://cdn.example.test/hls/seg-1.ts')}"


async def test_stream_with_video_dto_infers_dash_mode() -> None:
    mpd = b'<?xml version="1.0"?><MPD><BaseURL>sub/</BaseURL></MPD>'

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=mpd)

    video = Video(
        url="https://cdn.example.test/dash/stream",
        quality=720,
        format="mpd",
        headers={"Referer": "https://dash.example.test/"},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await stream(video, client, _proxy_rewriter)
        raw_out = await _collect_bytes(proxy_resp)

    assert proxy_resp.headers["Content-Type"] == "application/dash+xml"
    root = etree.fromstring(raw_out)
    base_el = root.find("BaseURL")
    assert base_el is not None
    assert base_el.text == _proxy_rewriter("https://cdn.example.test/dash/sub/")


async def test_stream_with_video_dto_infers_binary_mode_without_rewriter() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.headers.get("Referer") == "https://mp4.example.test/"
        assert request.headers.get("Range") == "bytes=10-15"
        return httpx2.Response(
            206,
            content=b"abcdef",
            headers={"Content-Type": "video/mp4", "Content-Range": "bytes 10-15/100"},
        )

    video = Video(
        url="https://cdn.example.test/files/movie.mp4",
        quality=1080,
        format="mp4",
        headers={"Referer": "https://mp4.example.test/"},
    )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        proxy_resp = await stream(
            video,
            client,
            headers={"Range": "bytes=10-15"},
            chunk_size=3,
        )
        chunks = [c async for c in proxy_resp.content]

    assert proxy_resp.status_code == 206
    assert proxy_resp.headers["Content-Type"] == "video/mp4"
    assert chunks == [b"abc", b"def"]


async def test_stream_with_url_string_infers_modes_and_validates_rewriter() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url).endswith(".m3u8"):
            return httpx2.Response(200, text="#EXTM3U\npart.ts\n")
        return httpx2.Response(200, content=b"ts-binary-data", headers={"Content-Type": "video/mp2t"})

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="url_rewriter is required when stream mode is 'hls'"):
            await stream("https://cdn.example.test/live/index.m3u8", client)

        with pytest.raises(ValueError, match="url_rewriter is required when stream mode is 'dash'"):
            await stream("https://cdn.example.test/live/manifest.mpd", client)

        hls_resp = await stream(
            "https://cdn.example.test/live/index.m3u8",
            client,
            _proxy_rewriter,
        )
        assert (await _collect_bytes(hls_resp)).decode("utf-8") == (
            f"#EXTM3U\n{_proxy_rewriter('https://cdn.example.test/live/part.ts')}"
        )

        bin_resp = await stream("https://cdn.example.test/live/part.ts", client)
        assert await _collect_bytes(bin_resp) == b"ts-binary-data"
        assert bin_resp.headers["Content-Type"] == "video/mp2t"
