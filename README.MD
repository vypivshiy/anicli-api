# anicli-api

>[!note]
> Переход с версии `0.x` на `1.x` описан в [MIGRATION.md](MIGRATION.md). ~~Сожалею что вы страдали от того интерфейса~~

Программный интерфейс набора парсеров аниме из русскоязычных источников и сторонних видеоплееров.

Работает асинхронно на базе `httpx2`. Парсеры обращаются к REST API источников либо извлекают данные из HTML-страниц с помощью `lxml`, `cssselect` и сгенерированных `sscgen`-парсеров.

## Install

`pip install anicli-api`

## Overview

Структура проекта:

- `providers` — модули для поиска, получения онгоингов, метаданных аниме, эпизодов и источников из аниме-каталогов.
- `extractors` — модули для извлечения прямых ссылок на видеопотоки из сторонних плееров.

```
anicli_api
├── models.py - модели данных (SearchItem, OngoingItem, Anime, Episode, Source, Video)
├── exceptions.py - классы исключений
├── cli.py - интерактивный CLI для ручного тестирования
├── http/ - преднастроенный httpx2.AsyncClient, ретраи и обход антибот-защит
├── providers/ - модули аниме-каталогов (BaseProvider)
│     ├── _parsers/... автоматически сгенерированные парсеры (sscgen)
│     └── ... реализации провайдеров
├── extractors/ - модули извлечения ссылок на видео (VideoExtractor)
│     ├── _parsers/... автоматически сгенерированные парсеры (sscgen)
│     └── ... реализации видео-экстракторов
└── tools/ - утилиты (плейлисты, m3u, парсинг манифестов, reverse proxy)
dev/ - KDL-схемы парсеров (sscgen), Swagger-спецификации и вспомогательные скрипты
```

Схематичный принцип работы провайдера из `anicli_api.providers`:

```mermaid
flowchart TD
    P[Provider] -->|"ongoing()"| O["list[OngoingItem]"]
    P -->|"search('QUERY')"| S["list[SearchItem]"]
    P -->|"get_anime(url)"| A[Anime]

    O -->|"get_anime(item)"| A
    S -->|"get_anime(item)"| A

    A -->|"get_episodes(anime)"| Ep["list[Episode]"]
    Ep -->|"get_sources(episode)"| So["list[Source]"]
    So -->|"get_videos(source)"| V["list[Video]"]
```

>[!note] 
> `ongoing()`: у большинства провайдеров метод парсит ленту недавних обновлений с главной страницы источника, поэтому в выдачу могут попадать не только текущие онгоинги, но и перезаливы или новые озвучки старых тайтлов.

## Quickstart

### Интерактивный CLI

Для быстрой проверки провайдеров и видео-экстракторов встроен CLI-инструмент ([PEP-0338](https://peps.python.org/pep-0338/)):

```bash
# запуск интерактивного режима по имени провайдера
python -m anicli_api animego

# с выводом готовой команды для запуска mpv и через прокси
python -m anicli_api animego --mpv --proxy socks5://127.0.0.1:1080

# открытие страницы тайтла по прямой ссылке (для поддерживаемых провайдеров)
python -m anicli_api "https://animego.me/anime/eksperimenty-leyn-1114" --mpv

# прямое извлечение видео из ссылки на сторонний плеер
python -m anicli_api "https://video.sibnet.ru/shell.php?videoid=432356" --mpv
```

Справка по всем аргументам (`--header`, `--cookie`, `--insecure`) и списку доступных модулей:

```bash
python -m anicli_api --help
```

### Пример использования API

```python
import asyncio
from anicli_api.providers import AnimeGo  # или любой другой провайдер


def _print_rows(items):
    print(*[f"{i}) {r}" for i, r in enumerate(items)], sep="\n")


async def main():
    async with AnimeGo() as provider:
        while True:
            results = await provider.search(input("search query > "))
            if not results:
                print("Not found, try again")
                continue
            _print_rows(results)

            anime = await provider.get_anime(results[int(input("anime > "))])
            print(anime)

            episodes = await provider.get_episodes(anime)
            _print_rows(episodes)
            episode = episodes[int(input("episode > "))]

            sources = await provider.get_sources(episode)
            _print_rows(sources)
            source = sources[int(input("source > "))]

            videos = await provider.get_videos(source)
            _print_rows(videos)
            video = videos[int(input("video > "))]
            print(video.format, video.quality, video.url, video.headers)


if __name__ == "__main__":
    asyncio.run(main())
```

## Video Extractors

Модули из `anicli_api.extractors` можно использовать отдельно от провайдеров для извлечения прямых ссылок на видеопотоки из встраиваемых плееров:

>[!tip] 
> Эти модули минимально реализуют получение ссылок на видео с необходимыми метаданными и заголовками для воспроизведения/скачивания и не стремятся стать заменой `yt-dlp`.

```python
import asyncio
import httpx2

from anicli_api.extractors import Sibnet

URL = "https://video.sibnet.ru/shell.php?videoid=432356"


async def main():
    # Можно передать стандартный httpx2.AsyncClient или преднастроенный anicli_api.http.new_client()
    async with httpx2.AsyncClient() as client:
        videos = await Sibnet(client).extract(URL)
        print(*videos, sep="\n")


if __name__ == "__main__":
    asyncio.run(main())
```

## Providers

Классы провайдеров находятся в модуле `anicli_api.providers`.

>[!warning]
> Часть источников и CDN видеоплееров может быть недоступна в РФ из-за блокировок РКН / фильтрации ТСПУ, тогда как другие (например, `AnimeGo`, `Kodik`, `Aniboom`), напротив, блокируют запросы с зарубежных VPN / прокси вне СНГ и стран Балтии. При проблемах с доступом подбирайте подходящую геолокацию.

- **Class** — имя класса в `anicli_api.providers`
- **Type** — способ получения данных:
  - **API** — REST API запросы
  - **SSR** — парсинг HTML-страниц (Server-Side Rendering)
- **Dubbers** — тип озвучек:
  - **many** — множество студий озвучки и субтитров
  - **author** — собственная (авторская) озвучка проекта

| Class | URL | Type | Dubbers | Note |
| :--- | :--- | :--- | :--- | :--- |
| `AnimeGo` | https://animego.me | SSR | many | плееры `Kodik`, `Aniboom`, `Sibnet`; не работает с IP вне СНГ и стран Балтии |
| `Aniliberty` | https://aniliberty.top | API | author | бывший Anilibria; собственный плеер (HLS до 1080p) |
| `AnimeLib` | https://v4.animelib.org | API | many | плеер `Kodik` и собственный CDN (до 4K, требует заголовок `Authorization: Bearer ...`); при частых запросах возможен бан по IP (HTTP 403) |
| `AnimeOn` | https://animeon.cc | API | many | сторонние плееры (`Kodik`, `Alloha` и др.) |
| `AnimeVost` | https://animevost.org | API | author | собственный плеер (MP4 до 720p) |
| `DreamersCast` | https://dreamerscast.com | API + SSR | author | собственный плеер (HLS/DASH до 1080p) |
| `HdRezka` | https://hdrezka-home.tv | SSR | many | собственный плеер (до 1080p) |
| `SameBand` | https://sameband.studio | SSR | author | собственный плеер (HLS до 1080p) |
| `YummyAnime` | https://site.yummyani.me | API | many | сторонние плееры (`Kodik`, `Aniboom`, `Sibnet`, `Alloha`, `Aksor`, `CdnVideoHub`) |

## Video Extractors Description

Классы экстракторов сторонних видеоплееров находятся в `anicli_api.extractors` (собственные плееры провайдеров `Aniliberty`, `AnimeVost`, `DreamersCast`, `HdRezka`, `SameBand`, `AnimeLib` обрабатываются напрямую внутри `provider.get_videos(source)`).

- **Class** — имя класса в `anicli_api.extractors`
- **Max quality** — максимальное вертикальное разрешение (`quality`), например `360`, `480`, `720`, `1080`, `2048` (2K), `4096` (4K)

| Class | Max quality | Note |
| :--- | :--- | :--- |
| `Kodik` | 720 (на старых тайтлах — 480) | **работает только с IP СНГ и стран Балтии** |
| `Aniboom` | 1080 | **работает только с IP СНГ и стран Балтии**. Иногда не возвращает MPD-ссылку на видео |
| `Sibnet` | 480 | для воспроизведения требуется заголовок `Referer` из `Video.headers` |
| `Aksor` | 1080, 2048 (2K), 4096 (4K) | плеер `player.aksor.tv` |
| `Alloha` | 1080 | требует передачи заголовков из `Video.headers` (`Origin`, `Referer`, `User-Agent`) |
| `CdnVideoHub` | 1080, 2160 (4K) | (okcdn) [streamlink/streamlink#6369](https://github.com/streamlink/streamlink/issues/6369#issuecomment-2565443159): IP-адрес и `User-Agent` плеера должны совпадать с теми, с которых выполнялся запрос экстрактора |

## HTTP Client

Провайдеры принимают настройки сети напрямую (`proxy`, `headers`, `cookies`, `verify`) либо готовый экземпляр `httpx2.AsyncClient` (созданный через фабрику `anicli_api.http.new_client` или напрямую из `httpx2`).

- При использовании `async with Provider(...) as provider:` внутренний HTTP-клиент закрывается автоматически при выходе из контекста.
- Если в провайдер передан внешний `client=...`, жизненный цикл сессии остаётся за вызывающим кодом (это позволяет переиспользовать один клиент между несколькими провайдерами и видео-экстракторами).

```python
import httpx2
from anicli_api.extractors import Kodik
from anicli_api.http import HEADERS, RetryPolicy, RetryTransport, new_client
from anicli_api.providers import AnimeGo, YummyAnime

# 1. Настройка прокси и заголовков напрямую в провайдере (клиент закроется сам)
async with AnimeGo(
    proxy="socks5://127.0.0.1:1080",
    headers={"User-Agent": "CustomAgent/1.0"},
) as provider:
    results = await provider.search("lain")

# 2. Преднастроенный клиент через фабрику new_client (HTTP/2, браузерные HEADERS, RetryTransport)
async with new_client(proxy="socks5://127.0.0.1:1080") as client:
    animego = AnimeGo(client=client)
    yummy = YummyAnime(client=client)
    kodik = Kodik(client)

# 3. Полностью кастомный httpx2.AsyncClient (при необходимости можно подключить RetryTransport)
base_transport = httpx2.AsyncHTTPTransport(http2=True, proxy="http://127.0.0.1:8080")
async with httpx2.AsyncClient(
    transport=RetryTransport(base_transport, RetryPolicy(max_attempts=5)),
    headers=HEADERS,
    timeout=httpx2.Timeout(30.0),
    follow_redirects=True,
) as custom_client:
    provider = AnimeGo(client=custom_client)
    results = await provider.search("lain")
```

## See also

- [MIGRATION.md](MIGRATION.md) — руководство по миграции с версии `0.x` на `1.x`
- [docs.md](docs.md) — подробная документация по моделям и утилитам (`tools`)
- [dev](dev) — KDL-схемы парсеров (`sscgen`), Swagger-спецификации и скрипты для разработки

## Примечания

- **Этот проект не включает инструменты кеширования и сохранения всех полученных данных, только готовые реализации парсеров и программные интерфейсы.**
- Проект разработан преимущественно на личное, некоммерческое использование с client-side стороны. Проект не несет ответственности за поломки, убытки, и решение предоставляется «Как есть» в соответствии с [MIT](LICENSE) лицензией.
- Основная цель этого проекта — связать автоматизацию и эффективность извлечения того, что предоставляется пользователю в Интернете. Весь контент, доступный в рамках проекта, размещается на внешних неаффилированных источниках.
