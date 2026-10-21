"""Tests for anicli_api2.tools.m3u, package exports in anicli_api2.tools, and end-to-end tools integration."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx2
import pytest

import anicli_api2.tools as tools_pkg
from anicli_api2.models import Anime, AnimeTarget, Episode, OngoingItem, SearchItem, Source, SourceTarget, Video
from anicli_api2.providers.base import BaseProvider
from anicli_api2.tools import (
    DEFAULT_CHUNK_SIZE,
    PlaylistItem,
    ProxyResponse,
    StreamMode,
    StreamTarget,
    TitleFormatter,
    UrlRewriter,
    default_title_formatter,
    generate_m3u,
    generate_m3u_from_videos,
    get_source_identity,
    get_video_by_quality,
    iter_playlist,
    resolve_stream_mode,
    reverse_stream_binary,
    reverse_stream_dash,
    reverse_stream_hls,
    select_video_by_quality,
    stream,
)


def _make_item(
    ordinal: int,
    url: str,
    *,
    audio_url: str | None = None,
    headers: dict[str, str] | None = None,
    anime_title: str = "Serial Experiments Lain",
    ep_title: str | None = None,
    source_title: str = "AniLibria",
    quality: int = 1080,
) -> PlaylistItem:
    anime = Anime(id="lain", title=anime_title)
    episode = Episode(ordinal=ordinal, title=ep_title or f"Layer {ordinal:02d}")
    source = Source(title=source_title, url=f"https://aniboom.one/embed/{ordinal}")
    video = Video(
        url=url,
        quality=quality,
        format="m3u8",
        headers=headers or {},
        audio_url=audio_url,
    )
    return PlaylistItem(
        anime=anime,
        episode=episode,
        source=source,
        video=video,
        title=default_title_formatter(anime, episode, source, video),
    )


# ---------- Video.audio_url and Video.__str__ ----------


def test_video_audio_url_and_str_formatting() -> None:
    default_video = Video(url="https://cdn.example.test/1080.m3u8", quality=1080, format="m3u8")
    assert default_video.audio_url is None
    assert str(default_video) == "[1080p] (m3u8) https://cdn.example.test/1080.m3u8"

    demuxed_video = Video(
        url="https://cdn.example.test/video_1080.m3u8",
        quality=1080,
        format="m3u8",
        audio_url="https://cdn.example.test/audio_rus.m3u8",
    )
    assert demuxed_video.audio_url == "https://cdn.example.test/audio_rus.m3u8"
    assert str(demuxed_video) == "[1080p] (m3u8) https://cdn.example.test/video_1080.m3u8"

    zero_quality_video = Video(url="https://cdn.example.test/raw.mp4", quality=0, format="mp4")
    assert str(zero_quality_video) == "[0p] (mp4) https://cdn.example.test/raw.mp4"


# ---------- Public exports in anicli_api2.tools ----------


def test_tools_package_exports_all_public_symbols() -> None:
    expected_exports = {
        "DEFAULT_CHUNK_SIZE",
        "PlaylistItem",
        "ProxyResponse",
        "StreamMode",
        "StreamTarget",
        "TitleFormatter",
        "UrlRewriter",
        "default_title_formatter",
        "expand_video",
        "expand_videos",
        "generate_m3u",
        "generate_m3u_from_videos",
        "get_source_identity",
        "get_video_by_quality",
        "iter_playlist",
        "parse_dash_mpd",
        "parse_hls_master",
        "parse_m3u8_attributes",
        "resolve_stream_mode",
        "reverse_stream_binary",
        "reverse_stream_dash",
        "reverse_stream_hls",
        "select_video_by_quality",
        "stream",
    }
    assert set(tools_pkg.__all__) == expected_exports
    for name in expected_exports:
        assert hasattr(tools_pkg, name), f"Missing export {name} on anicli_api2.tools"

    assert DEFAULT_CHUNK_SIZE == 65536
    assert get_video_by_quality is select_video_by_quality
    assert callable(get_source_identity)
    assert callable(resolve_stream_mode)
    assert callable(reverse_stream_binary)
    assert callable(reverse_stream_dash)
    assert callable(reverse_stream_hls)
    assert StreamMode is not None
    assert StreamTarget is not None
    assert TitleFormatter is not None
    assert UrlRewriter is not None


# ---------- generate_m3u ----------


def test_generate_m3u_empty_returns_header_only() -> None:
    assert generate_m3u([]) == "#EXTM3U"


def test_generate_m3u_formats_playlist_items() -> None:
    items = [
        _make_item(1, "https://cdn.example.test/ep1.m3u8"),
        _make_item(2, "https://cdn.example.test/ep2.m3u8"),
    ]

    result = generate_m3u(items)

    expected = (
        "#EXTM3U\n\n"
        "#EXTINF:0,Serial Experiments Lain - 1 Layer 01\n"
        "https://cdn.example.test/ep1.m3u8\n\n"
        "#EXTINF:0,Serial Experiments Lain - 2 Layer 02\n"
        "https://cdn.example.test/ep2.m3u8"
    )
    assert result == expected


def test_generate_m3u_supports_custom_rewrite_item_url() -> None:
    items = [
        _make_item(1, "https://cdn.example.test/ep1.m3u8", quality=1080),
        _make_item(2, "https://cdn.example.test/ep2.m3u8", quality=720),
    ]

    result = generate_m3u(
        items,
        rewrite_item_url=lambda item: (
            f"http://127.0.0.1:8000/proxy?ep={item.episode.ordinal}"
            f"&q={item.video.quality}&u={quote(item.video.url, safe='')}"
        ),
    )

    assert result == (
        "#EXTM3U\n\n"
        "#EXTINF:0,Serial Experiments Lain - 1 Layer 01\n"
        "http://127.0.0.1:8000/proxy?ep=1&q=1080&u=https%3A%2F%2Fcdn.example.test%2Fep1.m3u8\n\n"
        "#EXTINF:0,Serial Experiments Lain - 2 Layer 02\n"
        "http://127.0.0.1:8000/proxy?ep=2&q=720&u=https%3A%2F%2Fcdn.example.test%2Fep2.m3u8"
    )


def test_generate_m3u_emits_vlc_headers_when_enabled() -> None:
    items = [
        _make_item(
            1,
            "https://cdn.example.test/ep1.m3u8",
            headers={
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64)",
                "Referer": "https://aniboom.one/",
                "X-Custom": "ignored",
            },
        ),
        _make_item(
            2,
            "https://cdn.example.test/ep2.m3u8",
            headers={},
        ),
    ]

    without_vlc = generate_m3u(items, include_vlc_headers=False)
    assert "#EXTVLCOPT" not in without_vlc

    with_vlc = generate_m3u(items, include_vlc_headers=True)
    assert with_vlc == (
        "#EXTM3U\n\n"
        "#EXTVLCOPT:http-user-agent=Mozilla/5.0 (X11; Linux x86_64)\n"
        "#EXTVLCOPT:http-referrer=https://aniboom.one/\n"
        "#EXTINF:0,Serial Experiments Lain - 1 Layer 01\n"
        "https://cdn.example.test/ep1.m3u8\n\n"
        "#EXTINF:0,Serial Experiments Lain - 2 Layer 02\n"
        "https://cdn.example.test/ep2.m3u8"
    )


def test_generate_m3u_emits_input_slave_and_supports_rewrite_audio_url() -> None:
    items = [
        _make_item(
            1,
            "https://cdn.example.test/ep1_video.m3u8",
            audio_url="https://cdn.example.test/ep1_audio.m3u8",
            headers={"Referer": "https://aniboom.one/"},
        ),
        _make_item(
            2,
            "https://cdn.example.test/ep2_muxed.m3u8",
            audio_url=None,
            headers={"Referer": "https://aniboom.one/"},
        ),
    ]

    # Without VLC HTTP headers, input-slave must still be emitted for demuxed streams
    without_vlc_headers = generate_m3u(items, include_vlc_headers=False)
    assert without_vlc_headers == (
        "#EXTM3U\n\n"
        "#EXTVLCOPT:input-slave=https://cdn.example.test/ep1_audio.m3u8\n"
        "#EXTINF:0,Serial Experiments Lain - 1 Layer 01\n"
        "https://cdn.example.test/ep1_video.m3u8\n\n"
        "#EXTINF:0,Serial Experiments Lain - 2 Layer 02\n"
        "https://cdn.example.test/ep2_muxed.m3u8"
    )

    # With VLC HTTP headers and rewrite_audio_url callback
    with_vlc_and_rewrite = generate_m3u(
        items,
        rewrite_item_url=lambda item: f"http://127.0.0.1:8000/v/{item.episode.ordinal}.m3u8",
        rewrite_audio_url=lambda item: f"http://127.0.0.1:8000/a/{item.episode.ordinal}.m3u8",
        include_vlc_headers=True,
    )
    assert with_vlc_and_rewrite == (
        "#EXTM3U\n\n"
        "#EXTVLCOPT:http-referrer=https://aniboom.one/\n"
        "#EXTVLCOPT:input-slave=http://127.0.0.1:8000/a/1.m3u8\n"
        "#EXTINF:0,Serial Experiments Lain - 1 Layer 01\n"
        "http://127.0.0.1:8000/v/1.m3u8\n\n"
        "#EXTVLCOPT:http-referrer=https://aniboom.one/\n"
        "#EXTINF:0,Serial Experiments Lain - 2 Layer 02\n"
        "http://127.0.0.1:8000/v/2.m3u8"
    )


# ---------- generate_m3u_from_videos ----------


def test_generate_m3u_from_videos_empty() -> None:
    assert generate_m3u_from_videos([]) == "#EXTM3U"
    assert generate_m3u_from_videos([], []) == "#EXTM3U"


def test_generate_m3u_from_videos_raises_on_length_mismatch() -> None:
    v1 = Video(url="https://cdn.example.test/1.mp4", quality=1080, format="mp4")
    v2 = Video(url="https://cdn.example.test/2.mp4", quality=1080, format="mp4")

    with pytest.raises(ValueError, match="same length"):
        generate_m3u_from_videos([v1, v2], ["Only One Title"])

    with pytest.raises(ValueError, match="same length"):
        generate_m3u_from_videos([], ["Extra Title"])


def test_generate_m3u_from_videos_default_and_custom_titles() -> None:
    v1 = Video(url="https://cdn.example.test/1.mp4", quality=1080, format="mp4")
    v2 = Video(url="https://cdn.example.test/2.mp4", quality=720, format="mp4")

    default_m3u = generate_m3u_from_videos([v1, v2])
    assert default_m3u == (
        "#EXTM3U\n\n"
        "#EXTINF:0,Episode 1\n"
        "https://cdn.example.test/1.mp4\n\n"
        "#EXTINF:0,Episode 2\n"
        "https://cdn.example.test/2.mp4"
    )

    titled_m3u = generate_m3u_from_videos([v1, v2], ["Ep 01 - Start", "Ep 02 - Next"])
    assert titled_m3u == (
        "#EXTM3U\n\n"
        "#EXTINF:0,Ep 01 - Start\n"
        "https://cdn.example.test/1.mp4\n\n"
        "#EXTINF:0,Ep 02 - Next\n"
        "https://cdn.example.test/2.mp4"
    )


def test_generate_m3u_from_videos_rewrite_and_case_insensitive_vlc_headers() -> None:
    v1 = Video(
        url="https://cdn.example.test/1.m3u8",
        quality=1080,
        format="m3u8",
        headers={"user-agent": "CustomAgent/1.0", "referrer": "https://kodik.info/"},
    )
    v2 = Video(
        url="https://cdn.example.test/2.m3u8",
        quality=720,
        format="m3u8",
        headers={"Referer": "https://sibnet.ru/", "User-Agent": ""},
    )

    result = generate_m3u_from_videos(
        [v1, v2],
        ["First", "Second"],
        rewrite_video_url=lambda v: f"https://proxy.local/video?src={quote(v.url, safe='')}&q={v.quality}",
        include_vlc_headers=True,
    )

    assert result == (
        "#EXTM3U\n\n"
        "#EXTVLCOPT:http-user-agent=CustomAgent/1.0\n"
        "#EXTVLCOPT:http-referrer=https://kodik.info/\n"
        "#EXTINF:0,First\n"
        "https://proxy.local/video?src=https%3A%2F%2Fcdn.example.test%2F1.m3u8&q=1080\n\n"
        "#EXTVLCOPT:http-referrer=https://sibnet.ru/\n"
        "#EXTINF:0,Second\n"
        "https://proxy.local/video?src=https%3A%2F%2Fcdn.example.test%2F2.m3u8&q=720"
    )


def test_generate_m3u_from_videos_emits_input_slave_and_supports_rewrite_audio_url() -> None:
    v1 = Video(
        url="https://cdn.example.test/1_video.m3u8",
        quality=1080,
        format="m3u8",
        headers={"Referer": "https://dreamerscast.com/"},
        audio_url="https://cdn.example.test/1_audio.m3u8",
    )
    v2 = Video(
        url="https://cdn.example.test/2_muxed.mp4",
        quality=720,
        format="mp4",
    )

    plain = generate_m3u_from_videos([v1, v2], ["Ep 1", "Ep 2"])
    assert plain == (
        "#EXTM3U\n\n"
        "#EXTVLCOPT:input-slave=https://cdn.example.test/1_audio.m3u8\n"
        "#EXTINF:0,Ep 1\n"
        "https://cdn.example.test/1_video.m3u8\n\n"
        "#EXTINF:0,Ep 2\n"
        "https://cdn.example.test/2_muxed.mp4"
    )

    rewritten = generate_m3u_from_videos(
        [v1, v2],
        ["Ep 1", "Ep 2"],
        rewrite_video_url=lambda v: f"https://proxy.local/v?u={quote(v.url, safe='')}",
        rewrite_audio_url=lambda v: f"https://proxy.local/a?u={quote(v.audio_url or '', safe='')}",
        include_vlc_headers=True,
    )
    assert rewritten == (
        "#EXTM3U\n\n"
        "#EXTVLCOPT:http-referrer=https://dreamerscast.com/\n"
        "#EXTVLCOPT:input-slave=https://proxy.local/a?u=https%3A%2F%2Fcdn.example.test%2F1_audio.m3u8\n"
        "#EXTINF:0,Ep 1\n"
        "https://proxy.local/v?u=https%3A%2F%2Fcdn.example.test%2F1_video.m3u8\n\n"
        "#EXTINF:0,Ep 2\n"
        "https://proxy.local/v?u=https%3A%2F%2Fcdn.example.test%2F2_muxed.mp4"
    )


# ---------- End-to-End Integration: iter_playlist + generate_m3u + stream ----------


class _IntegrationProvider(BaseProvider):
    def __init__(self, client: httpx2.AsyncClient) -> None:
        super().__init__(client=client)

    async def search(self, query: str) -> list[SearchItem[Any]]:
        return []

    async def ongoing(self) -> list[OngoingItem[Any]]:
        return []

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[Any]:
        return Anime(id="lain", title="Lain")

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[Any]]:
        return [
            Episode(ordinal=1, title="Weird"),
            Episode(ordinal=2, title="Girls"),
        ]

    async def get_sources(self, episode: Episode[Any]) -> list[Source[Any]]:
        if episode.ordinal == 1:
            return [Source(title="AniDUB", url="https://kodik.info/seria/1/h1/720p")]
        return [Source(title="AniDUB", url="https://kodik.biz/seria/2/h2/720p")]

    async def get_videos(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        assert isinstance(source, Source)
        if source.url and "kodik.info" in source.url:
            return [
                Video(
                    url="https://origin.example.test/hls/ep1/master.m3u8",
                    quality=1080,
                    format="m3u8",
                    headers={"Referer": "https://kodik.info/", "User-Agent": "AniCli/2.0"},
                )
            ]
        return [
            Video(
                url="https://origin.example.test/hls/ep2/master.m3u8",
                quality=720,
                format="m3u8",
                headers={"Referer": "https://kodik.biz/", "User-Agent": "AniCli/2.0"},
            )
        ]


async def test_end_to_end_iter_playlist_generate_m3u_and_reverse_proxy_stream() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == "https://origin.example.test/hls/ep1/master.m3u8":
            assert request.headers.get("Referer") == "https://kodik.info/"
            assert request.headers.get("User-Agent") == "AniCli/2.0"
            return httpx2.Response(
                302,
                headers={"Location": "https://edge.cdn.example.test/ep1/1080/index.m3u8"},
            )
        if str(request.url) == "https://edge.cdn.example.test/ep1/1080/index.m3u8":
            return httpx2.Response(
                200,
                text='#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\nseg-01.ts\n',
            )
        return httpx2.Response(404)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        provider = _IntegrationProvider(client=client)
        anime = await provider.get_anime("lain")
        episodes = await provider.get_episodes(anime)
        first_sources = await provider.get_sources(episodes[0])
        first_videos = await provider.get_videos(first_sources[0])

        playlist_items = [
            item
            async for item in iter_playlist(
                provider,
                episodes,
                anime=anime,
                reference_source=first_sources[0],
                reference_video=first_videos[0],
            )
        ]

        assert len(playlist_items) == 2
        assert [item.video.quality for item in playlist_items] == [1080, 720]

        m3u_text = generate_m3u(
            playlist_items,
            rewrite_item_url=lambda item: f"http://127.0.0.1:9000/stream/{item.episode.ordinal}.m3u8",
            include_vlc_headers=True,
        )
        assert "#EXTVLCOPT:http-user-agent=AniCli/2.0" in m3u_text
        assert "#EXTVLCOPT:http-referrer=https://kodik.info/" in m3u_text
        assert "http://127.0.0.1:9000/stream/1.m3u8" in m3u_text
        assert "http://127.0.0.1:9000/stream/2.m3u8" in m3u_text

        proxy_resp: ProxyResponse = await stream(
            playlist_items[0].video,
            client,
            url_rewriter=lambda u: f"http://127.0.0.1:9000/seg?u={quote(u, safe='')}",
        )
        body = (await _collect_proxy_bytes(proxy_resp)).decode("utf-8")

    assert proxy_resp.status_code == 200
    assert proxy_resp.headers["Content-Type"] == "application/vnd.apple.mpegurl"
    assert (
        '#EXT-X-MAP:URI="http://127.0.0.1:9000/seg?u=https%3A%2F%2Fedge.cdn.example.test%2Fep1%2F1080%2Finit.mp4"'
        in body
    )
    assert "http://127.0.0.1:9000/seg?u=https%3A%2F%2Fedge.cdn.example.test%2Fep1%2F1080%2Fseg-01.ts" in body


async def _collect_proxy_bytes(resp: ProxyResponse) -> bytes:
    chunks: list[bytes] = []
    async for chunk in resp.content:
        chunks.append(chunk)
    return b"".join(chunks)
