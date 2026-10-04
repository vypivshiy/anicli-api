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
from anicli_api.v2.player.base import BasePlayer
from anicli_api.v2.player.registry import default_registry
from anicli_api.v2.typing import SourceContext

logger = logging.getLogger("anicli-api.v2.player.kodik")

_KODIK_URL_RULE = re.compile(r"https?://(www\.)?\w{5,32}\.\w{2,6}/(?:serial?|season|video|film)/\d+/\w+/\d{3,4}p")


@default_registry.register
class Kodik(BasePlayer):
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
            raise PlayerError(
                f"Kodik API returned status {response_api.status_code}",
                url=str(response_api.url),
                player="kodik",
            )

        try:
            data = response_api.json()
        except Exception as exc:
            raise ParseError(f"Failed to parse Kodik API JSON response: {exc}", url=str(response_api.url)) from exc

        if not isinstance(data, dict) or "links" not in data:
            raise ParseError("Kodik API response missing 'links' field", url=str(response_api.url))

    @classmethod
    def _decrypt_rot18(cls, text: str) -> str:
        res = []
        for char in text:
            if "A" <= char <= "Z":
                res.append(chr((ord(char) - ord("A") + 18) % 26 + ord("A")))
            elif "a" <= char <= "z":
                res.append(chr((ord(char) - ord("a") + 18) % 26 + ord("a")))
            else:
                res.append(char)
        return "".join(res)

    @classmethod
    def _decode_url(cls, raw_url: str) -> str:
        if raw_url.endswith(".m3u8"):
            return raw_url if raw_url.startswith("http") else f"https:{raw_url}"

        rot = cls._decrypt_rot18(raw_url)
        padding = (4 - len(rot) % 4) % 4
        rot += "=" * padding

        try:
            decoded = b64decode(rot).decode("utf-8")
        except Exception as exc:
            raise ParseError(f"Failed to base64 decode stream URL: {exc}") from exc

        return decoded if decoded.startswith("http") else f"https:{decoded}"

    @classmethod
    def _update_api_path(cls, js_content: str) -> None:
        match = re.search(r"\$\.ajax[^)]+atob\([\"\'](\w+=*)[\'\"]\)", js_content)
        if match:
            path_b64 = match.group(1)
            cls._CACHED_API_PATH = b64decode(path_b64).decode("utf-8")
        else:
            cls._CACHED_API_PATH = "/ftor"

    @classmethod
    def _build_media(cls, resp_api: Any, netloc: str) -> Media:
        links = resp_api.json()["links"]
        streams: list[MediaStream] = []
        stream_headers = {
            "referer": f"https://{netloc}/",
        }

        qualities = [("360", 360), ("480", 480), ("720", 720)]
        for key, q_val in qualities:
            if key in links and links[key]:
                raw_stream_url = links[key][0]["src"]
                stream_url = cls._decode_url(raw_stream_url)
                if q_val == 720 and "/480.mp4:" in stream_url:
                    stream_url = stream_url.replace("/480.mp4:", "/720.mp4:")

                streams.append(
                    MediaStream(
                        url=stream_url,
                        quality=q_val,
                        format="m3u8",
                        headers=stream_headers,
                    )
                )

        if not streams and links:
            for k, val in links.items():
                if val and isinstance(val, list):
                    q = int(k) if k.isdigit() else 480
                    streams.append(
                        MediaStream(
                            url=cls._decode_url(val[0]["src"]),
                            quality=q,
                            format="m3u8",
                            headers=stream_headers,
                        )
                    )

        return Media(
            streams=streams,
            headers=stream_headers,
            extra={},
        )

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

        self._check_cache_manifest_error(resp_api, url)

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

        self._check_cache_manifest_error(resp_api, url)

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


__all__ = ["Kodik"]
