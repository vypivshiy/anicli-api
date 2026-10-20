import re
from typing import Any, TypedDict, cast
from httpx2 import HTTPError

from anicli_api2.exceptions import APIProviderError
from anicli_api2.models import Anime, Episode, OngoingItem, SearchItem, Source, Video
from anicli_api2.providers._parsers import dreamerscast_parser as p
from anicli_api2.providers.base import ANIME_URL, BaseProvider


class T_Extra(TypedDict):
    json: p.ReleaseJson

class T_AnimeExtra(TypedDict):
    player_js_encoded: str
    player_js_url: str

class DreamersCast(BaseProvider):
    BASE_URL = "https://dreamerscast.com/"

    async def search(self, query: str) -> list[SearchItem[T_Extra]]:
        result = await p.DreamcastAPI.async_search(self.client, query=query)
        if not result.is_ok:
            # TODO: handle errors
            return []
        releases = result.value
        releases = cast(p.DreamCastResponseJson, releases)
        results = [
            SearchItem(
                id=str(i["id"]),
                title=i["russian"] if i.get("russian", None) else i["original"],
                thumbnail=i["image"],
                url=i["url"],
                extra={"json": i},
            )
            for i in releases["releases"]
        ]
        return results

    async def ongoing(self) -> list[OngoingItem[T_Extra]]:
        result = await p.DreamcastAPI.async_ongoing(self.client)
        if not result.is_ok:
            # TODO: handle errors
            return []
        releases = result.value
        releases = cast(p.DreamCastResponseJson, releases)
        results = [
            OngoingItem(
                id=str(i["id"]),
                title=i["russian"] if i.get("russian", None) else i["original"],
                thumbnail=i["image"],
                url=i["url"],
                extra={"json": i},
            )
            for i in releases["releases"]
        ]
        return results

    async def get_anime(self, target: OngoingItem[T_Extra] | SearchItem[T_Extra] | ANIME_URL) -> Anime[T_AnimeExtra]:
        # TODO: url handle
        # TODO: this path or full url?
        resp = await self.client.get(target.url)
        page = p.PageAnime(resp.text).parse()
        return Anime(
            id=target.id,
            title=page["title"],
            thumbnail=page["thumbnail"],
            description=page["description"],
            extra={"player_js_encoded": page["player_js_encoded"], "player_js_url": page["player_js_url"]}
        )


    async def get_episodes(self, anime: Anime[T_AnimeExtra]) -> list[Episode[Any]]:
        # дублирование extractor логики
        from anicli_api2.extractors.dreamcast import extract_playlist
        resp = await self.client.get(anime.extra["player_js_url"])
        playlist = extract_playlist(resp.text, anime.extra["player_js_encoded"])
        # parse to episode objects
        return await super().get_episodes(anime)

    async def get_sources(self, episode: Episode[Any]) -> list[Source[Any]]:
        return await super().get_sources(episode)

    async def get_videos(self, source: Source[Any] | str) -> list[Video[Any]]:
        return await super().get_videos(source)