"""Экстрактор видеопотоков из стороннего плеера Kodik (kodik.info, kodikplayer.com, aniqit.com и др.)."""

from __future__ import annotations

from base64 import b64decode
import re
from typing import Any, ClassVar
from urllib.parse import urlsplit

import httpx2

from anicli_api.exceptions import APIExtractorError
from anicli_api.extractors._parsers import kodik as p
from anicli_api.extractors.base import VideoExtractor
from anicli_api.models import SourceTarget, Video


class Kodik(VideoExtractor):
    """Экстрактор HLS-потоков (`.m3u8`) из видеоплеера Kodik."""

    URL_PATTERN = re.compile(
        r"""
        https?://(?:www\.)?
        \w{5,32}\.\w{2,6}/  # известные домены: 'kodik.info', 'kodikplayer.com', 'anivod.ru', 'aniqit.com'
        (?:serial?|season|video|film)/  # сегмент типа медиа
        \d+/\w+/  # ID и хэш видео
        \d{3,4}p  # базовое разрешение в URL
        """,
        re.X,
    )

    API_PATH: ClassVar[str] = "/ftor"
    API_CONSTS_PAYLOAD: ClassVar[dict[str, Any]] = {"bad_user": False, "info": {}, "cdn_is_working": True}
    RE_API_PATH = re.compile(r"\$\.ajax[^)]+atob\([\"\'](\w+=*)[\'\"]\)")
    RE_CACHE_MANIFEST_ERROR = re.compile(r'<div class="message">(.*?)</div>')

    _RESOLUTIONS: tuple[tuple[str, int], ...] = (
        ("360", 360),
        ("480", 480),
        ("720", 720),
        ("1080", 1080),
    )

    def __init__(self, client: httpx2.AsyncClient) -> None:
        super().__init__(client)
        self._api_path: str = self.API_PATH

    async def extract(self, source: SourceTarget[Any]) -> list[Video[dict[str, Any]]]:
        item = self._normalize_source(source)
        assert item.url is not None
        source_url = item.url
        req_headers = dict(item.headers) if item.headers else None
        req_cookies = dict(item.cookies) if item.cookies else None

        try:
            response = await self.client.get(source_url, headers=req_headers, cookies=req_cookies)
        except httpx2.HTTPError as exc:
            raise APIExtractorError(f"[kodik] Transport error while fetching {source_url}: {exc}") from exc

        if response.status_code == 500 and "An unhandled lowlevel error occurred" in response.text:
            raise APIExtractorError(
                f"[kodik] returns 'An unhandled lowlevel error occurred' with {response.status_code} status code."
                f" It's kodik issue, not anicli-api."
            )

        if re.search(r'<div class="message">Видео не найдено</div>', response.text):
            raise APIExtractorError(
                f"[kodik] video deleted. {response.status_code} status code. It's kodik issue, not anicli-api."
            )

        if not response.is_success:
            raise APIExtractorError(f"[kodik] HTTP {response.status_code} while fetching player page {source_url}")

        try:
            page = p.PageMainKodikMin(response.text).parse()
        except Exception as exc:
            raise APIExtractorError(f"[kodik] Failed to parse player page {source_url}: {exc}") from exc

        netloc = urlsplit(source_url).netloc
        url_api = f"https://{netloc}{self._api_path}"

        payload: dict[str, Any] = dict(page["api_payload"])
        payload.update(self.API_CONSTS_PAYLOAD)

        api_headers = {
            "origin": f"https://{netloc}",
            "referer": source_url,
            "accept": "application/json, text/javascript, */*; q=0.01",
        }

        try:
            resp2 = await self.client.post(
                url_api,
                data=payload,
                headers=api_headers,
                cookies=req_cookies,
            )
        except httpx2.HTTPError as exc:
            raise APIExtractorError(f"[kodik] Transport error while posting to {url_api}: {exc}") from exc

        if not resp2.is_success:
            url_script = f"https://{netloc}{page['player_js_path']}"
            try:
                resp_script = await self.client.get(url_script, headers=req_headers, cookies=req_cookies)
            except httpx2.HTTPError as exc:
                raise APIExtractorError(f"[kodik] Transport error while fetching script {url_script}: {exc}") from exc

            if not resp_script.is_success:
                raise APIExtractorError(
                    f"[kodik] HTTP {resp_script.status_code} while fetching player script {url_script}"
                )

            match = self.RE_API_PATH.search(resp_script.text)
            if not match:
                raise APIExtractorError("[kodik] failed to extract API path from player script.")

            path = b64decode(match[1]).decode()
            self._api_path = path
            url_api = f"https://{netloc}{self._api_path}"

            try:
                resp2 = await self.client.post(
                    url_api,
                    data=payload,
                    headers=api_headers,
                    cookies=req_cookies,
                )
            except httpx2.HTTPError as exc:
                raise APIExtractorError(f"[kodik] Transport error while posting to {url_api}: {exc}") from exc

        if not resp2.is_success and "text/html" in resp2.headers.get("content-type", ""):
            msg_error = self.RE_CACHE_MANIFEST_ERROR.search(resp2.text)
            if msg_error:
                msg = (
                    f"[kodik]: '{msg_error[1]}' API returns 500 status wout json response, "
                    f"try later extract this video. It's kodik issue, not anicli-api."
                )
            else:
                msg = (
                    "[kodik]: API returns 500 status wout json response, "
                    "try later extract this video. It's kodik issue, not anicli-api."
                )
            raise APIExtractorError(msg)

        if not resp2.is_success:
            raise APIExtractorError(f"[kodik] API request to {url_api} failed with HTTP {resp2.status_code}")

        try:
            body = resp2.json()
            links = body["links"]
        except Exception as exc:
            raise APIExtractorError(f"[kodik] Invalid JSON response from {url_api}: {exc}") from exc

        if not isinstance(links, dict):
            raise APIExtractorError(f"[kodik] Unexpected 'links' payload from {url_api}: {links!r}")

        videos: list[Video[dict[str, Any]]] = []
        for key, quality in self._RESOLUTIONS:
            entries = links.get(key)
            if not entries or not isinstance(entries, list):
                continue
            first = entries[0]
            if not isinstance(first, dict):
                continue
            raw_src = first.get("src")
            if not raw_src or not isinstance(raw_src, str):
                continue
            try:
                decoded_url = self._decode_url(raw_src)
            except Exception as exc:
                raise APIExtractorError(f"[kodik] Failed to decode stream URL for {key}p: {exc}") from exc
            if quality == 720:
                decoded_url = decoded_url.replace("/480.mp4:", "/720.mp4:")
            videos.append(Video(format="m3u8", quality=quality, url=decoded_url))

        if not videos:
            raise APIExtractorError(f"[kodik] No playable video streams found for {source_url}")

        return videos

    @staticmethod
    def _decode_url(url_encoded: str) -> str:
        """Декодирует обфусцированную строку Kodik в полный HTTPS URL потока."""
        if url_encoded.endswith(".m3u8"):
            return url_encoded if url_encoded.startswith("https") else f"https:{url_encoded}"

        base64_url = ""
        for char in url_encoded:
            if char.isupper():
                base64_url += chr((ord(char) - 65 + 18) % 26 + 65)
            elif char.islower():
                base64_url += chr((ord(char) - 97 + 18) % 26 + 97)
            else:
                base64_url += char
        if not base64_url.endswith("=="):
            base64_url += "=="
        decoded_url = b64decode(base64_url).decode()
        return decoded_url if decoded_url.startswith("https") else f"https:{decoded_url}"
