# Declarative KDL Parsers (sscgen) Paired with Imperative Providers

`anicli_api` splits data extraction into two distinct layers: auto-generated low-level parsers (`_parsers/*.py`) compiled by `sscgen` from declarative `.kdl` schemas (`dev/providers/*.kdl` and `dev/extractors/*.kdl`), and handwritten `BaseProvider` / `VideoExtractor` classes that orchestrate requests and construct domain DTOs.

## Why

- **Resilience to markup and schema churn**: CSS/XPath selectors, regex pipelines, and JSON projections break most frequently when target websites update their frontend or REST payloads. Keeping them in declarative `.kdl` schemas makes selector maintenance and linting independent from Python control flow.
- **Explicit error boundaries via `_unwrap()`**: Generated `sscgen` REST clients return a discriminated union `Ok[T] | Err[E] | UnknownErr | TransportErr` instead of raising raw transport exceptions. `BaseProvider._unwrap()` and `VideoExtractor._unwrap()` centralize the conversion of non-`Ok` results into `APIProviderError` or `APIExtractorError` while narrowing the return type to `T` without manual `cast()` calls in every method.
- **Strict separation of concerns**: Generated `_parsers` never import `anicli_api` domain models; they return typed dictionaries (`TypedDict`), while providers handle fallback strategies, URL normalization, and DTO mapping.
