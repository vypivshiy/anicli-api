from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Optional

from anicli_api.v2.models import Video, Videos
from anicli_api.v2.player.base import BasePlayer
from anicli_api.v2.player.registry import player_registry

if TYPE_CHECKING:
    import httpx

_DIRECT_STREAM_RULE = re.compile(
    r"^https?://[^\s]+\.(mp4|m3u8|mpd|webm|mkv)(?:[?#].*)?$",
    re.IGNORECASE,
)


@player_registry.register
class DirectStreamPlayer(BasePlayer):
    """Player extractor for direct media streams (.mp4, .m3u8, .mpd, etc.)."""

    rule = _DIRECT_STREAM_RULE
    URL_RULE = _DIRECT_STREAM_RULE

    async def extract(
        self,
        url: str,
        http: httpx.AsyncClient,
        context: Optional[dict[str, Any]] = None,
        *,
        extra: Optional[dict[str, Any]] = None,
        player: Optional[str] = None,
        **kwargs: Any,
    ) -> Videos:
        items: list[Video] = []
        extra_dict = dict(extra or {})
        if not extra_dict and context:
            if "extra" in context and isinstance(context["extra"], dict):
                extra_dict = dict(context["extra"])
            elif "std" in context or "hd" in context:
                extra_dict = dict(context)

        # If extra contains explicit std / hd stream links (e.g. from AnimeVost)
        if "std" in extra_dict or "hd" in extra_dict:
            if extra_dict.get("std"):
                items.append(Video(url=extra_dict["std"], quality=480, format="mp4"))
            if extra_dict.get("hd"):
                items.append(Video(url=extra_dict["hd"], quality=720, format="mp4"))

        if not items:
            format_match = re.search(r"\.(mp4|m3u8|mpd|webm|mkv)", url, re.IGNORECASE)
            fmt = format_match.group(1).lower() if format_match else "mp4"
            quality_match = re.search(r"(?<!\d)(144|240|360|480|720|1080|1440|2160)p?(?!\d)", url)
            quality = int(quality_match.group(1)) if quality_match else 720
            headers = kwargs.get("headers") or (context.get("headers") if context else {}) or {}
            items.append(Video(url=url, quality=quality, format=fmt, headers=headers))

        player_name = player or (getattr(context, "get", lambda k: None)("player") if context else None) or "direct"
        return Videos(items, player=player_name)


__all__ = ["DirectStreamPlayer"]
