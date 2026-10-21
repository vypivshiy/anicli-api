"""Провайдер аниме-каталога DreamersCast (dreamerscast.com).

Включает встроенный распаковщик и дешифратор плейлистов PlayerJS
(автор исследования алгоритма обфускации — https://github.com/barsikus007).
"""

from __future__ import annotations

import base64
import json
import re
from typing import Any, TypedDict, cast
import urllib.parse
from urllib.parse import urlsplit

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
from anicli_api2.providers._parsers import dreamerscast_parser as p
from anicli_api2.providers.base import BaseProvider
from anicli_api2.tools.manifest import expand_videos


class T_Vars(TypedDict, total=False):
    """Дополнительные переменные конфигурации плеера PlayerJS."""

    vlc: str  # '0','1',...


class T_FileItem(TypedDict):
    """Элемент расшифрованного плейлиста PlayerJS для одной серии."""

    label: str
    title: str
    file: str
    thumbnails: str
    embed: str
    id: str
    vars: T_Vars


class T_Buffer(TypedDict):
    """Настройки буферизации DASH-потока PlayerJS."""

    fastSwitchEnabled: str
    flushBufferAtTrackSwitch: str


class T_Streaming(TypedDict):
    """Конфигурация потокового воспроизведения PlayerJS."""

    buffer: T_Buffer


class T_DashSettings(TypedDict):
    """Настройки DASH в плейлисте PlayerJS."""

    streaming: T_Streaming


class T_PlayerPlaylist(TypedDict):
    """Расшифрованный JSON-плейлист плеера DreamersCast (PlayerJS)."""

    id: str
    file: list[T_FileItem]
    poster: str
    url: str
    cuid: str
    dashsettings: T_DashSettings


class T_Extra(TypedDict):
    """Дополнительные данные карточки каталога DreamersCast."""

    json: p.ReleaseJson


class T_AnimeExtra(TypedDict):
    """Дополнительные данные тайтла DreamersCast для расшифровки плейлиста."""

    player_js_encoded: str
    player_js_url: str


class T_EpisodeExtra(TypedDict):
    """Дополнительные данные серии DreamersCast."""

    item: T_FileItem
    file: str


class T_SourceExtra(TypedDict):
    """Дополнительные данные источника видео DreamersCast."""

    file: str


NoneType = type(None)  # py3.8 backport type
T_PACKED = tuple[str, int, int, list[str], NoneType, dict[str, str]]

# Константы из PlayerJS
_O_Y = "xx???x=xx?x??="  # maybe dynamic
_ABC = "ABCDEFGHIJKLMabcdefghijklmNOPQRSTUVWXYZnopqrstuvwxyz"
_SALT_ABC_STRING = f"{_ABC}0123456789+/="

_RE_O_U1 = re.compile(r"u:\s*\\\s*['\"]([^=]+=[\\]+)\s*['\"]")
"""Регулярное выражение для извлечения зашифрованного словаря ключей из PlayerJS."""

_BASE36_STRING = "0123456789abcdefghijklmnopqrstuvwxyz"

# Якоря поиска обфусцированного блока (p,a,c,k,e,d)
_PARAMS_START = "return p}('"
_PARAMS_PACKED_OFFSET = len(_PARAMS_START) - 1

__all__ = [
    "DreamersCast",
    "Salt",
    "extract_playlist",
    "pepper",
    "sugar",
]


def parse_params_to_unpack(packed: str) -> T_PACKED:
    """Извлекает аргументы `(p, a, c, k, e, d)` из упакованного JS-скрипта PlayerJS.

    Args:
        packed: Исходный обфусцированный код файла `playerjs.js`.

    Returns:
        Кортеж аргументов для функции :func:`unpack_playerjs`.

    Raises:
        ValueError: Если не удалось найти или распарсить блок параметров.
    """
    index = packed.find(_PARAMS_START)  # start js code paks

    packed = packed[index + _PARAMS_PACKED_OFFSET : -1]
    p_re = re.search(r"'(.*[^\\])',", packed)
    try:
        p = p_re[1]  # type: ignore
        packed = packed[p_re.span(1)[1] + 2 :]  # type: ignore
        a_re = re.search(r"(\d+),", packed)
        a = int(a_re[1])  # type: ignore
        packed = packed[a_re.span(1)[1] + 1 :]  # type: ignore
        c_re = re.search(r"(\d+),", packed)
        c = int(c_re[1])  # type: ignore
        packed = packed[c_re.span(1)[1] + 1 :]  # type: ignore
        k_re = re.search(r"'(.*)[^\\]'\.split", packed)
        k = k_re[1].split("|")  # type: ignore
    except AttributeError as e:
        raise ValueError("Could not extract params from packed playerjs") from e
    _, d = None, {}  # type: ignore
    return p, a, c, k, _, d


def unpack_playerjs(p: str, a: int, c: int, k: list[str], _: Any, d: dict[str, str]) -> str:
    """Распаковывает код PlayerJS, сжатый упаковщиком Dean Edwards.

    Args:
        p: Шаблон сжатого кода.
        a: Основание системы счисления.
        c: Количество заменяемых токенов.
        k: Таблица словарных замен.
        _: Зарезервированный аргумент (не используется).
        d: Словарь отображения токенов.

    Returns:
        Распакованный JavaScript-код.
    """

    def e(c: int) -> str:
        return ("" if c < a else e(c // a)) + (chr(c + 29) if (c := c % a) > 35 else _BASE36_STRING[c])

    while c:
        c -= 1
        d[e(c)] = k[c] or e(c)
    p = re.sub(r"\b\w+\b", lambda e: d.get(e.group(), e.group()), p)

    return p


def get_crypt_codes(playerjs_packed_script: str) -> str:
    """Извлекает зашифрованную строку ключей из упакованного скрипта PlayerJS.

    Args:
        playerjs_packed_script: Сырой текст скрипта `playerjs`.

    Returns:
        Зашифрованная строка параметров `u`.
    """
    packed_params = parse_params_to_unpack(playerjs_packed_script)
    playerjs_script = unpack_playerjs(*packed_params)

    return _RE_O_U1.search(playerjs_script)[1]  # type: ignore


# region playerjs crypto
def decode(x: str) -> str:
    """Декодирует строку с префиксом `#1` или `#0` по алгоритму PlayerJS.

    Args:
        x: Зашифрованная строка.

    Returns:
        Декодированная строка.
    """
    if x[:2] == "#1":
        return Salt().d(pepper(x[2:], -1))
    elif x[:2] == "#0":
        return Salt().d(x[2:])
    else:
        return x


class Salt:
    """Кастомный Base64/UTF-8 декодер из обфусцированного кода PlayerJS."""

    def __init__(self, key_str: str = _SALT_ABC_STRING) -> None:
        self._keyStr = key_str

    def d(self, e: str) -> str:
        """Декодирует строку с использованием алфавита `_keyStr`."""
        t = ""
        f = 0
        e = "".join([c for c in e if c in self._keyStr])
        while f < len(e):
            s = self._keyStr.index(e[f])
            f += 1
            o = self._keyStr.index(e[f])
            f += 1
            u = self._keyStr.index(e[f])
            f += 1
            a = self._keyStr.index(e[f])
            f += 1
            n = (s << 2) | (o >> 4)
            r = ((o & 15) << 4) | (u >> 2)
            i = ((u & 3) << 6) | a
            t += chr(n)
            if u != 64:
                t += chr(r)
            if a != 64:
                t += chr(i)
        return self._ud(t)

    @staticmethod
    def _ud(e: str) -> str:
        """Декодирует мультибайтовые последовательности UTF-8."""
        t = ""
        n = 0
        while n < len(e):
            r = ord(e[n])
            if r < 128:
                t += chr(r)
                n += 1
            elif 191 < r < 224:
                c2 = ord(e[n + 1])
                t += chr(((r & 31) << 6) | (c2 & 63))
                n += 2
            else:
                c2 = ord(e[n + 1])
                c3 = ord(e[n + 2])
                t += chr(((r & 15) << 12) | ((c2 & 63) << 6) | (c3 & 63))
                n += 3
        return t


def pepper(s: str, n: int) -> str:
    """Выполняет сдвиг латинских символов в строке по ключу :func:`sugar`.

    Args:
        s: Входная зашифрованная строка.
        n: Направление и множитель сдвига.

    Returns:
        Строка после подстановки символов.
    """
    s = s.replace("+", "#")
    s = s.replace("#", "+")
    a: float = sugar(_O_Y) * n
    if n < 0:
        a += len(_ABC) / 2
    r = _ABC[int(a * 2) :] + _ABC[: int(a * 2)]
    return re.sub(r"[A-Za-z]", lambda c: r[_ABC.index(c.group())], s)


def sugar(x: str) -> int:
    """Вычисляет числовой сдвиг из битовой маски вида `xx???x=xx?x??=`.

    Args:
        x: Маска символов `x` и `?`, разделённая `=`.

    Returns:
        Целочисленное значение сдвига.
    """
    parts = x.split(chr(61))
    result = ""
    c1 = chr(120)
    for item in parts:
        encoded = "".join(chr(49) if char == c1 else chr(48) for char in item)
        chr_val = int(encoded, 2) if encoded else 0
        result += chr(chr_val)
    return int(result[:-1])


# endregion playerjs crypto


def b64e_url_params(s: str) -> str:
    """Кодирует URL-экранированную строку в Base64."""
    return base64.b64encode(urllib.parse.quote(s).encode()).decode()


def b64d_url_params(s: str) -> str:
    """Декодирует строку из Base64 и снимает URL-экранирование."""
    return urllib.parse.unquote(base64.b64decode(s).decode())


def extract_playlist(player_js_packed_response: str, player_encoded: str) -> T_PlayerPlaylist:
    """Распаковывает и расшифровывает плейлист из плеера DreamersCast (PlayerJS).

    Args:
        player_js_packed_response: Сырой текст обфусцированного скрипта `playerjs.js`.
        player_encoded: Зашифрованная строка конфигурации из `new Playerjs("...")` на странице аниме.

    Returns:
        Расшифрованный словарь плейлиста :class:`T_PlayerPlaylist`.
    """
    o_u = get_crypt_codes(player_js_packed_response)
    v = json.loads(decode(o_u))
    v["file3_separator"] = "//"
    a = player_encoded[2:]
    # bk0 ... bk4 keys
    for key in (f"bk{i}" for i in range(4, -1, -1)):
        if (result := v.get(key)) and result not in ("undefined", "", None):
            a = a.replace(v["file3_separator"] + b64e_url_params(result), "")
    # unsafe, maybe throw error
    playlist: T_PlayerPlaylist = json.loads(b64d_url_params(a))

    if not isinstance(playlist["file"], str):
        return playlist
    # single episode available - it returns 'str' type instead list[T_FileItem]
    # result['file']='https://play.dreamerscast.com/dash/.../manifest.mpd or https://play.dreamerscast.com/hls/.../master.m3u8'
    file = playlist["file"]
    file = cast(str, file)
    playlist["file"] = [  # type: ignore
        {"file": file, "label": "", "title": "", "thumbnails": "", "embed": "", "id": "", "vars": {"vlc": 0}}
    ]

    return playlist


class DreamersCast(BaseProvider):
    """Провайдер каталога и собственных потоков студии DreamersCast (`dreamerscast.com`)."""

    BASE_URL = "https://dreamerscast.com"
    URL_PATTERN = re.compile(r"https?://(?:www\.)?dreamerscast\.com/home/release/[\w-]+")

    def _normalize_url(self, url: str) -> str:
        """Приводит относительный путь или `//`-ссылку к полному HTTPS URL.

        Args:
            url: Исходный путь или URL.

        Returns:
            Нормализованный полный URL.
        """
        if url.startswith("//"):
            return f"https:{url}"
        if url.startswith("/"):
            return f"{self.BASE_URL}{url}"
        if not url.startswith("http"):
            return f"{self.BASE_URL}/{url.lstrip('/')}"
        return url

    async def search(self, query: str) -> list[SearchItem[T_Extra]]:
        """Выполняет поиск релизов на сайте DreamersCast.

        Args:
            query: Поисковый запрос.

        Returns:
            Список найденных карточек :class:`SearchItem`.

        Raises:
            APIProviderError: При сетевой ошибке или некорректном ответе API.
        """
        releases = self._unwrap(await p.DreamcastAPI.async_search(self.client, query=query))
        return [
            SearchItem(
                id=str(i["id"]),
                title=i.get("russian") or i["original"],
                thumbnail=self._normalize_url(i["image"]),
                url=self._normalize_url(i["url"]),
                extra={"json": i},
            )
            for i in releases["releases"]
        ]

    async def ongoing(self) -> list[OngoingItem[T_Extra]]:
        """Возвращает список текущих онгоингов и последних релизов DreamersCast.

        Returns:
            Список карточек :class:`OngoingItem`.

        Raises:
            APIProviderError: При сетевой ошибке или некорректном ответе API.
        """
        releases = self._unwrap(await p.DreamcastAPI.async_ongoing(self.client))
        return [
            OngoingItem(
                id=str(i["id"]),
                title=i.get("russian") or i["original"],
                thumbnail=self._normalize_url(i["image"]),
                url=self._normalize_url(i["url"]),
                extra={"json": i},
            )
            for i in releases["releases"]
        ]

    async def get_anime(self, target: AnimeTarget[Any]) -> Anime[T_AnimeExtra]:
        """Загружает страницу релиза DreamersCast и извлекает метаданные и параметры PlayerJS.

        Args:
            target: Карточка :class:`SearchItem`, :class:`OngoingItem` или прямая ссылка
                на страницу релиза (`https://dreamerscast.com/home/release/...`).

        Returns:
            Объект :class:`Anime` с сохранёнными `player_js_encoded` и `player_js_url` в `extra`.

        Raises:
            APIProviderError: Если URL не поддерживается, страница недоступна или не удалось
                извлечь данные плеера.
        """
        item = self._normalize_target(target)
        if item.url:
            url = self._normalize_url(item.url)
        elif item.id.startswith(("/home/release/", "http")):
            url = self._normalize_url(item.id)
        else:
            url = f"{self.BASE_URL}/home/release/{item.id.lstrip('/')}"

        url_path = urlsplit(url).path
        try:
            page = (await p.PageAnime.async_fetch(self.client, url_path=url_path)).parse()
        except Exception as exc:
            raise APIProviderError(f"[DreamersCast] Failed to fetch anime from {url!r}: {exc}") from exc

        return Anime(
            id=item.id,
            title=page["title"],
            url=url,
            thumbnail=page["thumbnail"],
            description=page["description"],
            extra={
                "player_js_encoded": page["player_js_encoded"],
                "player_js_url": page["player_js_url"],
            },
        )

    async def get_episodes(self, anime: Anime[T_AnimeExtra]) -> list[Episode[T_EpisodeExtra]]:
        """Скачивает скрипт PlayerJS, расшифровывает плейлист и возвращает список серий.

        Args:
            anime: Объект :class:`Anime`, полученный из :meth:`get_anime`.

        Returns:
            Список объектов :class:`Episode` с порядковыми номерами `1..N`.

        Raises:
            APIProviderError: При ошибке загрузки скрипта PlayerJS или сбое расшифровки плейлиста.
        """
        player_js_url = anime.extra.get("player_js_url")
        player_js_encoded = anime.extra.get("player_js_encoded")
        if not player_js_url or not player_js_encoded:
            raise APIProviderError("[DreamersCast] Missing player_js metadata in Anime.extra")

        try:
            resp = await self.client.get(player_js_url)
            resp.raise_for_status()
            playlist = extract_playlist(resp.text, player_js_encoded)
        except Exception as exc:
            raise APIProviderError(
                f"[DreamersCast] Failed to extract playlist from {player_js_url!r}: {exc}"
            ) from exc

        if not playlist.get("file"):
            return []

        return [
            Episode(
                ordinal=i,
                title=item.get("title") or f"Episode {i}",
                id=str(item.get("id") or i),
                extra={"item": item, "file": item["file"]},
            )
            for i, item in enumerate(playlist["file"], 1)
        ]

    async def get_sources(self, episode: Episode[T_EpisodeExtra]) -> list[Source[T_SourceExtra]]:
        """Возвращает внутренний источник `DreamersCast` для выбранной серии.

        Args:
            episode: Объект :class:`Episode`, полученный из :meth:`get_episodes`.

        Returns:
            Список из одного объекта :class:`Source` (`title="DreamersCast"`, `url=None`).
        """
        return [
            Source(
                title="DreamersCast",
                url=None,
                id=episode.id,
                extra={"file": episode.extra["file"]},
            )
        ]

    async def get_videos(self, source: SourceTarget[T_SourceExtra]) -> list[Video[Any]]:
        """Извлекает видеопотоки (`m3u8` и `mpd`) из расшифрованной строки `file`.

        Потоки упорядочиваются так, чтобы HLS (`m3u8`) шёл первым, а DASH (`mpd`) — вторым,
        после чего мастер-манифесты автоматически раскрываются через
        :func:`~anicli_api2.tools.manifest.expand_videos` (с сохранением исходных `1080p`
        записей при недоступности манифестов).

        Args:
            source: Объект :class:`Source`, полученный из :meth:`get_sources`.

        Returns:
            Список объектов :class:`Video`.

        Raises:
            APIExtractorError: Если передан не :class:`Source` или не найдено ни одного видеопотока.
        """
        if not isinstance(source, Source):
            raise APIExtractorError("[DreamersCast] DreamersCast requires a Source object")

        file_str = source.extra.get("file", "")
        parts = file_str.split()
        videos: list[Video[Any]] = []
        for part in parts:
            if not part.startswith("http"):
                continue
            ext = part.rsplit(".", 1)[-1]
            videos.append(Video(format=ext, quality=1080, url=part))

        videos.reverse()  # m3u8 first, mpd second
        if not videos:
            raise APIExtractorError("[DreamersCast] No video streams found")
        return await expand_videos(videos, self.client)
