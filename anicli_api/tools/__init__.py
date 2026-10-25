"""Вспомогательные инструменты воспроизведения, разбора манифестов и проксирования медиапотоков."""

from __future__ import annotations

from .m3u import generate_m3u, generate_m3u_from_videos
from .manifest import (
    expand_video,
    expand_videos,
    parse_dash_mpd,
    parse_hls_master,
)
from .playlist import (
    PlaylistItem,
    TitleFormatter,
    default_title_formatter,
    get_source_identity,
    get_video_by_quality,
    iter_playlist,
    select_video_by_quality,
)
from .reverse_proxy import (
    DEFAULT_CHUNK_SIZE,
    ProxyResponse,
    StreamMode,
    StreamTarget,
    UrlRewriter,
    resolve_stream_mode,
    reverse_stream_binary,
    reverse_stream_dash,
    reverse_stream_hls,
    stream,
)

__all__ = [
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
    "resolve_stream_mode",
    "reverse_stream_binary",
    "reverse_stream_dash",
    "reverse_stream_hls",
    "select_video_by_quality",
    "stream",
]
