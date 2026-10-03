from __future__ import annotations

import json
from dataclasses import asdict
from unittest.mock import MagicMock

import httpx
import pytest

from anicli_api._http import ANUBIS_CHALLENGE_MARKERS, DDOSServerDetectError
from anicli_api.v2.client import (
    AsyncClientSession,
    BaseAsyncHTTPClient,
    BaseHTTPClient,
    ClientSession,
    raise_for_status,
)
from anicli_api.v2.exceptions import (
    AnicliError,
    ContentNotFoundError,
    DetachedEntityError,
    GeoblockedError,
    ParseError,
    PlayerError,
    ProtectionBlockError,
    SourceError,
    UnsupportedFeatureError,
)
from anicli_api.v2.models import Media, MediaStream
from anicli_api.v2.typing import (
    AnimeExtra,
    MediaExtra,
    MediaStreamExtra,
    SourceContext,
)


def test_media_stream_creation_and_properties():
    stream = MediaStream(
        url="https://example.com/video.m3u8",
        quality=720,
        format="m3u8",
        headers={"referer": "https://example.com/"},
        extra={"resolution": "1280x720"},
    )
    assert stream.url == "https://example.com/video.m3u8"
    assert stream.quality == 720
    assert stream.format == "m3u8"
    assert stream.type == "m3u8"
    assert stream.headers == {"referer": "https://example.com/"}
    assert stream.extra == {"resolution": "1280x720"}
    assert "[720p] (m3u8)" in str(stream)


def test_media_stream_audio_representation():
    stream = MediaStream(
        url="https://example.com/audio.mp3",
        quality=0,
        format="audio",
    )
    assert "[audio] (audio)" in str(stream)


def test_media_stream_dict_and_json_serialization():
    stream = MediaStream(
        url="https://example.com/video.mp4",
        quality=1080,
        format="mp4",
        headers={"User-Agent": "test-agent"},
        extra={"codec": "h264"},
    )
    data = stream.to_dict()
    assert data == {
        "url": "https://example.com/video.mp4",
        "quality": 1080,
        "format": "mp4",
        "headers": {"User-Agent": "test-agent"},
        "extra": {"codec": "h264"},
    }

    # Verify standard dataclass asdict
    assert asdict(stream) == data

    # Verify JSON serialization
    json_str = stream.to_json()
    assert json.loads(json_str) == data

    # Round-trip deserialization
    recreated = MediaStream.from_dict(data)
    assert recreated == stream

    recreated_from_json = MediaStream.from_json(json_str)
    assert recreated_from_json == stream


def test_media_creation_defaults_and_helpers():
    media = Media()
    assert media.streams == []
    assert media.headers == {}
    assert media.extra == {}
    assert len(media) == 0
    assert list(media) == []
    assert media.best is None
    assert media.get_stream(720) is None


def test_media_iteration_indexing_and_best():
    s1 = MediaStream(url="https://example.com/360.m3u8", quality=360, format="m3u8")
    s2 = MediaStream(url="https://example.com/720.m3u8", quality=720, format="m3u8")
    s3 = MediaStream(url="https://example.com/1080.m3u8", quality=1080, format="m3u8")

    media = Media(streams=[s1, s2, s3], headers={"Referer": "https://example.com/"})
    assert len(media) == 3
    assert media[0] == s1
    assert media[2] == s3
    assert list(media) == [s1, s2, s3]
    assert media.best == s3
    assert media.get_stream(quality=720) == s2
    assert media.get_stream(format="m3u8") == s1
    assert media.get_stream(quality=480) is None


def test_media_dict_and_json_serialization():
    s1 = MediaStream(url="https://example.com/360.mp4", quality=360, format="mp4")
    s2 = MediaStream(url="https://example.com/720.mp4", quality=720, format="mp4")
    media = Media(
        streams=[s1, s2],
        headers={"referer": "https://example.com"},
        extra={"subtitles": [{"lang": "ru", "url": "https://example.com/sub.vtt"}]},
    )

    data = media.to_dict()
    assert data["headers"] == {"referer": "https://example.com"}
    assert len(data["streams"]) == 2
    assert data["streams"][0]["quality"] == 360
    assert data["streams"][1]["quality"] == 720
    assert data["extra"]["subtitles"][0]["lang"] == "ru"

    # Dataclass asdict equality
    assert asdict(media) == data

    # Clean JSON serialization
    json_str = media.to_json()
    assert json.loads(json_str) == data

    # Round trip deserialization
    recreated = Media.from_dict(data)
    assert recreated.headers == media.headers
    assert len(recreated.streams) == 2
    assert recreated.streams[0] == s1
    assert recreated.streams[1] == s2

    from_json_recreated = Media.from_json(json_str)
    assert from_json_recreated.headers == media.headers
    assert from_json_recreated.streams == media.streams


def test_typing_definitions():
    ctx: SourceContext = {
        "referer": "https://animego.me/",
        "origin": "https://animego.me",
        "user_agent": "Custom/1.0",
        "cookies": {"session": "abc"},
        "vk_id": "12345",
        "headers": {"X-Custom": "val"},
        "extra": {"key": "val"},
    }
    assert ctx["referer"] == "https://animego.me/"

    m_extra: MediaExtra = {
        "intro": (12, 90),
        "outro": [1200, 1290],
        "thumbnails": "https://example.com/thumb.jpg",
    }
    assert m_extra["intro"] == (12, 90)

    s_extra: MediaStreamExtra = {
        "resolution": "1920x1080",
        "bandwidth": 2500000,
        "fps": 60,
    }
    assert s_extra["bandwidth"] == 2500000

    a_extra: AnimeExtra = {
        "shikimori_id": 356,
        "rating": 8.5,
        "genres": ["Action", "Fantasy"],
    }
    assert a_extra["shikimori_id"] == 356


def test_exceptions_hierarchy():
    assert issubclass(SourceError, AnicliError)
    assert issubclass(PlayerError, AnicliError)
    assert issubclass(ContentNotFoundError, AnicliError)
    assert issubclass(GeoblockedError, AnicliError)
    assert issubclass(ProtectionBlockError, AnicliError)
    assert issubclass(ParseError, AnicliError)
    assert issubclass(DetachedEntityError, AnicliError)
    assert issubclass(UnsupportedFeatureError, AnicliError)


def test_exceptions_payloads_and_messages():
    err_source = SourceError("Failed request", url="https://example.com/api", status_code=500, source="animevost")
    assert err_source.url == "https://example.com/api"
    assert err_source.status_code == 500
    assert err_source.source == "animevost"
    assert str(err_source) == "Failed request"

    err_player = PlayerError("Kodik failure", url="https://kodik.info", player="kodik")
    assert err_player.player == "kodik"
    assert err_player.url == "https://kodik.info"

    err_not_found = ContentNotFoundError("Episode missing", url="https://example.com/ep/1", status_code=404)
    assert err_not_found.status_code == 404

    err_geo = GeoblockedError("Region blocked", url="https://example.com", status_code=451, region="RU")
    assert err_geo.region == "RU"
    assert err_geo.status_code == 451

    err_protect = ProtectionBlockError("Blocked by cloudflare", url="https://example.com", status_code=403, service="cloudflare")
    assert err_protect.service == "cloudflare"

    err_parse = ParseError("Invalid JSON", url="https://example.com/data", payload="<html>")
    assert err_parse.payload == "<html>"

    err_detached = DetachedEntityError()
    assert "detached" in str(err_detached).lower()

    err_unsupported = UnsupportedFeatureError("Shikimori resolution not supported")
    assert "Shikimori" in str(err_unsupported)


def test_client_session_lifecycle_and_ownership():
    # Managed client (owns client)
    session = ClientSession()
    assert session._owns_client is True
    assert not session.is_closed
    session.close()
    assert session.is_closed

    # Context manager
    with ClientSession() as s:
        assert not s.is_closed
    assert s.is_closed

    # Borrowed client (does not own client)
    raw_client = httpx.Client()
    session_borrowed = ClientSession(client=raw_client)
    assert session_borrowed._owns_client is False
    session_borrowed.close()
    assert not raw_client.is_closed  # Raw client must remain open!
    raw_client.close()


@pytest.mark.asyncio
async def test_async_client_session_lifecycle_and_ownership():
    # Managed client
    session = AsyncClientSession()
    assert session._owns_client is True
    assert not session.is_closed
    await session.aclose()
    assert session.is_closed

    # Context manager
    async with AsyncClientSession() as s:
        assert not s.is_closed
    assert s.is_closed

    # Borrowed client
    raw_async = httpx.AsyncClient()
    session_borrowed = AsyncClientSession(client=raw_async)
    assert session_borrowed._owns_client is False
    await session_borrowed.aclose()
    assert not raw_async.is_closed
    await raw_async.aclose()


def test_client_session_custom_headers_non_mutating():
    raw_client = httpx.Client(headers={"Base": "1"})
    session = ClientSession(client=raw_client, headers={"Custom": "2"})

    req_kwargs = session._prepare_kwargs({"headers": {"Call": "3"}})
    assert req_kwargs["headers"] == {"Custom": "2", "Call": "3"}
    # Verify raw client headers was never mutated
    assert "Custom" not in raw_client.headers
    raw_client.close()


def test_injected_client_default_headers_not_wiped():
    raw_client = httpx.Client(headers={"Authorization": "Bearer 123"})
    session = ClientSession(client=raw_client)
    # When caller passes no headers and session has no headers, "headers" should not be set to {}
    prepared = session._prepare_kwargs({})
    assert "headers" not in prepared

    prepared_none = session._prepare_kwargs({"headers": None})
    assert "headers" not in prepared_none

    # When caller passes headers, they should be present
    prepared_call = session._prepare_kwargs({"headers": {"X-Custom": "val"}})
    assert prepared_call["headers"] == {"X-Custom": "val"}
    raw_client.close()

    raw_async = httpx.AsyncClient(headers={"Authorization": "Bearer 123"})
    async_session = AsyncClientSession(client=raw_async)
    prepared_async = async_session._prepare_kwargs({})
    assert "headers" not in prepared_async


def test_client_session_error_translation_ddos_and_transport():
    mock_client = MagicMock(spec=httpx.Client)
    mock_client.request.side_effect = DDOSServerDetectError("ddos detected")

    session = ClientSession(client=mock_client)
    with pytest.raises(ProtectionBlockError) as exc_info:
        session.get("https://example.com")
    assert "ddos" in str(exc_info.value).lower()

    # Transport error
    mock_client.request.side_effect = httpx.ConnectError("Connection refused")
    with pytest.raises(SourceError) as exc_info:
        session.get("https://example.com")
    assert "Transport error" in str(exc_info.value)

    # Timeout error
    mock_client.request.side_effect = httpx.ReadTimeout("Read timed out")
    with pytest.raises(SourceError) as exc_info:
        session.get("https://example.com")
    assert "Timeout" in str(exc_info.value)


def test_raise_for_status_mappings():
    # 200 OK
    resp_200 = httpx.Response(200, request=httpx.Request("GET", "https://example.com"))
    raise_for_status(resp_200)  # Should not raise

    # 404 Not Found
    resp_404 = httpx.Response(404, request=httpx.Request("GET", "https://example.com/notfound"))
    with pytest.raises(ContentNotFoundError) as exc_info:
        raise_for_status(resp_404)
    assert exc_info.value.status_code == 404

    # 451 Geoblocked
    resp_451 = httpx.Response(451, request=httpx.Request("GET", "https://example.com/blocked"))
    with pytest.raises(GeoblockedError) as exc_info:
        raise_for_status(resp_451)
    assert exc_info.value.status_code == 451

    # 403 with Geoblock text
    resp_geo_text = httpx.Response(
        403,
        text="Доступ ограничен для вашей страны",
        request=httpx.Request("GET", "https://example.com/geo"),
    )
    with pytest.raises(GeoblockedError):
        raise_for_status(resp_geo_text)

    # 403 with Cloudflare
    resp_cf = httpx.Response(
        403,
        headers={"Server": "cloudflare"},
        request=httpx.Request("GET", "https://example.com/cf"),
    )
    with pytest.raises(ProtectionBlockError) as exc_info:
        raise_for_status(resp_cf)
    assert exc_info.value.service == "cloudflare"

    # 200 with unbypassed Anubis challenge markers
    anubis_html = f"<html><body><script {ANUBIS_CHALLENGE_MARKERS[0]}></script><script {ANUBIS_CHALLENGE_MARKERS[1]}></script></body></html>"
    resp_anubis = httpx.Response(
        200,
        headers={"Content-Type": "text/html"},
        text=anubis_html,
        request=httpx.Request("GET", "https://example.com/anubis"),
    )
    with pytest.raises(ProtectionBlockError) as exc_info:
        raise_for_status(resp_anubis)
    assert exc_info.value.service == "anubis"

    # Generic 500
    resp_500 = httpx.Response(500, request=httpx.Request("GET", "https://example.com/server_err"))
    with pytest.raises(SourceError) as exc_info:
        raise_for_status(resp_500)
    assert exc_info.value.status_code == 500


def test_base_client_aliases():
    assert BaseHTTPClient is ClientSession
    assert BaseAsyncHTTPClient is AsyncClientSession
