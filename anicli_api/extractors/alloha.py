"""Экстрактор видеопотоков из стороннего плеера Alloha (alloha.yani.tv, yani.allarknow.online)."""

from __future__ import annotations

import hashlib
import re
from typing import Any, ClassVar
from urllib.parse import urlsplit

import httpx2

from anicli_api.exceptions import APIExtractorError
from anicli_api.extractors._parsers import alloha as p
from anicli_api.extractors.base import VideoExtractor
from anicli_api.models import SourceTarget, Video

# ==============================================================================
# Как работает плеер Alloha и вывод на видеопоток (по результатам реверса app.*.js)
# ==============================================================================
#
# 1. Загрузка HTML-страницы iframe-плеера:
#    Плеер встраивается через URL вида:
#      https://alloha.yani.tv/?token_movie=<hash>&translation=<id>&season=<s>&episode=<e>&token=<partner_token>
#    При GET-запросе сервер проверяет заголовок `Referer` (должен соответствовать сайту-партнёру,
#    например `https://ru.yummy-ani.me/`). Внутри браузера скрипт проверяет `window != window.top`
#    (`isFramed`), но при прямом HTTP-запросе сервер сразу отдаёт полный HTML.
#
#    В HTML-документе содержатся три ключевых артефакта:
#      a) `<meta name="viewporti" content="...">` — одноразовая строка (~90 символов), в которой
#         перестановкой символов зашифрован Base64-токен сессии `Borth`. Сразу после чтения
#         скрипт плеера удаляет этот тег из DOM (`$("meta[name=viewporti]").remove()`).
#      b) `const userParam = { token: '...', ... }` — партнёрский токен (`token`), передаваемый
#         далее в теле POST-запроса.
#      c) `const fileList = JSON.parse('{...}')` — структура сезонов, серий и озвучек. Поле
#         `fileList.active` уже указывает на выбранные в URL `season`, `episode` и `translation`,
#         а `fileList.active.id` содержит внутренний числовой ID видеофайла (например, `1776471`).
#
# 2. Генерация заголовка авторизации `Borth`:
#    Для получения ссылок на поток плеер отправляет POST-запрос с заголовком:
#      `Borth: <fp_hash>|<borth_b64>`
#
#    - Первая часть (`<fp_hash>`) — 64-символьный SHA-256 hex-хеш отпечатка браузера (функции `HI()`/`Hs()`
#      в бандле собирают User-Agent без версий, таймзону, экран, параметры WebGL/Canvas и длину буфера
#      OfflineAudioContext, склеивают через `||` и хешируют SHA-256). Так как сервер не знает реальные
#      параметры клиента, подходит любой валидный 64-символьный SHA-256 hex-хеш.
#
#    - Вторая часть (`<borth_b64>`) — результат трёх последовательных детерминированных перестановок
#      символов строки `viewporti`: `iS(iQ(iM(viewporti, rotate), rotate), rotate)` (в актуальном
#      бандле флаг циклического сдвига `i2 = False`):
#        * `_im` (`iM`): группирует позиции индексов `0..N-1` по битовой длине индекса
#          (`0` для `x = 0`, `x.bit_length()` для `x > 0`), нарезает входную строку на корзины
#          в обратном порядке (`k .. 0`) и собирает результирующую строку по корзинам.
#        * `_iq` (`iQ`): группирует позиции индексов `0..N-1` по числу младших нулевых бит
#          (`k` для `x = 0`, `(x & -x).bit_length() - 1` для `x > 0`), нарезает строку на корзины
#          в прямом порядке (`0 .. k`) и собирает результирующую строку по корзинам.
#        * `_is` (`iS`): находит наименьшее простое число `P >= N + 1`, обходит индексы `< N` с шагом 2
#          по модулю `P` (`cur = (cur + 2) % P`) и переставляет символы `out[order[i]] = s[i]`.
#      На выходе получается Base64-строка, которая при декодировании всегда имеет структуру:
#        `<short_id>|<10-значный unix_timestamp>|<server_signature>`
#      (например: `aPD4BEoRA8Q|1792716866|jjraPnZPNoVI0xd6ro1lczq5VEfi4JGL1OdQxqRdlL0`).
#
# 3. Запрос к API `/bnsi/movies/<id>` (или `/bnsi/trailers/<id>`):
#    Плеер выполняет `POST https://<host>/bnsi/movies/<fileList.active.id>` с заголовком `Borth`
#    и form-data `token=<userParam.token>&av1=true&autoplay=0&audio=&subtitle=`.
#    В JSON-ответе приходит массив аудиодорожек `hlsSource`:
#      - Выбранная в URL озвучка помечена флагом `"default": true`.
#      - В словаре `quality` (`"360"`, `"480"`, `"720"`, `"1080"`, `"2160"`) для каждого разрешения
#        лежат два зеркала CDN (`*.vkvideo.cloud`), разделённые подстрокой `" or "`.
#      - В заголовках ответа также возвращается новый `Borth` (используется плеером для следующего
#        переключения серии без перезагрузки iframe).
#
# 4. Заголовки для воспроизведения HLS-потока (`master.m3u8`, `index-*.m3u8`, `seg-*.m4s`):
#    Плеер инициализирует `Hls.js` с хуками `xhrSetup` / `fetchSetup`, добавляющими:
#      - `Origin: https://<alloha_host>` (обязателен: без `Origin` CDN `*.vkvideo.cloud` отвечает 403)
#      - `Referer: https://<alloha_host>/`
#      - `Accepts-Controls: <fp_hash>`
#      - `Authorizations: Bearer <GUARD_TOKEN>` (статический токен из функции `U2` в `app.*.js`)
#    Подключение к WebSocket (`pnr` / `pnk`) для скачивания и воспроизведения HLS-потоков не требуется.


def _im(s: str) -> str:
    # Шаг 1 (`iM` в app.js): деобфускация корзинами по номеру старшего бита индекса (`bit_length`).
    n = len(s)
    if n <= 2:
        return s
    k = 0
    while (1 << k) < n:
        k += 1

    def bucket(x: int) -> int:
        return 0 if x == 0 else x.bit_length()

    counts = [0] * (k + 1)
    for x in range(n):
        counts[bucket(x)] += 1

    # В `iM` входная строка нарезается по корзинам в обратном порядке: от k до 0.
    chunks = [""] * (k + 1)
    pos = 0
    for b in range(k, -1, -1):
        cnt = counts[b]
        chunks[b] = s[pos : pos + cnt]
        pos += cnt

    offsets = [0] * (k + 1)
    out: list[str] = []
    for x in range(n):
        b = bucket(x)
        out.append(chunks[b][offsets[b]])
        offsets[b] += 1

    return "".join(out)


def _iq(s: str) -> str:
    # Шаг 2 (`iQ` в app.js): деобфускация корзинами по числу младших нулевых бит (trailing zeros).
    n = len(s)
    if n <= 2:
        return s
    k = 0
    while (1 << k) < n:
        k += 1

    def bucket(x: int) -> int:
        return k if x == 0 else (x & -x).bit_length() - 1

    counts = [0] * (k + 1)
    for x in range(n):
        counts[bucket(x)] += 1

    # В `iQ` входная строка нарезается по корзинам в прямом порядке: от 0 до k.
    chunks = [""] * (k + 1)
    pos = 0
    for b in range(k + 1):
        cnt = counts[b]
        chunks[b] = s[pos : pos + cnt]
        pos += cnt

    offsets = [0] * (k + 1)
    out: list[str] = []
    for x in range(n):
        b = bucket(x)
        out.append(chunks[b][offsets[b]])
        offsets[b] += 1

    return "".join(out)


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    d = 3
    while d * d <= n:
        if n % d == 0:
            return False
        d += 2
    return True


def _is(s: str) -> str:
    # Шаг 3 (`iS` в app.js): перестановка индексов с шагом 2 по модулю наименьшего простого P >= N + 1.
    n = len(s)
    if n <= 2:
        return s
    prime = max(2, n + 1)
    while not _is_prime(prime):
        prime += 1

    visited = [False] * n
    order: list[int] = []
    cur = 0
    while len(order) < n:
        cur = (cur + 2) % prime
        if cur < n and not visited[cur]:
            order.append(cur)
            visited[cur] = True

    out = [""] * n
    for idx, target_idx in enumerate(order):
        out[target_idx] = s[idx]

    return "".join(out)


class Alloha(VideoExtractor):
    """Экстрактор HLS-потоков (`.m3u8`) из видеоплеера Alloha (`alloha.yani.tv`, `yani.allarknow.online`)."""

    URL_PATTERN = re.compile(
        r"""
        https?://(?:www\.)?
        (?:[\w.-]*alloha[\w.-]*|yani\.allarknow\.online)/
        \?[^\s#]*token_movie=[a-zA-Z0-9]+
        """,
        re.X,
    )

    DEFAULT_REFERER: ClassVar[str] = "https://ru.yummy-ani.me/"
    """Заголовок `Referer` по умолчанию для загрузки HTML-страницы iframe плеера."""

    GUARD_TOKEN: ClassVar[str] = (
        "pXzvbyDGLYyB6VkwsWZDv3iMKZtsXNzpzRyxZUcsKHXxsSeaYakbo3hw9mBFRc5VQTpqAX6BW8aDEqyLaHYcXSQi"
        "V6KHYTVTK6MYRphNAy5sBjtrevqkDzKmLqNdfMZGEU9NELjmtKfZy3RNGzCd767sNh1mXEj4tCcvqndHtzmwAbZN"
        "khm4ghDEasodotMBewypNQ56uotJAQGX11csfeRfBAPk8DcUWWkkqzxca8vbnEw12vUFbBzT6hz8ZB3F3dzUhUXo"
        "L2cr1WM1bXQArRCS1MUNMz3X5WDMMQoZKxj2AMTRqp7QQX4dDB9B7VzEZTmyFULhm1AcHHMkoMvSVvKYoBoAKLyc"
        "YAgMHeD4ECJcGEAGpnkJhrV57zQ7"
    )
    """Статический Bearer-токен (`guard` из функции `U2` в `app.*.js`) для заголовка `Authorizations`."""

    @staticmethod
    def decode_viewporti(viewporti: str) -> str:
        """Декодирует значение `<meta name="viewporti">` во вторую (Base64) часть заголовка `Borth`.

        Args:
            viewporti (str): Сырое содержимое атрибута `content` мета-тега `viewporti`.

        Returns:
            str: Base64-кодированная строка `<id>|<timestamp>|<signature>` для заголовка `Borth`.
        """
        return _is(_iq(_im(viewporti)))

    @classmethod
    def build_borth(cls, viewporti: str, seed: str = "alloha-player") -> tuple[str, str]:
        """Формирует пару `(fp_hash, borth_header)` из значения мета-тега `viewporti`.

        Args:
            viewporti (str): Сырое значение атрибута `content` из `<meta name="viewporti">`.
            seed (str): Входная строка для генерации SHA-256 хеша клиентского отпечатка.

        Returns:
            tuple[str, str]: Кортеж `(fp_hash, borth_header)`, где `borth_header` равен `"{fp_hash}|{b64}"`.
        """
        fp_hash = hashlib.sha256(seed.encode("utf-8")).hexdigest()
        borth_b64 = cls.decode_viewporti(viewporti)
        return fp_hash, f"{fp_hash}|{borth_b64}"

    async def extract(self, source: SourceTarget[Any]) -> list[Video[dict[str, Any]]]:
        """Извлекает список прямых HLS-видеопотоков из URL страницы плеера Alloha.

        Args:
            source (SourceTarget[Any]): Объект `Source` или прямая ссылка на iframe плеера Alloha.

        Returns:
            list[Video[dict[str, Any]]]: Отсортированный по возрастанию качества список HLS-потоков.

        Raises:
            APIExtractorError: При ошибке загрузки страницы плеера, разбора `viewporti`/`fileList`
                или получения потоков из `/bnsi/`.
        """
        item = self._normalize_source(source)
        assert item.url is not None
        source_url = item.url

        # 1. Запрашиваем HTML iframe-плеера (с обязательным Referer партнёрского сайта).
        req_headers = {"Referer": self.DEFAULT_REFERER}
        if item.headers:
            req_headers.update(item.headers)
        req_cookies = dict(item.cookies) if item.cookies else None

        try:
            response = await self.client.get(source_url, headers=req_headers, cookies=req_cookies)
        except httpx2.HTTPError as exc:
            raise APIExtractorError(f"[Alloha] Transport error while fetching {source_url}: {exc}") from exc

        if not response.is_success:
            raise APIExtractorError(f"[Alloha] HTTP {response.status_code} while fetching player page {source_url}")

        # 2. Извлекаем `viewporti`, `userParam.token` и `fileList` через сгенерированный парсер.
        try:
            page = p.PageAlloha(response.text).parse()
        except Exception as exc:
            raise APIExtractorError(f"[Alloha] Failed to parse player page {source_url}: {exc}") from exc

        viewporti = page["viewporti"]
        token = page["token"]
        file_list = page["file_list"]
        movie_id = file_list["active"]["id"]
        media_type = file_list["type"]

        if not viewporti:
            raise APIExtractorError(f"[Alloha] Empty viewporti token on page {source_url}")

        # 3. Вычисляем заголовок авторизации `Borth: <fp_hash>|<borth_b64>` и отправляем POST в `/bnsi/`.
        fp_hash, borth_header = self.build_borth(viewporti, seed=source_url)
        parsed_url = urlsplit(source_url)
        scheme = parsed_url.scheme or "https"
        netloc = parsed_url.netloc
        origin = f"{scheme}://{netloc}"

        endpoint_segment = "trailers" if media_type == "trailer" else "movies"
        api_url = f"{origin}/bnsi/{endpoint_segment}/{movie_id}"

        api_headers = {
            "Origin": origin,
            "Referer": source_url,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Borth": borth_header,
        }
        api_payload = {
            "token": token,
            "av1": "true",
            "autoplay": "0",
            "audio": "",
            "subtitle": "",
        }

        try:
            api_resp = await self.client.post(
                api_url,
                data=api_payload,
                headers=api_headers,
                cookies=req_cookies,
            )
        except httpx2.HTTPError as exc:
            raise APIExtractorError(f"[Alloha] Transport error while posting to {api_url}: {exc}") from exc

        if not api_resp.is_success:
            raise APIExtractorError(f"[Alloha] API request to {api_url} failed with HTTP {api_resp.status_code}")

        try:
            body = api_resp.json()
            hls_sources = body["hlsSource"]
        except Exception as exc:
            raise APIExtractorError(f"[Alloha] Invalid JSON response from {api_url}: {exc}") from exc

        if not isinstance(hls_sources, list) or not hls_sources:
            raise APIExtractorError(f"[Alloha] Empty or invalid 'hlsSource' payload from {api_url}: {hls_sources!r}")

        # 4. Выбираем активную аудиодорожку (помечена `"default": True`, иначе первая в списке).
        selected_source: dict[str, Any] | None = None
        for entry in hls_sources:
            if isinstance(entry, dict) and entry.get("default"):
                selected_source = entry
                break
        if selected_source is None:
            first_entry = hls_sources[0]
            if isinstance(first_entry, dict):
                selected_source = first_entry

        if selected_source is None or not isinstance(selected_source.get("quality"), dict):
            raise APIExtractorError(f"[Alloha] Missing quality map in hlsSource from {api_url}")

        # Заголовки для воспроизведения потока на CDN (`*.vkvideo.cloud`):
        # CDN проверяет `Origin`, а `Accepts-Controls` и `Authorizations` повторяют xhrSetup Hls.js.
        stream_headers = {
            "Origin": origin,
            "Referer": f"{origin}/",
            "Accepts-Controls": fp_hash,
            "Authorizations": f"Bearer {self.GUARD_TOKEN}",
        }

        videos: list[Video[dict[str, Any]]] = []
        quality_map: dict[str, Any] = selected_source["quality"]
        for q_str, raw_urls in quality_map.items():
            if not isinstance(raw_urls, str) or not raw_urls.strip():
                continue
            try:
                quality_val = int(q_str)
            except ValueError:
                continue

            # Каждое разрешение содержит основную и резервную ссылку, разделённые `" or "`.
            primary_url = raw_urls.split(" or ", 1)[0].replace(r"\/", "/").strip()
            if not primary_url:
                continue

            videos.append(
                Video(
                    format="m3u8",
                    quality=quality_val,
                    url=primary_url,
                    headers=dict(stream_headers),
                )
            )

        if not videos:
            raise APIExtractorError(f"[Alloha] No playable video streams found for {source_url}")

        videos.sort(key=lambda v: v.quality)
        return videos
