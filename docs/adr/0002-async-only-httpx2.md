# Async-Only API on httpx2

`anicli_api` (v1) maintained dual synchronous and asynchronous interfaces (`search` / `a_search`, `ongoing` / `a_ongoing`, `get_anime` / `a_get_anime`, etc.) and constructed both `httpx.Client` and `httpx.AsyncClient` on every extractor instance. `anicli_api` (v2) is strictly asynchronous and built exclusively on `httpx2.AsyncClient`.

## Why

- **Eliminating implementation duplication**: Dual sync/async methods doubled the surface area of every provider, video extractor, parser call, and test suite, while sync wrappers over async loops (`BackgroundRunner`) introduced thread/loop lifecycle complexity.
- **Natural concurrency for scraping and probing**: Resolving playlists, probing stream availability (such as `HEAD` checks on optional 720p streams), and querying multiple providers or extractors concurrently are inherently I/O-bound workloads suited to `asyncio`.
- **Clear client ownership**: `BaseProvider` either creates and owns a pre-configured `httpx2.AsyncClient` via `new_client()` (closing it automatically on `async with` exit) or borrows an externally injected `AsyncClient` without closing or mutating it.
