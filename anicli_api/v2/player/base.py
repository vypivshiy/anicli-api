from __future__ import annotations

import inspect
import re
from abc import ABCMeta, abstractmethod
from functools import wraps
from typing import TYPE_CHECKING, Any, Callable, Union

from anicli_api.v2.client import AsyncClientSession, ClientSession
from anicli_api.v2.models import Media
from anicli_api.v2.typing import SourceContext

if TYPE_CHECKING:
    from httpx import AsyncClient, Client


class _hybrid_method:
    """Descriptor allowing a method to be invoked on either an instance or class."""

    def __init__(self, fn: Callable[..., Any]) -> None:
        self.fn = fn

    def __get__(self, instance: Any, owner: type[Any]) -> Any:
        if instance is None:
            if inspect.isabstract(owner):
                if inspect.iscoroutinefunction(self.fn):

                    @wraps(self.fn)
                    async def async_abstract_wrapper(*args: Any, **kwargs: Any) -> Any:
                        if args and isinstance(args[0], owner):
                            return await self.fn(args[0], *args[1:], **kwargs)
                        raise TypeError(
                            f"Cannot invoke hybrid method '{self.fn.__name__}' on abstract class '{owner.__name__}' "
                            f"without an instance. Instantiate a concrete subclass or pass an instance as the first argument."
                        )

                    return async_abstract_wrapper

                @wraps(self.fn)
                def sync_abstract_wrapper(*args: Any, **kwargs: Any) -> Any:
                    if args and isinstance(args[0], owner):
                        return self.fn(args[0], *args[1:], **kwargs)
                    raise TypeError(
                        f"Cannot invoke hybrid method '{self.fn.__name__}' on abstract class '{owner.__name__}' "
                        f"without an instance. Instantiate a concrete subclass or pass an instance as the first argument."
                    )

                return sync_abstract_wrapper

            target = owner()
        else:
            target = instance

        @wraps(self.fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            return self.fn(target, *args, **kwargs)

        return wrapper


class _PlayerMeta(ABCMeta):
    def __eq__(cls, other: Any) -> bool:
        if isinstance(other, str) and hasattr(cls, "matches_url"):
            return cls.matches_url(other)
        return super().__eq__(other)

    def __hash__(cls) -> int:
        return super().__hash__()


class BasePlayerExtractor(metaclass=_PlayerMeta):
    """Abstract base class for all player/balancer extractors."""

    URL_RULE: Union[str, re.Pattern] = NotImplemented

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        for attr in ("_extract_impl", "extract_media", "_extract_trans"):
            fn = cls.__dict__.get(attr)
            if fn is not None and hasattr(fn, "get_usual_function") and hasattr(fn, "get_async_function"):
                cls._extract = fn.get_usual_function()  # type: ignore[assignment]
                cls._async_extract = fn.get_async_function()  # type: ignore[assignment]
                break

    def __init__(
        self,
        session: ClientSession | None = None,
        async_session: AsyncClientSession | None = None,
        *,
        client: Client | None = None,
        async_client: AsyncClient | None = None,
        headers: dict[str, str] | None = None,
        proxy: str | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> None:
        if session is not None:
            self.session = session
        elif client is not None:
            self.session = ClientSession(client=client)
        else:
            self.session = ClientSession(headers=headers, proxy=proxy, timeout=timeout, **kwargs)

        if async_session is not None:
            self.async_session = async_session
        elif async_client is not None:
            self.async_session = AsyncClientSession(client=async_client)
        else:
            self.async_session = AsyncClientSession(headers=headers, proxy=proxy, timeout=timeout, **kwargs)

    @property
    def http(self) -> Any:
        return self.session.client

    @property
    def http_async(self) -> Any:
        return self.async_session.client

    @classmethod
    def normalize_url(cls, url: str) -> str:
        """Normalize URL strings (e.g. scheme-relative '//' to 'https://')."""
        url = url.strip()
        if url.startswith("//"):
            return f"https:{url}"
        return url

    @classmethod
    def matches_url(cls, url: str) -> bool:
        """Check whether this extractor handles the given URL."""
        if cls.URL_RULE is NotImplemented:
            return False
        normalized = cls.normalize_url(url)
        rule = cls.URL_RULE
        if isinstance(rule, str):
            rule = re.compile(rule)
        return bool(rule.match(normalized) or rule.search(normalized))

    @classmethod
    def match(cls, url: str) -> bool:
        return cls.matches_url(url)

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, str):
            return self.matches_url(other)
        return super().__eq__(other)

    @_hybrid_method
    def extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        **kwargs: Any,
    ) -> Media:
        """Synchronously extract media from the player URL."""
        return self._extract(url, context=context, **kwargs)

    @_hybrid_method
    async def async_extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        **kwargs: Any,
    ) -> Media:
        """Asynchronously extract media from the player URL."""
        return await self._async_extract(url, context=context, **kwargs)

    @_hybrid_method
    async def a_extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        **kwargs: Any,
    ) -> Media:
        """Alias for async_extract."""
        return await self._async_extract(url, context=context, **kwargs)

    @abstractmethod
    def _extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        **kwargs: Any,
    ) -> Media:
        raise NotImplementedError

    @abstractmethod
    async def _async_extract(
        self,
        url: str,
        *,
        context: SourceContext | None = None,
        **kwargs: Any,
    ) -> Media:
        raise NotImplementedError

    def close(self) -> None:
        self.session.close()

    async def aclose(self) -> None:
        await self.async_session.aclose()


BasePlayer = BasePlayerExtractor

__all__ = ["BasePlayer", "BasePlayerExtractor"]
