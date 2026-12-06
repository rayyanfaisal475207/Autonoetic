"""MC1: per-user and per-route rate limits (SRS SEC-08, TC-SEC-03)."""

import os
import time
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from autonoetic.api.app import create_app
from autonoetic.api.rate_limits import RedisRateLimitStore
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant

pytestmark = pytest.mark.integration

REDIS_IMAGE = "redis:7"


@pytest.fixture(scope="module")
def redis_url() -> Iterator[str]:
    """A Redis server: ``AUTONOETIC_TEST_REDIS_URL`` or a throwaway container."""
    configured = os.environ.get("AUTONOETIC_TEST_REDIS_URL")
    if configured:
        yield configured
        return
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    from redis import Redis
    from redis.exceptions import ConnectionError as RedisConnectionError
    from testcontainers.core.container import DockerContainer

    container = DockerContainer(REDIS_IMAGE).with_exposed_ports(6379)
    container.start()
    try:
        url = f"redis://{container.get_container_host_ip()}:{container.get_exposed_port(6379)}/0"
        deadline = time.monotonic() + 30
        while True:
            try:
                if Redis.from_url(url).ping():
                    break
            except RedisConnectionError:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("Redis did not start")
            time.sleep(0.3)
        yield url
    finally:
        container.stop()


def _signed_in(app: Any, tenant: Tenant) -> TestClient:
    client = TestClient(app)
    login = client.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
    assert login.status_code == 204
    return client


def test_a_user_over_the_limit_gets_429_with_retry_after(database: Database) -> None:
    ali = make_tenant(database.app, START, label="rl-ali")
    sara = make_tenant(database.app, START, label="rl-sara")
    clock = SimulatedClock(START)
    settings = Settings(
        environment="test", rate_limits={"default": {"capacity": 3, "per_minute": 60}}
    )
    app = create_app(settings=settings, engine=database.app, clock=clock)
    with _signed_in(app, ali) as a, _signed_in(app, sara) as s:
        assert [a.get("/api/v1/me").status_code for _ in range(3)] == [200, 200, 200]
        limited = a.get("/api/v1/me")
        assert limited.status_code == 429
        assert limited.headers["retry-after"] == "1"
        body = limited.json()
        assert body["code"] == "rate_limited" and body["retry_after_s"] == 1
        assert limited.headers["content-type"].startswith("application/problem+json")
        # another user has their own bucket
        assert s.get("/api/v1/me").status_code == 200
        # one second refills one request
        clock.advance(timedelta(seconds=1))
        assert a.get("/api/v1/me").status_code == 200
        assert a.get("/api/v1/me").status_code == 429


def test_route_classes_have_separate_buckets(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="rl-class")
    settings = Settings(
        environment="test",
        rate_limits={
            "default": {"capacity": 2, "per_minute": 60},
            "feedback": {"capacity": 1, "per_minute": 1},
        },
    )
    app = create_app(settings=settings, engine=database.app, clock=SimulatedClock(START))
    with _signed_in(app, tenant) as client:
        # the limit is taken before the body is checked, so an empty body is enough here
        first = client.post("/api/v1/feedback", json={})
        assert first.status_code == 422
        second = client.post("/api/v1/feedback", json={})
        assert second.status_code == 429
        assert second.headers["retry-after"] == "60"
        # the default bucket is untouched by feedback requests
        assert client.get("/api/v1/me").status_code == 200


def test_sign_in_is_limited_per_client_ip(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="rl-ip")
    settings = Settings(environment="test", rate_limits={"auth": {"capacity": 2, "per_minute": 2}})
    app = create_app(settings=settings, engine=database.app, clock=SimulatedClock(START))
    login = {"email": tenant.email, "password": PASSWORD}
    with TestClient(app) as client:
        assert client.post("/api/v1/auth/login", json=login).status_code == 204
        assert client.post("/api/v1/auth/login", json=login).status_code == 204
        refused = client.post("/api/v1/auth/login", json=login)
        assert refused.status_code == 429
        assert refused.headers["retry-after"] == "30"
        # a spoofed X-Forwarded-For does not get a fresh bucket (no trusted proxy configured)
        spoofed = client.post(
            "/api/v1/auth/login", json=login, headers={"X-Forwarded-For": "203.0.113.9"}
        )
        assert spoofed.status_code == 429


def test_redis_buckets_refill_and_expire(redis_url: str) -> None:
    from redis import Redis

    store = RedisRateLimitStore.from_url(redis_url)
    key = f"rl:test:{time.time_ns()}"
    now = 1_000_000.0
    assert store.take(key, 2, 60, now).allowed
    assert store.take(key, 2, 60, now).allowed
    denied = store.take(key, 2, 60, now)
    assert not denied.allowed and denied.retry_after_s == 1
    assert store.take(key, 2, 60, now + 1).allowed
    assert 0 < Redis.from_url(redis_url).ttl(key) <= 62


def test_the_api_shares_buckets_through_redis(database: Database, redis_url: str) -> None:
    tenant = make_tenant(database.app, START, label="rl-redis")
    settings = Settings(
        environment="test",
        rate_limit_store="redis",
        redis_url=redis_url,
        rate_limits={"default": {"capacity": 2, "per_minute": 60}},
    )
    clock = SimulatedClock(START + timedelta(days=400))  # a bucket no other test touched
    one = create_app(settings=settings, engine=database.app, clock=clock)
    two = create_app(settings=settings, engine=database.app, clock=clock)
    with _signed_in(one, tenant) as a:
        assert a.get("/api/v1/me").status_code == 200
        with TestClient(two, cookies=a.cookies) as b:  # another API process, same user
            assert b.get("/api/v1/me").status_code == 200
            assert b.get("/api/v1/me").status_code == 429
            assert a.get("/api/v1/me").status_code == 429


def test_an_unreachable_limiter_lets_requests_through(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="rl-down")
    settings = Settings(
        environment="test",
        rate_limit_store="redis",
        redis_url="redis://127.0.0.1:1/0",
        rate_limits={"default": {"capacity": 1, "per_minute": 1}},
    )
    app = create_app(settings=settings, engine=database.app, clock=SimulatedClock(START))
    with _signed_in(app, tenant) as client:
        assert [client.get("/api/v1/me").status_code for _ in range(3)] == [200, 200, 200]
