from __future__ import annotations

import logging
import re
from typing import Any, List, Optional, cast

from attr import define, field
from httpx import Response

from anicli_api.base import (
    BaseAnime,
    BaseEpisode,
    BaseExtractor,
    BaseOngoing,
    BaseSearch,
    BaseSource,
)
from anicli_api.player.base import Video
from anicli_api.source.parsers.animego_parser import (
    ContentJson,
    EpisodeVideosType,
    PageAnime,
    PageEpisode as PageEpisode,  # noqa: F401
    PageEpisodeType,
    PageOngoing as PageOngoing,  # noqa: F401
    PageSearch as PageSearch,  # noqa: F401
    PageSource as PageSource,  # noqa: F401
)
from anicli_api.v2.models import (
    Anime as V2Anime,
    Episode as V2Episode,
    OngoingResult,
    SearchResult,
    Source as V2Source,
)
from anicli_api.v2.source.animego import AnimeGo, SyncAnimeGo
from anicli_api.v2.typing import SourceContext

logger = logging.getLogger("anicli-api")


# test not available players in country
RE_PLAYER_BLOCKED = re.compile(
    r'<div\b[^>]*\bclass\s*=\s*["\'][^"\']*\bplayer-blocked\b[^"\']*["\'][^>]*>', flags=re.IGNORECASE
)
# (msg text)
RE_DIV_H5_ERR = re.compile(
    r'<div\b([^>]*)\bclass\s*=\s*["\'][^"\']*\bh5\b[^"\']*["\']([^>]*)>(.*?)</div>', flags=re.IGNORECASE | re.DOTALL
)


class Extractor(BaseExtractor):
    BASE_URL = "https://animego.me"

    @staticmethod
    def _remove_ongoings_dups(ongoings: list["Ongoing"]) -> list["Ongoing"]:
        # remove duplicates and accumulate by episode and dubber keys
        sorted_ongs: dict[int, "Ongoing"] = {}
        for ong in ongoings:
            key = hash(ong.url + ong.episode)
            if sorted_ongs.get(key):
                sorted_ongs[key].dub += f", {ong.dub}"
            else:
                sorted_ongs[key] = ong
        return list(sorted_ongs.values())

    def search(self, query: str) -> list["Search"]:
        v2 = SyncAnimeGo(client=self.http)
        try:
            results = v2.search(query)
        except Exception:
            return []
        return [
            Search(
                title=item.title,
                thumbnail=item.thumbnail or "",
                url=item.extra.get("url_path", item.url.replace(self.BASE_URL, "")),
                _v2_result=item,
                **self._kwargs_http,
            )
            for item in results
        ]

    async def a_search(self, query: str) -> list["Search"]:
        v2 = AnimeGo(async_client=self.http_async)
        try:
            results = await v2.search(query)
        except Exception:
            return []
        return [
            Search(
                title=item.title,
                thumbnail=item.thumbnail or "",
                url=item.extra.get("url_path", item.url.replace(self.BASE_URL, "")),
                _v2_result=item,
                **self._kwargs_http,
            )
            for item in results
        ]

    def ongoing(self) -> list["Ongoing"]:
        v2 = SyncAnimeGo(client=self.http)
        try:
            results = v2.ongoing()
        except Exception:
            return []
        ongoings = [
            Ongoing(
                title=item.title,
                thumbnail=item.thumbnail or "",
                url=item.extra.get("url_path", item.url.replace(self.BASE_URL, "")),
                episode=item.extra.get("episode", ""),
                dub=item.extra.get("dub", ""),
                _v2_result=item,
                **self._kwargs_http,
            )
            for item in results
        ]
        return self._remove_ongoings_dups(ongoings)

    async def a_ongoing(self) -> list["Ongoing"]:
        v2 = AnimeGo(async_client=self.http_async)
        try:
            results = await v2.ongoing()
        except Exception:
            return []
        ongoings = [
            Ongoing(
                title=item.title,
                thumbnail=item.thumbnail or "",
                url=item.extra.get("url_path", item.url.replace(self.BASE_URL, "")),
                episode=item.extra.get("episode", ""),
                dub=item.extra.get("dub", ""),
                _v2_result=item,
                **self._kwargs_http,
            )
            for item in results
        ]
        return self._remove_ongoings_dups(ongoings)


@define(kw_only=True)
class Search(BaseSearch):
    _v2_result: Optional[SearchResult] = field(default=None, repr=False, alias="_v2_result")

    def get_anime(self) -> "Anime":
        v2 = SyncAnimeGo(client=self.http)
        target = self._v2_result if self._v2_result is not None else self.url
        v2_anime = v2.get_anime(target)
        return Anime(
            title=v2_anime.title,
            thumbnail=v2_anime.thumbnail or self.thumbnail,
            description=v2_anime.description or "",
            id=v2_anime.id,
            raw_json=v2_anime.extra.get("raw_response", {}),
            _v2_anime=v2_anime,
            **self._kwargs_http,
        )

    async def a_get_anime(self) -> "Anime":
        v2 = AnimeGo(async_client=self.http_async)
        target = self._v2_result if self._v2_result is not None else self.url
        v2_anime = await v2.get_anime(target)
        return Anime(
            title=v2_anime.title,
            thumbnail=v2_anime.thumbnail or self.thumbnail,
            description=v2_anime.description or "",
            id=v2_anime.id,
            raw_json=v2_anime.extra.get("raw_response", {}),
            _v2_anime=v2_anime,
            **self._kwargs_http,
        )

    def _extract(self, resp: str) -> "Anime":
        return Anime(**PageAnime(resp).parse(), **self._kwargs_http)

    @staticmethod
    def _is_valid_page(resp: Response) -> bool:
        if resp.is_success:
            return True
        logger.warning(
            "%s returns status code [%s] content-length=%s",
            resp.url,
            resp.status_code,
            len(resp.content),
        )
        return False

    def _create_anime(self) -> "Anime":
        return Anime(
            title=self.title,
            thumbnail=self.thumbnail,
            description="",
            id=self.url.split("-")[-1],
            raw_json={},
            **self._kwargs_http,
        )


@define(kw_only=True)
class Ongoing(BaseOngoing):
    episode: str = ""
    dub: str = ""
    _v2_result: Optional[OngoingResult] = field(default=None, repr=False, alias="_v2_result")

    def _extract(self, resp: str) -> "Anime":
        return Anime(**PageAnime(resp).parse(), **self._kwargs_http)

    @staticmethod
    def _is_valid_page(resp: Response) -> bool:
        if resp.is_success:
            return True
        logger.warning(
            "%s returns status code [%s] content-length=%s",
            resp.url,
            resp.status_code,
            len(resp.content),
        )
        return False

    def _create_anime(self) -> "Anime":
        return Anime(
            title=self.title,
            thumbnail=self.thumbnail,
            description="",
            id=self.url.split("-")[-1],
            raw_json={},
            **self._kwargs_http,
        )

    def get_anime(self) -> "Anime":
        v2 = SyncAnimeGo(client=self.http)
        target = self._v2_result if self._v2_result is not None else self.url
        v2_anime = v2.get_anime(target)
        return Anime(
            title=v2_anime.title,
            thumbnail=v2_anime.thumbnail or self.thumbnail,
            description=v2_anime.description or "",
            id=v2_anime.id,
            raw_json=v2_anime.extra.get("raw_response", {}),
            _v2_anime=v2_anime,
            **self._kwargs_http,
        )

    async def a_get_anime(self) -> "Anime":
        v2 = AnimeGo(async_client=self.http_async)
        target = self._v2_result if self._v2_result is not None else self.url
        v2_anime = await v2.get_anime(target)
        return Anime(
            title=v2_anime.title,
            thumbnail=v2_anime.thumbnail or self.thumbnail,
            description=v2_anime.description or "",
            id=v2_anime.id,
            raw_json=v2_anime.extra.get("raw_response", {}),
            _v2_anime=v2_anime,
            **self._kwargs_http,
        )

    def __str__(self):
        return f"{self.title} {self.episode} ({self.dub})"


@define(kw_only=True)
class Anime(BaseAnime):
    id: str
    raw_json: ContentJson = field(factory=dict)
    _v2_anime: Optional[V2Anime] = field(default=None, repr=False, alias="_v2_anime")

    def _extract_epidodes(self, result: PageEpisodeType) -> list["Episode"]:
        dubbers = result["dubbers"]
        if result["episodes"]:
            return [
                Episode(
                    title=data["title"],
                    ordinal=data["num"],
                    dubbers=dubbers,
                    id=data["id"],
                    videos=[],
                    **self._kwargs_http,
                )
                for data in result["episodes"]
            ]
        return [
            Episode(
                title=self.title,
                ordinal=1,
                id=self.id,
                dubbers=dubbers,
                videos=result["videos"],
                **self._kwargs_http,
            ),
        ]

    def get_episodes(self) -> list["Episode"]:
        v2 = SyncAnimeGo(client=self.http)
        target: Any = self._v2_anime if self._v2_anime is not None else self.id
        v2_episodes = v2.get_episodes(target)
        return [
            Episode(
                title=ep.title,
                ordinal=ep.ordinal,
                dubbers=ep.extra.get("dubbers", {}),
                id=ep.id,
                videos=ep.extra.get("videos", []),
                _v2_episode=ep,
                **self._kwargs_http,
            )
            for ep in v2_episodes
        ]

    async def a_get_episodes(self) -> list["Episode"]:
        v2 = AnimeGo(async_client=self.http_async)
        target: Any = self._v2_anime if self._v2_anime is not None else self.id
        v2_episodes = await v2.get_episodes(target)
        return [
            Episode(
                title=ep.title,
                ordinal=ep.ordinal,
                dubbers=ep.extra.get("dubbers", {}),
                id=ep.id,
                videos=ep.extra.get("videos", []),
                _v2_episode=ep,
                **self._kwargs_http,
            )
            for ep in v2_episodes
        ]


@define(kw_only=True)
class Episode(BaseEpisode):
    dubbers: dict[str, str] = field(factory=dict)
    id: str = ""
    videos: List[EpisodeVideosType] = field(factory=list)
    _v2_episode: Optional[V2Episode] = field(default=None, repr=False, alias="_v2_episode")

    def get_sources(self) -> list["Source"]:
        v2 = SyncAnimeGo(client=self.http)
        target = self._v2_episode
        if target is None:
            target = V2Episode(
                id=self.id,
                title=self.title,
                ordinal=self.ordinal,
                extra={"dubbers": self.dubbers, "videos": self.videos},
            )
        v2_sources = v2.get_sources(target)
        return [
            Source(
                title=s.title,
                url=s.url,
                _v2_source=s,
                **self._kwargs_http,
            )
            for s in v2_sources
        ]

    async def a_get_sources(self) -> list["Source"]:
        v2 = AnimeGo(async_client=self.http_async)
        target = self._v2_episode
        if target is None:
            target = V2Episode(
                id=self.id,
                title=self.title,
                ordinal=self.ordinal,
                extra={"dubbers": self.dubbers, "videos": self.videos},
            )
        v2_sources = await v2.get_sources(target)
        return [
            Source(
                title=s.title,
                url=s.url,
                _v2_source=s,
                **self._kwargs_http,
            )
            for s in v2_sources
        ]


@define(kw_only=True)
class Source(BaseSource):
    _v2_source: Optional[V2Source] = field(default=None, repr=False, alias="_v2_source")

    def get_videos(
        self,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        timeout: float | None = None,
    ) -> list[Video]:
        target = self._v2_source
        if target is None:
            cookies_dict: dict[str, str] = {}
            if hasattr(self.http, "cookies"):
                cookies_dict = dict(self.http.cookies)
            context = {
                "referer": "https://animego.me/",
                "cookies": cookies_dict,
                "headers": {"referer": "https://animego.me/"},
            }
            target = V2Source(
                id="legacy_animego",
                title=self.title,
                url=self.url,
                episode_id=None,
                context=cast(SourceContext, context),
                extra={},
            )
        v2 = SyncAnimeGo(client=self.http)
        try:
            media = v2.get_media(target, headers=headers, cookies=cookies, timeout=timeout)
            if media.streams:
                return [
                    Video(type=s.format, quality=s.quality, url=s.url, headers=s.headers)
                    for s in media.streams
                ]
        except Exception:
            pass
        return list(super().get_videos(headers=headers, cookies=cookies, timeout=timeout))

    async def a_get_videos(
        self,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        timeout: float | None = None,
    ) -> list[Video]:
        target = self._v2_source
        if target is None:
            cookies_dict: dict[str, str] = {}
            if hasattr(self.http_async, "cookies"):
                cookies_dict = dict(self.http_async.cookies)
            context = {
                "referer": "https://animego.me/",
                "cookies": cookies_dict,
                "headers": {"referer": "https://animego.me/"},
            }
            target = V2Source(
                id="legacy_animego",
                title=self.title,
                url=self.url,
                episode_id=None,
                context=cast(SourceContext, context),
                extra={},
            )
        v2 = AnimeGo(async_client=self.http_async)
        try:
            media = await v2.get_media(target, headers=headers, cookies=cookies, timeout=timeout)
            if media.streams:
                return [
                    Video(type=s.format, quality=s.quality, url=s.url, headers=s.headers)
                    for s in media.streams
                ]
        except Exception:
            pass
        return list(await super().a_get_videos(headers=headers, cookies=cookies, timeout=timeout))


__all__ = ["Extractor", "Search", "Ongoing", "Anime", "Episode", "Source"]

if __name__ == "__main__":
    from anicli_api.tools import cli

    cli(Extractor())
