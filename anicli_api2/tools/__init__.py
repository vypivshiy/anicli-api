"""Вспомогательные инструменты воспроизведения и проксирования медиапотоков для ``anicli_api2``.

Пакет объединяет четыре группы утилит:

1. **Итерация по срезу серий и подбор качества** (:mod:`anicli_api2.tools.playlist`):
   :class:`PlaylistItem`, :data:`TitleFormatter`, :func:`default_title_formatter`,
   :func:`select_video_by_quality` (:func:`get_video_by_quality`),
   :func:`get_source_identity`, :func:`iter_playlist`.
2. **Генерация M3U-плейлистов** (:mod:`anicli_api2.tools.m3u`):
   :func:`generate_m3u`, :func:`generate_m3u_from_videos`.
3. **Разбор и обогащение манифестов HLS/DASH** (:mod:`anicli_api2.tools.manifest`):
   :func:`parse_m3u8_attributes`, :func:`parse_hls_master`, :func:`parse_dash_mpd`,
   :func:`expand_video`, :func:`expand_videos`.
4. **Реверс-проксирование HLS, DASH и бинарных потоков** (:mod:`anicli_api2.tools.reverse_proxy`):
   :data:`DEFAULT_CHUNK_SIZE`, :class:`ProxyResponse`, :data:`StreamMode`,
   :data:`StreamTarget`, :data:`UrlRewriter`, :func:`resolve_stream_mode`,
   :func:`reverse_stream_hls`, :func:`reverse_stream_dash`,
   :func:`reverse_stream_binary`, :func:`stream`.
"""

from __future__ import annotations

from .m3u import generate_m3u, generate_m3u_from_videos
from .manifest import (
    expand_video,
    expand_videos,
    parse_dash_mpd,
    parse_hls_master,
    parse_m3u8_attributes,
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
    "parse_m3u8_attributes",
    "resolve_stream_mode",
    "reverse_stream_binary",
    "reverse_stream_dash",
    "reverse_stream_hls",
    "select_video_by_quality",
    "stream",
]
