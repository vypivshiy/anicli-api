from __future__ import annotations

from typing import Any, Optional

import httpx
from attrs import define, field

from anicli_api.base import (
    BaseAnime,
    BaseEpisode,
    BaseExtractor,
    BaseOngoing,
    BaseSearch,
    BaseSource,
)
from anicli_api.player.base import Video
from anicli_api.source.parsers.animevost_parser import (
    ItemJson,
    PlaylistResponseJson,
    SearchResponseJson,  # noqa: F401
)
from anicli_api.v2.models import (
    Anime as V2Anime,
    Episode as V2Episode,
    OngoingResult,
    SearchResult,
    Source as V2Source,
)
from anicli_api.v2.source.animevost import AnimeVost, SyncAnimeVost


class Extractor(BaseExtractor):
    BASE_URL = "https://api.animevost.org/v1/"

    def search(self, query: str) -> list["Search"]:
        v2 = SyncAnimeVost(client=self.http)
        try:
            results = v2.search(query)
        except Exception:
            return []
        return [
            Search(
                title=res.title,
                thumbnail=res.thumbnail or "",
                url=res.url,
                data=res.extra,
                _v2_result=res,
                **self._kwargs_http,
            )
            for res in results
        ]

    async def a_search(self, query: str) -> list["Search"]:
        v2 = AnimeVost(async_client=self.http_async)
        try:
            results = await v2.search(query)
        except Exception:
            return []
        return [
            Search(
                title=res.title,
                thumbnail=res.thumbnail or "",
                url=res.url,
                data=res.extra,
                _v2_result=res,
                **self._kwargs_http,
            )
            for res in results
        ]

    def ongoing(self) -> list["Ongoing"]:
        v2 = SyncAnimeVost(client=self.http)
        try:
            results = v2.ongoing(page=1, quantity=20)
        except Exception:
            return []
        return [
            Ongoing(
                title=res.title,
                thumbnail=res.thumbnail or "",
                url=res.url,
                data=res.extra,
                _v2_result=res,
                **self._kwargs_http,
            )
            for res in results
        ]

    async def a_ongoing(self) -> list["Ongoing"]:
        v2 = AnimeVost(async_client=self.http_async)
        try:
            results = await v2.ongoing(page=1, quantity=20)
        except Exception:
            return []
        return [
            Ongoing(
                title=res.title,
                thumbnail=res.thumbnail or "",
                url=res.url,
                data=res.extra,
                _v2_result=res,
                **self._kwargs_http,
            )
            for res in results
        ]


@define(kw_only=True)
class Search(BaseSearch):
    data: ItemJson = field(factory=dict)
    _v2_result: Optional[SearchResult] = field(default=None, repr=False, alias="_v2_result")

    def get_anime(self) -> "Anime":
        v2 = SyncAnimeVost(client=self.http)
        target = self._v2_result if self._v2_result is not None else self.data
        if not target and self.url and self.url != "_":
            target = self.url
        v2_anime = v2.get_anime(target)
        raw_data = v2_anime.extra.get("raw_response", self.data)
        return Anime(
            title=v2_anime.title,
            description=v2_anime.description or "",
            thumbnail=v2_anime.thumbnail or self.thumbnail,
            data=raw_data,
            _v2_anime=v2_anime,
            **self._kwargs_http,
        )

    async def a_get_anime(self) -> "Anime":
        v2 = AnimeVost(async_client=self.http_async)
        target = self._v2_result if self._v2_result is not None else self.data
        if not target and self.url and self.url != "_":
            target = self.url
        v2_anime = await v2.get_anime(target)
        raw_data = v2_anime.extra.get("raw_response", self.data)
        return Anime(
            title=v2_anime.title,
            description=v2_anime.description or "",
            thumbnail=v2_anime.thumbnail or self.thumbnail,
            data=raw_data,
            _v2_anime=v2_anime,
            **self._kwargs_http,
        )


@define(kw_only=True)
class Ongoing(BaseOngoing):
    data: ItemJson = field(factory=dict)
    _v2_result: Optional[OngoingResult] = field(default=None, repr=False, alias="_v2_result")

    def get_anime(self) -> "Anime":
        v2 = SyncAnimeVost(client=self.http)
        target = self._v2_result if self._v2_result is not None else self.data
        if not target and self.url and self.url != "_":
            target = self.url
        v2_anime = v2.get_anime(target)
        raw_data = v2_anime.extra.get("raw_response", self.data)
        return Anime(
            title=v2_anime.title,
            description=v2_anime.description or "",
            thumbnail=v2_anime.thumbnail or self.thumbnail,
            data=raw_data,
            _v2_anime=v2_anime,
            **self._kwargs_http,
        )

    async def a_get_anime(self) -> "Anime":
        v2 = AnimeVost(async_client=self.http_async)
        target = self._v2_result if self._v2_result is not None else self.data
        if not target and self.url and self.url != "_":
            target = self.url
        v2_anime = await v2.get_anime(target)
        raw_data = v2_anime.extra.get("raw_response", self.data)
        return Anime(
            title=v2_anime.title,
            description=v2_anime.description or "",
            thumbnail=v2_anime.thumbnail or self.thumbnail,
            data=raw_data,
            _v2_anime=v2_anime,
            **self._kwargs_http,
        )


@define(kw_only=True)
class Anime(BaseAnime):
    data: ItemJson = field(factory=dict)
    _v2_anime: Optional[V2Anime] = field(default=None, repr=False, alias="_v2_anime")

    def get_episodes(self) -> list["Episode"]:
        v2 = SyncAnimeVost(client=self.http)
        target: Any = self._v2_anime if self._v2_anime is not None else (self.data.get("id") or self.title)
        v2_episodes = v2.get_episodes(target)
        return [
            Episode(
                title=ep.title,
                ordinal=ep.ordinal,
                data=ep.extra.get("data", {}),
                _v2_episode=ep,
                **self._kwargs_http,
            )
            for ep in v2_episodes
        ]

    async def a_get_episodes(self) -> list["Episode"]:
        v2 = AnimeVost(async_client=self.http_async)
        target: Any = self._v2_anime if self._v2_anime is not None else (self.data.get("id") or self.title)
        v2_episodes = await v2.get_episodes(target)
        return [
            Episode(
                title=ep.title,
                ordinal=ep.ordinal,
                data=ep.extra.get("data", {}),
                _v2_episode=ep,
                **self._kwargs_http,
            )
            for ep in v2_episodes
        ]


@define(kw_only=True)
class Episode(BaseEpisode):
    data: PlaylistResponseJson = field(factory=dict)
    _v2_episode: Optional[V2Episode] = field(default=None, repr=False, alias="_v2_episode")

    def get_sources(self) -> list["Source"]:
        v2 = SyncAnimeVost(client=self.http)
        target = self._v2_episode
        if target is None:
            target = V2Episode(
                id=str(self.data.get("id", self.ordinal)),
                title=self.title,
                ordinal=self.ordinal,
                extra={"data": self.data, "std": self.data.get("std", ""), "hd": self.data.get("hd", "")},
            )
        v2_sources = v2.get_sources(target)
        return [
            Source(
                title=src.title,
                url=src.url,
                hd=src.extra.get("hd", self.data.get("hd", "")),
                std=src.extra.get("std", self.data.get("std", "")),
                _v2_source=src,
                **self._kwargs_http,
            )
            for src in v2_sources
        ]

    async def a_get_sources(self) -> list["Source"]:
        v2 = AnimeVost(async_client=self.http_async)
        target = self._v2_episode
        if target is None:
            target = V2Episode(
                id=str(self.data.get("id", self.ordinal)),
                title=self.title,
                ordinal=self.ordinal,
                extra={"data": self.data, "std": self.data.get("std", ""), "hd": self.data.get("hd", "")},
            )
        v2_sources = await v2.get_sources(target)
        return [
            Source(
                title=src.title,
                url=src.url,
                hd=src.extra.get("hd", self.data.get("hd", "")),
                std=src.extra.get("std", self.data.get("std", "")),
                _v2_source=src,
                **self._kwargs_http,
            )
            for src in v2_sources
        ]

    def __str__(self):
        return self.title


@define(kw_only=True)
class Source(BaseSource):
    _hd: str = field(alias="hd")
    _std: str = field(alias="std")
    _v2_source: Optional[V2Source] = field(default=None, repr=False, alias="_v2_source")

    @property
    def hd(self) -> str:
        return self._hd

    @property
    def std(self) -> str:
        return self._std

    def get_videos(
        self,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        timeout: float | None = None,
    ) -> list[Video]:
        req = self._request_kwargs(headers, cookies, timeout if timeout is not None else 5.0)
        videos: list[Video] = []
        std_url = self._std
        hd_url = self._hd
        if self._v2_source is not None and self._v2_source.extra:
            std_url = self._v2_source.extra.get("std", std_url)
            hd_url = self._v2_source.extra.get("hd", hd_url)
        if std_url:
            videos.append(Video(type="mp4", quality=480, url=std_url))
        if hd_url:
            try:
                if self.http.head(hd_url, follow_redirects=True, **req).is_success:
                    videos.append(Video(type="mp4", quality=720, url=hd_url))
            except httpx.HTTPError:
                pass
        return videos

    async def a_get_videos(
        self,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        timeout: float | None = None,
    ) -> list[Video]:
        req = self._request_kwargs(headers, cookies, timeout if timeout is not None else 5.0)
        videos: list[Video] = []
        std_url = self._std
        hd_url = self._hd
        if self._v2_source is not None and self._v2_source.extra:
            std_url = self._v2_source.extra.get("std", std_url)
            hd_url = self._v2_source.extra.get("hd", hd_url)
        if std_url:
            videos.append(Video(type="mp4", quality=480, url=std_url))
        if hd_url:
            try:
                resp = await self.http_async.head(hd_url, follow_redirects=True, **req)
                if resp.is_success:
                    videos.append(Video(type="mp4", quality=720, url=hd_url))
            except httpx.HTTPError:
                pass
        return videos


__all__ = ["Extractor", "Search", "Ongoing", "Anime", "Episode", "Source"]

if __name__ == "__main__":
    from anicli_api.tools.dummy_cli import cli

    cli(Extractor())
