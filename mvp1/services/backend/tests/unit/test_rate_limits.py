"""MC1: token buckets, route classes and client IPs for rate limits (SRS SEC-08)."""

from typing import Any

from starlette.requests import Request

from autonoetic.api.rate_limits import MemoryRateLimitStore, client_ip
from autonoetic.config import Settings
from autonoetic.config.settings import DEFAULT_RATE_LIMITS


def _request(headers: dict[str, str], peer: str = "10.0.0.5") -> Request:
    scope: dict[str, Any] = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (peer, 50000),
    }
    return Request(scope)


def test_a_bucket_allows_its_burst_then_refills_at_its_rate() -> None:
    store = MemoryRateLimitStore()
    assert [store.take("k", 3, 60, 100.0).allowed for _ in range(3)] == [True, True, True]
    denied = store.take("k", 3, 60, 100.0)
    assert not denied.allowed and denied.retry_after_s == 1
    assert store.take("k", 3, 60, 100.5).allowed is False  # half a token is not enough
    assert store.take("k", 3, 60, 101.0).allowed
    # a long pause refills only up to the burst size
    assert [store.take("k", 3, 60, 1000.0).allowed for _ in range(4)] == [True, True, True, False]


def test_retry_after_rounds_up_to_whole_seconds() -> None:
    store = MemoryRateLimitStore()
    assert store.take("slow", 1, 1, 0.0).allowed
    assert store.take("slow", 1, 1, 0.0).retry_after_s == 60
    assert store.take("slow", 1, 1, 59.5).retry_after_s == 1


def test_client_ip_ignores_forwarded_for_unless_proxies_are_trusted() -> None:
    spoofed = _request({"X-Forwarded-For": "203.0.113.9"})
    assert client_ip(spoofed, Settings(environment="test")) == "10.0.0.5"
    behind_one = _request({"X-Forwarded-For": "203.0.113.9, 198.51.100.7"})
    assert client_ip(behind_one, Settings(environment="test", forwarded_for_hops=1)) == (
        "198.51.100.7"
    )
    assert client_ip(behind_one, Settings(environment="test", forwarded_for_hops=2)) == (
        "203.0.113.9"
    )
    # fewer entries than trusted hops: fall back to the peer
    assert client_ip(spoofed, Settings(environment="test", forwarded_for_hops=2)) == "10.0.0.5"


def test_configured_limits_replace_defaults_class_by_class() -> None:
    settings = Settings(environment="test", rate_limits={"chat": {"capacity": 5, "per_minute": 5}})
    assert settings.rate_limits["chat"].capacity == 5
    assert settings.rate_limits["upload"] == DEFAULT_RATE_LIMITS["upload"]
    assert settings.rate_limit_backend == "memory"
    assert Settings(environment="staging").rate_limit_backend == "redis"
