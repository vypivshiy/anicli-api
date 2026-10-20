"""Tests for VideoExtractor._normalize_source and regenerated parser schemas."""

from __future__ import annotations

import re
from typing import Any

import httpx2
import pytest

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors._parsers import cdnvideohub_parser as cvh_p
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.models import Source, SourceTarget, Video
from anicli_api2.providers._parsers import (
    aniliberty_parser as aniliberty_p,
    yummy_anime_me_parser as yummy_p,
)


class DummyExtractor(VideoExtractor):
    URL_PATTERN = re.compile(r"https?://player\.example\.test/embed/\d+")

    async def extract(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        item = self._normalize_source(source)
        return [Video(url=item.url or "", quality=720, format="m3u8", headers=dict(item.headers))]


def make_extractor() -> DummyExtractor:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda req: httpx2.Response(200)))
    return DummyExtractor(client)


def test_normalize_source_wraps_valid_raw_url() -> None:
    extractor = make_extractor()
    url = "https://player.example.test/embed/42"

    item = extractor._normalize_source(url)

    assert isinstance(item, Source)
    assert item.title == "DummyExtractor"
    assert item.url == url
    assert item.headers == {}
    assert item.cookies == {}
    assert item.extra == {}


def test_normalize_source_rejects_unsuitable_raw_url() -> None:
    extractor = make_extractor()

    with pytest.raises(APIExtractorError, match="not supported by extractor DummyExtractor"):
        extractor._normalize_source("https://other.example.test/video/42")


def test_normalize_source_rejects_empty_raw_url() -> None:
    extractor = make_extractor()

    with pytest.raises(APIExtractorError, match="not supported by extractor DummyExtractor"):
        extractor._normalize_source("")


def test_normalize_source_returns_valid_source_unchanged() -> None:
    extractor = make_extractor()
    source = Source(
        title="Anilibria",
        url="https://player.example.test/embed/99",
        id="dub-1",
        headers={"Referer": "https://site.example.test/"},
        cookies={"session": "abc"},
        extra={"key": "val"},
    )

    item = extractor._normalize_source(source)

    assert item is source
    assert item.headers == {"Referer": "https://site.example.test/"}
    assert item.cookies == {"session": "abc"}
    assert item.extra == {"key": "val"}


def test_normalize_source_rejects_source_with_unsuitable_url() -> None:
    extractor = make_extractor()
    bad_source = Source(title="Bad", url="https://wrong.example.test/embed/1")

    with pytest.raises(APIExtractorError, match="not supported by extractor DummyExtractor"):
        extractor._normalize_source(bad_source)

    with pytest.raises(APIExtractorError, match="not supported by extractor DummyExtractor"):
        extractor._normalize_source(bad_source, require_url=False)


def test_normalize_source_requires_url_by_default() -> None:
    extractor = make_extractor()
    url_less = Source(title="Internal", url=None, extra={"vk_id": "123_456"})

    with pytest.raises(APIExtractorError, match="does not contain a player URL"):
        extractor._normalize_source(url_less)


def test_normalize_source_allows_missing_url_when_require_url_is_false() -> None:
    extractor = make_extractor()
    url_less = Source(title="Internal", url=None, extra={"vk_id": "123_456"})

    item = extractor._normalize_source(url_less, require_url=False)

    assert item is url_less
    assert item.url is None
    assert item.extra == {"vk_id": "123_456"}


def test_normalize_source_rejects_unsupported_type() -> None:
    extractor = make_extractor()

    with pytest.raises(APIExtractorError, match="Unsupported source type"):
        extractor._normalize_source(12345)  # type: ignore[arg-type]


def test_cdnvideohub_parser_includes_moved_cvh_helpers() -> None:
    iframe_url = (
        "https://ru.yummyani.me/iframeCVH.html?dubbing_code=Sanae&anime_id=339&episode=1"
    )
    params = cvh_p.PageCVHIframeParams(iframe_url).parse()
    assert params == {"anime_id": 339, "episode": 1, "dubbing_code": "Sanae"}

    html_doc = '<html><head><script type="module" crossorigin src="/assets/index-abc.js"></script></head></html>'
    assert cvh_p.extract_cvh_path(html_doc) == "/assets/index-abc.js"

    js_doc = 'const a = { "data-aggregator": "mali", "data-publisher-id": 745 };'
    js_params = cvh_p.PageJsCVHParams(js_doc).parse()
    assert js_params == {"data_pub_id": "745", "aggr": "mali"}


async def test_yummy_anime_parser_sends_lang_ru_and_supports_new_endpoints() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/anime":
            return httpx2.Response(200, json={"response": []})
        return httpx2.Response(
            200,
            json={"response": [{" error ": "stub"}]},
        )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with client:
        res = await yummy_p.YummyAnimeApi.async_ongoing(client, offset=0, limit=10)
        assert res.is_ok
        assert res.value == {"response": []}

    assert len(seen) == 1
    req = seen[0]
    assert req.headers["Lang"] == "ru"
    assert req.url.params["status"] == "ongoing"
    assert req.url.params["ep_from"] == "1"
    assert req.url.params["offset"] == "0"
    assert req.url.params["limit"] == "10"


async def test_aniliberty_parser_accepts_string_slug_for_release() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"id": 100, "episodes": []})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    async with client:
        res = await aniliberty_p.AnilibertyApi.async_get_release_episodes(
            client, id="oshi-no-ko"
        )
        assert res.is_ok
        assert res.value == {"id": 100, "episodes": []}

    assert len(seen) == 1
    assert seen[0].url.path == "/api/v1/anime/releases/oshi-no-ko"
    assert seen[0].url.params["include"] == "id,episodes"
