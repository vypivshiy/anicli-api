import re
from typing import Any, TypedDict, cast
from httpx2 import HTTPError

from anicli_api2.exceptions import APIProviderError
from anicli_api2.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api2.providers._parsers import animevost_parser as p
from anicli_api2.providers.base import ANIME_URL, BaseProvider


class T_Extra(TypedDict):
    json: p.ItemJson

class T_EpisodeExtra(TypedDict):
    json: p.PlaylistResponseJson

class AnimeVost(BaseProvider):
    BASE_URL = "https://api.animevost.org/v1/"
    # todo: cover extract 
    async def search(self, query: str) -> list[SearchItem[T_Extra]]:
        result = await p.AnimeVostAPI.async_search(self.client, query=query)
        if not result.is_ok:
            # TODO: handle errors
            return []
        value = result.value
        value = cast(p.SearchResponseJson, value)
        results = [
            SearchItem(
                id=str(i["id"]),
                title=i["title"],
                thumbnail=i["urlImagePreview"],
                url="_",  # stub,
                extra={"json": i}
            )
            for i in value["data"]
        ]
        return results

    async def ongoing(self) -> list[OngoingItem[T_Extra]]:
        result = await p.AnimeVostAPI.async_last(self.client, page=1, quantity=30)
        if not result.is_ok:
            # TODO: handle errors
            return []
        value = result.value
        value = cast(p.SearchResponseJson, value)
        results = [
            OngoingItem(
                id=str(i["id"]),
                title=i["title"],
                thumbnail=i["urlImagePreview"],
                url="_",  # stub,
                extra={"json": i},
            )
            for i in value["data"]
        ]
        return results

    async def get_anime(self, target: OngoingItem[T_Extra] | SearchItem[T_Extra] | ANIME_URL) -> Anime[T_Extra]:
        # TODO: cover
        # https://animevost.org/
        # https://v14.vost.pw/ - mirrors too
        return Anime(
            id=target.id,
            title=target.title,
            thumbnail=target.thumbnail,
            description=target.extra["json"]["description"],
            extra={"json": target.extra["json"]}
        )

    async def get_episodes(self, anime: Anime[T_Extra]) -> list[Episode[T_EpisodeExtra]]:
        result = await p.AnimeVostAPI.async_playlist(
            self.client, id=int(anime.id))
        if not result.is_ok:
            # TODO: handle errors
            return []
        value = result.value
        value = cast(list[p.PlaylistResponseJson], value)
        results = [
            Episode(id="_", title=data["name"], ordinal=i, extra={"json": data}) 
            for i, data in enumerate(value, 1)
        ]
        return results

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_EpisodeExtra]]:
        return [
            Source(id=episode.id, title=episode.title, url="_", extra={"json": episode.extra["json"]})
        ]

    async def get_videos(self, source: Source[T_EpisodeExtra] | str) -> list[Video[Any]]:
        videos = [Video(format="mp4", quality=480, url=source.extra["json"]["std"])]
        # может отстуствовать HD (720p) видео
        # нужен образец такого тайтла
        try:
            # TODO: maybe use stream and try load first bytes?
            if (await self.client.head(source.extra["json"]["hd"], follow_redirects=True)).is_success:
                videos.append(Video(format="mp4", quality=720, url=source.extra["json"]["hd"]))
        except HTTPError:
            pass
        return videos
