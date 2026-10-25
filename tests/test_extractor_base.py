"""Tests for VideoExtractor._normalize_source and providers/extractors package registries."""

from __future__ import annotations

import re
from typing import Any

import httpx2
import pytest

from anicli_api import providers
from anicli_api.exceptions import APIExtractorError
from anicli_api.extractors.base import VideoExtractor
from anicli_api.models import Source, SourceTarget, Video
from anicli_api.providers.base import BaseProvider


class DummyExtractor(VideoExtractor):
    URL_PATTERN = re.compile(r"https?://player\.example\.test/embed/\d+")

    async def extract(self, source: SourceTarget[Any]) -> list[Video[Any]]:
        item = self._normalize_source(source)
        return [Video(url=item.url or "", quality=720, format="m3u8", headers=dict(item.headers))]


def make_extractor() -> DummyExtractor:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda req: httpx2.Response(200)))
    return DummyExtractor(client)


def test_providers_registry_exports_all_providers() -> None:
    expected = (
        "Aniliberty",
        "AnimeGo",
        "AnimeLib",
        "AnimeOn",
        "AnimeVost",
        "BaseProvider",
        "DreamersCast",
        "HdRezka",
        "SameBand",
        "YummyAnime",
    )
    assert providers.__all__ == expected
    assert dir(providers) == sorted(expected)

    for name in expected:
        cls = getattr(providers, name)
        assert issubclass(cls, BaseProvider)

    with pytest.raises(AttributeError):
        _ = providers.NonExistentProvider  # type: ignore[attr-defined]


def test_normalize_source_valid_inputs() -> None:
    extractor = make_extractor()
    url = "https://player.example.test/embed/42"

    from_url = extractor._normalize_source(url)
    assert from_url == Source(title="DummyExtractor", url=url)

    source = Source(
        title="Anilibria",
        url="https://player.example.test/embed/99",
        id="dub-1",
        headers={"Referer": "https://site.example.test/"},
        cookies={"session": "abc"},
        extra={"key": "val"},
    )
    assert extractor._normalize_source(source) is source

    url_less = Source(title="Internal", url=None, extra={"vk_id": "123_456"})
    assert extractor._normalize_source(url_less, require_url=False) is url_less


@pytest.mark.parametrize(
    ("bad_input", "require_url", "match_msg"),
    [
        ("https://other.example.test/video/42", True, "not supported by extractor DummyExtractor"),
        ("", True, "not supported by extractor DummyExtractor"),
        (
            Source(title="Bad", url="https://wrong.example.test/embed/1"),
            True,
            "not supported by extractor DummyExtractor",
        ),
        (
            Source(title="Bad", url="https://wrong.example.test/embed/1"),
            False,
            "not supported by extractor DummyExtractor",
        ),
        (
            Source(title="Internal", url=None, extra={"vk_id": "123_456"}),
            True,
            "does not contain a player URL",
        ),
        (12345, True, "Unsupported source type"),
    ],
)
def test_normalize_source_rejects_invalid_inputs(
    bad_input: Any,
    require_url: bool,
    match_msg: str,
) -> None:
    extractor = make_extractor()
    with pytest.raises(APIExtractorError, match=match_msg):
        extractor._normalize_source(bad_input, require_url=require_url)
