"""Парсеры манифестов HLS (``.m3u8``) и DASH (``.mpd``) и утилиты обогащения видеопотоков.

Модуль предоставляет чистые функции разбора мастер-плейлистов HLS (RFC 8216) и
манифестов MPEG-DASH (ISO/IEC 23009-1), а также асинхронные обёртки
:func:`expand_video` и :func:`expand_videos` для автоматического раскрытия
доступных разрешений и привязки внешних (демультиплексированных) аудиодорожек
к полю :attr:`~anicli_api2.models.Video.audio_url`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Literal, TypedDict
from urllib.parse import urljoin

from httpx2 import AsyncClient
from lxml import etree

from anicli_api2.models import HttpUrl, Video

from .reverse_proxy import resolve_stream_mode

__all__ = [
    "AudioTrackInfo",
    "DashRepresentationInfo",
    "ManifestExtra",
    "expand_video",
    "expand_videos",
    "parse_dash_mpd",
    "parse_hls_master",
    "parse_m3u8_attributes",
]

_M3U8_ATTR_RE = re.compile(r'(?P<key>[A-Z0-9-]+)=(?P<val>"[^"]+"|[^",]+)(?:,|$)')
_RESOLUTION_RE = re.compile(r"(?P<width>\d+)[xX](?P<height>\d+)")

_AUDIO_CODEC_PREFIXES: tuple[str, ...] = (
    "mp4a",
    "aac",
    "opus",
    "vorbis",
    "flac",
    "mp3",
    "ac-3",
    "ec-3",
    "alac",
    "speex",
)

_VIDEO_CODEC_PREFIXES: tuple[str, ...] = (
    "avc",
    "hev",
    "hvc",
    "vp09",
    "vp9",
    "vp08",
    "vp8",
    "av01",
    "mp4v",
    "dvh",
)


class AudioTrackInfo(TypedDict, total=False):
    """Метаданные внешней аудиодорожки из манифеста HLS или MPEG-DASH."""

    url: str
    # HLS (#EXT-X-MEDIA:TYPE=AUDIO)
    group_id: str
    name: str
    language: str | None
    default: bool
    autoselect: bool
    channels: str | None
    # DASH (<AdaptationSet contentType="audio"> / <Representation>)
    id: str
    bandwidth: int
    asr: int
    codecs: str | None
    lang: str | None


class DashRepresentationInfo(TypedDict):
    """Метаданные видео-представления ``<Representation>`` в манифесте MPEG-DASH."""

    id: str
    width: int | None
    height: int
    bandwidth: int | None
    fps: float | None
    codecs: str | None


class ManifestExtra(TypedDict, total=False):
    """Словарь дополнительных метаданных видеопотока, извлечённых из манифеста."""

    width: int
    height: int
    bandwidth: int
    fps: float
    codecs: str
    representation_id: str
    audio_tracks: list[AudioTrackInfo]
    representations: list[DashRepresentationInfo]


class _DashVideoRep(TypedDict):
    id: str
    url: str
    width: int | None
    height: int
    bandwidth: int | None
    fps: float | None
    codecs: str | None
    is_direct: bool


class _DashAudioRep(TypedDict):
    id: str
    url: str
    bandwidth: int
    asr: int
    codecs: str | None
    lang: str | None
    is_direct: bool


def parse_m3u8_attributes(attrib: str) -> dict[str, str]:
    """Разобрать строку атрибутов тега HLS (``KEY=VALUE,KEY2="VALUE2"``) в словарь.

    Адаптировано из регулярного выражения разбора атрибутов RFC 8216 в ``yt-dlp``.
    Кавычки вокруг строковых значений автоматически удаляются.

    Args:
        attrib: Подстрока атрибутов после двоеточия в директиве ``#EXT-X-*``.

    Returns:
        Словарь ``{ключ: значение}`` со строковыми ключами и значениями без кавычек.
    """
    result: dict[str, str] = {}
    for key, val in _M3U8_ATTR_RE.findall(attrib):
        if len(val) >= 2 and val.startswith('"') and val.endswith('"'):
            val = val[1:-1]
        result[key] = val
    return result


def _is_audio_only_codecs(codecs_str: str | None) -> bool:
    """Проверить, описывает ли строка ``CODECS`` исключительно аудиопоток без видео."""
    if not codecs_str:
        return False
    parts = [c.strip().lower() for c in codecs_str.split(",") if c.strip()]
    if not parts:
        return False
    has_video = any(p.startswith(_VIDEO_CODEC_PREFIXES) for p in parts)
    if has_video:
        return False
    return all(p == "none" or p.startswith(_AUDIO_CODEC_PREFIXES) for p in parts)


def _build_video_extra(
    base_extra: Mapping[str, Any] | None,
    *,
    width: int | None = None,
    height: int | None = None,
    bandwidth: int | None = None,
    fps: float | None = None,
    codecs: str | None = None,
    representation_id: str | None = None,
    audio_tracks: Sequence[AudioTrackInfo] = (),
) -> dict[str, Any]:
    """Сформировать словарь ``extra`` с метаданными видеопотока из манифеста."""
    extra: dict[str, Any] = dict(base_extra) if base_extra else {}
    if representation_id:
        extra["representation_id"] = representation_id
    if width is not None:
        extra["width"] = width
    if height is not None:
        extra["height"] = height
    if bandwidth is not None:
        extra["bandwidth"] = bandwidth
    if fps is not None:
        extra["fps"] = fps
    if codecs is not None:
        extra["codecs"] = codecs
    if len(audio_tracks) > 1:
        extra["audio_tracks"] = [dict(t) for t in audio_tracks]
    return extra


def parse_hls_master(
    manifest_text: str,
    base_url: HttpUrl,
    *,
    headers: Mapping[str, str] | None = None,
    base_extra: Mapping[str, Any] | None = None,
) -> list[Video[dict[str, Any]]]:
    """Разобрать мастер-плейлист HLS (``.m3u8``) в список объектов :class:`Video`.

    Выполняет двухпроходное сканирование манифеста:
      1. На первом проходе собирает внешние аудиодорожки ``#EXT-X-MEDIA:TYPE=AUDIO``
         с атрибутами ``GROUP-ID`` и ``URI``, ранжируя дорожки внутри каждой группы
         по приоритету ``DEFAULT=YES`` -> ``AUTOSELECT=YES`` -> порядок появления.
      2. На втором проходе обрабатывает вариантные потоки ``#EXT-X-STREAM-INF``,
         фильтрует audio-only потоки (без ``RESOLUTION`` или только с аудиокодеками),
         разрешает относительные URL относительно ``base_url`` и привязывает
         основную аудиодорожку соответствующей группы к :attr:`Video.audio_url`.

    Если передан медиаплейлист сегментов (содержит ``#EXT-X-TARGETDURATION``) или
    текст не начинается с заголовка ``#EXTM3U``, функция возвращает пустой список ``[]``.

    Args:
        manifest_text: Текстовое содержимое файла ``.m3u8``.
        base_url: Базовый URL манифеста (после всех HTTP-редиректов) для разрешения
            относительных ссылок.
        headers: HTTP-заголовки, которые будут скопированы в каждый созданный :class:`Video`.
        base_extra: Исходный словарь ``extra``, поля которого будут скопированы
            и дополнены метаданными варианта (``width``, ``height``, ``bandwidth``,
            ``fps``, ``codecs``, ``audio_tracks``).

    Returns:
        Список объектов :class:`Video`, отсортированный по возрастанию ``quality``.
    """
    stripped_manifest = manifest_text.lstrip()
    if not stripped_manifest.startswith("#EXTM3U"):
        return []
    if "#EXT-X-TARGETDURATION" in manifest_text:
        return []

    lines = [line.strip() for line in manifest_text.splitlines()]

    # Pass 1: Collect #EXT-X-MEDIA:TYPE=AUDIO renditions with URI
    audio_groups: dict[str, list[AudioTrackInfo]] = {}
    for line in lines:
        if not line.startswith("#EXT-X-MEDIA:"):
            continue
        attrs = parse_m3u8_attributes(line.split(":", 1)[1])
        if attrs.get("TYPE") != "AUDIO":
            continue
        group_id = attrs.get("GROUP-ID")
        uri = attrs.get("URI")
        if not group_id or not uri:
            continue

        track_info: AudioTrackInfo = {
            "group_id": group_id,
            "name": attrs.get("NAME", ""),
            "language": attrs.get("LANGUAGE"),
            "url": urljoin(base_url, uri),
            "default": attrs.get("DEFAULT") == "YES",
            "autoselect": attrs.get("AUTOSELECT") == "YES",
            "channels": attrs.get("CHANNELS"),
        }
        audio_groups.setdefault(group_id, []).append(track_info)

    for tracks in audio_groups.values():
        tracks.sort(key=lambda t: (not t.get("default", False), not t.get("autoselect", False)))

    # Pass 2: Collect #EXT-X-STREAM-INF video variants
    videos: list[Video[dict[str, Any]]] = []
    pending_inf: dict[str, str] | None = None

    for line in lines:
        if line.startswith("#EXT-X-STREAM-INF:"):
            pending_inf = parse_m3u8_attributes(line.split(":", 1)[1])
            continue

        if not line or line.startswith("#"):
            continue

        if pending_inf is None:
            continue

        stream_inf = pending_inf
        pending_inf = None

        codecs_str = stream_inf.get("CODECS")
        if _is_audio_only_codecs(codecs_str):
            continue

        res_str = stream_inf.get("RESOLUTION", "")
        res_match = _RESOLUTION_RE.search(res_str)
        if res_match is None:
            continue

        width = int(res_match.group("width"))
        height = int(res_match.group("height"))
        if height <= 0:
            continue

        variant_url = urljoin(base_url, line)
        audio_group_id = stream_inf.get("AUDIO")
        group_tracks = audio_groups.get(audio_group_id, []) if audio_group_id else []
        audio_url: str | None = group_tracks[0].get("url") if group_tracks else None

        extra = _build_video_extra(
            base_extra,
            width=width,
            height=height,
            bandwidth=_parse_int(stream_inf.get("AVERAGE-BANDWIDTH") or stream_inf.get("BANDWIDTH")),
            fps=_parse_frame_rate(stream_inf.get("FRAME-RATE")),
            codecs=codecs_str,
            audio_tracks=group_tracks,
        )

        videos.append(
            Video(
                url=variant_url,
                quality=height,
                format="m3u8",
                headers=dict(headers) if headers else {},
                audio_url=audio_url,
                extra=extra,
            )
        )

    videos.sort(key=lambda v: v.quality)
    return videos


def _local_name(elem: etree._Element) -> str:
    """Вернуть локальное имя XML-узла без пространства имён."""
    if not isinstance(elem.tag, str):
        return ""
    return elem.tag.rsplit("}", 1)[-1]


def _parse_int(val: str | None) -> int | None:
    """Безопасно преобразовать строку в ``int`` или вернуть ``None``."""
    if not val:
        return None
    try:
        return int(val.strip())
    except ValueError:
        return None


def _parse_frame_rate(val: str | None) -> float | None:
    """Безопасно разобрать атрибут ``frameRate`` (число или дробь ``24000/1001``) в ``float``."""
    if not val:
        return None
    cleaned = val.strip()
    if "/" in cleaned:
        num_str, den_str = cleaned.split("/", 1)
        try:
            den = float(den_str)
            return float(num_str) / den if den != 0 else None
        except ValueError:
            return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _resolve_dash_base_url(
    elements: Sequence[etree._Element],
    mpd_base_url: str,
) -> str:
    """Разрешить иерархию ``<BaseURL>`` сверху вниз (``MPD -> Period -> AdaptationSet -> Representation``)."""
    current_url = mpd_base_url
    for el in elements:
        base_el = next(
            (c for c in el if _local_name(c) == "BaseURL" and c.text and c.text.strip()),
            None,
        )
        if base_el is not None and base_el.text:
            current_url = urljoin(current_url, base_el.text.strip())
    return current_url


def _has_segment_template_or_list(elements: Sequence[etree._Element]) -> bool:
    """Проверить наличие дочерних элементов ``<SegmentTemplate>`` или ``<SegmentList>``."""
    for el in elements:
        for child in el:
            if _local_name(child) in ("SegmentTemplate", "SegmentList"):
                return True
    return False


def _has_base_url(elements: Sequence[etree._Element]) -> bool:
    """Проверить наличие собственного непустого элемента ``<BaseURL>`` у переданных узлов."""
    for el in elements:
        for child in el:
            if _local_name(child) == "BaseURL" and child.text and child.text.strip():
                return True
    return False


def _merge_dash_attribs(*elements: etree._Element) -> dict[str, str]:
    """Объединить XML-атрибуты иерархии узлов DASH с приведением ключей и значений к ``str``."""
    merged: dict[str, str] = {}
    for el in elements:
        for key, val in el.attrib.items():
            k_str = key.decode("utf-8", errors="ignore") if isinstance(key, bytes) else str(key)
            v_str = val.decode("utf-8", errors="ignore") if isinstance(val, bytes) else str(val)
            merged[k_str] = v_str
    return merged


def _classify_dash_content_type(attrs: Mapping[str, str]) -> Literal["video", "audio"] | None:
    """Определить тип содержимого (``'video'``, ``'audio'`` или ``None``) по атрибутам DASH."""
    content_type = attrs.get("contentType", "").strip().lower()
    if content_type == "video":
        return "video"
    if content_type == "audio":
        return "audio"

    mime_type = attrs.get("mimeType", "").strip().lower()
    if mime_type.startswith("video/"):
        return "video"
    if mime_type.startswith("audio/"):
        return "audio"

    if attrs.get("height") or attrs.get("width"):
        return "video"
    if attrs.get("audioSamplingRate"):
        return "audio"

    codecs = attrs.get("codecs", "").strip().lower()
    if codecs:
        if codecs.startswith(_VIDEO_CODEC_PREFIXES):
            return "video"
        if codecs.startswith(_AUDIO_CODEC_PREFIXES):
            return "audio"

    return None


def parse_dash_mpd(
    mpd_content: bytes | str,
    base_url: HttpUrl,
    *,
    headers: Mapping[str, str] | None = None,
    base_extra: Mapping[str, Any] | None = None,
) -> list[Video[dict[str, Any]]]:
    """Разобрать манифест MPEG-DASH (``.mpd``) в список объектов :class:`Video`.

    Поддерживает два основных профиля DASH-манифестов:
      1. **Прямые однофайловые представления (``<BaseURL>`` без ``<SegmentTemplate>`` / ``<SegmentList>``)**:
         возвращает по одному объекту :class:`Video` на каждое видео-представление с прямой
         ссылкой ``url`` на видеопоток и привязанным ``audio_url`` лучшей аудиодорожки
         (по максимальному ``@bandwidth`` и ``@audioSamplingRate``).
      2. **Сегментированные манифесты (``<SegmentTemplate>`` / ``<SegmentList>``)**:
         возвращает один объект :class:`Video` с ``url=base_url``, ``quality``, равным
         максимальной высоте видео-представления, и списком всех обнаруженных профилей
         в ``extra["representations"]``.

    При синтаксической ошибке XML или отсутствии видео-представлений возвращает ``[]``.

    Args:
        mpd_content: Байтовое или строковое содержимое XML-манифеста ``.mpd``.
        base_url: Базовый URL манифеста (после редиректов) для разрешения ``<BaseURL>``.
        headers: HTTP-заголовки, которые будут скопированы в каждый созданный :class:`Video`.
        base_extra: Исходный словарь ``extra``, копируемый в каждый созданный :class:`Video`.

    Returns:
        Список объектов :class:`Video`, отсортированный по возрастанию ``quality``.
    """
    raw_bytes = mpd_content.encode("utf-8") if isinstance(mpd_content, str) else mpd_content
    if not raw_bytes or not raw_bytes.strip():
        return []

    try:
        root = etree.fromstring(raw_bytes)
    except (etree.XMLSyntaxError, ValueError):
        return []

    if _local_name(root).upper() != "MPD":
        return []

    video_reps: list[_DashVideoRep] = []
    audio_reps: list[_DashAudioRep] = []

    for period in root:
        if _local_name(period) != "Period":
            continue
        for adaptation_set in period:
            if _local_name(adaptation_set) != "AdaptationSet":
                continue
            for representation in adaptation_set:
                if _local_name(representation) != "Representation":
                    continue

                attrs = _merge_dash_attribs(period, adaptation_set, representation)
                content_type = _classify_dash_content_type(attrs)
                if content_type is None:
                    continue

                hierarchy = (root, period, adaptation_set, representation)
                rep_url = _resolve_dash_base_url(hierarchy, base_url)
                has_segments = _has_segment_template_or_list((representation, adaptation_set, period))

                rep_id = attrs.get("id", "")
                bandwidth = _parse_int(attrs.get("bandwidth"))
                codecs = attrs.get("codecs", "").strip() or None

                if content_type == "audio":
                    is_direct = _has_base_url((representation, adaptation_set)) and not has_segments
                    asr = _parse_int(attrs.get("audioSamplingRate"))
                    audio_reps.append(
                        {
                            "id": rep_id,
                            "url": rep_url,
                            "bandwidth": bandwidth or 0,
                            "asr": asr or 0,
                            "codecs": codecs,
                            "lang": attrs.get("lang"),
                            "is_direct": is_direct,
                        }
                    )
                else:
                    height = _parse_int(attrs.get("height"))
                    if height is None or height <= 0:
                        continue
                    is_direct = _has_base_url((representation,)) and not has_segments
                    width = _parse_int(attrs.get("width"))
                    fps = _parse_frame_rate(attrs.get("frameRate"))
                    video_reps.append(
                        {
                            "id": rep_id,
                            "url": rep_url,
                            "width": width,
                            "height": height,
                            "bandwidth": bandwidth,
                            "fps": fps,
                            "codecs": codecs,
                            "is_direct": is_direct,
                        }
                    )

    if not video_reps:
        return []

    best_audio: _DashAudioRep | None = (
        max(audio_reps, key=lambda r: (r["bandwidth"], r["asr"])) if audio_reps else None
    )
    clean_audio_tracks: list[AudioTrackInfo] = [
        {
            "id": a["id"],
            "url": a["url"],
            "bandwidth": a["bandwidth"],
            "asr": a["asr"],
            "codecs": a["codecs"],
            "lang": a["lang"],
        }
        for a in audio_reps
    ]

    direct_video_reps = [r for r in video_reps if r["is_direct"]]
    if direct_video_reps:
        best_audio_url: str | None = (
            best_audio["url"] if (best_audio is not None and best_audio["is_direct"]) else None
        )
        videos: list[Video[dict[str, Any]]] = []
        for v_rep in direct_video_reps:
            extra = _build_video_extra(
                base_extra,
                width=v_rep["width"],
                height=v_rep["height"],
                bandwidth=v_rep["bandwidth"],
                fps=v_rep["fps"],
                codecs=v_rep["codecs"],
                representation_id=v_rep["id"],
                audio_tracks=clean_audio_tracks,
            )

            videos.append(
                Video(
                    url=v_rep["url"],
                    quality=v_rep["height"],
                    format="mpd",
                    headers=dict(headers) if headers else {},
                    audio_url=best_audio_url,
                    extra=extra,
                )
            )
        videos.sort(key=lambda v: v.quality)
        return videos

    # SegmentTemplate / SegmentList chunked MPD -> emit a single enriched Video
    video_reps.sort(key=lambda r: (r["height"], r["bandwidth"] or 0))
    max_quality = max(r["height"] for r in video_reps)
    representations_meta: list[DashRepresentationInfo] = [
        {
            "id": r["id"],
            "width": r["width"],
            "height": r["height"],
            "bandwidth": r["bandwidth"],
            "fps": r["fps"],
            "codecs": r["codecs"],
        }
        for r in video_reps
    ]

    summary_extra: dict[str, Any] = dict(base_extra) if base_extra else {}
    summary_extra["representations"] = representations_meta
    if len(clean_audio_tracks) > 1:
        summary_extra["audio_tracks"] = [dict(t) for t in clean_audio_tracks]

    return [
        Video(
            url=base_url,
            quality=max_quality,
            format="mpd",
            headers=dict(headers) if headers else {},
            audio_url=None,
            extra=summary_extra,
        )
    ]


async def expand_video(
    video: Video[Any],
    client: AsyncClient,
) -> list[Video[Any]]:
    """Загрузить и раскрыть манифест HLS (``.m3u8``) или DASH (``.mpd``) для одного :class:`Video`.

    Если поток не является манифестом HLS или DASH (например, имеет формат ``mp4``),
    функция возвращает ``[video]`` без выполнения сетевых запросов.
    При любых сетевых ошибках, HTTP-статусе ``>= 400``, некорректном формате манифеста
    или медиаплейлисте сегментов (``#EXT-X-TARGETDURATION``) возвращает исходный
    ``[video]`` (graceful fallback).

    Args:
        video: Исходный объект :class:`Video`.
        client: Асинхронный HTTP-клиент :class:`httpx2.AsyncClient`.

    Returns:
        Список раскрытых объектов :class:`Video` по разрешениям или ``[video]``.
    """
    mode = resolve_stream_mode(video.format)
    if mode == "binary":
        mode = resolve_stream_mode(video.url)
    if mode not in ("hls", "dash"):
        return [video]

    try:
        resp = await client.get(
            video.url,
            headers=dict(video.headers) if video.headers else None,
            follow_redirects=True,
        )
        if resp.status_code >= 400:
            return [video]

        final_url = str(resp.url)
        base_extra: Mapping[str, Any] | None = (
            video.extra if isinstance(video.extra, Mapping) else None
        )

        if mode == "hls":
            expanded = parse_hls_master(
                resp.text,
                final_url,
                headers=video.headers,
                base_extra=base_extra,
            )
        else:
            expanded = parse_dash_mpd(
                resp.content,
                final_url,
                headers=video.headers,
                base_extra=base_extra,
            )
    except Exception:
        return [video]

    return expanded if expanded else [video]


async def expand_videos(
    videos: Sequence[Video[Any]],
    client: AsyncClient,
) -> list[Video[Any]]:
    """Последовательно раскрыть манифесты HLS и DASH для коллекции объектов :class:`Video`.

    Бинарные потоки (``mp4``, ``webm``) пропускаются без сетевых запросов, а мастер-манифесты
    ``.m3u8`` и ``.mpd`` заменяются списком конкретных качеств с сохранением fallback
    на исходный :class:`Video` при ошибках сети.

    Args:
        videos: Последовательность объектов :class:`Video`.
        client: Асинхронный HTTP-клиент :class:`httpx2.AsyncClient`.

    Returns:
        Плоский список объектов :class:`Video` после раскрытия всех манифестов.
    """
    result: list[Video[Any]] = []
    for video in videos:
        expanded = await expand_video(video, client)
        result.extend(expanded)
    return result
