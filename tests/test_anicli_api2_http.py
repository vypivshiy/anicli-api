"""Tests for anicli_api2.http (httpx2 transport, retries, Anubis/DDoS helpers)."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx2
import pytest

from anicli_api2.http import (
    RetryPolicy,
    RetryTransport,
    anubis_headers,
    have_ddos_protect,
    new_client,
)
from anicli_api2.http.retry import parse_retry_after


class FakeSleep:
    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def make_client(handler, policy: RetryPolicy) -> tuple[httpx2.AsyncClient, FakeSleep]:
    sleep = FakeSleep()
    transport = RetryTransport(httpx2.MockTransport(handler), policy, sleep=sleep)
    return httpx2.AsyncClient(transport=transport), sleep


def scripted(*outcomes):
    """Handler that yields the given outcomes in order (Exception instances are raised)."""
    queue = list(outcomes)
    calls: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return handler, calls


# ---------- RetryPolicy ----------


def test_policy_rejects_zero_attempts():
    with pytest.raises(ValueError):
        RetryPolicy(max_attempts=0)


def test_policy_delay_is_exponential_and_capped(monkeypatch):
    monkeypatch.setattr(random, "uniform", lambda a, b: b)  # take the upper bound
    policy = RetryPolicy(base_delay=0.5, max_delay=4.0)
    assert [policy.delay(n) for n in (1, 2, 3)] == [0.5, 1.0, 2.0]
    assert policy.delay(10) == 4.0


def test_policy_delay_has_full_jitter_range():
    policy = RetryPolicy(base_delay=1.0, max_delay=8.0)
    for n in (1, 2, 3, 4):
        upper = min(1.0 * 2 ** (n - 1), 8.0)
        samples = [policy.delay(n) for _ in range(200)]
        assert all(0 <= s <= upper for s in samples)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("5", 5.0),
        ("0", 0.0),
        ("-1", None),
        ("", None),
        (None, None),
        ("not a date", None),
    ],
)
def test_parse_retry_after_seconds(value, expected):
    assert parse_retry_after(value) == expected


def test_parse_retry_after_http_date_in_past_is_zero():
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    assert parse_retry_after(format_datetime(past, usegmt=True)) == 0.0


def test_parse_retry_after_http_date_in_future_is_positive():
    future = datetime.now(timezone.utc) + timedelta(seconds=60)
    value = parse_retry_after(format_datetime(future, usegmt=True))
    assert value is not None and 0 < value <= 60


# ---------- RetryTransport: exceptions ----------


async def test_post_retries_connect_error_then_succeeds():
    handler, calls = scripted(
        httpx2.ConnectError("refused"),
        httpx2.Response(200),
    )
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3))
    async with client:
        resp = await client.post("https://example.test/", content=b"x")
    assert resp.status_code == 200
    assert len(calls) == 2
    assert len(sleep.calls) == 1


async def test_post_is_not_retried_on_read_timeout():
    handler, calls = scripted(httpx2.ReadTimeout("slow"), httpx2.Response(200))
    client, sleep = make_client(handler, RetryPolicy(max_attempts=5))
    async with client:
        with pytest.raises(httpx2.ReadTimeout):
            await client.post("https://example.test/", content=b"x")
    assert len(calls) == 1
    assert sleep.calls == []


async def test_get_retries_read_timeout_then_succeeds():
    handler, calls = scripted(httpx2.ReadTimeout("slow"), httpx2.Response(200))
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3))
    async with client:
        resp = await client.get("https://example.test/")
    assert resp.status_code == 200
    assert len(calls) == 2
    assert len(sleep.calls) == 1


async def test_get_raises_last_exception_after_max_attempts():
    handler, calls = scripted(
        httpx2.ReadTimeout("1"),
        httpx2.ReadTimeout("2"),
        httpx2.ReadTimeout("3"),
    )
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3))
    async with client:
        with pytest.raises(httpx2.ReadTimeout, match="3"):
            await client.get("https://example.test/")
    assert len(calls) == 3
    assert len(sleep.calls) == 2


async def test_non_network_exception_propagates_without_retry():
    handler, calls = scripted(ValueError("bug"), httpx2.Response(200))
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3))
    async with client:
        with pytest.raises(ValueError):
            await client.get("https://example.test/")
    assert len(calls) == 1
    assert sleep.calls == []


# ---------- RetryTransport: status codes ----------


async def test_get_retries_503_then_returns_200():
    handler, calls = scripted(httpx2.Response(503), httpx2.Response(200))
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3))
    async with client:
        resp = await client.get("https://example.test/")
    assert resp.status_code == 200
    assert len(calls) == 2
    assert len(sleep.calls) == 1


async def test_post_is_not_retried_on_503():
    handler, calls = scripted(httpx2.Response(503), httpx2.Response(200))
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3))
    async with client:
        resp = await client.post("https://example.test/", content=b"x")
    assert resp.status_code == 503
    assert len(calls) == 1
    assert sleep.calls == []


async def test_exhausted_status_returns_last_response():
    handler, calls = scripted(
        httpx2.Response(502),
        httpx2.Response(502),
        httpx2.Response(502),
    )
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3))
    async with client:
        resp = await client.get("https://example.test/")
    assert resp.status_code == 502
    assert len(calls) == 3
    assert len(sleep.calls) == 2


async def test_non_retry_status_is_returned_immediately():
    handler, calls = scripted(httpx2.Response(404), httpx2.Response(200))
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3))
    async with client:
        resp = await client.get("https://example.test/")
    assert resp.status_code == 404
    assert len(calls) == 1
    assert sleep.calls == []


async def test_retry_after_is_honored_and_capped():
    handler, _ = scripted(
        httpx2.Response(429, headers={"Retry-After": "120"}),
        httpx2.Response(200),
    )
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3, max_retry_after=10.0))
    async with client:
        resp = await client.get("https://example.test/")
    assert resp.status_code == 200
    assert sleep.calls == [10.0]


async def test_retry_after_seconds_used_when_below_cap():
    handler, _ = scripted(
        httpx2.Response(429, headers={"Retry-After": "3"}),
        httpx2.Response(200),
    )
    client, sleep = make_client(handler, RetryPolicy(max_attempts=3, max_retry_after=30.0))
    async with client:
        await client.get("https://example.test/")
    assert sleep.calls == [3.0]


# ---------- new_client ----------


def test_new_client_wraps_retry_transport_and_disables_native_retries():
    client = new_client(http2=False)
    assert isinstance(client, httpx2.AsyncClient)
    assert isinstance(client._transport, RetryTransport)  # noqa: SLF001
    assert isinstance(client._transport._transport, httpx2.AsyncHTTPTransport)  # noqa: SLF001


# ---------- Anubis helper ----------


def test_anubis_headers_strips_mozilla():
    assert anubis_headers({"User-Agent": "Mozilla/5.0 (X11)"}) == {"User-Agent": "/5.0 (X11)"}


def test_anubis_headers_keeps_non_mozilla_user_agent():
    assert anubis_headers({"User-Agent": "curl/8.0"}) == {"User-Agent": "curl/8.0"}


def test_anubis_headers_does_not_modify_input():
    source = {"User-Agent": "Mozilla/5.0"}
    anubis_headers(source)
    assert source == {"User-Agent": "Mozilla/5.0"}


def test_anubis_headers_raises_explicit_error_without_user_agent():
    with pytest.raises(KeyError, match="User-Agent"):
        anubis_headers({"Accept": "*/*"})


async def test_anubis_request_sends_stripped_ua_and_leaves_client_untouched():
    seen: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.headers["User-Agent"])
        return httpx2.Response(200)

    client = httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler),
        headers={"User-Agent": "Mozilla/5.0 (X11)"},
    )
    async with client:
        await client.get("https://example.test/", headers=anubis_headers(client.headers))
        await client.get("https://example.test/")

    assert seen == ["/5.0 (X11)", "Mozilla/5.0 (X11)"]
    assert client.headers["User-Agent"] == "Mozilla/5.0 (X11)"


# ---------- DDoS helper ----------


@pytest.mark.parametrize(
    "headers, status, expected",
    [
        ({"Server": "cloudflare", "Connection": "close"}, 200, True),
        ({"Server": "ddos-guard"}, 403, True),
        ({"Server": "cloudflare", "Connection": "keep-alive"}, 200, False),
        ({"Server": "nginx", "Connection": "close"}, 200, False),
        ({"Server": "nginx"}, 403, False),
        ({}, 200, False),
    ],
)
def test_have_ddos_protect(headers, status, expected):
    assert have_ddos_protect(httpx2.Response(status, headers=headers)) is expected
