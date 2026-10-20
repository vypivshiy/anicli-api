# anicli-api

Async library for searching anime catalogs and extracting playable media streams from Russian-language anime websites, APIs, and third-party video players.

## Language

**Provider**:
An anime catalog website or API that supplies search results, ongoing updates, release metadata, episode lists, and playback sources.
_Avoid_: Source (when referring to a catalog site), Extractor (when referring to a catalog parser), Site, Catalog

**VideoExtractor**:
A component that resolves a player embed URL or playback descriptor into direct playable media streams.
_Avoid_: Player, Decoder, SourceExtractor

**SearchItem**:
A lightweight catalog entry returned by a search query, sufficient to identify and fetch the full `Anime`.
_Avoid_: SearchResult, Search

**OngoingItem**:
A lightweight catalog entry representing a recently aired or updated release from the provider's feed.
_Avoid_: OngoingResult, Ongoing, UpdateItem

**Anime**:
The full metadata record of an anime release (title, synopsis, poster, and provider-specific context needed to list episodes).
_Avoid_: Release, Title, Show

**Episode**:
A single numbered entry (or movie entry) of an `Anime`, ordered by its 1-based `ordinal` number.
_Avoid_: Serie, Chapter

**Source**:
A playback option for an `Episode`, representing a specific voiceover/dubbing studio paired with either a third-party player embed URL or direct stream metadata.
_Avoid_: Dubber, Translation, PlayerLink

**Video**:
A direct playable media stream (HLS `.m3u8`, DASH `.mpd`, `.mp4`, or audio) at a specific vertical resolution (`quality`) along with any HTTP headers required for playback.
_Avoid_: Stream, MediaStream, Link

**Parser**:
A declarative HTML or REST response schema (defined in `.kdl` and compiled via `sscgen`) that extracts raw structured data before it is mapped into domain models.
_Avoid_: Scraper, Adapter
