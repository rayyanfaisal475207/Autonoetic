from fastapi.testclient import TestClient

from autonoetic.api.app import create_app
from autonoetic.config import Settings


def test_health_returns_ok() -> None:
    client = TestClient(create_app())
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


def test_real_data_is_off_by_default() -> None:
    assert Settings().allow_real_data is False


def test_tc_4_22_05_health_shows_the_model_component_degraded_while_a_circuit_is_open() -> None:
    from autonoetic.llm_gateway.breaker import (
        DEFAULT_RULE,
        reset_shared_breakers,
        shared_breakers,
    )

    reset_shared_breakers()
    client = TestClient(create_app())
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["components"]["model"] == {
        "status": "ok",
        "detail": {"circuits": 0, "not_closed": []},
    }
    breakers = shared_breakers(DEFAULT_RULE)
    try:
        for _ in range(DEFAULT_RULE.failures):
            breakers.failure("answer", "ollama:qwen3.5:4b")
        body = client.get("/api/v1/health").json()
        assert body["status"] == "degraded"
        assert body["components"]["model"]["detail"]["not_closed"] == [
            {"route": "answer", "target": "ollama:qwen3.5:4b", "state": "open"}
        ]
        breakers.success("answer", "ollama:qwen3.5:4b")
        assert client.get("/api/v1/health").json()["status"] == "ok"
    finally:
        reset_shared_breakers()


def test_build_gateway_shares_the_process_breakers() -> None:
    from datetime import UTC, datetime

    from autonoetic.clock import SimulatedClock
    from autonoetic.llm_gateway import build_gateway

    clock = SimulatedClock(datetime(2026, 3, 2, tzinfo=UTC))
    first, second = build_gateway(Settings(), clock=clock), build_gateway(Settings(), clock=clock)
    assert first.breakers is second.breakers
