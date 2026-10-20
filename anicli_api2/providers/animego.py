"""Провайдер аниме-каталога AnimeGo (animego.me и зеркала)."""

from __future__ import annotations

import re
from re import Pattern
from typing import Any, ClassVar, TypedDict, cast

from httpx2 import HTTPError

from anicli_api2.exceptions import APIProviderError
from anicli_api2.models import (
    Anime,
    AnimeTarget,
    Episode,
    OngoingItem,
    SearchItem,
    Source,
)
from anicli_api2.providers._parsers import animego_parser as p
from anicli_api2.providers.base import BaseProvider


class T_OngoingExtra(TypedDict):
    """Дополнительные метаданные карточки онгоинга :class:`AnimeGo`.

    Attributes:
        episode: Номер вышедшей серии в виде строки.
        dub: Название студии озвучки (при дедупликации — список озвучек через запятую).
    """

    episode: str
    dub: str


class T_AnimeExtra(TypedDict):
    """Дополнительные метаданные карточки тайтла :class:`AnimeGo`.

    Attributes:
        raw_json: Структурированные метаданные ``application/ld+json`` со страницы
            тайтла (при срабатывании fallback на HTTP 403/404 — пустой словарь).
    """

    raw_json: p.ContentJson


class T_EpisodeExtra(TypedDict):
    """Контекст серии или полнометражного фильма :class:`AnimeGo`.

    Attributes:
        dubbers: Словарь соответствия ID студии озвучки и её названия.
        videos: Предзагруженный список видеоплееров (заполняется для полнометражных
            фильмов; для сериалов равен пустому списку ``[]``).
    """

    dubbers: p.DubbersType
    videos: list[p.EpisodeVideosType]


class AnimeGo(BaseProvider):
    """Провайдер аниме-каталога `AnimeGo <https://animego.me>`_.

    Работает поверх SSR HTML-страниц и JSON/HTML API плеера ``animego.me``:
    - :meth:`search` парсит выдачу поиска ``/search/anime``;
    - :meth:`ongoing` парсит ленту обновлений главной страницы и дедуплицирует
      записи по паре ``(url_path, episode)``, объединяя названия озвучек в ``extra["dub"]``;
    - :meth:`get_anime` извлекает метаданные со страницы тайтла, а при региональной
      блокировке SSR-страницы (HTTP 403/404) возвращает минимальный объект :class:`Anime`
      с числовым ID из slug для сохранения работоспособности API плеера;
    - :meth:`get_episodes` возвращает список серий для сериалов и синтезирует
      единственный эпизод (``ordinal=1``) для полнометражных фильмов;
    - :meth:`get_sources` формирует список сторонних плееров с заголовком
      ``Referer: https://animego.me/`` для последующего извлечения потоков через
      :meth:`~anicli_api2.providers.base.BaseProvider.get_videos`.
    """

    BASE_URL: ClassVar[str] = "https://animego.me"
    """Базовый URL сайта AnimeGo."""

    URL_PATTERN: ClassVar[Pattern[str]] = re.compile(
        r"""
        https?://(?:www\.)?
        animego\.(?:me|org|site|one|club)/anime/[^/?#]+
        """,
        re.X,
    )
    """Регулярное выражение для валидации ссылок на страницы тайтлов AnimeGo."""

    async def search(self, query: str) -> list[SearchItem[dict[str, Any]]]:
        """Выполняет поиск тайтлов на ``animego.me`` по текстовому запросу.

        Args:
            query: Поисковый запрос.

        Returns:
            Список найденных карточек :class:`~anicli_api2.models.SearchItem`.

        Raises:
            APIProviderError: При сетевой ошибке или сбое парсинга HTML.
        """
        try:
            page = await p.PageSearch.async_fetch(self.client, query=query)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[AnimeGo] Search failed for query {query!r}: {exc}") from exc

        return [
            SearchItem(
                id=i["url_path"].removeprefix("/anime/"),
                title=i["title"],
                thumbnail=i["thumbnail"],
                url=(
                    f"{self.BASE_URL}{i['url_path']}"
                    if i["url_path"].startswith("/")
                    else f"{self.BASE_URL}/{i['url_path']}"
                ),
            )
            for i in result
        ]

    async def ongoing(self) -> list[OngoingItem[T_OngoingExtra]]:
        """Возвращает дедуплицированный список текущих онгоингов с главной страницы.

        Несколько обновлений одной и той же серии от разных студий озвучки
        схлопываются в один элемент :class:`~anicli_api2.models.OngoingItem`
        по ключу ``(url_path, episode)`` с перечислением озвучек через запятую
        в ``extra["dub"]``.

        Returns:
            Список карточек :class:`~anicli_api2.models.OngoingItem`.

        Raises:
            APIProviderError: При сетевой ошибке или сбое парсинга HTML.
        """
        try:
            page = await p.PageOngoing.async_fetch(self.client)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(f"[AnimeGo] Failed to fetch ongoing list: {exc}") from exc

        dedup: dict[tuple[str, str], OngoingItem[T_OngoingExtra]] = {}
        for i in result:
            url_path = i["url_path"]
            episode = i["episode"]
            dub = i["dub"]
            key = (url_path, episode)
            if key in dedup:
                existing = dedup[key]
                existing_dub = existing.extra["dub"]
                existing_dubs = [d.strip() for d in existing_dub.split(",") if d.strip()]
                merged_dub = (
                    f"{existing_dub}, {dub}" if dub not in existing_dubs else existing_dub
                )
                dedup[key] = OngoingItem(
                    id=existing.id,
                    title=existing.title,
                    thumbnail=existing.thumbnail,
                    url=existing.url,
                    extra={"episode": episode, "dub": merged_dub},
                )
            else:
                full_url = (
                    f"{self.BASE_URL}{url_path}"
                    if url_path.startswith("/")
                    else f"{self.BASE_URL}/{url_path}"
                )
                dedup[key] = OngoingItem(
                    id=url_path.removeprefix("/anime/"),
                    title=i["title"],
                    thumbnail=i["thumbnail"],
                    url=full_url,
                    extra={"episode": episode, "dub": dub},
                )
        return list(dedup.values())

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_AnimeExtra]:
        """Возвращает полную карточку тайтла :class:`~anicli_api2.models.Anime` по карточке каталога или URL.

        Нормализует входной ``target`` через :meth:`_normalize_target` и запрашивает
        SSR-страницу тайтла. Если страница возвращает HTTP 403 или 404 (например, при
        региональной блокировке описания тайтла в РФ), извлекает числовой ID из
        суффикса URL-slug и возвращает fallback-объект :class:`~anicli_api2.models.Anime`
        с минимальными метаданными (``description=None``), позволяя продолжить
        получение серий через :meth:`get_episodes`.

        Args:
            target: Карточка :class:`~anicli_api2.models.SearchItem`,
                :class:`~anicli_api2.models.OngoingItem` или прямая ссылка на тайтл.

        Returns:
            Объект :class:`~anicli_api2.models.Anime`.

        Raises:
            APIProviderError: Если URL не поддерживается провайдером, произошла
                сетевая ошибка, либо при блокировке страницы из slug не удалось
                извлечь числовой идентификатор тайтла.
        """
        item = self._normalize_target(target)
        slug = item.id.removeprefix("/anime/").strip("/")
        url = item.url or f"{self.BASE_URL}/anime/{slug}"

        try:
            resp = await self.client.get(url)
        except HTTPError as exc:
            raise APIProviderError(
                f"[AnimeGo] HTTP transport error while fetching {url!r}: {exc}"
            ) from exc

        if resp.status_code in (403, 404):
            anime_id = slug.rsplit("-", 1)[-1]
            if anime_id.isdigit():
                return Anime(
                    id=anime_id,
                    title=item.title,
                    url=url,
                    thumbnail=item.thumbnail,
                    description=None,
                    extra={"raw_json": cast(p.ContentJson, {})},
                )
            raise APIProviderError(
                f"[AnimeGo] Anime page {url!r} returned HTTP {resp.status_code} "
                f"and numeric ID could not be extracted from slug {slug!r}"
            )

        if not resp.is_success:
            raise APIProviderError(
                f"[AnimeGo] Failed to fetch anime page {url!r}: HTTP {resp.status_code}"
            )

        try:
            result = p.PageAnime(resp.text).parse()
        except Exception as exc:
            raise APIProviderError(
                f"[AnimeGo] Failed to parse anime page {url!r}: {exc}"
            ) from exc

        return Anime(
            id=result["id"],
            title=result["title"],
            url=url,
            description=result["description"],
            thumbnail=result["thumbnail"],
            extra={"raw_json": result["raw_json"]},
        )

    async def get_episodes(self, anime: Anime[Any]) -> list[Episode[T_EpisodeExtra]]:
        """Возвращает список доступных эпизодов для сериала или фильма.

        Для многосерийных тайтлов возвращает список эпизодов из блока
        ``.player-video-bar__item``. Для полнометражных фильмов, у которых
        список ``episodes`` пуст, но присутствуют кнопки плееров в ``videos``,
        синтезирует единственный объект :class:`~anicli_api2.models.Episode`
        с ``ordinal=1``, ``id=anime_id`` и ``title=anime.title``.

        Args:
            anime: Объект :class:`~anicli_api2.models.Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список объектов :class:`~anicli_api2.models.Episode`.

        Raises:
            APIProviderError: При ошибке запроса к ``/player/{anime_id}`` или парсинга ответа.
        """
        anime_id = anime.id.rstrip("/").rsplit("-", 1)[-1]
        if not anime_id:
            raise APIProviderError(f"[AnimeGo] Invalid anime ID: {anime.id!r}")

        try:
            page = await p.PageEpisode.async_fetch(self.client, anime_id=anime_id)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(
                f"[AnimeGo] Failed to fetch episodes for anime_id={anime_id!r}: {exc}"
            ) from exc

        if result["episodes"]:
            return [
                Episode(
                    id=i["id"],
                    ordinal=i["num"],
                    title=i["title"],
                    extra={"dubbers": result["dubbers"], "videos": []},
                )
                for i in result["episodes"]
            ]

        if result["videos"]:
            return [
                Episode(
                    id=anime_id,
                    ordinal=1,
                    title=anime.title,
                    extra={"dubbers": result["dubbers"], "videos": result["videos"]},
                )
            ]

        return []

    async def get_sources(
        self, episode: Episode[T_EpisodeExtra]
    ) -> list[Source[dict[str, Any]]]:
        """Возвращает список вариантов озвучки и плееров для выбранной серии или фильма.

        Для полнометражных фильмов формирует источники напрямую из предзагруженного
        списка ``episode.extra["videos"]``. Для серий сериала выполняет запрос к
        ``/player/videos/{episode.id}`` через ``PageSource``. Каждому источнику
        проставляется заголовок ``Referer: https://animego.me/``.

        Args:
            episode: Объект :class:`~anicli_api2.models.Episode`, полученный из :meth:`get_episodes`.

        Returns:
            Список объектов :class:`~anicli_api2.models.Source`.

        Raises:
            APIProviderError: Если для серии не указан ``episode.id`` или запрос
                к ``/player/videos/{episode.id}`` завершился ошибкой.
        """
        source_headers = {"Referer": f"{self.BASE_URL}/"}
        videos = episode.extra.get("videos") if isinstance(episode.extra, dict) else None
        if videos:
            dubbers = episode.extra.get("dubbers", {})
            return [
                Source(
                    title=dubbers.get(i["data_provide_dubbing"], "???"),
                    url=i["player"],
                    id=i.get("data_provider", ""),
                    headers=dict(source_headers),
                )
                for i in videos
            ]

        if not episode.id:
            raise APIProviderError("[AnimeGo] Episode id is required to fetch series sources")

        try:
            page = await p.PageSource.async_fetch(self.client, episode_id=episode.id)
            result = page.parse()
        except Exception as exc:
            raise APIProviderError(
                f"[AnimeGo] Failed to fetch sources for episode_id={episode.id!r}: {exc}"
            ) from exc

        return [
            Source(
                title=result["dubbers"].get(
                    i["data_provide_dubbing"],
                    i.get("data_translation_title") or i.get("title") or "???",
                ),
                url=i["url"],
                id=i.get("data_provider", ""),
                headers=dict(source_headers),
            )
            for i in result["videos"]
        ]
