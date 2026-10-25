"""Экстрактор видеопотоков из стороннего плеера Sibnet (video.sibnet.ru)."""

from __future__ import annotations

import re
from typing import Any

import httpx2

from anicli_api.exceptions import APIExtractorError
from anicli_api.extractors.base import VideoExtractor
from anicli_api.models import SourceTarget, Video


class Sibnet(VideoExtractor):
    """Экстрактор прямых MP4-потоков из видеоплеера Sibnet (`video.sibnet.ru`)."""

    URL_PATTERN = re.compile(r"https?://(?:www\.)?video\.sibnet")

    _RE_MP4_PATH = re.compile(r'"(?P<url>/v/.*?\.mp4)"')

    async def extract(self, source: SourceTarget[Any]) -> list[Video[Any]]:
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
