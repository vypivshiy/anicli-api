# Transport-Level Retries and Stateless Protection Bypass

`anicli_api2.http` disables native `httpx2` connection retries (`retries=0`) in favor of a custom `RetryTransport` configured by `RetryPolicy`, and exposes stateless helpers (`anubis_headers`, `have_ddos_protect`) instead of mutating client-level headers or cookies inside extractors.

## Why

- **Safe, predictable retry semantics**: Native transport retries only cover initial connection failures and would multiply if stacked with custom retry logic. `RetryTransport` retries `ConnectError` / `ConnectTimeout` for all HTTP methods (since the request never reached the server) and retries other network/timeout errors and `retry_statuses` (`429, 500, 502, 503, 504`) strictly for idempotent methods, using exponential backoff with full jitter and honoring `Retry-After` up to `max_retry_after`.
- **Concurrency safety on shared clients**: Mutating `client.headers` or `client.cookies` (e.g., stripping `"Mozilla"` from `User-Agent` to bypass Anubis challenges or setting player-specific `Referer` headers) caused race conditions when a single `AsyncClient` was shared across concurrent tasks. Passing per-request headers via `anubis_headers(client.headers)` and `Source.headers` / `Source.cookies` leaves the underlying `AsyncClient` untouched.
