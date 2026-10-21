"""Экстрактор видеопотоков из стороннего плеера Aniboom (aniboom.one)."""

from __future__ import annotations

import json
import re
from typing import Any, Mapping

import httpx2

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors._parsers import aniboom_parser as p
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.models import SourceTarget, Video
from anicli_api2.tools.manifest import expand_videos


def _extract_stream_src(raw: Any, fallback: str = "") -> str:
    """Извлекает строковый URL потока из поля ``dash`` / ``hls`` в ``data-parameters``."""
    if isinstance(raw, Mapping):
        return str(raw.get("src") or fallback)
    if isinstance(raw, str) and raw:
        if raw.startswith("{"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, Mapping):
                    return str(parsed.get("src") or fallback)
            except ValueError:
                pass
        return raw
    return fallback


class Aniboom(VideoExtractor):
    """Экстрактор DASH (``.mpd``) и HLS (``.m3u8``) потоков из embed-страниц Aniboom.

    Особенности плеера:
    - Для получения HTML страницы плеера требуется заголовок ``Referer`` (по умолчанию
      ``https://animego.me/``, может быть переопределён через ``Source.headers``).
    - Для воспроизведения полученных потоков медиаплеер должен передавать заголовки
      из :attr:`VIDEO_HEADERS` в ``Title-Case`` регистре (включая ``Accept-Language: ru-RU``
      для снятия ограничения скорости).
    - Иногда бэкенд Aniboom возвращает ссылку ``.m3u8`` внутри поля ``dash.src`` вместо ``.mpd``;
      в этом случае экстрактор возвращает единый ``m3u8`` поток.
    """

    URL_PATTERN = re.compile(
        r"""
        https?://(?:www\.)?
        aniboom\.one/
        embed/
        [a-zA-Z0-9-_]+
        """,
        re.X,
    )

    DEFAULT_REFERER = "https://animego.me/"
    """Заголовок ``Referer`` по умолчанию для запроса embed-страницы Aniboom."""

    VIDEO_HEADERS: dict[str, str] = {
        "Referer": "https://aniboom.one/",
        "Accept-Language": "ru-RU",
        "Origin": "https://aniboom.one",
    }
    """Заголовки для воспроизведения потоков Aniboom (ключи строго в ``Title-Case``)."""

    RE_TITLE_ERROR = re.compile(r"<title>(.+?)</title>")
    """Регулярное выражение для извлечения заголовка ошибки при статусе HTTP 404."""

    async def extract(self, source: SourceTarget[Any]) -> list[Video[dict[str, Any]]]:
        """Извлекает список видеопотоков (``mpd`` и ``m3u8``) из ссылки или :class:`~anicli_api2.models.Source` Aniboom.

        Мастер-манифесты ``.m3u8`` и ``.mpd`` автоматически раскрываются через
        :func:`~anicli_api2.tools.manifest.expand_videos` (с сохранением исходных
        ``1080p`` записей при недоступности манифестов).

        Args:
            source: Объект :class:`~anicli_api2.models.Source` или прямая ссылка на ``aniboom.one/embed/...``.

        Returns:
            Список объектов :class:`~anicli_api2.models.Video` с заголовками :attr:`VIDEO_HEADERS`.

        Raises:
            APIExtractorError: При ошибке HTTP 404/403, сбое парсинга ``#video[data-parameters]``
                или отсутствии ссылок на потоки.
        """
        item = self._normalize_source(source)
        assert item.url is not None
        source_url = item.url
        req_headers = {"Referer": self.DEFAULT_REFERER, **item.headers}
        req_cookies = dict(item.cookies) if item.cookies else None

        try:
            resp = await self.client.get(source_url, headers=req_headers, cookies=req_cookies)
        except httpx2.HTTPError as exc:
            raise APIExtractorError(f"[Aniboom] Transport error while fetching {source_url}: {exc}") from exc

        if resp.status_code == 404:
            match = self.RE_TITLE_ERROR.search(resp.text)
            msg = match[1] if match else "Not Found"
            err_msg = (
                f"Aniboom returns 404 code with `{msg}` error. "
                f"Maybe you missing `episode` and `translation` GET params or your IP in geoblock?"
            )
            raise APIExtractorError(err_msg)

        if not resp.is_success:
            raise APIExtractorError(f"[Aniboom] HTTP {resp.status_code} while fetching {source_url}")

        try:
            page = p.PageAniboom(resp.text).parse()
        except Exception as exc:
            raise APIExtractorError(f"[Aniboom] Failed to parse player page {source_url}: {exc}") from exc

        data_params: Mapping[str, Any] = page.get("data_parameters", {})
        dash_fallback = page.get("dash") or ""
        hls_fallback = page.get("hls") or ""

        dash_src = _extract_stream_src(data_params.get("dash"), dash_fallback)
        hls_src = _extract_stream_src(data_params.get("hls"), hls_fallback)

        videos: list[Video[dict[str, Any]]] = []
        if dash_src.endswith(".m3u8"):
            videos.append(
                Video(
                    format="m3u8",
                    quality=1080,
                    url=hls_src or dash_src,
                    headers=dict(self.VIDEO_HEADERS),
                )
            )
        else:
            if dash_src:
                videos.append(
                    Video(
                        format="mpd",
                        quality=1080,
                        url=dash_src,
                        headers=dict(self.VIDEO_HEADERS),
                    )
                )
            if hls_src:
                videos.append(
                    Video(
                        format="m3u8",
                        quality=1080,
                        url=hls_src,
                        headers=dict(self.VIDEO_HEADERS),
                    )
                )

        if not videos:
            raise APIExtractorError(f"[Aniboom] No playable video streams found for {source_url}")

        return await expand_videos(videos, self.client)
