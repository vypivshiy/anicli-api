# Миграция с `0.x` на `1.x`

## Главные изменения

- **Python `>=3.10`** и **`httpx2>=2.13.1`** (вместо `httpx`).
- **Только async**: синхронные методы удалены, префикс `a_` убран (`a_search` → `search`, `a_parse` → `extract`).
- **Stateless-провайдеры + чистые DTO**: модели (`SearchItem`, `OngoingItem`, `Anime`, `Episode`, `Source`, `Video`) больше не содержат HTTP-клиент и сетевые методы — все запросы выполняются через провайдер.

## Было / Стало

```python
# --- 0.x ---
from anicli_api.source.animego import Extractor
from anicli_api.player.sibnet import SibNet

ex = Extractor()
results = await ex.a_search("lain")
anime = await results[0].a_get_anime()
episodes = await anime.a_get_episodes()
sources = await episodes[0].a_get_sources()
videos = await sources[0].a_get_videos()

direct = await SibNet().a_parse("https://video.sibnet.ru/shell.php?videoid=432356")

# --- 1.x ---
from anicli_api.providers import AnimeGo
from anicli_api.extractors import Sibnet
from anicli_api.http import new_client

async with AnimeGo() as provider:
    results = await provider.search("lain")
    anime = await provider.get_anime(results[0])      # или get_anime(url) если это не чистый rest-api
    episodes = await provider.get_episodes(anime)
    sources = await provider.get_sources(episodes[0])
    videos = await provider.get_videos(sources[0])    # или get_videos(player_url)

async with new_client() as client:
    direct = await Sibnet(client).extract("https://video.sibnet.ru/shell.php?videoid=432356")
```

## Переименования модулей и классов

| `0.x` | `1.x` |
| :--- | :--- |
| `anicli_api.source.*` (`BaseExtractor`) | `anicli_api.providers.*` (`BaseProvider`) |
| `source.animego.Extractor` | `providers.AnimeGo` |
| `source.anilibria.Extractor` | `providers.Aniliberty` |
| `source.anilibme.Extractor` | `providers.AnimeLib` |
| `source.animevost.Extractor` | `providers.AnimeVost` |
| `source.dreamcast.Extractor` | `providers.DreamersCast` |
| `source.hdrezka.Extractor` | `providers.HdRezka` |
| `source.sameband.Extractor` | `providers.SameBand` |
| `source.yummy_anime.Extractor` | `providers.YummyAnime` |
| *(новый)* | `providers.AnimeOn` |
| `anicli_api.player.*` (`BaseVideoExtractor`) | `anicli_api.extractors.*` (`VideoExtractor`) |
| `player.sibnet.SibNet` | `extractors.Sibnet` |
| `player.kodik.Kodik`, `aniboom.Aniboom`, `aksor.Aksor`, `cdnvideohub.CdnVideoHub` | `extractors.Kodik`, `Aniboom`, `Aksor`, `CdnVideoHub` |
| `player.csst.CsstOnline` | *удалён* (добавлен `extractors.Alloha`) |
| `player.a_parse(url)` / `_compare_url(url)` | `extractor.extract(source_or_url)` / `suitable(url)` |

## Модели данных (`anicli_api.models`)

Все модели — `@dataclass(frozen=True, slots=True)` с полем `extra: TExtra` для специфичных данных провайдера (бывшие `raw_json`, `data` и т.п.):

- `BaseSearch` → `SearchItem(id, title, url=None, thumbnail=None, extra={})`
- `BaseOngoing` → `OngoingItem(id, title, url=None, thumbnail=None, extra={})`
- `BaseAnime` → `Anime(id, title, url=None, thumbnail=None, description=None, extra={})`
- `BaseEpisode` → `Episode(ordinal, title, id=None, extra={})` (`.num` удалён, используйте `.ordinal`)
- `BaseSource` → `Source(title, url=None, id=None, headers={}, cookies={}, extra={})`
- `Video` → `Video(url, quality, format, headers={}, audio_url=None, extra={})`:
  - `type` переименован в `format` (свойство `.type` оставлено как алиас);
  - внешняя аудиодорожка вынесена в `audio_url` (отдельные потоки с `quality=0` больше не создаются);
  - `video.dict()` удалён (используйте `dataclasses.asdict`).

## HTTP и ошибки

- `anicli_api._http` → `anicli_api.http`: фабрика `new_client(proxy=..., headers=..., cookies=..., verify=..., policy=...)`, `RetryTransport`, `RetryPolicy`, `anubis_headers`, `have_ddos_protect`.
- Настройки сети передаются прямо в провайдер: `AnimeGo(client=..., proxy=..., headers=..., cookies=..., verify=True)`.
- `async with Provider() as provider:` автоматически закрывает внутренний HTTP-клиент. Если передан внешний `client=...`, провайдер им не владеет (вызов `async with Provider(client=...)` выдаст `UserWarning` и не закроет клиент — управляйте сессией через `async with client:`).
- Единые исключения в `anicli_api`: `APIError` → `APIProviderError`, `APIExtractorError` (`DDOSServerDetectError` удалён).

## Утилиты (`anicli_api.tools`) и CLI

- **CLI**: `python -m anicli_api.tools.dummy_cli <name>` → `python -m anicli_api <provider_or_url> [--mpv] [--proxy ...]`.
- **Плейлисты**: `async_video_picker_iterator` → `iter_playlist(provider, episodes, anime=..., reference_source=..., reference_video=...)`; `get_video_by_quality` → `select_video_by_quality` (алиас сохранён).
- **M3U**: `generate_playlist` / `generate_asyncio_playlist` → синхронные `generate_m3u(items)` и `generate_m3u_from_videos(videos, titles)`.
- **Новое в `tools`**: `manifest` (`parse_hls_master`, `parse_dash_mpd`, `expand_video`, `expand_videos`) и `reverse_proxy` (`stream`, `reverse_stream_hls`, `reverse_stream_dash`, `reverse_stream_binary`).
- **Удалено**: `anicli_api.tools.cookies`, `anicli_api.tools.helpers`, `anicli_api.tools.dummy_cli`, `anicli_api._logger`.
