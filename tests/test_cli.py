"""Тесты CLI-модуля ``anicli_api.cli`` и точки входа ``python -m anicli_api``."""

from __future__ import annotations

import json
import httpx2
import pytest

from anicli_api.cli import (
    async_main,
    build_parser,
    format_video,
    generate_mpv_cmd,
    main,
)
from anicli_api.models import Video
from tests.test_aniliberty import (
    _make_catalog_release,
    _make_catalog_response,
    _make_episode,
    _make_release_detail,
)


def test_build_parser_arguments() -> None:
    parser = build_parser()
    args = parser.parse_args(
        [
            "animego",
            "--mpv",
            "--proxy",
            "socks5://127.0.0.1:1080",
            "-H",
            "Authorization: Bearer secret",
            "-H",
            "X-Test: 1",
            "-c",
            "session=abc",
            "-k",
        ]
    )
    assert args.target == "animego"
    assert args.mpv is True
    assert args.proxy == "socks5://127.0.0.1:1080"
    assert args.headers == ["Authorization: Bearer secret", "X-Test: 1"]
    assert args.cookies == ["session=abc"]
    assert args.verify is False


def test_generate_mpv_cmd_and_format_video_do_not_mutate_headers() -> None:
    headers = {
        "Referer": "https://animego.me/",
        "User-Agent": "CustomUA/1.0",
        "Accept-Language": "ru-RU",
    }
    vid = Video(
        url="https://cdn.example.com/stream.m3u8",
        quality=1080,
        format="m3u8",
        headers=dict(headers),
    )

    cmd = generate_mpv_cmd(vid)
    assert cmd == (
        'mpv "https://cdn.example.com/stream.m3u8" '
        '--user-agent="CustomUA/1.0" '
        '--referrer="https://animego.me/" '
        '--http-header-fields="Accept-Language: ru-RU"'
    )
    # headers dictionary on Video must not be mutated
    assert vid.headers == headers

    out_default = format_video(vid, mpv=False)
    assert "[1080p] (m3u8) https://cdn.example.com/stream.m3u8" in out_default
    assert "Headers: {" in out_default
    assert "MPV:" not in out_default

    out_mpv = format_video(vid, mpv=True)
    assert "MPV: mpv " in out_mpv

    vid_with_audio = Video(
        url="https://cdn.example.com/media_0.m3u8",
        quality=360,
        format="m3u8",
        headers=dict(headers),
        audio_url="https://cdn.example.com/media_1.m3u8",
    )
    out_audio = format_video(vid_with_audio, mpv=True)
    assert "Audio: https://cdn.example.com/media_1.m3u8" in out_audio
    assert '--audio-file="https://cdn.example.com/media_1.m3u8"' in out_audio


@pytest.mark.asyncio
async def test_cli_embedded_player_url_routing(capsys: pytest.CaptureFixture[str]) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            text='<script>player.src([{src: "/v/abc123/720.mp4", type: "video/mp4"}]);</script>',
        )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    parser = build_parser()
    args = parser.parse_args(["https://video.sibnet.ru/shell.php?videoid=12345", "--mpv"])

    exit_code = await async_main(args, client=client)
    await client.aclose()

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "[480p] (mp4) https://video.sibnet.ru/v/abc123/720.mp4" in captured.out
    assert "Headers: {'Referer': 'https://video.sibnet.ru/shell.php?videoid=12345'}" in captured.out
    assert (
        'MPV: mpv "https://video.sibnet.ru/v/abc123/720.mp4" '
        '--referrer="https://video.sibnet.ru/shell.php?videoid=12345"'
    ) in captured.out


@pytest.mark.asyncio
async def test_cli_anime_title_url_pipeline(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    release_payload = _make_release_detail(
        release_id=9500,
        alias="serial-experiments-lain",
        title="Эксперименты Лэйн",
        episodes=[
            _make_episode(
                ep_id="ep-1",
                ordinal=1.0,
                name="Weird",
                hls_480="https://cache.libria.fun/videos/480.m3u8",
                hls_720="https://cache.libria.fun/videos/720.m3u8",
                hls_1080="https://cache.libria.fun/videos/1080.m3u8",
            )
        ],
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            text=json.dumps(release_payload),
            headers={"Content-Type": "application/json"},
        )

    # Interactive choices: EPISODE -> 1, SOURCE -> 1, VIDEO -> 3 (1080p)
    inputs = iter(["1", "1", "3"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    parser = build_parser()
    args = parser.parse_args(["https://aniliberty.top/anime/releases/release/serial-experiments-lain", "--mpv"])

    exit_code = await async_main(args, client=client)
    await client.aclose()

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Эксперименты Лэйн" in captured.out
    assert "[1080p] (m3u8) https://cache.libria.fun/videos/1080.m3u8" in captured.out
    assert 'MPV: mpv "https://cache.libria.fun/videos/1080.m3u8"' in captured.out


@pytest.mark.asyncio
async def test_cli_provider_repl_search_and_player_commands(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    search_payload = _make_catalog_response(
        [
            _make_catalog_release(
                release_id=9500,
                alias="serial-experiments-lain",
                title="Эксперименты Лэйн",
            )
        ]
    )
    release_payload = _make_release_detail(
        release_id=9500,
        alias="serial-experiments-lain",
        title="Эксперименты Лэйн",
        episodes=[
            _make_episode(
                ep_id="ep-1",
                ordinal=1.0,
                name="Weird",
                hls_480="https://cache.libria.fun/videos/480.m3u8",
                hls_720="",
                hls_1080=None,
            )
        ],
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        url_str = str(request.url)
        if "/anime/catalog/releases" in url_str:
            return httpx2.Response(
                200,
                text=json.dumps(search_payload),
                headers={"Content-Type": "application/json"},
            )
        if "/anime/releases/" in url_str:
            return httpx2.Response(
                200,
                text=json.dumps(release_payload),
                headers={"Content-Type": "application/json"},
            )
        if "video.sibnet.ru" in url_str:
            return httpx2.Response(
                200,
                text='<script>player.src([{src: "/v/xyz/480.mp4", type: "video/mp4"}]);</script>',
            )
        return httpx2.Response(404)

    # REPL sequence:
    # 1. "h" -> print help
    # 2. "s lain" -> choice title "1" -> choice episode "1" -> choice source "1" -> choice video "1"
    # 3. "p https://video.sibnet.ru/shell.php?videoid=999"
    # 4. EOFError -> exit REPL
    repl_inputs = iter(
        [
            "h",
            "s lain",
            "1",
            "1",
            "1",
            "1",
            "p https://video.sibnet.ru/shell.php?videoid=999",
        ]
    )

    def fake_input(prompt: str = "") -> str:
        try:
            return next(repl_inputs)
        except StopIteration as exc:
            raise EOFError from exc

    monkeypatch.setattr("builtins.input", fake_input)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    parser = build_parser()
    args = parser.parse_args(["aniliberty"])

    exit_code = await async_main(args, client=client)
    await client.aclose()

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "s <query> - search by query" in captured.out
    assert "[480p] (m3u8) https://cache.libria.fun/videos/480.m3u8" in captured.out
    assert "[480p] (mp4) https://video.sibnet.ru/v/xyz/480.mp4" in captured.out
    assert "MPV:" not in captured.out


def test_cli_unknown_provider_and_unknown_url(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["nonexistent_provider"]) == 1
    err1 = capsys.readouterr().err
    assert "Unknown provider 'nonexistent_provider'" in err1

    assert main(["https://example.com/unknown/url"]) == 1
    err2 = capsys.readouterr().err
    assert "No suitable provider or video extractor found for URL" in err2
