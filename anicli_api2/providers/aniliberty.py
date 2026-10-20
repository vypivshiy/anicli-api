import re
from typing import Any, TypedDict, cast

from anicli_api2.exceptions import APIProviderError
from anicli_api2.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api2.providers._parsers import aniliberty_parser as p
from anicli_api2.providers.base import ANIME_URL, BaseProvider


class T_CatalogExtra(TypedDict):
    json: p.CatalogReleaseJson


class T_EpisodeExtra(TypedDict):
    json: p.EpisodeJson

class T_SoureExtra(TypedDict):
    json: p.EpisodeJson
    hls_480: str
    hls_720: str
    hls_1080: str

class Aniliberty(BaseProvider):
    # API only
    # TODO: site endpoint support? https://aniliberty.top
    URL_PATTERN = re.compile(r"https://aniliberty\.top/")
    BASE_URL = "https://aniliberty.top/api/v1"

    async def search(self, query: str) -> list[SearchItem[T_CatalogExtra]]:
        result = await p.AnilibertyApi.async_search_catalog(self.client, search=query)
        if not result.is_ok:
            return []
        value = result.value
        value = cast(p.CatalogReleasesResponseJson, value)
        return [
            SearchItem(
                id=i["id"],
                title=i["name"]["main"],
                url="_",  # TODO
                thumbnail=i["poster"]["thumbnail"],
                extra={"json": i}
            ) 
            for i in value["data"]
        ]

    async def ongoing(self) -> list[OngoingItem[T_CatalogExtra]]:
        result = await p.AnilibertyApi.async_ongoing_catalog(self.client)
        if not result.is_ok:
            return []
        value = result.value
        value = cast(p.CatalogReleasesResponseJson, value)
        return [
            OngoingItem(
                id=i["id"]
                title=i["name"]["main"],
                thumbnail=i["poster"]["thumbnail"],
                url="_",  # STUB
                extra={"json": i}
            )
            for i in value["data"]
        ]

    async def get_anime(self, target: OngoingItem[T_CatalogExtra] | SearchItem[T_CatalogExtra] | ANIME_URL) -> Anime[T_CatalogExtra]:
        # eg str input 
        # https://aniliberty.top/anime/releases/release/aoashi-season-2

        return Anime(
            id=target.id,
            title=target.title,
            thumbnail=target.thumbnail,
            description=target.extra["json"]["description"],
            extra={"json": target.extra["json"]}
        )

    async def get_episodes(self, anime: Anime[T_CatalogExtra]) -> list[Episode[T_EpisodeExtra]]:
        # https://anilibria.top/api/docs/v1#/Аниме.Релизы/1a04f3ab108f6960aacb815ecabe29d2
        release_id = anime.id
        result = await p.AnilibertyApi.async_get_release(self.client, id=int(release_id))
        if not result.is_ok:
            return []
        value = result.value
        value = cast(p.ReleaseDetailJson, value)
        episodes = [
            Episode(
                id=i["id"],
                # swagger schema says, contains string, but can be null
                title=i["name"] or "Episode",
                ordinal=int(i["ordinal"]),
                extra={"json": i},
            )
            for i in value["episodes"]
            ]
        return episodes

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_SoureExtra]]:
        return [
            Source(
                title="Aniliberty",
                url="_",  # Stub
                extra={"json": episode.extra["json"],
                       "hls_480": episode.extra["json"]["hls_480"],
                       "hls_720": episode.extra["json"]["hls_720"],
                       "hls_1080": episode.extra["json"]["hls_1080"],
                       }
            )
        ]

    async def get_videos(self, source: Source[T_SoureExtra] | str) -> list[Video[Any]]:
        # TODO: move to extractors?
        return [
            Video(format="m3u8", url=source.extra["hls_480"], quality=480),
            Video(format="m3u8", url=source.extra["hls_720"], quality=720),
            Video(format="m3u8", url=source.extra["hls_1080"], quality=1080),
        ]