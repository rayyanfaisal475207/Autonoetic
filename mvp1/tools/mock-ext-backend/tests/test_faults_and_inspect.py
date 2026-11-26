"""Fault injection and the /_inspect request log."""

import json
from uuid import uuid4

import pytest
from conftest import bearer, load_fixtures, post, sign_in
from fastapi.testclient import TestClient

from mock_ext_backend.faults import FAULTS


@pytest.mark.parametrize(("fault", "status_code"), sorted((k, v[0]) for k, v in FAULTS.items()))
def test_header_faults_return_the_documented_problem(
    client: TestClient, fault: str, status_code: tuple[int, object]
) -> None:
    tokens = sign_in(client)
    status, code = FAULTS[fault]
    response = client.get("/ext/v1/config", headers={**bearer(tokens), "X-Mock-Scenario": fault})
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == code.value
    if status in (429, 503):
        assert response.headers["retry-after"] == "30"
        assert body["retry_after_s"] == 30
        assert body["retryable"] is True


def test_queued_faults_hit_the_next_calls_then_stop(client: TestClient) -> None:
    tokens = sign_in(client)
    scenario = {"endpoint": "config", "fault": "rate_limited", "times": 2, "retry_after_s": 45}
    assert client.post("/_/scenario", json=scenario).status_code == 204
    first = client.get("/ext/v1/config", headers=bearer(tokens))
    assert (first.status_code, first.headers["retry-after"]) == (429, "45")
    assert client.get("/ext/v1/config", headers=bearer(tokens)).status_code == 429
    assert client.get("/ext/v1/config", headers=bearer(tokens)).status_code == 200


def test_wildcard_faults_and_latency(client: TestClient) -> None:
    tokens = sign_in(client)
    assert client.post("/_/scenario", json={"fault": "server_error"}).status_code == 204
    assert client.get("/ext/v1/status", headers=bearer(tokens)).status_code == 500
    assert client.post("/_/scenario", json={"fault": "latency:5"}).status_code == 204
    assert client.get("/ext/v1/status", headers=bearer(tokens)).status_code == 200
    assert client.post("/_/scenario", json={"fault": "explode"}).status_code == 400


def test_inspect_records_bodies_as_sent_and_redacts_auth(client: TestClient) -> None:
    tokens = sign_in(client)
    fixture = next(f for f in load_fixtures() if f["id"] == "metadata-only-visit")
    response = post(client, "/ext/v1/events:batch", {"events": [fixture["payload"]]}, tokens)
    assert response.status_code == 200
    log = client.get("/_/inspect").json()["requests"]
    batch = [r for r in log if r["path"] == "/ext/v1/events:batch"]
    assert len(batch) == 1
    assert batch[0]["body"] == {"events": [fixture["payload"]]}
    assert batch[0]["status"] == 200
    assert batch[0]["headers"]["authorization"] == "<redacted>"
    assert tokens["access_token"] not in json.dumps(log)
    # Test-only routes are not recorded.
    assert not [r for r in log if r["path"].startswith("/_")]


def test_reset_forgets_everything(client: TestClient) -> None:
    tokens = sign_in(client)
    client.get("/ext/v1/config", headers=bearer(tokens))
    assert client.post("/_/reset").status_code == 204
    after = client.get("/_/inspect").json()
    assert after["requests"] == [] and after["devices"] == []
    assert client.get("/ext/v1/config", headers=bearer(tokens)).status_code == 401


def test_commands_are_queued_pulled_and_acknowledged_once(client: TestClient) -> None:
    tokens = sign_in(client)
    command_id = client.post("/_/commands", json={"type": "pause_collection"}).json()["command_id"]
    pulled = client.get("/ext/v1/commands", headers=bearer(tokens)).json()["commands"]
    assert [c["command_id"] for c in pulled] == [command_id]
    ack = {"command_id": command_id, "status": "applied"}
    for _ in range(2):
        response = client.post(
            f"/ext/v1/commands/{command_id}/ack", json=ack, headers=bearer(tokens)
        )
        assert response.status_code == 204
    assert client.get("/ext/v1/commands", headers=bearer(tokens)).json()["commands"] == []
    unknown = str(uuid4())
    response = client.post(
        f"/ext/v1/commands/{unknown}/ack",
        json={"command_id": unknown, "status": "applied"},
        headers=bearer(tokens),
    )
    assert response.status_code == 404
    disconnect = client.post("/_/commands", json={"type": "disconnect"})
    assert disconnect.status_code == 422  # disconnect needs a choice
