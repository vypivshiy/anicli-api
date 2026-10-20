import re
from typing import Any, cast

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.extractors._parsers import aksor_parser as p
from anicli_api2.models import Source, Video


class Aksor(VideoExtractor):
    # реализация скопирована из yt-dlp, так оно работает и не меняется много лет...
    # не выявнено использования embed варианта, поэтому так минимально
    # https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/sibnet.py
    URL_PATTERN = re.compile(
        r"""
        https?://(www\.)?
        (player)?\.
        aksor(\.yani)?\.tv
        /video
    """,
        re.X,
    )
    _QUALITY_KEYS = {"q1080": 1080, "q360": 360, "q480": 480, "q720": 720, "q2k": 2048, "q4k": 4096}

    async def extract(self, source: str | Source[Any]) -> list[Video[Any]]:
        source_url = source.url if isinstance(source, Source) else source
        # "https://player.aksor.tv/video/be348c0423c77acd06f24bcbee51c5fc"
        source_url = source_url.split("?", 1)[0]
        video_id = source_url.split("/")[-1]
        result = await p.AksorPlayerApi.async_fetch(self.client, video_id=video_id)
        if not result.is_ok:
            return []
        value = result.value
        value = cast(p.AksorAPIResponseJson, value)
        videos: list[Video] = []
        for quality, video_url in value["qualities"].items():
            if not video_url:
                continue
            quality = self._QUALITY_KEYS[quality]
            type_ = video_url.split(".")[-1]
            videos.append(
                Video(
                    format=type_,
                    url=video_url,
                    quality=quality,
                )
            )
        return videos