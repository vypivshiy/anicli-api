import re
from typing import Any

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.models import Source, Video


class Sibnet(VideoExtractor):
    # реализация скопирована из yt-dlp, так оно работает и не меняется много лет...
    # не выявнено использования embed варианта, поэтому так минимально
    # https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/sibnet.py
    URL_PATTERN = re.compile(r"https?://(www\.)?video\.sibnet")

    async def extract(self, source: str | Source[Any]) -> list[Video[Any]]:
        source_url = source.url if isinstance(source, Source) else source
        resp = await self.client.get(source_url)
        if path := re.search(r'"(?P<url>/v/.*?\.mp4)"', resp.text):
            url = f"https://video.sibnet.ru{path[1]}"
            # без referer не запуститься обратите внимание
            return [Video(format="mp4", quality=480, url=url, headers={"Referer": source_url})]
        raise APIExtractorError()