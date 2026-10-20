"""Интерактивный CLI-инструмент для ручного тестирования провайдеров и видео-экстракторов ``anicli_api2``."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence
import sys
from typing import Any, TypeVar

from httpx2 import AsyncClient

from . import extractors, providers
from .extractors.base import VideoExtractor
from .http import new_client
from .models import Anime, Source, Video
from .providers.base import BaseProvider

__all__ = (
    "async_main",
    "build_parser",
    "format_video",
    "generate_mpv_cmd",
    "main",
)

_T = TypeVar("_T")

HELP_TEXT = """h - print help
s <query> - search by query
o - get ongoings
p <url> - extract videos from embedded player url
u <url> - open anime title page url
"""


def _list_provider_names() -> list[str]:
    """Возвращает отсортированный список имён зарегистрированных классов провайдеров."""
    return [name for name in providers.__all__ if name != "BaseProvider"]


def _list_extractor_names() -> list[str]:
    """Возвращает отсортированный список имён зарегистрированных классов видео-экстракторов."""
    return [name for name in extractors.__all__ if name != "VideoExtractor"]


def _normalize_name(name: str) -> str:
    """Нормализует имя провайдера/экстрактора для регистронезависимого сопоставления."""
    return name.strip().lower().replace("_", "").replace("-", "")


def _resolve_provider_by_name(name: str) -> type[BaseProvider] | None:
    """Находит класс провайдера по имени (без учёта регистра и разделителей ``_``/``-``)."""
    target_norm = _normalize_name(name)
    for cls_name in _list_provider_names():
        if _normalize_name(cls_name) == target_norm:
            cls: type[BaseProvider] = getattr(providers, cls_name)
            return cls
    return None


def _resolve_provider_by_url(url: str) -> type[BaseProvider] | None:
    """Находит класс провайдера, поддерживающий указанный URL страницы тайтла."""
    for cls_name in _list_provider_names():
        cls: type[BaseProvider] = getattr(providers, cls_name)
        if cls.suitable(url):
            return cls
    return None


def _resolve_extractor_by_url(url: str) -> type[VideoExtractor] | None:
    """Находит класс видео-экстрактора, поддерживающий указанный URL плеера."""
    for cls_name in _list_extractor_names():
        cls: type[VideoExtractor] = getattr(extractors, cls_name)
        if cls.suitable(url):
            return cls
    return None


def _is_url(target: str) -> bool:
    """Проверяет, является ли аргумент HTTP/HTTPS или протокол-относительным URL."""
    return target.startswith(("http://", "https://", "//"))


def _normalize_target_url(url: str) -> str:
    """Приводит протокол-относительный URL (``//...``) к ``https://...``."""
    stripped = url.strip()
    if stripped.startswith("//"):
        return f"https:{stripped}"
    return stripped


def _parse_kv_pairs(raw_items: Sequence[str] | None, sep: str) -> dict[str, str] | None:
    """Парсит список строк вида ``Key: Value`` или ``name=value`` в словарь."""
    if not raw_items:
        return None
    parsed: dict[str, str] = {}
    for item in raw_items:
        if sep not in item:
            raise ValueError(f"Invalid argument {item!r}: expected format with {sep!r}")
        key, value = item.split(sep, 1)
        parsed[key.strip()] = value.strip()
    return parsed


def generate_mpv_cmd(video: Video[Any]) -> str:
    """Формирует команду запуска ``mpv`` для объекта :class:`~anicli_api2.models.Video` без мутации его заголовков.

    Args:
        video: Объект видеопотока :class:`~anicli_api2.models.Video`.

    Returns:
        Готовая строка команды ``mpv "..."`` с опциями ``--user-agent``, ``--referrer``
        и ``--http-header-fields`` при наличии соответствующих HTTP-заголовков.
    """
    if not video.headers:
        return f'mpv "{video.url}"'

    opts: list[str] = []
    extra_fields: list[str] = []
    referrer_val: str | None = None
    user_agent_val: str | None = None

    for key, value in video.headers.items():
        key_lower = key.lower()
        if key_lower in ("referer", "referrer"):
            referrer_val = value
        elif key_lower == "user-agent":
            user_agent_val = value
        else:
            escaped = value.replace('"', '\\"')
            extra_fields.append(f'"{key}: {escaped}"')

    if user_agent_val:
        escaped_ua = user_agent_val.replace('"', '\\"')
        opts.append(f'--user-agent="{escaped_ua}"')
    if referrer_val:
        escaped_ref = referrer_val.replace('"', '\\"')
        opts.append(f'--referrer="{escaped_ref}"')
    if extra_fields:
        opts.append(f"--http-header-fields={','.join(extra_fields)}")

    if opts:
        return f'mpv "{video.url}" {" ".join(opts)}'
    return f'mpv "{video.url}"'


def format_video(video: Video[Any], *, mpv: bool = False) -> str:
    """Форматирует объект :class:`~anicli_api2.models.Video` для вывода в консоль.

    Args:
        video: Объект :class:`~anicli_api2.models.Video`.
        mpv: Добавлять ли строку с готовой командой ``mpv``.

    Returns:
        Многострочное представление видеопотока.
    """
    headers_repr = repr(video.headers) if video.headers else "None"
    lines = [
        str(video),
        f"Headers: {headers_repr}",
    ]
    if mpv:
        lines.append(f"MPV: {generate_mpv_cmd(video)}")
    return "\n".join(lines)


def _format_item_line(item: Any) -> str:
    """Форматирует элемент списка для интерактивного меню выбора."""
    if isinstance(item, Source):
        target_info = item.url or item.id or "internal"
        return f"{item.title} ({target_info})"
    return str(item)


def _pretty_print(items: Sequence[_T]) -> None:
    """Печатает нумерованный список элементов (с 1)."""
    for idx, item in enumerate(items, 1):
        print(f"[{idx}] {_format_item_line(item)}")


def _choice(items: Sequence[_T], input_state: str = "") -> _T:
    """Запрашивает у пользователя номер элемента из списка и возвращает выбранный объект."""
    _pretty_print(items)
    while True:
        ch = input(f"{input_state})> ").strip()
        if ch.isdigit() and 0 <= int(ch) - 1 < len(items):
            return items[int(ch) - 1]


def _is_empty(items: Sequence[Any]) -> bool:
    """Проверяет, пуст ли список результатов, и печатает ``not found`` при пустом списке."""
    if items:
        return False
    print("not found")
    return True


def _print_videos_list(videos: Sequence[Video[Any]], *, mpv: bool = False) -> None:
    """Печатает список извлечённых видеопотоков (режим прямого URL плеера или команды ``p <url>``)."""
    if _is_empty(videos):
        return
    for video in videos:
        print(format_video(video, mpv=mpv))


async def _anime_entry(provider: BaseProvider, anime: Anime[Any], *, mpv: bool = False) -> None:
    """Выполняет интерактивный проход по шагам ``get_episodes -> get_sources -> get_videos``."""
    episodes = await provider.get_episodes(anime)
    if _is_empty(episodes):
        return

    print(anime.title)
    print("=" * len(anime.title))
    if anime.description:
        print(anime.description)

    print("choice episode")
    episode = _choice(episodes, "EPISODE")

    sources = await provider.get_sources(episode)
    if _is_empty(sources):
        return

    print("choice source")
    source = _choice(sources, "SOURCE")

    videos = await provider.get_videos(source)
    if _is_empty(videos):
        return

    print("choice vids")
    video = _choice(videos, "VIDEO")
    print(format_video(video, mpv=mpv))


async def _search_entry(provider: BaseProvider, query: str, *, mpv: bool = False) -> None:
    """Выполняет поиск ``search(query)`` и переходит к выбору тайтла."""
    results = await provider.search(query)
    if _is_empty(results):
        return
    print("choice title")
    item = _choice(results, "SEARCH")
    anime = await provider.get_anime(item)
    await _anime_entry(provider, anime, mpv=mpv)


async def _ongoing_entry(provider: BaseProvider, *, mpv: bool = False) -> None:
    """Получает список онгоингов ``ongoing()`` и переходит к выбору тайтла."""
    results = await provider.ongoing()
    if _is_empty(results):
        return
    print("choice title")
    item = _choice(results, "ONGOING")
    anime = await provider.get_anime(item)
    await _anime_entry(provider, anime, mpv=mpv)


async def _extract_player_url(client: AsyncClient, url: str, *, mpv: bool = False) -> bool:
    """Извлекает и печатает видеопотоки по прямой ссылке на embedded-плеер.

    Returns:
        ``True``, если подходящий :class:`VideoExtractor` найден и вызван, иначе ``False``.
    """
    extractor_cls = _resolve_extractor_by_url(url)
    if extractor_cls is None:
        return False
    videos = await extractor_cls(client).extract(url)
    _print_videos_list(videos, mpv=mpv)
    return True


async def _repl_loop(provider: BaseProvider, *, mpv: bool = False) -> None:
    """Запускает интерактивный REPL-цикл для выбранного провайдера."""
    print("load:", provider.BASE_URL or provider.__class__.__name__)
    print("type h for get all commands. PRESS ctrl+c for exit")
    while True:
        try:
            cmd = input("> ").strip()
            if not cmd:
                continue
            if cmd.lower() == "h":
                print(HELP_TEXT)
            elif cmd.startswith("s "):
                await _search_entry(provider, cmd.removeprefix("s ").strip(), mpv=mpv)
            elif cmd == "o":
                await _ongoing_entry(provider, mpv=mpv)
            elif cmd.startswith("p "):
                url = _normalize_target_url(cmd.removeprefix("p "))
                if not await _extract_player_url(provider.client, url, mpv=mpv):
                    print(f"ERROR: No suitable video extractor found for URL: {url}", file=sys.stderr)
            elif cmd.startswith("u "):
                url = _normalize_target_url(cmd.removeprefix("u "))
                anime = await provider.get_anime(url)
                await _anime_entry(provider, anime, mpv=mpv)
            elif _is_url(cmd):
                url = _normalize_target_url(cmd)
                if provider.suitable(url):
                    anime = await provider.get_anime(url)
                    await _anime_entry(provider, anime, mpv=mpv)
                elif not await _extract_player_url(provider.client, url, mpv=mpv):
                    print(f"ERROR: No suitable handler found for URL: {url}", file=sys.stderr)
        except (KeyboardInterrupt, EOFError):
            return


def build_parser() -> argparse.ArgumentParser:
    """Создаёт и настраивает парсер аргументов командной строки ``argparse.ArgumentParser``."""
    available_providers = ", ".join(_list_provider_names())
    available_extractors = ", ".join(_list_extractor_names())
    epilog = f"Available providers: {available_providers}\nAvailable video extractors: {available_extractors}"
    parser = argparse.ArgumentParser(
        prog="python -m anicli_api2",
        description="Interactive pipeline runner for anicli_api2 providers and video extractors.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "target",
        help="Provider name (e.g. animego, animelib), anime title page URL, or embedded player URL",
    )
    parser.add_argument(
        "--mpv",
        action="store_true",
        default=False,
        help="Generate and print mpv command for extracted video streams",
    )
    parser.add_argument(
        "--proxy",
        default=None,
        help="HTTP/SOCKS5 proxy URL (e.g. socks5://127.0.0.1:1080)",
    )
    parser.add_argument(
        "-H",
        "--header",
        action="append",
        dest="headers",
        metavar="HEADER",
        help="Custom HTTP header in 'Key: Value' format (can be specified multiple times)",
    )
    parser.add_argument(
        "-c",
        "--cookie",
        action="append",
        dest="cookies",
        metavar="COOKIE",
        help="Custom HTTP cookie in 'name=value' format (can be specified multiple times)",
    )
    parser.add_argument(
        "-k",
        "--insecure",
        action="store_false",
        dest="verify",
        default=True,
        help="Disable TLS certificate verification",
    )
    return parser


async def async_main(
    args: argparse.Namespace,
    *,
    client: AsyncClient | None = None,
) -> int:
    """Асинхронная точка входа CLI, выполняющая роутинг ``target`` и запуск пайплайна.

    Args:
        args: Распарсенные аргументы командной строки из :func:`build_parser`.
        client: Опциональный преднастроенный экземпляр ``httpx2.AsyncClient`` (для тестов).

    Returns:
        Код возврата процесса (``0`` при успехе, ``1`` при ошибке аргументов/роутинга).
    """
    try:
        headers = _parse_kv_pairs(args.headers, ":")
        cookies = _parse_kv_pairs(args.cookies, "=")
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    owns_client = client is None
    http_client = client or new_client(
        proxy=args.proxy,
        headers=headers,
        cookies=cookies,
        verify=args.verify,
    )

    try:
        target: str = args.target.strip()
        if _is_url(target):
            url = _normalize_target_url(target)
            extractor_cls = _resolve_extractor_by_url(url)
            if extractor_cls is not None:
                videos = await extractor_cls(http_client).extract(url)
                _print_videos_list(videos, mpv=args.mpv)
                return 0

            provider_cls = _resolve_provider_by_url(url)
            if provider_cls is not None:
                provider = provider_cls(client=http_client)
                anime = await provider.get_anime(url)
                await _anime_entry(provider, anime, mpv=args.mpv)
                return 0

            print(
                f"ERROR: No suitable provider or video extractor found for URL: {url}",
                file=sys.stderr,
            )
            return 1

        provider_cls = _resolve_provider_by_name(target)
        if provider_cls is None:
            print(
                f"ERROR: Unknown provider {target!r}. Available providers: {', '.join(_list_provider_names())}",
                file=sys.stderr,
            )
            return 1

        provider = provider_cls(client=http_client)
        await _repl_loop(provider, mpv=args.mpv)
        return 0
    finally:
        if owns_client:
            await http_client.aclose()


def main(argv: Sequence[str] | None = None) -> int:
    """Синхронная точка входа CLI для вызова из ``python -m anicli_api2``.

    Args:
        argv: Список аргументов командной строки (по умолчанию ``sys.argv[1:]``).

    Returns:
        Целочисленный код завершения.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    return asyncio.run(async_main(args))
