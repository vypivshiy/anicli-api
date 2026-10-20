from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Optional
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
from anicli_api.v2 import exceptions
from anicli_api.v2.exceptions import (
    AnicliError,
    ContentNotFoundError,
    GeoblockedError,
    ParseError,
    PlayerError,
    ProtectionBlockError,
    ProviderError,
    ProviderNotFoundError,
    SourceError,
    SourceNotFoundError,
    UnsupportedFeatureError,
)
from anicli_api.v2.models import (
    Anime,
    BaseDTO,
    Episode,
    Media,
    MediaFormat,
    MediaStream,
    OngoingResult,
    SearchResult,
    Source,
    Video,
    Videos,
)
from anicli_api.v2.typing import (
    AnimeExtra,
    MediaExtra,
    MediaStreamExtra,
    SourceContext,
)


# ==========================================
# BaseDTO Generic Introspection Tests
# ==========================================


def test_base_dto_zero_fields():
    """Verify BaseDTO defines no dataclass fields directly to prevent inheritance conflicts."""
    assert not hasattr(BaseDTO, "__dataclass_fields__")


@dataclass
class _ChildDTO(BaseDTO):
    name: str
    score: int = 10


@dataclass
class _ParentDTO(BaseDTO):
    title: str
    child: Optional[_ChildDTO] = None
    children: list[_ChildDTO] = field(default_factory=list)
    tags: dict[str, Any] = field(default_factory=dict)


def test_base_dto_nested_serialization_roundtrip():
    child1 = _ChildDTO(name="Child 1", score=99)
    child2 = _ChildDTO(name="Child 2", score=42)
    parent = _ParentDTO(
        title="Parent Title",
        child=child1,
        children=[child1, child2],
        tags={"featured": True, "stars": 5},
    )

    data = parent.to_dict()
    assert data == {
        "title": "Parent Title",
        "child": {"name": "Child 1", "score": 99},
        "children": [
            {"name": "Child 1", "score": 99},
            {"name": "Child 2", "score": 42},
        ],
        "tags": {"featured": True, "stars": 5},
    }

    # JSON serialization
    json_str = parent.to_json()
    assert json.loads(json_str) == data

    # Deserialization from dict
    restored = _ParentDTO.from_dict(data)
    assert restored == parent
    assert isinstance(restored.child, _ChildDTO)
    assert all(isinstance(c, _ChildDTO) for c in restored.children)

    # Deserialization from JSON
    restored_json = _ParentDTO.from_json(json_str)
    assert restored_json == parent


def test_base_dto_from_dict_ignores_unknown_keys():
    data = {
        "title": "Clean Title",
        "child": {"name": "Sub", "score": 10, "unknown_sub_field": 123},
        "unknown_root_field": "ignored",
        "_client": "ignored_client",
    }
    restored = _ParentDTO.from_dict(data)
    assert restored.title == "Clean Title"
    assert restored.child == _ChildDTO(name="Sub", score=10)
    assert not hasattr(restored, "unknown_root_field")
    assert not hasattr(restored, "_client")


def test_base_dto_from_dict_defaults_and_errors():
    # Uses default for score
    child = _ChildDTO.from_dict({"name": "Solo"})
    assert child.name == "Solo"
    assert child.score == 10

    # Missing required argument raises TypeError
    with pytest.raises(TypeError):
        _ChildDTO.from_dict({})

    # Non-dict argument raises TypeError
    with pytest.raises(TypeError):
        _ChildDTO.from_dict(["not", "a", "dict"])  # type: ignore[arg-type]


# ==========================================
# Pure DTO Model Tests
# ==========================================


def test_search_result_dto():
    res = SearchResult(
        id="anime-123",
        title="Steins;Gate",
        url="https://example.com/anime/steins-gate",
        thumbnail="https://example.com/thumb.jpg",
        description="Time travel mystery",
        extra={"year": 2011},
    )
    assert res.id == "anime-123"
    assert res.title == "Steins;Gate"
    assert res.url == "https://example.com/anime/steins-gate"
    assert res.thumbnail == "https://example.com/thumb.jpg"
    assert res.description == "Time travel mystery"
    assert res.extra == {"year": 2011}
    assert str(res) == "Steins;Gate"

    # Verify Active Record removal
    assert not hasattr(res, "_client")
    assert not hasattr(res, "get_anime")

    # Roundtrip serialization
    data = res.to_dict()
    assert asdict(res) == data
    restored = SearchResult.from_dict(data)
    assert restored == res
    assert SearchResult.from_json(res.to_json()) == res


def test_ongoing_result_dto():
    ongoing = OngoingResult(
        id="ongoing-456",
        title="Frieren",
        url="https://example.com/anime/frieren",
    )
    assert ongoing.id == "ongoing-456"
    assert ongoing.title == "Frieren"
    assert ongoing.thumbnail is None
    assert ongoing.description is None
    assert ongoing.extra == {}
    assert str(ongoing) == "Frieren"

    # Verify Active Record removal
    assert not hasattr(ongoing, "_client")
    assert not hasattr(ongoing, "get_anime")

    # Roundtrip serialization
    data = ongoing.to_dict()
    assert OngoingResult.from_dict(data) == ongoing
    assert OngoingResult.from_json(ongoing.to_json()) == ongoing


def test_anime_dto():
    anime = Anime(
        id="title-789",
        title="Fullmetal Alchemist",
        url="https://example.com/anime/fma",
        thumbnail="https://example.com/fma.jpg",
        description="Two brothers search for Philosopher's stone",
        genres=["Action", "Adventure", "Drama"],
        extra={"rating": 9.1},
    )
    assert anime.id == "title-789"
    assert anime.title == "Fullmetal Alchemist"
    assert anime.genres == ["Action", "Adventure", "Drama"]
    assert anime.extra == {"rating": 9.1}
    assert str(anime) == "Fullmetal Alchemist"

    # Verify Active Record removal
    assert not hasattr(anime, "_client")
    assert not hasattr(anime, "get_episodes")

    # Roundtrip serialization
    data = anime.to_dict()
    assert Anime.from_dict(data) == anime
    assert Anime.from_json(anime.to_json()) == anime


def test_episode_dto():
    ep = Episode(
        id="ep-1",
        title="To You, in 2000 Years",
        ordinal=1,
        anime_id="title-789",
        extra={"duration": 1420},
    )
    assert ep.id == "ep-1"
    assert ep.title == "To You, in 2000 Years"
    assert ep.ordinal == 1
    assert ep.anime_id == "title-789"
    assert ep.extra == {"duration": 1420}
    assert str(ep) == "[1] To You, in 2000 Years"

    # Verify Active Record removal
    assert not hasattr(ep, "_client")
    assert not hasattr(ep, "get_sources")

    # Roundtrip serialization
    data = ep.to_dict()
    assert Episode.from_dict(data) == ep
    assert Episode.from_json(ep.to_json()) == ep


def test_source_dto():
    src = Source(
        id="src-1",
        title="Kodik (Sub)",
        url="https://kodik.info/seria/123/456/720p",
        episode_id="ep-1",
        context={"referer": "https://animego.me/", "headers": {"User-Agent": "test"}},
        extra={"translation_id": 610},
    )
    assert src.id == "src-1"
    assert src.title == "Kodik (Sub)"
    assert src.url == "https://kodik.info/seria/123/456/720p"
    assert src.episode_id == "ep-1"
    assert src.context == {"referer": "https://animego.me/", "headers": {"User-Agent": "test"}}
    assert src.extra == {"translation_id": 610}
    assert str(src) == "[Kodik (Sub)] https://kodik.info/seria/123/456/720p"

    # Verify Active Record removal
    assert not hasattr(src, "_client")
    assert not hasattr(src, "get_media")

    # Roundtrip serialization
    data = src.to_dict()
    assert Source.from_dict(data) == src
    assert Source.from_json(src.to_json()) == src


def test_video_dto_creation_and_properties():
    video = Video(
        url="https://example.com/video.m3u8",
        quality=720,
        format="m3u8",
        headers={"referer": "https://example.com/"},
        extra={"resolution": "1280x720"},
    )
    assert video.url == "https://example.com/video.m3u8"
    assert video.quality == 720
    assert video.format == "m3u8"
    assert video.type == "m3u8"  # Backward compatibility alias
    assert video.headers == {"referer": "https://example.com/"}
    assert video.extra == {"resolution": "1280x720"}
    assert "[720p] (m3u8)" in str(video)

    # Audio stream representation
    audio = Video(url="https://example.com/audio.mp3", quality=0, format="audio")
    assert "[audio] (audio)" in str(audio)

    # MediaStream backward compatibility alias
    assert MediaStream is Video
    assert MediaFormat is not None


def test_video_serialization_and_legacy_type():
    video = Video(
        url="https://example.com/video.mp4",
        quality=1080,
        format="mp4",
        headers={"User-Agent": "test-agent"},
        extra={"codec": "h264"},
    )
    data = video.to_dict()
    assert data == {
        "url": "https://example.com/video.mp4",
        "quality": 1080,
        "format": "mp4",
        "headers": {"User-Agent": "test-agent"},
        "extra": {"codec": "h264"},
    }
    assert asdict(video) == data
    assert Video.from_dict(data) == video
    assert Video.from_json(video.to_json()) == video

    # Legacy dictionary with 'type' key instead of 'format'
    legacy_data = {
        "url": "https://example.com/video.mp4",
        "quality": 1080,
        "type": "mp4",
    }
    restored_legacy = Video.from_dict(legacy_data)
    assert restored_legacy.url == "https://example.com/video.mp4"
    assert restored_legacy.quality == 1080
    assert restored_legacy.format == "mp4"


# ==========================================
# Videos Sequence Container Tests
# ==========================================


def test_videos_container_sequence_compliance():
    assert issubclass(Videos, Sequence)

    videos = Videos()
    assert len(videos) == 0
    assert list(videos) == []
    assert videos.headers == {}
    assert videos.player is None
    assert videos.extra == {}
    assert videos.best is None
    assert videos.worst is None
    assert videos.get(720) is None


def test_videos_container_operations_and_properties():
    v1 = Video(url="https://example.com/360.mp4", quality=360, format="mp4")
    v2 = Video(url="https://example.com/720.m3u8", quality=720, format="m3u8")
    v3 = Video(url="https://example.com/1080.mp4", quality=1080, format="mp4")

    videos = Videos(
        [v1, v2, v3],
        headers={"Referer": "https://example.com/"},
        player="kodik",
    )

    # Sequence operations
    assert len(videos) == 3
    assert videos[0] == v1
    assert videos[2] == v3
    assert list(videos) == [v1, v2, v3]
    assert v2 in videos
    assert Video(url="other", quality=0, format="mp4") not in videos

    # Slicing returns a Videos container preserving headers & player
    sliced = videos[1:]
    assert isinstance(sliced, Videos)
    assert len(sliced) == 2
    assert sliced[0] == v2
    assert sliced[1] == v3
    assert sliced.headers == {"Referer": "https://example.com/"}
    assert sliced.player == "kodik"

    # Properties and filtering
    assert videos.best == v3
    assert videos.worst == v1
    assert videos.get(720) == v2
    assert videos.get(format="m3u8") == v2
    assert videos.get(1080, "mp4") == v3
    assert videos.get(480) is None
    assert videos.get_stream(720) == v2  # Legacy alias

    # Compatibility properties
    assert videos.items == [v1, v2, v3]
    assert videos.streams == [v1, v2, v3]
    assert videos.headers == {"Referer": "https://example.com/"}
    assert videos.player == "kodik"

    # Equality
    assert videos == Videos([v1, v2, v3], headers={"Referer": "https://example.com/"}, player="kodik")
    assert videos == [v1, v2, v3]


def test_videos_container_serialization_and_legacy_streams():
    v1 = Video(url="https://example.com/360.mp4", quality=360, format="mp4")
    v2 = Video(url="https://example.com/720.mp4", quality=720, format="mp4")
    videos = Videos(
        [v1, v2],
        headers={"referer": "https://example.com"},
        player="animevost",
        extra={"subtitles": [{"lang": "ru", "url": "https://example.com/sub.vtt"}]},
    )

    data = videos.to_dict()
    assert data["headers"] == {"referer": "https://example.com"}
    assert data["player"] == "animevost"
    assert len(data["items"]) == 2
    assert data["items"][0]["quality"] == 360
    assert data["items"][1]["quality"] == 720
    assert data["extra"]["subtitles"][0]["lang"] == "ru"

    # Round trip
    restored = Videos.from_dict(data)
    assert restored == videos
    assert Videos.from_json(videos.to_json()) == videos

    # Legacy dictionary containing 'streams' instead of 'items'
    legacy_data = {
        "streams": [v1.to_dict(), v2.to_dict()],
        "headers": {"referer": "https://example.com"},
    }
    restored_legacy = Videos.from_dict(legacy_data)
    assert len(restored_legacy) == 2
    assert restored_legacy[0] == v1
    assert restored_legacy[1] == v2

    # Media backward compatibility alias
    assert Media is Videos


# ==========================================
# Exception Hierarchy and Payload Tests
# ==========================================


def test_exceptions_hierarchy():
    assert issubclass(ProviderError, AnicliError)
    assert SourceError is ProviderError
    assert issubclass(ProviderNotFoundError, ProviderError)
    assert SourceNotFoundError is ProviderNotFoundError
    assert issubclass(PlayerError, AnicliError)
    assert issubclass(ContentNotFoundError, AnicliError)
    assert issubclass(GeoblockedError, AnicliError)
    assert issubclass(ProtectionBlockError, AnicliError)
    assert issubclass(ParseError, AnicliError)
    assert issubclass(UnsupportedFeatureError, AnicliError)

    # Verify DetachedEntityError was completely removed
    assert not hasattr(exceptions, "DetachedEntityError")


def test_exceptions_payloads_and_messages():
    err_prov = ProviderError("Failed request", url="https://example.com/api", status_code=500, provider="animevost")
    assert err_prov.url == "https://example.com/api"
    assert err_prov.status_code == 500
    assert err_prov.provider == "animevost"
    assert err_prov.source == "animevost"  # Synchronized alias
    assert str(err_prov) == "Failed request"

    err_source = SourceError("Source fail", source="animego")
    assert err_source.source == "animego"
    assert err_source.provider == "animego"

    err_not_found_prov = ProviderNotFoundError("Provider missing", provider="unknown")
    assert err_not_found_prov.provider == "unknown"
    assert isinstance(err_not_found_prov, KeyError)

    err_player = PlayerError("Kodik failure", url="https://kodik.info", player="kodik")
    assert err_player.player == "kodik"
    assert err_player.url == "https://kodik.info"

    err_not_found = ContentNotFoundError("Episode missing", url="https://example.com/ep/1", status_code=404)
    assert err_not_found.status_code == 404

    err_geo = GeoblockedError("Region blocked", url="https://example.com", status_code=451, region="RU")
    assert err_geo.region == "RU"
    assert err_geo.status_code == 451

    err_protect = ProtectionBlockError(
        "Blocked by cloudflare", url="https://example.com", status_code=403, service="cloudflare"
    )
    assert err_protect.service == "cloudflare"

    err_parse = ParseError("Invalid JSON", url="https://example.com/data", payload="<html>")
    assert err_parse.payload == "<html>"

    err_unsupported = UnsupportedFeatureError("Shikimori resolution not supported")
    assert "Shikimori" in str(err_unsupported)


# ==========================================
# Typing and Client Session Tests
# ==========================================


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
    anubis_html = (
        f"<html><body><script {ANUBIS_CHALLENGE_MARKERS[0]}></script>"
        f"<script {ANUBIS_CHALLENGE_MARKERS[1]}></script></body></html>"
    )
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


def test_dtos_are_frozen():
    import dataclasses

    sr = SearchResult(id="1", title="T", url="U")
    with pytest.raises(dataclasses.FrozenInstanceError):
        sr.title = "Mutated"  # type: ignore[misc]
    replaced_sr = dataclasses.replace(sr, title="Updated")
    assert replaced_sr.title == "Updated"
    assert sr.title == "T"

    ong = OngoingResult(id="2", title="T2", url="U2")
    with pytest.raises(dataclasses.FrozenInstanceError):
        ong.title = "Mutated"  # type: ignore[misc]
    replaced_ong = dataclasses.replace(ong, title="Updated")
    assert replaced_ong.title == "Updated"

    anime = Anime(id="3", title="T3", url="U3")
    with pytest.raises(dataclasses.FrozenInstanceError):
        anime.title = "Mutated"  # type: ignore[misc]
    replaced_anime = dataclasses.replace(anime, genres=["Action"])
    assert replaced_anime.genres == ["Action"]

    ep = Episode(id="4", title="T4", ordinal=1)
    with pytest.raises(dataclasses.FrozenInstanceError):
        ep.ordinal = 2  # type: ignore[misc]
    replaced_ep = dataclasses.replace(ep, ordinal=2)
    assert replaced_ep.ordinal == 2

    src = Source(id="5", title="T5", url="U5")
    with pytest.raises(dataclasses.FrozenInstanceError):
        src.url = "Mutated"  # type: ignore[misc]
    replaced_src = dataclasses.replace(src, title="NewTitle")
    assert replaced_src.title == "NewTitle"

    v = Video(url="U6", quality=720, format="mp4")
    with pytest.raises(dataclasses.FrozenInstanceError):
        v.quality = 1080  # type: ignore[misc]
    replaced_v = dataclasses.replace(v, quality=1080)
    assert replaced_v.quality == 1080


def test_base_provider_extract_id_always_returns_str():
    from anicli_api.v2.source.base import BaseProvider

    class DummyProvider(BaseProvider):
        async def search(self, query: str, page: int = 1):
            return []

        async def get_anime(self, target: Any):
            raise NotImplementedError

        async def get_episodes(self, target: Any):
            return []

        async def get_sources(self, target: Any):
            return []

    p = DummyProvider(http=MagicMock())
    assert p.extract_id(12345) == "12345"
    assert isinstance(p.extract_id(12345), str)
    assert p.extract_id({"id": 6789}) == "6789"
    assert isinstance(p.extract_id({"id": 6789}), str)
    assert p.extract_id("https://site.org/anime/42-title.html") == "42"
    assert isinstance(p.extract_id("https://site.org/anime/42-title.html"), str)
    assert p.extract_id(SearchResult(id="999", title="T", url="U")) == "999"
    assert isinstance(p.extract_id(SearchResult(id="999", title="T", url="U")), str)
