import re
from typing import Any

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors._parsers import aniboom_parser as p
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.models import Source, Video


class Aniboom(VideoExtractor):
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

    VIDEO_HEADERS = {
        # headers ключи заголовки должны быть в "Title Case", иначе видеопоток вернёт 403 статус код
        "Referer": "https://aniboom.one/",
        # эмпирически выявлено, что "Accept-Language": "ru-RU" увеличивает скорость загрузки
        # иначе она очень низкая, не пригодная для использования
        "Accept-Language": "ru-RU",
        "Origin": "https://aniboom.one",
    }

    RE_TITLE_ERROR = re.compile(r"<title>(.+?)</title>")

    async def extract(self, source: Source | str) -> list[Video[dict[str, Any]]]:
        if isinstance(source, Source):
            source_url = source.url
            req_headers = {"Referer": self.DEFAULT_REFERER, **source.headers}
            req_cookies = source.cookies or None
        else:
            source_url = source
            req_headers = {"Referer": self.DEFAULT_REFERER}
            req_cookies = None

        resp = await self.client.get(source_url, headers=req_headers, cookies=req_cookies)

        # видео удалено или пропущены GET params episode=[0-9]+&translation=[0-9]+
        if resp.status_code == 404:
            match = self.RE_TITLE_ERROR.search(resp.text)
            msg = match[1] if match else "Not Found"
            err_msg = (
                f"Aniboom returns 404 code with `{msg}` error. "
                f"Maybe you missing `episode` and `translation` GET params or your IP in geoblock?"
            )
            raise APIExtractorError(err_msg)

        page = p.PageAniboom(resp.text).parse()

        # backend может не вернуть dash плейлист, но там будет m3u8
        # https://github.com/vypivshiy/ani-cli-ru/issues/29
        #
        # { ...
        # "dash":"{\"src\":\"https:...master_device.m3u8\",\
        # "type\":\"application\\\/dash+xml\"}",
        # ... }
        dash_src = page["data_parameters"].get("dash", {}).get("src", "")
        hls_src = page["data_parameters"].get("hls", {}).get("src", "")
        if dash_src.endswith(".m3u8"):
            return [
                Video(format="m3u8", quality=1080, url=hls_src or dash_src, headers=self.VIDEO_HEADERS)
            ]

        videos: list[Video[dict[str, Any]]] = []
        if dash_src:
            videos.append(
                Video(format="mpd", quality=1080, url=dash_src, headers=self.VIDEO_HEADERS)
            )
        if hls_src:
            videos.append(
                Video(format="m3u8", quality=1080, url=hls_src, headers=self.VIDEO_HEADERS)
            )
        return videos
