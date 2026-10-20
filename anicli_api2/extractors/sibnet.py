"""Экстрактор видеопотоков из стороннего плеера Sibnet (video.sibnet.ru)."""

from __future__ import annotations

import re
from typing import Any

import httpx2

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.models import SourceTarget, Video


class Sibnet(VideoExtractor):
    """Экстрактор прямых MP4-потоков из видеоплеера Sibnet (``video.sibnet.ru``).

    Извлекает относительный путь ``/v/...mp4`` из скрипта инициализации плеера на странице
    и формирует объект :class:`~anicli_api2.models.Video` с обязательным заголовком ``Referer``.
    """

    URL_PATTERN = re.compile(r"https?://(?:www\.)?video\.sibnet")

    _RE_MP4_PATH = re.compile(r'"(?P<url>/v/.*?\.mp4)"')

    async def extract(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        """Извлекает прямой MP4-поток (480p) из страницы плеера Sibnet.

        Args:
            source: Объект :class:`~anicli_api2.models.Source` или прямая ссылка на ``video.sibnet.ru``.

        Returns:
            Список из одного объекта :class:`~anicli_api2.models.Video` (``format="mp4"``, ``quality=480``)
            с заголовком ``Referer``, указывающим на страницу плеера.

        Raises:
            APIExtractorError: Если URL не поддерживается, сервер вернул ошибку HTTP
                или ссылка на ``.mp4`` не найдена в теле страницы.
        """
        item = self._normalize_source(source)
        assert item.url is not None
        source_url = item.url
        req_headers = dict(item.headers) if item.headers else None
        req_cookies = dict(item.cookies) if item.cookies else None

        try:
            resp = await self.client.get(source_url, headers=req_headers, cookies=req_cookies)
        except httpx2.HTTPError as exc:
            raise APIExtractorError(f"[Sibnet] Transport error while fetching {source_url}: {exc}") from exc

        if not resp.is_success:
            raise APIExtractorError(f"[Sibnet] HTTP {resp.status_code} while fetching {source_url}")

        if match := self._RE_MP4_PATH.search(resp.text):
            url = f"https://video.sibnet.ru{match['url']}"
            return [Video(format="mp4", quality=480, url=url, headers={"Referer": source_url})]

        raise APIExtractorError(f"[Sibnet] Failed to extract mp4 stream URL from {source_url}")
