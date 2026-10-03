from __future__ import annotations

import logging
import re
from base64 import b64decode
from typing import Any, Optional
from urllib.parse import urlsplit

from anicli_api.player.parsers.kodik_parser import PageMainKodikMin
from anicli_api.v2.exceptions import (
    ContentNotFoundError,
    GeoblockedError,
    ParseError,
    PlayerError,
    ProtectionBlockError,
    SourceError,
)
from anicli_api.v2.models import Media, MediaStream
from anicli_api.v2.player.base import BasePlayerExtractor
from anicli_api.v2.player.registry import default_registry
from anicli_api.v2.typing import SourceContext

logger = logging.getLogger("anicli-api.v2.player.kodik")

_KODIK_URL_RULE = re.compile(r"https?://(www\.)?\w{5,32}\.\w{2,6}/(?:serial?|season|video|film)/\d+/\w+/\d{3,4}p")


class Kodik(BasePlayerExtractor):
    """Extractor for Kodik video player and balancers."""

    URL_RULE = _KODIK_URL_RULE
    API_CONSTS_PAYLOAD = {"bad_user": False, "info": {}, "cdn_is_working": True}
    _CACHED_API_PATH: Optional[str] = None

    @classmethod
    def _build_page_request(
        cls,
        context: SourceContext | None,
        kwargs: dict[str, Any],
    ) -> tuple[dict[str, str], dict[str, str] | None]:
        page_headers: dict[str, str] = {}
        cookies: dict[str, str] | None = None

        if context:
            if "headers" in context and context["headers"]:
                page_headers.update(context["headers"])
            if "referer" in context and context["referer"]:
                page_headers["referer"] = context["referer"]
            if "origin" in context and context["origin"]:
                page_headers["origin"] = context["origin"]
            if "user_agent" in context and context["user_agent"]:
                page_headers["user-agent"] = context["user_agent"]
            if "cookies" in context and context["cookies"]:
                cookies = dict(context["cookies"])

        if "headers" in kwargs and kwargs["headers"]:
            page_headers.update(kwargs["headers"])
        if "cookies" in kwargs and kwargs["cookies"]:
            if cookies is None:
                cookies = {}
            cookies.update(kwargs["cookies"])

        return page_headers, cookies

    @classmethod
    def _check_page_errors(cls, response: Any, url: str) -> None:
        text = response.text
        status = response.status_code

        if status == 404 or '<div class="message">Видео не найдено</div>' in text:
            raise ContentNotFoundError(f"Kodik video not found for {url}", url=url, status_code=status)

        if (
            status == 451
            or "Видео заблокировано в вашей стране" in text
            or "Доступ ограничен" in text
            or "недоступно в вашем регионе" in text.lower()
        ):
            raise GeoblockedError(f"Kodik video is geoblocked for {url}", url=url, status_code=status)

        if status == 500 and "An unhandled lowlevel error occurred" in text:
            raise PlayerError(f"Kodik server returned lowlevel 500 error for {url}", url=url, player="kodik")

        if status == 403:
            raise ProtectionBlockError(f"Kodik page returned 403 for {url}", url=url, status_code=403)

        if not response.is_success:
            raise SourceError(f"Kodik page returned HTTP {status} for {url}", url=url, status_code=status)

    @classmethod
    def _check_cache_manifest_error(cls, response_api: Any, url: str) -> None:
        if response_api.status_code == 500 and "text/html" in response_api.headers.get("content-type", ""):
            msg_match = re.search(r'<div class="message">(.*?)</div>', response_api.text)
            err_msg = msg_match.group(1) if msg_match else "Cache manifest error"
            raise PlayerError(f"Kodik API error: {err_msg}", url=url, player="kodik")

    @classmethod
    def _check_api_errors(cls, response_api: Any, url: str) -> None:
        cls._check_cache_manifest_error(response_api, url)

        if not response_api.is_success:
            raise SourceError(
                f"Kodik API returned HTTP {response_api.status_code} for {url}",
                url=url,
                status_code=response_api.status_code,
            )

    @classmethod
    def _update_api_path(cls, js_text: str) -> None:
        match = re.search(r"\$\.ajax[^)]+atob\([\"\'](\w+=)[\'\"]\)", js_text)
        if not match:
            raise ParseError("Failed to extract Kodik API path from player JS")
        cls._CACHED_API_PATH = b64decode(match.group(1)).decode()

    @staticmethod
    def _decrypt_url(encoded_str: str) -> str:
        """Decrypt string with custom ROT cipher (+18 offset)."""
        res = []
        for char in encoded_str:
            if char.isupper():
                res.append(chr((ord(char) - 65 + 18) % 26 + 65))
            elif char.islower():
                res.append(chr((ord(char) - 97 + 18) % 26 + 97))
            else:
                res.append(char)
        return "".join(res)

    def _decode(self, url_encoded: str) -> str:
        """Decode video URL (ROT cipher + Base64)."""
        if url_encoded.endswith(".m3u8"):
            return url_encoded if url_encoded.startswith("https") else f"https:{url_encoded}"

        base64_url = self._decrypt_url(url_encoded)
        if not base64_url.endswith("=="):
            base64_url += "=="
        decoded_url = b64decode(base64_url).decode()
        return decoded_url if decoded_url.startswith("https") else f"https:{decoded_url}"

    def _build_media(self, response_api: Any, netloc: str) -> Media:
        try:
            api_data = response_api.json()
        except Exception as exc:
            raise ParseError(f"Failed to parse Kodik API JSON response: {exc}") from exc

        links = api_data.get("links", {})
        streams: list[MediaStream] = []
        playback_headers = {"referer": f"https://{netloc}/"}

        for quality in (360, 480, 720, 1080):
            q_key = str(quality)
            if q_key in links and links[q_key]:
                raw_src = links[q_key][0].get("src", "")
                if not raw_src:
                    continue
                decoded = self._decode(raw_src)
                if quality == 720 and "/480.mp4:" in decoded:
                    decoded = decoded.replace("/480.mp4:", "/720.mp4:")
                streams.append(
                    MediaStream(
                        url=decoded,
                        quality=quality,
                        format="m3u8",
                        headers=playback_headers,
                    )
                )

        return Media(streams=streams, headers=playback_headers, extra={})

    def _extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        **kwargs: Any,
    ) -> Media:
        url = self.normalize_url(url)
        if not self.matches_url(url):
            raise PlayerError(f"Invalid URL for Kodik player: {url}", url=url, player="kodik")

        page_headers, cookies = self._build_page_request(context, kwargs)
        req_kwargs: dict[str, Any] = {}
        if "timeout" in kwargs and kwargs["timeout"] is not None:
            req_kwargs["timeout"] = kwargs["timeout"]

        resp = self.session.get(url, headers=page_headers, cookies=cookies, **req_kwargs)
        self._check_page_errors(resp, url)

        try:
            page = PageMainKodikMin(resp.text).parse()
        except Exception as exc:
            raise ParseError(f"Failed to parse Kodik embed page {url}: {exc}", url=url) from exc

        api_payload = dict(page["api_payload"])
        api_payload.update(self.API_CONSTS_PAYLOAD)
        netloc = urlsplit(url).netloc
        player_js_path = page["player_js_path"]

        if not self._CACHED_API_PATH:
            resp_js = self.session.get(
                f"https://{netloc}{player_js_path}",
                headers=page_headers,
                cookies=cookies,
                **req_kwargs,
            )
            self._update_api_path(resp_js.text)

        api_url = f"https://{netloc}{self._CACHED_API_PATH}"
        api_headers = {
            "origin": f"https://{netloc}",
            "referer": url,
            "accept": "application/json, text/javascript, */*; q=0.01",
        }
        resp_api = self.session.post(
            api_url,
            data=api_payload,
            headers=api_headers,
            cookies=cookies,
            **req_kwargs,
        )

        # Check cache manifest error before attempting API path refresh
        self._check_cache_manifest_error(resp_api, url)

        # Handle expired API path
        if not resp_api.is_success:
            resp_js = self.session.get(
                f"https://{netloc}{player_js_path}",
                headers=page_headers,
                cookies=cookies,
                **req_kwargs,
            )
            self._update_api_path(resp_js.text)
            api_url = f"https://{netloc}{self._CACHED_API_PATH}"
            resp_api = self.session.post(
                api_url,
                data=api_payload,
                headers=api_headers,
                cookies=cookies,
                **req_kwargs,
            )

        self._check_api_errors(resp_api, url)
        return self._build_media(resp_api, netloc)

    async def _async_extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        **kwargs: Any,
    ) -> Media:
        url = self.normalize_url(url)
        if not self.matches_url(url):
            raise PlayerError(f"Invalid URL for Kodik player: {url}", url=url, player="kodik")

        page_headers, cookies = self._build_page_request(context, kwargs)
        req_kwargs: dict[str, Any] = {}
        if "timeout" in kwargs and kwargs["timeout"] is not None:
            req_kwargs["timeout"] = kwargs["timeout"]

        resp = await self.async_session.get(url, headers=page_headers, cookies=cookies, **req_kwargs)
        self._check_page_errors(resp, url)

        try:
            page = PageMainKodikMin(resp.text).parse()
        except Exception as exc:
            raise ParseError(f"Failed to parse Kodik embed page {url}: {exc}", url=url) from exc

        api_payload = dict(page["api_payload"])
        api_payload.update(self.API_CONSTS_PAYLOAD)
        netloc = urlsplit(url).netloc
        player_js_path = page["player_js_path"]

        if not self._CACHED_API_PATH:
            resp_js = await self.async_session.get(
                f"https://{netloc}{player_js_path}",
                headers=page_headers,
                cookies=cookies,
                **req_kwargs,
            )
            self._update_api_path(resp_js.text)

        api_url = f"https://{netloc}{self._CACHED_API_PATH}"
        api_headers = {
            "origin": f"https://{netloc}",
            "referer": url,
            "accept": "application/json, text/javascript, */*; q=0.01",
        }
        resp_api = await self.async_session.post(
            api_url,
            data=api_payload,
            headers=api_headers,
            cookies=cookies,
            **req_kwargs,
        )

        # Check cache manifest error before attempting API path refresh
        self._check_cache_manifest_error(resp_api, url)

        # Handle expired API path
        if not resp_api.is_success:
            resp_js = await self.async_session.get(
                f"https://{netloc}{player_js_path}",
                headers=page_headers,
                cookies=cookies,
                **req_kwargs,
            )
            self._update_api_path(resp_js.text)
            api_url = f"https://{netloc}{self._CACHED_API_PATH}"
            resp_api = await self.async_session.post(
                api_url,
                data=api_payload,
                headers=api_headers,
                cookies=cookies,
                **req_kwargs,
            )

        self._check_api_errors(resp_api, url)
        return self._build_media(resp_api, netloc)


default_registry.register(Kodik)

__all__ = ["Kodik"]
