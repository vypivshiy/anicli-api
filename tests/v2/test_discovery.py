from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import anicli_api.v2 as v2
from anicli_api.v2.exceptions import SourceError, SourceNotFoundError
from anicli_api.v2.meta import (
    SOURCES,
    SourceMetadata,
    get_source,
    get_source_metadata,
    list_sources,
    sources,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    Media,
    MediaStream,
    SearchResult,
    Source,
)
from anicli_api.v2.source import AnimeGo, AnimeVost, SyncAnimeGo, SyncAnimeVost
from anicli_api.v2.tools.demo_cli import (
    build_parser,
    format_media,
    main,
    print_media,
    run_animego_async,
    run_animego_sync,
    run_animevost_async,
    run_animevost_sync,
)


# ============================================================================
# Discovery & Registry Tests
# ============================================================================


def test_list_sources() -> None:
    all_sources = list_sources()
    assert isinstance(all_sources, list)
    assert len(all_sources) >= 2

    source_names = {s.name for s in all_sources}
    assert "animevost" in source_names
    assert "animego" in source_names

    for s in all_sources:
        assert isinstance(s, SourceMetadata)
        assert isinstance(s.name, str) and s.name
        assert isinstance(s.title, str) and s.title
        assert isinstance(s.supports_shikimori, bool)
        assert isinstance(s.supports_ongoing, bool)
        assert isinstance(s.async_cls, type)
        assert isinstance(s.sync_cls, type)


def test_get_source_metadata() -> None:
    vost_meta = get_source_metadata("animevost")
    assert vost_meta.name == "animevost"
    assert vost_meta.title == "AnimeVost"
    assert vost_meta.supports_shikimori is False
    assert vost_meta.supports_ongoing is True
    assert vost_meta.async_cls is AnimeVost
    assert vost_meta.sync_cls is SyncAnimeVost
    assert vost_meta.description is not None

    go_meta = get_source_metadata("animego")
    assert go_meta.name == "animego"
    assert go_meta.title == "AnimeGo"
    assert go_meta.supports_shikimori is True
    assert go_meta.supports_ongoing is True
    assert go_meta.async_cls is AnimeGo
    assert go_meta.sync_cls is SyncAnimeGo
    assert go_meta.description is not None

    # Case-insensitivity test
    assert get_source_metadata("AnimeVost") is vost_meta
    assert get_source_metadata("AnimeGo") is go_meta
    assert get_source_metadata("  ANIMEGO  ") is go_meta


def test_get_source_cls() -> None:
    # Default is async_cls
    assert get_source("animevost") is AnimeVost
    assert get_source("animevost", sync=False) is AnimeVost
    assert get_source("animevost", sync=True) is SyncAnimeVost

    assert get_source("animego") is AnimeGo
    assert get_source("animego", sync=False) is AnimeGo
    assert get_source("animego", sync=True) is SyncAnimeGo

    # Case insensitivity
    assert get_source("AnimeVost", sync=True) is SyncAnimeVost
    assert get_source("ANIMEGO", sync=False) is AnimeGo


def test_source_metadata_to_dict() -> None:
    vost_meta = get_source_metadata("animevost")
    d = vost_meta.to_dict()
    assert d["name"] == "animevost"
    assert d["title"] == "AnimeVost"
    assert d["supports_shikimori"] is False
    assert d["supports_ongoing"] is True
    assert d["async_cls"] == "AnimeVost"
    assert d["sync_cls"] == "SyncAnimeVost"


def test_sources_catalog_dict_access() -> None:
    assert SOURCES["animevost"].name == "animevost"
    assert SOURCES["AnimeVost"].name == "animevost"
    assert "animevost" in SOURCES
    assert "AnimeGo" in SOURCES
    assert SOURCES.get("animevost") is not None
    assert SOURCES.get("AnimeVost") is not None
    assert SOURCES.get("nonexistent") is None
    assert sources is SOURCES


def test_unknown_source_error_handling() -> None:
    with pytest.raises(KeyError) as exc_info_key:
        get_source("unknown_source")
    assert isinstance(exc_info_key.value, SourceError)
    assert isinstance(exc_info_key.value, SourceNotFoundError)

    with pytest.raises(SourceError) as exc_info_src:
        get_source_metadata("unknown_source")
    assert isinstance(exc_info_src.value, KeyError)
    assert exc_info_src.value.source == "unknown_source"

    with pytest.raises(KeyError):
        _ = SOURCES["unknown_source"]


def test_re_exports_in_v2_package() -> None:
    assert v2.SourceMetadata is SourceMetadata
    assert v2.SOURCES is SOURCES
    assert v2.sources is sources
    assert v2.get_source is get_source
    assert v2.get_source_metadata is get_source_metadata
    assert v2.list_sources is list_sources
    assert v2.SourceNotFoundError is SourceNotFoundError
    assert v2.Client is not None
    assert v2.SyncClient is not None
    assert v2.BoundProvider is not None
    assert v2.SyncBoundProvider is not None
    assert v2.BackgroundRunner is not None

    for item in [
        "SourceMetadata",
        "SOURCES",
        "sources",
        "get_source",
        "get_source_metadata",
        "list_sources",
        "SourceNotFoundError",
        "Client",
        "SyncClient",
        "BoundProvider",
        "SyncBoundProvider",
        "BackgroundRunner",
    ]:
        assert item in v2.__all__


# ============================================================================
# Demo CLI Tests
# ============================================================================


def test_demo_cli_parser_defaults() -> None:
    parser = build_parser()
    args = parser.parse_args([])
    assert args.source == "all"
    assert args.mode == "both"
    assert args.query == "Lain"
    assert args.shikimori_id == 356


def test_demo_cli_parser_custom_args() -> None:
    parser = build_parser()
    args = parser.parse_args(
        [
            "--source",
            "animego",
            "--mode",
            "async",
            "--query",
            "Cowboy Bebop",
            "--shikimori-id",
            "1",
            "--proxy",
            "socks5://127.0.0.1:1080",
        ]
    )
    assert args.source == "animego"
    assert args.mode == "async"
    assert args.query == "Cowboy Bebop"
    assert args.shikimori_id == 1
    assert args.proxy == "socks5://127.0.0.1:1080"


def test_demo_cli_parser_help() -> None:
    parser = build_parser()
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["--help"])
    assert exc_info.value.code == 0


def test_demo_cli_format_media() -> None:
    media = Media(
        headers={"Referer": "https://animego.me/"},
        streams=[
            MediaStream(
                url="https://cdn.example.com/720.m3u8",
                quality=720,
                format="m3u8",
                headers={"Referer": "https://animego.me/"},
            ),
            MediaStream(
                url="https://cdn.example.com/480.mp4",
                quality=480,
                format="mp4",
            ),
        ],
        extra={"player": "kodik"},
    )
    text = format_media(media)
    assert "720p" in text
    assert "M3U8" in text
    assert "480p" in text
    assert "MP4" in text
    assert "Referer" in text

    # Verify print_media prints formatted text without errors
    print_media(media)


def test_demo_cli_main_mocked_calls() -> None:
    with (
        patch("anicli_api.v2.tools.demo_cli.run_animevost_sync") as mock_vost_sync,
        patch("anicli_api.v2.tools.demo_cli.run_animevost_async") as mock_vost_async,
        patch("anicli_api.v2.tools.demo_cli.run_animego_sync") as mock_go_sync,
        patch("anicli_api.v2.tools.demo_cli.run_animego_async") as mock_go_async,
    ):
        mock_vost_async.return_value = None
        mock_go_async.return_value = None

        code = main(["--source", "all", "--mode", "both", "--query", "Lain", "--proxy", "socks5://10.1.1.16:1080"])
        assert code == 0

        # AnimeVost uses direct connection when running all sources
        mock_vost_sync.assert_called_once_with("Lain", proxy=None)
        mock_vost_async.assert_called_once_with("Lain", proxy=None)
        # AnimeGo receives the configured proxy
        mock_go_sync.assert_called_once_with("Lain", 356, proxy="socks5://10.1.1.16:1080")
        mock_go_async.assert_called_once_with("Lain", 356, proxy="socks5://10.1.1.16:1080")


def test_demo_cli_main_specific_source_and_mode() -> None:
    with (
        patch("anicli_api.v2.tools.demo_cli.run_animevost_sync") as mock_vost_sync,
        patch("anicli_api.v2.tools.demo_cli.run_animego_sync") as mock_go_sync,
    ):
        code = main(["--source", "animevost", "--mode", "sync", "--query", "Test"])
        assert code == 0
        mock_vost_sync.assert_called_once()
        mock_go_sync.assert_not_called()


def test_demo_cli_main_error_handling() -> None:
    with patch("anicli_api.v2.tools.demo_cli.run_animevost_sync", side_effect=RuntimeError("Network explosion")):
        code = main(["--source", "animevost", "--mode", "sync"])
        assert code == 1


# ============================================================================
# Pipeline Walkthrough Tests with Mock Clients
# ============================================================================


def _create_mock_hierarchy(sync: bool = True) -> tuple[Any, Any, Any, Any, Any]:
    mock_media = Media(
        headers={"Referer": "https://example.com"},
        streams=[
            MediaStream(
                url="https://cdn.example.com/720.mp4",
                quality=720,
                format="mp4",
            )
        ],
    )
    mock_source = Source(
        id="src1",
        title="Kodik",
        url="https://kodikplayer.com/seria/1/2/720p",
    )
    mock_episode = Episode(
        id="ep1",
        title="Episode 1",
        ordinal=1,
    )
    mock_anime = Anime(
        id="123",
        title="Lain",
        url="https://example.com/anime/123",
        genres=["sci-fi"],
    )
    mock_search = SearchResult(
        id="123",
        title="Lain",
        url="https://example.com/anime/123",
    )
    return mock_search, mock_anime, mock_episode, mock_source, mock_media


def test_run_animevost_sync_pipeline(capsys: pytest.CaptureFixture[str]) -> None:
    mock_search, mock_anime, mock_episode, mock_source, mock_media = _create_mock_hierarchy(sync=True)

    mock_provider = MagicMock()
    mock_provider.search.return_value = [mock_search]
    mock_provider.get_anime.return_value = mock_anime
    mock_provider.get_episodes.return_value = [mock_episode]
    mock_provider.get_sources.return_value = [mock_source]
    mock_provider.extract_video.return_value = mock_media

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.provider.return_value = mock_provider

    with patch("anicli_api.v2.tools.demo_cli.SyncClient", return_value=mock_client):
        run_animevost_sync("Lain")

    out = capsys.readouterr().out
    assert "[AnimeVost] Sync Pipeline Demo" in out
    assert "Searching for: 'Lain'" in out
    assert "Found 1 episode(s)" in out
    assert "720p" in out
    assert "https://cdn.example.com/720.mp4" in out


@pytest.mark.asyncio
async def test_run_animevost_async_pipeline(capsys: pytest.CaptureFixture[str]) -> None:
    mock_search, mock_anime, mock_episode, mock_source, mock_media = _create_mock_hierarchy(sync=False)

    mock_provider = MagicMock()
    mock_provider.search = AsyncMock(return_value=[mock_search])
    mock_provider.get_anime = AsyncMock(return_value=mock_anime)
    mock_provider.get_episodes = AsyncMock(return_value=[mock_episode])
    mock_provider.get_sources = AsyncMock(return_value=[mock_source])
    mock_provider.extract_video = AsyncMock(return_value=mock_media)

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    mock_client.provider.return_value = mock_provider

    with patch("anicli_api.v2.tools.demo_cli.Client", return_value=mock_client):
        await run_animevost_async("Lain")

    out = capsys.readouterr().out
    assert "[AnimeVost] Async Pipeline Demo" in out
    assert "Found 1 episode(s)" in out
    assert "720p" in out


def test_run_animego_sync_pipeline(capsys: pytest.CaptureFixture[str]) -> None:
    mock_search, mock_anime, mock_episode, mock_source, mock_media = _create_mock_hierarchy(sync=True)

    mock_shiki_anime = Anime(
        id="228",
        title="Fate/stay night",
        url="https://animego.me/anime/fate",
        extra={"shikimori_id": 356},
    )

    mock_provider = MagicMock()
    mock_provider.search.return_value = [mock_search]
    mock_provider.get_anime.return_value = mock_anime
    mock_provider.get_episodes.return_value = [mock_episode]
    mock_provider.get_sources.return_value = [mock_source]
    mock_provider.extract_video.return_value = mock_media
    mock_provider.get_by_shikimori_id.return_value = mock_shiki_anime

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.provider.return_value = mock_provider

    with patch("anicli_api.v2.tools.demo_cli.SyncClient", return_value=mock_client):
        run_animego_sync("Lain", shikimori_id=356, proxy="socks5://test:1080")

    out = capsys.readouterr().out
    assert "[AnimeGo] Sync Pipeline Demo" in out
    assert "Proxy: socks5://test:1080" in out
    assert "Resolving by Shikimori ID..." in out
    assert "Fate/stay night" in out


@pytest.mark.asyncio
async def test_run_animego_async_pipeline(capsys: pytest.CaptureFixture[str]) -> None:
    mock_search, mock_anime, mock_episode, mock_source, mock_media = _create_mock_hierarchy(sync=False)

    mock_shiki_anime = Anime(
        id="228",
        title="Fate/stay night",
        url="https://animego.me/anime/fate",
        extra={"shikimori_id": 356},
    )

    mock_provider = MagicMock()
    mock_provider.search = AsyncMock(return_value=[mock_search])
    mock_provider.get_anime = AsyncMock(return_value=mock_anime)
    mock_provider.get_episodes = AsyncMock(return_value=[mock_episode])
    mock_provider.get_sources = AsyncMock(return_value=[mock_source])
    mock_provider.extract_video = AsyncMock(return_value=mock_media)
    mock_provider.get_by_shikimori_id = AsyncMock(return_value=mock_shiki_anime)

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    mock_client.provider.return_value = mock_provider

    with patch("anicli_api.v2.tools.demo_cli.Client", return_value=mock_client):
        await run_animego_async("Lain", shikimori_id=356)

    out = capsys.readouterr().out
    assert "[AnimeGo] Async Pipeline Demo" in out
    assert "Resolving by Shikimori ID..." in out
    assert "Fate/stay night" in out
