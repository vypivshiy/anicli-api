from ast import parse
import re
from typing import Any, cast
from urllib.parse import urlsplit, parse_qs, unquote_plus

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors._parsers import cdnvideohub_parser as p
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.models import Source, Video


class CdnVideoHub(VideoExtractor):
    # ???
    # https://animego.me/cdn-iframe/56854/AniLiberty/1/1
    # https://animego.me/cdn-iframe/47158/Dream Cast/1/1
    # https://ru.yummyani.me/iframeCVH.html?dubbing_code=Sanae&anime_id=339&episode=1&dubbing=%D0%9E%D0%B7%D0%B2%D1%83%D1%87%D0%BA%D0%B0+Sanae
    # https://animego.me/cdn-iframe/63489/1/1?dubbing=Dream%20Cast
    URL_PATTERN = re.compile(
        r"""
    # HTML params include (universal)
    (?:)
    """,
        re.X,
    )

    _RESOLUTION_MAPPING = {
        "mpegTinyUrl": 144,
        "mpegLowestUrl": 240,
        "mpegLowUrl": 360,
        "mpegMediumUrl": 480,
        "mpegHighUrl": 720,
        "mpegFullHdUrl": 1080,
        "mpegQhdUrl": 1440,
        "mpeg2kUrl": 2048,
        "mpeg4kUrl": 4096,
    }

    async def playlist_from_vk_id(self, vk_id: str) -> list[Video[dict[str, Any]]]:
        result = await p.CdnVideoHubAPI.async_from_vkid(self.client, id=vk_id)
        if not result.is_ok:
            raise APIExtractorError()
        value = cast(p.CdnVideoFromIdResponseJson, result.value)

        sources: dict[str, str] = dict(value["sources"])  # type: ignore[arg-type]
        videos: list[Video[dict[str, Any]]] = []
        # playlist master, обработать в конце
        hls_video = sources.pop("hlsUrl", "")
        dash_video = sources.pop("dashUrl", "")
        headers_stream = {"User-Agent": self.client.headers["User-Agent"]}
        for k, video in sources.items():
            if not video:
                continue
            quality = self._RESOLUTION_MAPPING.get(k, 0)
            videos.append(
                Video(
                    url=video,
                    format="mp4",
                    quality=quality,
                    # обязательно должен совпадать IP адрес и заголовок откуда делали запрос, иначе видеопоток не вернёт
                    headers=headers_stream,
                )
            )
        if videos:
            # hls, dash playlist - максимальное качество видео
            # TODO: API на парсинг плейлистов
            videos.sort(key=lambda i: i.quality)
            max_quality = videos[-1].quality
            if hls_video:
                videos.append(Video(url=hls_video, format="m3u8", quality=max_quality, headers=headers_stream))
            if dash_video:
                videos.append(Video(url=dash_video, format="mpd", quality=max_quality, headers=headers_stream))
        return videos

    # TODO: typing
    async def playlist_from_page_params(
        self, pub: str, aggr: str, id: str, episode: int, season: int, dubber: str
    ) -> list[Video[dict[str, Any]]]:
        result = await p.CdnVideoHubAPI.async_get_params_from_page(self.client, pub=pub, aggr=aggr, id=id)
        if not result.is_ok:
            raise APIExtractorError()
        value = cast(p.CdnVideoHubResponseJson, result.value)
        for data in value["items"]:
            if data["episode"] == episode and data["season"] == season and data["voiceStudio"] == dubber:
                vk_id = data["vkId"]
                return await self.playlist_from_vk_id(vk_id)
        raise APIExtractorError()

    async def extract(self, source: Source | str) -> list[Video[dict[str, Any]]]:
        if isinstance(source, Source):
            source_url = source.url
            cvh_extra = source.extra.get("cdnvideohub", {})

            # стратегия 1: если есть vk_id - парсим через его API
            if vk_id := cvh_extra.get("vk_id"):
                return await self.playlist_from_vk_id(vk_id=vk_id)

            # стратегия 2. нужны:
            # pub/data_publisher_id
            # aggr/data_aggregator
            # id/data_title_id
            # season, episode, dubber необходим для извлечения конкретного эпизода
            # обычно на странице находится в атрибутах тега <video-player> или js скриптах плейлиста
            # также, нужны дополнительные данные как episode, season, voiceStudio
            if (
                cvh_extra
                and (pub := cvh_extra.get("pub"))
                and (aggr := cvh_extra.get("aggr"))
                and (id := cvh_extra.get("id"))
                and (episode := cvh_extra.get("episode"))
                and (season := cvh_extra.get("season"))
                and (dubber := cvh_extra.get("dubber"))
            ):
                return await self.playlist_from_page_params(pub, aggr, id, episode, season, dubber)
        # стратегия 3: извлекать со страницы vk_id/ или pub, aggr, id
        elif isinstance(source, str):
            if "//animego" in source and "/cdn-iframe/" in source:
                # parse episode params
                # https://animego.me/cdn-iframe/63489/1/3?dubbing=Dream%20Cast
                if "?dubbing=" in source:
                    parts = re.search(r"/cdn-iframe/(?P<id>\d+)/(?P<season>\d+)/(?P<episode>\d+)\?dubbing\=(?P<dubbing>.*)", source).groupdict()
                else:
                    # https://animego.me/cdn-iframe/47158/Dream Cast/1/1
                    parts = re.search(r"/cdn-iframe/(?P<id>\d+)/(?P<dubber>.*)/(?P<season>\d+)/(?P<episode>\d+)", source).groupdict()
                
                
                resp = await self.client.get(source)

                page = p.PageParseCdnVideoData(resp.text).parse()
                pub, aggr, id = page["data_publisher_id"], page["data_aggregator"], page["data_title_id"]
                return await self.playlist_from_page_params(pub, aggr, id, parts["episode"], parts["season"], unquote_plus(parts["dubber"]))
            # https://ru.yummyani.me/iframeCVH.html?dubbing_code=Sanae&anime_id=339&episode=1&dubbing=%D0%9E%D0%B7%D0%B2%D1%83%D1%87%D0%BA%D0%B0+Sanae
            # ВОЗМОЖНО ЕСТЬ ЗЕРКАЛА
            elif "yummyani.me/iframeCVH.html?" in source:
                # TODO: move to cdnvideohub.kdl. this pilot impl, later refactoring
                from anicli_api2.providers._parsers.yummy_anime_me_parser import PageJsCVHParams, extract_cvh_path
                params = parse_qs(urlsplit(source).query)
                dubbing_code = unquote_plus(params["dubbing_code"][0])
                anime_id = params["anime_id"][0]
                episode = int(params["episode"][0])
                
                resp = await self.client.get(source)
                js_path = extract_cvh_path(resp.text)
                js_url = f"https://yummyani.me/{js_path}"
                resp_js = await self.client.get(js_url)
                js = PageJsCVHParams(resp_js.text).parse()

                pub, aggr = js["data_pub_id"], js["aggr"]
                # TODO: season optional argument
                return await self.playlist_from_page_params(pub, aggr, anime_id, episode, 1, dubbing_code)
        
            raise APIExtractorError("Unknown cdnvideohub target", source)

