from __future__ import annotations

import asyncio
import socket
from typing import Any, Optional

import httpx
import pytest

from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    GeoblockedError,
    ParseError,
    PlayerError,
    ProtectionBlockError,
)
from anicli_api.v2.models import Videos
from anicli_api.v2.player.base import BasePlayer, BasePlayerExtractor
from anicli_api.v2.player.kodik import Kodik
from anicli_api.v2.player.registry import (
    PlayerRegistry,
    default_registry,
    extract,
    player_registry,
    resolve,
)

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
        assert Kodik.match(url), f"Failed to match valid url via match(): {url}"
        # Metaclass operator hack Player == url must be removed
        assert not (Kodik == url)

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


def test_base_player_abstract():
    with pytest.raises(TypeError):
        BasePlayer()  # type: ignore[abstract]

    class IncompletePlayer(BasePlayer):
        rule = r"https://incomplete\.com/.*"

    with pytest.raises(TypeError):
        IncompletePlayer()  # type: ignore[abstract]

    assert BasePlayerExtractor is BasePlayer


def test_player_registry():
    # Verify Kodik in default registry
    test_url = "https://kodikplayer.com/seria/123/abc/720p"
    assert default_registry.resolve(test_url) is Kodik
    assert player_registry.resolve(test_url) is Kodik
    assert resolve(test_url) is Kodik

    with pytest.raises(PlayerError) as exc_info:
        player_registry.resolve("https://unknown-player.com/video/123")
    assert "No player extractor found" in str(exc_info.value)

    # Test custom registry
    reg = PlayerRegistry()

    class CustomPlayer(BasePlayer):
        rule = r"https://customplayer\.org/play/\d+"

        async def extract(
            self,
            url: str,
            http: httpx.AsyncClient,
            context: Optional[dict[str, Any]] = None,
            **kwargs: Any,
        ) -> Videos:
            return Videos(headers={"custom": "async"})

    reg.register(CustomPlayer)
    assert reg.resolve("https://customplayer.org/play/42") is CustomPlayer

    # Register via decorator
    @reg.register(r"https://another\.net/\w+")
    class AnotherPlayer(BasePlayer):
        async def extract(
            self,
            url: str,
            http: httpx.AsyncClient,
            context: Optional[dict[str, Any]] = None,
            **kwargs: Any,
        ) -> Videos:
            return Videos()

    assert reg.resolve("https://another.net/video") is AnotherPlayer

    # Test unregister
    assert reg.unregister(CustomPlayer) is True
    with pytest.raises(PlayerError):
        reg.resolve("https://customplayer.org/play/42")


@pytest.mark.asyncio
async def test_kodik_mocked_async_extraction():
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

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        kodik = Kodik()
        videos = await kodik.extract("https://kodikplayer.com/seria/123/abc/720p", http=mock_client)

        assert isinstance(videos, Videos)
        assert len(videos) == 3
        assert [v.quality for v in videos] == [360, 480, 720]
        assert all(v.format == "m3u8" for v in videos)
        # Check 720p link replaced /480.mp4: with /720.mp4:
        assert "/720.mp4:" in videos[2].url
        assert videos.headers == {"referer": "https://kodikplayer.com/"}
        assert videos.player == "kodik"
        assert videos.best == videos[2]
        assert videos.worst == videos[0]
        assert videos.get(quality=480) is not None
        assert videos.get(quality=480).quality == 480
        assert videos.get(quality=1080) is None


def test_kodik_sync_with_asyncio_run():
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
                        "720": [{"src": "https://cdn.example.com/720.mp4:hls:manifest.m3u8"}]
                    }
                },
            )
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    async def _run() -> Videos:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await Kodik().extract("https://kodikplayer.com/seria/123/abc/720p", http=client)

    videos = asyncio.run(_run())
    assert len(videos) == 1
    assert videos.best is not None
    assert videos.best.quality == 720


@pytest.mark.asyncio
async def test_kodik_source_context_forwarding():
    Kodik._CACHED_API_PATH = None
    captured_page_headers: dict[str, str] = {}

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

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        kodik = Kodik()
        context = {
            "referer": "https://animego.me/anime/123",
            "origin": "https://animego.me",
            "user_agent": "CustomTestAgent/1.0",
            "cookies": {"session": "token_abc"},
        }

        videos = await kodik.extract(
            "https://kodikplayer.com/seria/123/abc/720p",
            http=mock_client,
            context=context,
        )
        assert len(videos) == 1
        assert captured_page_headers["referer"] == "https://animego.me/anime/123"
        assert captured_page_headers["origin"] == "https://animego.me"
        assert captured_page_headers["user-agent"] == "CustomTestAgent/1.0"
        assert "token_abc" in captured_page_headers.get("cookie", "")


@pytest.mark.asyncio
async def test_kodik_registry_dispatch():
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

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        url = "https://kodikplayer.com/seria/123/abc/720p"

        # Via player_registry.extract
        videos = await player_registry.extract(url, http=mock_client)
        assert len(videos) == 1
        assert videos[0].quality == 480

        # Via module helper extract
        videos2 = await extract(url, http=mock_client)
        assert len(videos2) == 1
        assert videos2[0].quality == 480


@pytest.mark.asyncio
async def test_kodik_error_scenarios():
    url = "https://kodikplayer.com/seria/123/abc/720p"
    kodik = Kodik()

    # 1. 404 Video Not Found
    def handler_404(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="Not Found")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_404)) as client:
        with pytest.raises(ContentNotFoundError) as exc_info:
            await kodik.extract(url, http=client)
        assert exc_info.value.status_code == 404

    # 2. 200 with 'Видео не найдено'
    def handler_deleted(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text='<html><div class="message">Видео не найдено</div></html>')

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_deleted)) as client:
        with pytest.raises(ContentNotFoundError):
            await kodik.extract(url, http=client)

    # 3. Geoblocked 451 / Russian warning text
    def handler_geo(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><p>Видео заблокировано в вашей стране</p></html>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_geo)) as client:
        with pytest.raises(GeoblockedError):
            await kodik.extract(url, http=client)

    # 4. Lowlevel 500 error
    def handler_lowlevel(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="An unhandled lowlevel error occurred")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_lowlevel)) as client:
        with pytest.raises(PlayerError):
            await kodik.extract(url, http=client)

    # 5. Protection 403
    def handler_protect(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"Server": "cloudflare"}, text="Forbidden")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_protect)) as client:
        with pytest.raises(ProtectionBlockError) as exc_info_protect:
            await kodik.extract(url, http=client)
        assert exc_info_protect.value.status_code == 403

    # 6. Corrupted HTML causing ParseError
    def handler_corrupt(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><body>No scripts here</body></html>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_corrupt)) as client:
        with pytest.raises(ParseError):
            await kodik.extract(url, http=client)

    # 7. Cache manifest error in API POST
    Kodik._CACHED_API_PATH = "/ftor"

    def handler_manifest(request: httpx.Request) -> httpx.Response:
        req_url = str(request.url)
        if "/ftor" in req_url:
            return httpx.Response(
                500,
                headers={"Content-Type": "text/html"},
                text='<html><div class="message">Кэш: Ошибка манифеста</div></html>',
            )
        return httpx.Response(200, text=MOCK_HTML_PAGE)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_manifest)) as client:
        with pytest.raises(PlayerError) as exc_info_manifest:
            await kodik.extract(url, http=client)
        assert "Кэш: Ошибка манифеста" in str(exc_info_manifest.value)

    # 8. Invalid URL
    async with httpx.AsyncClient() as client:
        with pytest.raises(PlayerError) as exc_info_url:
            await kodik.extract("https://invalid.com/video/123", http=client)
        assert "Invalid URL" in str(exc_info_url.value)


@pytest.mark.asyncio
async def test_kodik_expired_api_path_refresh_retry():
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

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        kodik = Kodik()
        videos = await kodik.extract("https://kodikplayer.com/seria/123/abc/720p", http=mock_client)

        assert post_attempts == 2
        assert len(videos) == 1
        assert Kodik._CACHED_API_PATH == "/ftor"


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

    async def _run() -> Videos:
        async with httpx.AsyncClient(proxy="socks5://10.1.1.16:1080") as client:
            return await player_registry.extract(url, http=client, context=context)

    videos = asyncio.run(_run())
    assert len(videos) >= 2
    assert videos.best is not None
    assert videos.best.quality >= 480
    assert videos.best.format == "m3u8"
    assert videos.best.url.startswith("https://")
