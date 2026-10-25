"""Экстрактор видеопотоков из стороннего плеера Aksor (player.aksor.tv, player.aksor.yani.tv)."""

from __future__ import annotations

import re
from typing import Any, ClassVar

from anicli_api.exceptions import APIExtractorError
from anicli_api.extractors._parsers import aksor as p
from anicli_api.extractors.base import VideoExtractor
from anicli_api.models import SourceTarget, Video
from anicli_api.tools.manifest import expand_videos


class Aksor(VideoExtractor):
    """Экстрактор видеопотоков из REST API плеера Aksor (``player.aksor.tv/video/<id>``)."""

    URL_PATTERN = re.compile(
        r"""
        https?://(?:www\.)?
        (?:player\.)?
        aksor(?:\.yani)?\.tv
        /video
        """,
        re.X,
    )

    _QUALITY_KEYS: ClassVar[dict[str, int]] = {
        "q360": 360,
        "q480": 480,
        "q720": 720,
        "q1080": 1080,
        "q2k": 2048,
        "q4k": 4096,
    }

    async def extract(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        item = self._normalize_source(source)
        assert item.url is not None
        source_url = item.url

        clean_url = source_url.split("?", 1)[0].rstrip("/")
        video_id = clean_url.rsplit("/", 1)[-1]
        if not video_id or video_id == "video":
            raise APIExtractorError(f"[Aksor] Missing video_id in URL {source_url!r}")

        req_kwargs: dict[str, Any] = {}
        if item.headers:
            req_kwargs["headers"] = dict(item.headers)
        if item.cookies:
            req_kwargs["cookies"] = dict(item.cookies)

        value = self._unwrap(await p.AksorPlayerApi.async_fetch(self.client, video_id=video_id, **req_kwargs))

        videos: list[Video[Any]] = []
        for quality_key, video_url in value["qualities"].items():
            if not video_url or not isinstance(video_url, str):
                continue
            quality = self._QUALITY_KEYS.get(quality_key)
            if quality is None:
                continue
            ext = video_url.split("?", 1)[0].rsplit(".", 1)[-1]
            videos.append(
                Video(
                    format=ext,
                    url=video_url,
                    quality=quality,
                )
            )

        if not videos:
            raise APIExtractorError(f"[Aksor] No playable video streams found for {source_url}")

        return await expand_videos(videos, self.client)
