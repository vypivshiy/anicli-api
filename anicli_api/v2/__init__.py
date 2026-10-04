from anicli_api.v2.client import (
    AsyncClient,
    AsyncClientSession,
    BaseAsyncHTTPClient,
    BaseHTTPClient,
    Client,
    ClientSession,
    create_async_client,
    create_client,
)
from anicli_api.v2.exceptions import (
    AnicliError,
    ContentNotFoundError,
    DetachedEntityError,
    GeoblockedError,
    ParseError,
    PlayerError,
    ProtectionBlockError,
    SourceError,
    SourceNotFoundError,
    UnsupportedFeatureError,
)
from anicli_api.v2.meta import (
    SOURCES,
    SourceMetadata,
    get_source,
    get_source_metadata,
    list_sources,
    sources,
)
from anicli_api.v2.models import (
    Anime,
    Episode,
    Media,
    MediaFormat,
    MediaStream,
    OngoingResult,
    SearchResult,
    Source,
    asdict,
)
from anicli_api.v2.player import (
    BasePlayerExtractor,
    Kodik,
    PlayerRegistry,
    a_extract,
    async_extract,
    default_registry,
    extract,
    register,
    resolve,
    unregister,
)
from anicli_api.v2.source import (
    AnimeGo,
    AnimeVost,
    SyncAnimeGo,
    SyncAnimeVost,
)
from anicli_api.v2.typing import (
    AnimeExtra,
    MediaExtra,
    MediaStreamExtra,
    SourceContext,
)

__all__ = [
    # Exceptions
    "AnicliError",
    "SourceError",
    "SourceNotFoundError",
    "PlayerError",
    "ContentNotFoundError",
    "GeoblockedError",
    "ProtectionBlockError",
    "ParseError",
    "DetachedEntityError",
    "UnsupportedFeatureError",
    # Models
    "Media",
    "MediaStream",
    "MediaFormat",
    "SearchResult",
    "OngoingResult",
    "Anime",
    "Episode",
    "Source",
    "asdict",
    # Typing
    "MediaStreamExtra",
    "MediaExtra",
    "SourceContext",
    "AnimeExtra",
    # Client
    "ClientSession",
    "AsyncClientSession",
    "BaseHTTPClient",
    "BaseAsyncHTTPClient",
    # Player
    "BasePlayerExtractor",
    "Kodik",
    "PlayerRegistry",
    "default_registry",
    "register",
    "unregister",
    "resolve",
    "extract",
    "async_extract",
    "a_extract",
    # Sources
    "AnimeGo",
    "SyncAnimeGo",
    "AnimeVost",
    "SyncAnimeVost",
    # Metadata & Discovery
    "SourceMetadata",
    "SOURCES",
    "sources",
    "get_source",
    "get_source_metadata",
    "list_sources",
]
