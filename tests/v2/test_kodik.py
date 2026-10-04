from __future__ import annotations

import socket

import httpx
import pytest

from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    GeoblockedError,
    ParseError,
    PlayerError,
    ProtectionBlockError,
)
from anicli_api.v2.models import Media
from anicli_api.v2.player.base import BasePlayerExtractor
from anicli_api.v2.player.kodik import Kodik
from anicli_api.v2.player.registry import PlayerRegistry, default_registry

MOCK_HTML_PAGE = """
<html>
<head>
    <script type="text/javascript" src="/assets/js/player.min.js"></script>
</head>
<body>
    <script>
    var urlParams = '{"d": "kodikplayer.com", "d_sign": "ds", "pd": "pd", "pd_sign": "pds", "ref": "ref", "ref_sign": "refs", "advert_debug": false, "min_age": 18, "first_url": false}';
    var domain = "kodikplayer.com";
    var d_sign = "ds";
    var pd = "pd";
    var pd_sign = "pds";
    var ref = "ref";
    var ref_sign = "refs";
    vInfo.type = "seria";
    vInfo.hash = "hash123";
    vInfo.id = "123";
    </script>
</body>
</html>
"""

MOCK_JS_SCRIPT = '$.ajax({ url: atob("L2Z0b3I=") });'  # L2Z0b3I= -> /ftor


def test_kodik_url_rules():
    valid_urls = [
        "https://kodikplayer.com/seria/212154/fd2a2c60ef1244f8216699c71718cfc5/720p",
        "https://kodik.info/serial/12345/abcdef12345/480p",
        "https://kodik.info/season/12345/abcdef12345/360p",
        "https://kodik.info/video/12345/abcdef12345/1080p",
        "https://kodik.info/film/12345/abcdef12345/720p",
        "//kodikplayer.com/seria/212154/fd2a2c60ef1244f8216699c71718cfc5/720p",
        "https://kodikplayer.com/seria/212154/fd2a2c60ef1244f8216699c71718cfc5/720p?translations=false&min_age=18",
    ]
    for url in valid_urls:
        assert Kodik.matches_url(url), f"Failed to match valid url: {url}"
        assert Kodik == url

    invalid_urls = [
        "https://anilibria.tv/release/some-title.html",
        "https://kodik.info/random/12345/abcdef12345/720p",
        "https://kodik.info/seria/notanumber/abc/720p",
        "https://kodikplayer.com/seria/12345/abc",
        "ftp://kodik.info/seria/12345/abcdef/720p",
        "https://ex.co/seria/12345/abcdef/720p",
    ]
    for url in invalid_urls:
        assert not Kodik.matches_url(url), f"Should not match invalid url: {url}"
        assert not (Kodik == url)

    # Test URL normalization
    assert (
        Kodik.normalize_url("//kodikplayer.com/seria/1/a/720p")
        == "https://kodikplayer.com/seria/1/a/720p"
    )


def test_hybrid_method_abstract_class_behavior():
    with pytest.raises(TypeError) as exc_info:
        BasePlayerExtractor.extract("https://kodikplayer.com/seria/1/a/720p")
    assert "abstract class" in str(exc_info.value)
    assert "BasePlayerExtractor" in str(exc_info.value)


@pytest.mark.asyncio
async def test_hybrid_method_abstract_class_async_behavior():
    with pytest.raises(TypeError) as exc_info:
        await BasePlayerExtractor.async_extract("https://kodikplayer.com/seria/1/a/720p")
    assert "abstract class" in str(exc_info.value)
    assert "BasePlayerExtractor" in str(exc_info.value)


def test_player_registry():
    # Verify Kodik in default registry
    resolved = default_registry.resolve("https://kodikplayer.com/seria/123/abc/720p")
    assert resolved is Kodik

    with pytest.raises(PlayerError) as exc_info:
        default_registry.resolve("https://unknown-player.com/video/123")
    assert "No player extractor found" in str(exc_info.value)

    # Test custom registry
    reg = PlayerRegistry()

    class CustomPlayer(BasePlayerExtractor):
        URL_RULE = r"https://customplayer\.org/play/\d+"

        def _extract(self, url: str, *, context=None, **kwargs):
            return Media(headers={"custom": "1"})

        async def _async_extract(self, url: str, *, context=None, **kwargs):
            return Media(headers={"custom": "async"})

    reg.register(CustomPlayer)
    assert reg.resolve("https://customplayer.org/play/42") is CustomPlayer

    # Register via decorator
    @reg.register(r"https://another\.net/\w+")
    class AnotherPlayer(BasePlayerExtractor):
        URL_RULE = r"https://another\.net/\w+"

        def _extract(self, url: str, *, context=None, **kwargs):
            return Media()

        async def _async_extract(self, url: str, *, context=None, **kwargs):
            return Media()

    assert reg.resolve("https://another.net/video") is AnotherPlayer

    # Test unregister
    assert reg.unregister(CustomPlayer) is True
    with pytest.raises(PlayerError):
        reg.resolve("https://customplayer.org/play/42")


def test_kodik_mocked_sync_extraction():
    Kodik._CACHED_API_PATH = None

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "player.min.js" in url:
            return httpx.Response(200, text=MOCK_JS_SCRIPT)
        if "/ftor" in url:
            assert request.method == "POST"
            assert request.headers["origin"] == "https://kodikplayer.com"
            assert request.headers["referer"] == "https://kodikplayer.com/seria/123/abc/720p"
            return httpx.Response(
                200,
                json={
                    "links": {
                        "360": [{"src": "https://cdn.example.com/360.mp4:hls:manifest.m3u8"}],
                        "480": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}],
                        "720": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}],
                    }
                },
            )
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    kodik = Kodik(client=mock_client)
    media = kodik.extract("https://kodikplayer.com/seria/123/abc/720p")

    assert isinstance(media, Media)
    assert len(media.streams) == 3
    assert [s.quality for s in media.streams] == [360, 480, 720]
    assert all(s.format == "m3u8" for s in media.streams)
    # Check 720p link replaced /480.mp4: with /720.mp4:
    assert "/720.mp4:" in media.streams[2].url
    assert media.headers == {"referer": "https://kodikplayer.com/"}
    assert media.best == media.streams[2]
    mock_client.close()


@pytest.mark.asyncio
async def test_kodik_mocked_async_extraction():
    Kodik._CACHED_API_PATH = None

    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "player.min.js" in url:
            return httpx.Response(200, text=MOCK_JS_SCRIPT)
        if "/ftor" in url:
            return httpx.Response(
                200,
                json={
                    "links": {
                        "360": [{"src": "https://cdn.example.com/360.mp4:hls:manifest.m3u8"}],
                        "720": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}],
                    }
                },
            )
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    kodik = Kodik(async_client=mock_client)

    # Test async_extract
    media = await kodik.async_extract("https://kodikplayer.com/seria/123/abc/720p")
    assert len(media.streams) == 2
    assert media.streams[0].quality == 360
    assert media.streams[1].quality == 720

    # Test a_extract alias
    media_alias = await kodik.a_extract("https://kodikplayer.com/seria/123/abc/720p")
    assert len(media_alias.streams) == 2
    await mock_client.aclose()


def test_kodik_source_context_forwarding():
    Kodik._CACHED_API_PATH = None
    captured_page_headers = {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "player.min.js" in url:
            return httpx.Response(200, text=MOCK_JS_SCRIPT)
        if "/ftor" in url:
            return httpx.Response(
                200,
                json={
                    "links": {
                        "360": [{"src": "https://cdn.example.com/360.mp4:hls:manifest.m3u8"}]
                    }
                },
            )
        # Capture page GET request headers
        nonlocal captured_page_headers
        captured_page_headers = dict(request.headers)
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    kodik = Kodik(client=mock_client)

    context = {
        "referer": "https://animego.me/anime/123",
        "origin": "https://animego.me",
        "user_agent": "CustomTestAgent/1.0",
        "cookies": {"session": "token_abc"},
    }

    media = kodik.extract(
        "https://kodikplayer.com/seria/123/abc/720p",
        context=context,
    )
    assert len(media.streams) == 1
    assert captured_page_headers["referer"] == "https://animego.me/anime/123"
    assert captured_page_headers["origin"] == "https://animego.me"
    assert captured_page_headers["user-agent"] == "CustomTestAgent/1.0"
    assert "token_abc" in captured_page_headers.get("cookie", "")
    mock_client.close()


def test_kodik_registry_dispatch_sync_and_async():
    Kodik._CACHED_API_PATH = None

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "player.min.js" in url:
            return httpx.Response(200, text=MOCK_JS_SCRIPT)
        if "/ftor" in url:
            return httpx.Response(
                200,
                json={
                    "links": {
                        "480": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}]
                    }
                },
            )
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    media = default_registry.extract(
        "https://kodikplayer.com/seria/123/abc/720p",
        client=mock_client,
    )
    assert len(media.streams) == 1
    assert media.streams[0].quality == 480
    mock_client.close()


def test_kodik_error_scenarios():
    # 1. 404 Video Not Found
    def handler_404(_request):
        return httpx.Response(404, text="Not Found")

    with pytest.raises(ContentNotFoundError) as exc_info:
        Kodik(client=httpx.Client(transport=httpx.MockTransport(handler_404))).extract(
            "https://kodikplayer.com/seria/123/abc/720p"
        )
    assert exc_info.value.status_code == 404

    # 2. 200 with 'Видео не найдено'
    def handler_deleted(_request):
        return httpx.Response(200, text='<html><div class="message">Видео не найдено</div></html>')

    with pytest.raises(ContentNotFoundError):
        Kodik(client=httpx.Client(transport=httpx.MockTransport(handler_deleted))).extract(
            "https://kodikplayer.com/seria/123/abc/720p"
        )

    # 3. Geoblocked
    def handler_geo(_request):
        return httpx.Response(200, text="<html><p>Видео заблокировано в вашей стране</p></html>")

    with pytest.raises(GeoblockedError):
        Kodik(client=httpx.Client(transport=httpx.MockTransport(handler_geo))).extract(
            "https://kodikplayer.com/seria/123/abc/720p"
        )

    # 4. Lowlevel 500 error
    def handler_lowlevel(_request):
        return httpx.Response(500, text="An unhandled lowlevel error occurred")

    with pytest.raises(PlayerError):
        Kodik(client=httpx.Client(transport=httpx.MockTransport(handler_lowlevel))).extract(
            "https://kodikplayer.com/seria/123/abc/720p"
        )

    # 5. Protection 403
    def handler_protect(_request):
        return httpx.Response(403, headers={"Server": "cloudflare"}, text="Forbidden")

    with pytest.raises(ProtectionBlockError):
        Kodik(client=httpx.Client(transport=httpx.MockTransport(handler_protect))).extract(
            "https://kodikplayer.com/seria/123/abc/720p"
        )

    # 6. Corrupted HTML causing ParseError
    def handler_corrupt(_request):
        return httpx.Response(200, text="<html><body>No scripts here</body></html>")

    with pytest.raises(ParseError):
        Kodik(client=httpx.Client(transport=httpx.MockTransport(handler_corrupt))).extract(
            "https://kodikplayer.com/seria/123/abc/720p"
        )

    # 7. Cache manifest error in API POST
    Kodik._CACHED_API_PATH = "/ftor"

    def handler_manifest(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/ftor" in url:
            return httpx.Response(
                500,
                headers={"Content-Type": "text/html"},
                text='<html><div class="message">Кэш: Ошибка манифеста</div></html>',
            )
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    with pytest.raises(PlayerError) as exc_info:
        Kodik(client=httpx.Client(transport=httpx.MockTransport(handler_manifest))).extract(
            "https://kodikplayer.com/seria/123/abc/720p"
        )
    assert "Кэш: Ошибка манифеста" in str(exc_info.value)


def test_kodik_expired_api_path_refresh_retry():
    """Verify that when API POST fails initially, Kodik refreshes the API path from JS and retries."""
    Kodik._CACHED_API_PATH = "/old_expired_path"
    post_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal post_attempts
        url = str(request.url)
        if "player.min.js" in url:
            # Returns updated JS with new path /ftor
            return httpx.Response(200, text=MOCK_JS_SCRIPT)
        if "/old_expired_path" in url:
            post_attempts += 1
            return httpx.Response(403, text="Forbidden / Expired")
        if "/ftor" in url:
            post_attempts += 1
            return httpx.Response(
                200,
                json={
                    "links": {
                        "720": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}]
                    }
                },
            )
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    kodik = Kodik(client=mock_client)
    media = kodik.extract("https://kodikplayer.com/seria/123/abc/720p")

    assert post_attempts == 2
    assert len(media.streams) == 1
    assert Kodik._CACHED_API_PATH == "/ftor"
    mock_client.close()


@pytest.mark.asyncio
async def test_kodik_expired_api_path_refresh_retry_async():
    """Verify that when API POST fails initially in async mode, Kodik refreshes the API path from JS and retries."""
    Kodik._CACHED_API_PATH = "/old_expired_path"
    post_attempts = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal post_attempts
        url = str(request.url)
        if "player.min.js" in url:
            return httpx.Response(200, text=MOCK_JS_SCRIPT)
        if "/old_expired_path" in url:
            post_attempts += 1
            return httpx.Response(403, text="Forbidden / Expired")
        if "/ftor" in url:
            post_attempts += 1
            return httpx.Response(
                200,
                json={
                    "links": {
                        "720": [{"src": "https://cdn.example.com/480.mp4:hls:manifest.m3u8"}]
                    }
                },
            )
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    kodik = Kodik(async_client=mock_client)
    media = await kodik.a_extract("https://kodikplayer.com/seria/123/abc/720p")

    assert post_attempts == 2
    assert len(media.streams) == 1
    assert Kodik._CACHED_API_PATH == "/ftor"
    await mock_client.aclose()


def _is_proxy_available() -> bool:
    try:
        s = socket.socket()
        s.settimeout(1.0)
        s.connect(("10.1.1.16", 1080))
        s.close()
        return True
    except OSError:
        return False


@pytest.mark.e2e
def test_kodik_live_e2e_extraction():
    if not _is_proxy_available():
        pytest.skip("Local test proxy (10.1.1.16:1080) is not reachable")

    url = "https://kodikplayer.com/seria/212154/fd2a2c60ef1244f8216699c71718cfc5/720p?translations=false&min_age=18"
    context = {"referer": "https://animego.me/"}

    media = default_registry.extract(
        url,
        context=context,
        proxy="socks5://10.1.1.16:1080",
    )
    assert len(media.streams) >= 2
    assert media.best is not None
    assert media.best.quality >= 480
    assert media.best.format == "m3u8"
    assert media.best.url.startswith("https://")
