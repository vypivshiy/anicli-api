import re
from typing import Any, TypedDict

from anicli_api2.exceptions import APIProviderError
from anicli_api2.models import Anime, Episode, OngoingItem, SearchItem, Source
from anicli_api2.providers._parsers import animego_parser as p
from anicli_api2.providers.base import ANIME_URL, BaseProvider


class T_AnimeExtra(TypedDict):
    raw_json: p.ContentJson


class T_EpisodeExtra(TypedDict):
    dubbers: p.DubbersType
    videos: list[p.EpisodeVideosType]


class AnimeGo(BaseProvider):
    BASE_URL = "https://animego.me"
    URL_PATTERN = re.compile(
        r"""
        https?://(?:www\.)?   # PROTOCOL
        animego\.(?:me|org|site|one)  # known domains
        """,
        re.X,
    )

    async def search(self, query: str) -> list[SearchItem[dict[str, Any]]]:
        result = (await p.PageSearch.async_fetch(self.client, query=query)).parse()
        return [
            SearchItem(
                id=i["url_path"].removeprefix("/anime/"),
                title=i["title"],
                thumbnail=i["thumbnail"],
                url=self.BASE_URL + i["url_path"],
            )
            for i in result
        ]

    async def ongoing(self) -> list[OngoingItem[dict[str, Any]]]:
        result = (await p.PageOngoing.async_fetch(self.client)).parse()
        return [
            OngoingItem(
                id=i["url_path"].removeprefix("/anime/"),
                title=i["title"],
                thumbnail=i["thumbnail"],
                url=self.BASE_URL + i["url_path"],
            )
            for i in result
        ]

    async def get_anime(
        self, target: OngoingItem[dict[str, Any]] | SearchItem[dict[str, Any]] | ANIME_URL
    ) -> Anime[T_AnimeExtra]:
        if isinstance(target, str) and target.startswith("http"):
            # URL: 'https://animego.me/anime/eksperimenty-leyn-1114'
            url = target if target.startswith("http") else f"{self.BASE_URL}/anime/{target.removeprefix('/anime/')}"
            resp = await self.client.get(target)
            if not resp.is_success:
                # FALLBACK: если страница не доступна, API может работать
                slug = target.split("/anime/")[-1]


                # raise APIProviderError(f"Failed to fetch anime from {url}: HTTP {resp.status_code}")
            result = p.PageAnime(resp.text).parse()
        elif isinstance(target, (SearchItem, OngoingItem)):
            result = (await p.PageAnime.async_fetch(client=self.client, slug=target.id)).parse()
        else:
            raise APIProviderError(f"Unsupported target type: {type(target)!r}")
        # TODO: corner case: попробовать извлечь если не доступен title, извлечь из API с минимом
        return Anime(
            id=result["id"],
            title=result["title"],
            description=result["description"],
            thumbnail=result["thumbnail"],
            extra={"raw_json": result["raw_json"]},
        )

    async def get_episodes(
        self, anime: Anime[T_AnimeExtra] | OngoingItem[Any] | SearchItem[Any] | ANIME_URL
    ) -> list[Episode[T_EpisodeExtra]]:
        raw_id = anime if isinstance(anime, str) else anime.id
        anime_id = raw_id.rstrip("/").split("-")[-1]
        result = (await p.PageEpisode.async_fetch(self.client, anime_id=anime_id)).parse()
        return [
            Episode(
                id=i["id"],
                ordinal=i["num"],
                title=i["title"],
                extra={"dubbers": result["dubbers"], "videos": result["videos"]},
            )
            for i in result["episodes"]
        ]

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[dict[str, Any]]]:
        source_headers = {"Referer": f"{self.BASE_URL}/"}
        # если это films - парсить extra["videos"]
        # для сериалов делать запрос
        if episode.extra["videos"]:
            return [
                Source(
                    title=episode.extra["dubbers"].get(i["data_provide_dubbing"], "???"),
                    url=i["player"],
                    id=i.get("data_provider", ""),
                    headers=source_headers,
                )
                for i in episode.extra["videos"]
            ]

        result = (await p.PageSource.async_fetch(self.client, episode_id=episode.id)).parse()
        return [
            Source(
                title=result["dubbers"].get(i["data_provide_dubbing"], "???"),
                url=i["url"],
                id=i.get("data_provider", ""),
                headers=source_headers,
            )
            for i in result["videos"]
        ]


if __name__ == "__main__":
    import asyncio

    async def main():
        async with AnimeGo() as client:
            s = await client.search("lain")
            a = await client.get_anime(s[0])
            print(a)

    asyncio.run(main())


