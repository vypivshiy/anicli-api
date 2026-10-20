"""Провайдер аниме-каталога ``AnimeLib`` (animelib.org / api.cdnlibs.org)."""

from __future__ import annotations

import re
from re import Pattern
from typing import Any, ClassVar, TypedDict

from anicli_api2.exceptions import APIExtractorError, APIProviderError
from anicli_api2.models import (
    Anime,
    AnimeTarget,
    Episode,
    OngoingItem,
    SearchItem,
    Source,
    SourceTarget,
    Video,
)
from anicli_api2.providers._parsers import animelib_org_parser as p
from anicli_api2.providers.base import BaseProvider

__all__ = (
    "AnimeLib",
    "T_AnimeExtra",
    "T_EpisodeExtra",
    "T_ListExtra",
    "T_SourceExtra",
)


class T_ListExtra(TypedDict):
    """Дополнительные данные карточки каталога (:class:`SearchItem` / :class:`OngoingItem`) ``AnimeLib``."""

    json: p.AnimeListItemJson


class T_AnimeExtra(TypedDict):
    """Дополнительные данные карточки тайтла (:class:`Anime`) ``AnimeLib``."""

    json: p.AnimeDetailJson


class T_EpisodeExtra(TypedDict):
    """Дополнительные данные эпизода (:class:`Episode`) ``AnimeLib``."""

    json: p.EpisodeListItemJson


class T_SourceExtra(TypedDict):
    """Дополнительные данные источника видео (:class:`Source`) ``AnimeLib``."""

    json: p.PlayerJson


class AnimeLib(BaseProvider):
    """Провайдер аниме-каталога ``AnimeLib`` поверх REST API ``api.cdnlibs.org``.

    Особенности работы:
    - элементы каталога (:meth:`search`, :meth:`ongoing`) заполняют ``id=data["slug_url"]``
      и канонический URL ``https://animelib.org/ru/anime/<slug_url>``;
    - :meth:`get_anime` поддерживает как передачу карточек каталога (:class:`SearchItem`,
      :class:`OngoingItem`), так и прямые веб-ссылки на ``animelib.org`` через
      :meth:`_normalize_target`;
    - :meth:`get_sources` возвращает внешние источники ``Kodik`` (``id="kodik"``,
      ``url="https:" + src``) и, если клиент авторизован ``Bearer``-токеном,
      внутренние CDN-источники ``AnimeLib`` (``id="animelib"``, ``url=None``);
    - :meth:`get_videos` напрямую формирует MP4-потоки для внутренних источников
      ``id == "animelib"`` с заголовками ``Referer: https://v3.animelib.org`` и
      ``User-Agent``, а внешние источники (``Kodik``) делегирует базовой реализации
      ``await super().get_videos(source)``.

    Attributes:
        BASE_URL: Базовый URL веб-сайта ``AnimeLib``.
        API_BASE_URL: Базовый URL REST API бэкенда ``cdnlibs.org``.
        CDN_VIDEO_BASE_URL: Базовый префикс CDN для прямых MP4-потоков ``AnimeLib``.
        VIDEO_REFERER: Значение заголовка ``Referer`` для прямых видеопотоков ``AnimeLib``.
        URL_PATTERN: Регулярное выражение для распознавания прямых ссылок на тайтлы ``animelib.org``.
    """

    BASE_URL: ClassVar[str] = "https://animelib.org"
    """Базовый URL веб-сайта AnimeLib."""

    API_BASE_URL: ClassVar[str] = "https://api.cdnlibs.org/api"
    """Базовый URL REST API бэкенда cdnlibs.org."""

    CDN_VIDEO_BASE_URL: ClassVar[str] = "https://video1.cdnlibs.org/.%D0%B0s/"
    """Базовый URL CDN-сервера для внутренних MP4-видеопотоков AnimeLib."""

    VIDEO_REFERER: ClassVar[str] = "https://v3.animelib.org"
    """Обязательный заголовок Referer для воспроизведения внутренних видеопотоков AnimeLib."""

    URL_PATTERN: ClassVar[Pattern[str]] = re.compile(
        r"https?://(?:www\.)?animelib\.org/(?:ru/)?anime/[\w-]+"
    )
    """Регулярное выражение для валидации прямых ссылок на страницы аниме AnimeLib."""

    _SEARCH_FIELDS: ClassVar[list[str]] = ["rate", "rate_avg", "releaseDate"]
    _ONGOING_FIELDS: ClassVar[list[str]] = ["rate", "rate_avg", "userBookmark"]
    _SITE_ID: ClassVar[list[int]] = [1, 3]

    def _anime_url(self, slug_url: str) -> str:
        """Формирует каноническую веб-ссылку на страницу аниме по ``slug_url``.

        Args:
            slug_url: Строковый идентификатор тайтла со слаг-суффиксом
                (например, ``'316--serial-experiments-lain-anime'``).

        Returns:
            Полный HTTPS URL вида ``https://animelib.org/ru/anime/<slug_url>``.
        """
        return f"{self.BASE_URL}/ru/anime/{slug_url}"

    @staticmethod
    def _pick_title(data: p.AnimeListItemJson | p.AnimeDetailJson, fallback: str = "") -> str:
        """Выбирает приоритетное название тайтла (русское, основное или английское).

        Args:
            data: Словарь метаданных тайтла из ответа API.
            fallback: Запасное название, если все поля пусты.

        Returns:
            Непустая строка с названием тайтла либо ``fallback``.
        """
        return data.get("rus_name") or data.get("name") or data.get("eng_name") or fallback

    async def search(self, query: str) -> list[SearchItem[T_ListExtra]]:
        """Выполняет поиск аниме в каталоге ``AnimeLib`` по текстовому запросу.

        Args:
            query: Поисковая подстрока.

        Returns:
            Список карточек :class:`SearchItem` с ``id=data["slug_url"]``, каноническим
            URL страницы и полным JSON-объектом элемента в ``extra["json"]``.

        Raises:
            APIProviderError: При транспортной ошибке или HTTP-ошибке ответа API.
        """
        value = self._unwrap(
            await p.AnimelibOrgApi.async_list_anime(
                self.client,
                fields=self._SEARCH_FIELDS,
                site_id=self._SITE_ID,
                q=query,
            )
        )
        return [
            SearchItem(
                id=data["slug_url"],
                title=self._pick_title(data),
                url=self._anime_url(data["slug_url"]),
                thumbnail=data["cover"]["default"],
                extra={"json": data},
            )
            for data in value["data"]
        ]

    async def ongoing(self) -> list[OngoingItem[T_ListExtra]]:
        """Возвращает список текущих онгоингов каталога ``AnimeLib``.

        Запрашивает тайтлы со статусом онгоинга (``status=[1]``), отсортированные
        по дате выхода последнего эпизода (``sort_by="last_episode_at"``).

        Returns:
            Список карточек :class:`OngoingItem` с ``id=data["slug_url"]``, каноническим
            URL страницы и полным JSON-объектом элемента в ``extra["json"]``.

        Raises:
            APIProviderError: При транспортной ошибке или HTTP-ошибке ответа API.
        """
        value = self._unwrap(
            await p.AnimelibOrgApi.async_list_anime(
                self.client,
                fields=self._ONGOING_FIELDS,
                site_id=self._SITE_ID,
                status=[1],
                sort_by="last_episode_at",
            )
        )
        return [
            OngoingItem(
                id=data["slug_url"],
                title=self._pick_title(data),
                url=self._anime_url(data["slug_url"]),
                thumbnail=data["cover"]["default"],
                extra={"json": data},
            )
            for data in value["data"]
        ]

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_AnimeExtra]:
        """Возвращает полную карточку тайтла :class:`Anime` по элементу каталога или веб-ссылке.

        Нормализует ``target`` через :meth:`_normalize_target`, извлекая ``slug_url``
        как из :class:`SearchItem` / :class:`OngoingItem`, так и из прямой ссылки
        вида ``https://animelib.org/ru/anime/<slug_url>``, и запрашивает полные
        сведения о тайтле через ``AnimelibOrgApi.async_get_anime``.

        Args:
            target: Карточка :class:`SearchItem`, :class:`OngoingItem` или прямая
                HTTP/HTTPS ссылка на страницу тайтла.

        Returns:
            Объект :class:`Anime` с метаданными и словарём ``AnimeDetailJson`` в ``extra["json"]``.

        Raises:
            APIProviderError: Если прямая ссылка не поддерживается провайдером или
                запрос к API завершился ошибкой.
        """
        item = self._normalize_target(target)
        slug_url = item.id
        value = self._unwrap(
            await p.AnimelibOrgApi.async_get_anime(self.client, slug_url=slug_url)
        )
        data = value["data"]
        return Anime(
            id=data["slug_url"],
            title=self._pick_title(data, fallback=item.title),
            url=self._anime_url(data["slug_url"]),
            thumbnail=data["cover"]["default"],
            description=data.get("summary") or None,
            extra={"json": data},
        )

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[T_EpisodeExtra]]:
        """Возвращает список эпизодов для указанного тайтла.

        Args:
            anime: Объект :class:`Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список объектов :class:`Episode` с ``id=str(data["id"])``, порядковым
            номером ``ordinal`` и сырым JSON-объектом эпизода в ``extra["json"]``.

        Raises:
            APIProviderError: При транспортной ошибке или HTTP-ошибке ответа API.
        """
        value = self._unwrap(
            await p.AnimelibOrgApi.async_list_episodes(self.client, anime_id=anime.id)
        )
        episodes: list[Episode[T_EpisodeExtra]] = []
        for idx, data in enumerate(value["data"], 1):
            try:
                ordinal = int(float(data["number"]))
            except (ValueError, TypeError):
                ordinal = int(data.get("item_number") or idx)
            episodes.append(
                Episode(
                    id=str(data["id"]),
                    ordinal=ordinal,
                    title=data.get("name") or f"Episode {data['number']}",
                    extra={"json": data},
                )
            )
        return episodes

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_SourceExtra]]:
        """Возвращает список источников просмотра (озвучек и плееров) для выбранного эпизода.

        Преобразует элементы списка ``players`` из ответа ``AnimelibOrgApi.async_get_episode``:
        - плееры ``"kodik"`` маппятся во внешние источники :class:`Source` с
          ``id="kodik"`` и ``url="https:" + data["src"]``;
        - плееры ``"animelib"`` (доступны при наличии заголовка ``Authorization: Bearer ...``)
          маппятся во внутренние источники :class:`Source` с ``id="animelib"``,
          ``url=None`` и списком качеств видео в ``extra["json"]["video"]["quality"]``.

        Args:
            episode: Объект :class:`Episode`, полученный из :meth:`get_episodes`.

        Returns:
            Список объектов :class:`Source` для всех поддерживаемых плееров эпизода.

        Raises:
            APIProviderError: Если идентификатор эпизода отсутствует/некорректен или
                запрос к API завершился ошибкой.
        """
        raw_ep_id: str | int | None = episode.id
        if raw_ep_id is None:
            raw_ep_id = episode.extra.get("json", {}).get("id")
        if raw_ep_id is None:
            raise APIProviderError("[AnimeLib] Episode ID is required to fetch sources")
        try:
            ep_id = int(raw_ep_id)
        except (ValueError, TypeError) as exc:
            raise APIProviderError(f"[AnimeLib] Invalid numeric episode ID: {raw_ep_id!r}") from exc

        value = self._unwrap(await p.AnimelibOrgApi.async_get_episode(self.client, id=ep_id))
        sources: list[Source[T_SourceExtra]] = []
        for data in value["data"]["players"]:
            player_type = data["player"].lower()
            team_name = data["team"]["name"]
            if player_type == "kodik":
                src = data["src"]
                url = src if src.startswith("http") else f"https:{src}"
                sources.append(
                    Source(
                        title=team_name,
                        url=url,
                        id="kodik",
                        extra={"json": data},
                    )
                )
            elif player_type == "animelib":
                sources.append(
                    Source(
                        title=team_name,
                        url=None,
                        id="animelib",
                        extra={"json": data},
                    )
                )
        return sources

    async def get_videos(self, source: SourceTarget[T_SourceExtra]) -> list[Video[Any]]:
        """Извлекает прямые медиапотоки :class:`Video` для выбранного источника :class:`Source`.

        - Для внутренних источников ``AnimeLib`` (``source.id == "animelib"``) собирает
          прямые MP4-потоки из ``source.extra["json"]["video"]["quality"]`` с базовым
          префиксом :attr:`CDN_VIDEO_BASE_URL` и заголовками ``Referer: https://v3.animelib.org``
          и ``User-Agent``.
        - Для внешних источников (таких как ``Kodik``) или прямых URL плееров делегирует
          извлечение базовому методу ``await super().get_videos(source)``.

        Args:
            source: Объект :class:`Source` из :meth:`get_sources` или прямая ссылка
                на внешний плеер (:data:`HttpUrl`).

        Returns:
            Список доступных видеопотоков :class:`Video`.

        Raises:
            APIExtractorError: Если у внутреннего источника ``AnimeLib`` отсутствуют
                доступные потоки или не удалось извлечь видео из внешнего плеера.
        """
        if isinstance(source, Source) and (
            source.id == "animelib"
            or source.extra.get("json", {}).get("player", "").lower() == "animelib"
        ):
            raw_player = source.extra.get("json", {})
            raw_video = raw_player.get("video") if isinstance(raw_player, dict) else None
            qualities = raw_video.get("quality", []) if isinstance(raw_video, dict) else []
            user_agent: str = (
                source.headers.get("User-Agent")
                or self.client.headers.get("User-Agent")
                or ""
            )
            video_headers: dict[str, str] = {
                "Referer": self.VIDEO_REFERER,
                "User-Agent": user_agent,
            }
            videos = [
                Video(
                    format="mp4",
                    quality=int(q["quality"]),
                    url=(
                        q["href"]
                        if q["href"].startswith("http")
                        else f"{self.CDN_VIDEO_BASE_URL}{q['href'].lstrip('/')}"
                    ),
                    headers=dict(video_headers),
                )
                for q in qualities
                if q.get("href")
            ]
            if not videos:
                raise APIExtractorError("[AnimeLib] No internal video streams found")
            return videos

        return await super().get_videos(source)
