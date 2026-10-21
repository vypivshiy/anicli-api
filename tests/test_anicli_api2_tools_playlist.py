"""Tests for anicli_api2.tools.playlist (slice-play iterator, quality & source identity helpers)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any

import httpx2
import pytest

from anicli_api2.models import Anime, AnimeTarget, Episode, OngoingItem, SearchItem, Source, SourceTarget, Video
from anicli_api2.providers.base import BaseProvider
from anicli_api2.tools.playlist import (
    PlaylistItem,
    default_title_formatter,
    get_source_identity,
    get_video_by_quality,
    iter_playlist,
    select_video_by_quality,
)


class StubProvider(BaseProvider):
    """Offline stub provider driven by per-episode sources and per-source videos."""

    def __init__(
        self,
        sources_by_episode: dict[int, list[Source[Any]]],
        videos_by_source_key: dict[tuple[str, str | None, str | None], list[Video[Any]]],
    ) -> None:
        client = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda req: httpx2.Response(200)))
        super().__init__(client=client)
        self.sources_by_episode = sources_by_episode
        self.videos_by_source_key = videos_by_source_key
        self.visited_episodes: list[int] = []
        self.visited_sources: list[Source[Any]] = []

    async def search(self, query: str) -> list[SearchItem[Any]]:
        return []

    async def ongoing(self) -> list[OngoingItem[Any]]:
        return []

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[Any]:
        return Anime(id="1", title="Stub")

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[Any]]:
        return []

    async def get_sources(self, episode: Episode[Any]) -> list[Source[Any]]:
        self.visited_episodes.append(episode.ordinal)
        return list(self.sources_by_episode.get(episode.ordinal, []))

    async def get_videos(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        assert isinstance(source, Source)
        self.visited_sources.append(source)
        key = (source.title, source.url, source.id)
        return list(self.videos_by_source_key.get(key, []))


# ---------- PlaylistItem & default_title_formatter ----------


def test_playlist_item_is_frozen_and_slotted() -> None:
    anime = Anime(id="lain", title="Serial Experiments Lain")
    episode = Episode(ordinal=1, title="Weird")
    source = Source(title="AniLibria", url="https://aniboom.one/embed/abc")
    video = Video(url="https://cdn.example/1080.m3u8", quality=1080, format="m3u8")

    item = PlaylistItem(
        anime=anime,
        episode=episode,
        source=source,
        video=video,
        title=default_title_formatter(anime, episode, source, video),
    )

    assert item.title == "Serial Experiments Lain - 1 Weird"
    assert not hasattr(item, "__dict__")
    with pytest.raises(FrozenInstanceError):
        item.title = "Modified"  # type: ignore[misc]


# ---------- select_video_by_quality / get_video_by_quality ----------


def test_select_video_by_quality_alias() -> None:
    assert get_video_by_quality is select_video_by_quality


def test_select_video_by_quality_raises_on_empty() -> None:
    with pytest.raises(ValueError, match="empty"):
        select_video_by_quality([], 1080)


def test_select_video_by_quality_exact_and_closest() -> None:
    v360 = Video(url="https://cdn.example/360.mp4", quality=360, format="mp4")
    v720 = Video(url="https://cdn.example/720.mp4", quality=720, format="mp4")
    v1080 = Video(url="https://cdn.example/1080.mp4", quality=1080, format="mp4")
    videos = [v360, v720, v1080]

    assert select_video_by_quality(videos, 720) == v720
    assert select_video_by_quality([v360, v720], 1080) == v720
    assert select_video_by_quality([v360, v1080], 480) == v360


# ---------- get_source_identity ----------


def test_get_source_identity_matches_extractor_across_mirror_domains() -> None:
    s_kodik_info = Source(title="AniDUB", url="https://kodik.info/seria/100/hash1/720p")
    s_kodik_biz = Source(title="AniDUB", url="https://kodik.biz/seria/101/hash2/720p")
    s_aniqit = Source(title="AniDUB", url="https://aniqit.com/seria/102/hash3/720p")

    assert get_source_identity(s_kodik_info) == ("AniDUB", "Kodik")
    assert get_source_identity(s_kodik_biz) == ("AniDUB", "Kodik")
    assert get_source_identity(s_aniqit) == ("AniDUB", "Kodik")

    s_cvh_animego = Source(title="StudioBand", url="https://animego.me/cdn-iframe/12/1/1/1")
    s_cvh_mirror = Source(title="StudioBand", url="https://animego.org/cdn-iframe/12/1/1/2")
    s_cvh_yummy = Source(
        title="StudioBand",
        url="https://ru.yummyani.me/iframeCVH.html?anime_id=12&episode=3&dubbing_code=1",
    )
    assert get_source_identity(s_cvh_animego) == ("StudioBand", "CdnVideoHub")
    assert get_source_identity(s_cvh_mirror) == ("StudioBand", "CdnVideoHub")
    assert get_source_identity(s_cvh_yummy) == ("StudioBand", "CdnVideoHub")


def test_get_source_identity_falls_back_to_second_level_domain_for_subdomains() -> None:
    s1 = Source(title="AniLibria", url="https://s1.aniboom.one/embed/ep1")
    s2 = Source(title="AniLibria", url="https://s2.aniboom.one:8443/embed/ep2")

    assert get_source_identity(s1) == ("AniLibria", "aniboom.one")
    assert get_source_identity(s2) == ("AniLibria", "aniboom.one")


def test_get_source_identity_handles_internal_none_url_sources() -> None:
    s_ep1 = Source(title="Aniliberty", url=None, id="ep-uuid-1")
    s_ep2 = Source(title="Aniliberty", url=None, id="ep-uuid-2")
    s_external = Source(title="Aniliberty", url="https://kodik.info/seria/100/hash1/720p", id="kodik")

    assert get_source_identity(s_ep1) == ("Aniliberty", None)
    assert get_source_identity(s_ep2) == ("Aniliberty", None)
    assert get_source_identity(s_ep1) != get_source_identity(s_external)


# ---------- iter_playlist ----------


async def test_iter_playlist_resolves_across_mirror_and_subdomain_changes() -> None:
    anime = Anime(id="1", title="Lain")
    episodes = [
        Episode(ordinal=1, title="Ep 1"),
        Episode(ordinal=2, title="Ep 2"),
        Episode(ordinal=3, title="Ep 3"),
    ]

    ref_source = Source(title="AniDUB", url="https://kodik.info/seria/101/h1/720p")
    ep2_source = Source(title="AniDUB", url="https://kodik.biz/seria/102/h2/720p")
    ep3_source = Source(title="AniDUB", url="https://aniqit.com/seria/103/h3/720p")
    other_source = Source(title="OtherDub", url="https://kodik.info/seria/999/h9/720p")

    ref_video = Video(url="https://cdn.example/ep1_1080.m3u8", quality=1080, format="m3u8")
    ep2_video_720 = Video(url="https://cdn.example/ep2_720.m3u8", quality=720, format="m3u8")
    ep2_video_360 = Video(url="https://cdn.example/ep2_360.m3u8", quality=360, format="m3u8")
    ep3_video_1080 = Video(url="https://cdn.example/ep3_1080.m3u8", quality=1080, format="m3u8")

    provider = StubProvider(
        sources_by_episode={
            1: [other_source, ref_source],
            2: [ep2_source],
            3: [ep3_source],
        },
        videos_by_source_key={
            (ref_source.title, ref_source.url, ref_source.id): [ref_video],
            (ep2_source.title, ep2_source.url, ep2_source.id): [ep2_video_360, ep2_video_720],
            (ep3_source.title, ep3_source.url, ep3_source.id): [ep3_video_1080],
        },
    )

    items = [
        item
        async for item in iter_playlist(
            provider,
            episodes,
            anime=anime,
            reference_source=ref_source,
            reference_video=ref_video,
        )
    ]

    assert len(items) == 3
    assert [i.episode.ordinal for i in items] == [1, 2, 3]
    assert [i.video for i in items] == [ref_video, ep2_video_720, ep3_video_1080]
    assert [i.title for i in items] == [
        "Lain - 1 Ep 1",
        "Lain - 2 Ep 2",
        "Lain - 3 Ep 3",
    ]


async def test_iter_playlist_matches_internal_sources_with_none_url() -> None:
    anime = Anime(id="2", title="Trigun")
    episodes = [
        Episode(ordinal=1, title="First", id="1"),
        Episode(ordinal=2, title="Second", id="2"),
    ]
    s1 = Source(title="DreamersCast", url=None, id="1")
    s2 = Source(title="DreamersCast", url=None, id="2")
    v1 = Video(url="https://cdn.example/1.m3u8", quality=1080, format="m3u8")
    v2 = Video(url="https://cdn.example/2.m3u8", quality=1080, format="m3u8")

    provider = StubProvider(
        sources_by_episode={1: [s1], 2: [s2]},
        videos_by_source_key={
            (s1.title, s1.url, s1.id): [v1],
            (s2.title, s2.url, s2.id): [v2],
        },
    )

    items = [
        item
        async for item in iter_playlist(
            provider,
            episodes,
            anime=anime,
            reference_source=s1,
            reference_video=v1,
            title_formatter=lambda a, e, s, v: f"[{s.title}] {a.title} #{e.ordinal} ({v.quality}p)",
        )
    ]

    assert len(items) == 2
    assert items[0].title == "[DreamersCast] Trigun #1 (1080p)"
    assert items[1].title == "[DreamersCast] Trigun #2 (1080p)"


async def test_iter_playlist_strict_quality_skips_mismatch_and_continues() -> None:
    anime = Anime(id="3", title="Bebop")
    episodes = [
        Episode(ordinal=1, title="One"),
        Episode(ordinal=2, title="Two"),
        Episode(ordinal=3, title="Three"),
    ]
    s1 = Source(title="Sub", url="https://s1.aniboom.one/embed/1")
    s2 = Source(title="Sub", url="https://s2.aniboom.one/embed/2")
    s3 = Source(title="Sub", url="https://s3.aniboom.one/embed/3")

    v1 = Video(url="https://cdn.example/1_1080.mp4", quality=1080, format="mp4")
    v2_720 = Video(url="https://cdn.example/2_720.mp4", quality=720, format="mp4")
    v3 = Video(url="https://cdn.example/3_1080.mp4", quality=1080, format="mp4")

    provider = StubProvider(
        sources_by_episode={1: [s1], 2: [s2], 3: [s3]},
        videos_by_source_key={
            (s1.title, s1.url, s1.id): [v1],
            (s2.title, s2.url, s2.id): [v2_720],
            (s3.title, s3.url, s3.id): [v3],
        },
    )

    items = [
        item
        async for item in iter_playlist(
            provider,
            episodes,
            anime=anime,
            reference_source=s1,
            reference_video=v1,
            strict_quality=True,
        )
    ]

    assert [i.episode.ordinal for i in items] == [1, 3]
    assert [i.video for i in items] == [v1, v3]


async def test_iter_playlist_stops_when_source_disappears_or_videos_empty() -> None:
    anime = Anime(id="4", title="Monster")
    episodes = [
        Episode(ordinal=1, title="One"),
        Episode(ordinal=2, title="Two"),
        Episode(ordinal=3, title="Three"),
    ]
    ref_source = Source(title="TargetDub", url=None)
    other_source = Source(title="OtherDub", url=None)
    ref_video = Video(url="https://cdn.example/1.mp4", quality=720, format="mp4")

    provider_missing_source = StubProvider(
        sources_by_episode={
            1: [ref_source],
            2: [other_source],
            3: [ref_source],
        },
        videos_by_source_key={
            (ref_source.title, ref_source.url, ref_source.id): [ref_video],
        },
    )

    items = [
        item
        async for item in iter_playlist(
            provider_missing_source,
            episodes,
            anime=anime,
            reference_source=ref_source,
            reference_video=ref_video,
        )
    ]
    assert [i.episode.ordinal for i in items] == [1]
    assert provider_missing_source.visited_episodes == [1, 2]

    ep2_source = Source(title="TargetDub", url=None, id="empty")
    provider_empty_videos = StubProvider(
        sources_by_episode={
            1: [ref_source],
            2: [ep2_source],
            3: [ref_source],
        },
        videos_by_source_key={
            (ref_source.title, ref_source.url, ref_source.id): [ref_video],
            (ep2_source.title, ep2_source.url, ep2_source.id): [],
        },
    )

    items_empty = [
        item
        async for item in iter_playlist(
            provider_empty_videos,
            episodes,
            anime=anime,
            reference_source=ref_source,
            reference_video=ref_video,
        )
    ]
    assert [i.episode.ordinal for i in items_empty] == [1]
    assert provider_empty_videos.visited_episodes == [1, 2]
