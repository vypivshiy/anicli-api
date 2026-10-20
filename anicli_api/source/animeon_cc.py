# WIP (DO NOT EDIT)
from __future__ import annotations

import logging
import re
from typing import List, cast

from attr import define
from httpx import Response

from anicli_api.base import BaseAnime, BaseEpisode, BaseExtractor, BaseOngoing, BaseSearch, BaseSource
from anicli_api.source.parsers.animeon_cc_parser import ApiAnimeon, AnimeResponseJson, SearchResponseJson




class Extractor(BaseExtractor):
    BASE_URL = "https://animeon.cc"
    def search(self, query: str) -> list[Search]:
        result = ApiAnimeon.get_search(self.http, query=query, limit=50)
        if not result.is_ok:
            return []
        value = result.value
        value = cast(List[SearchResponseJson], value)
        return [
            Search(title=d["title"], 
                   url=self.BASE_URL + d["anime_url"],
                   thumbnail=self.BASE_URL + d["anime_poster"],
                   data=d,
                   **self._kwargs_http
                   )
            for d in value
        ]
    def ongoing(self):
        result = ApiAnimeon.get_ongoing(self.http, limit=50)
        if not result.is_ok:
            return []
        value = result.value
        value = cast(List[SearchResponseJson], value)
        return [
            Ongoing(title=d["title"], 
                    url=self.BASE_URL + d["anime_url"],
                    thumbnail=self.BASE_URL + d["anime_poster"],
                    data=d,
                    **self._kwargs_http
                    )
            for d in value
        ]



@define(kw_only=True)
class Search(BaseSearch):
    data: SearchResponseJson

    def get_anime(self) -> BaseAnime:
        result = ApiAnimeon.get_anime(self.http)
        return super().get_anime()


@define(kw_only=True)
class Ongoing(BaseOngoing):
    data: SearchResponseJson

    def get_anime(self) -> BaseAnime:
        return super().get_anime()


@define(kw_only=True)
class Anime(BaseAnime):
    data: AnimeResponseJson


@define(kw_only=True)
class Episode(BaseEpisode):
    pass

@define(kw_only=True)
class Source(BaseSource):
    pass
