"""Replay every shared ext-contract fixture (M02) against the mock: it must give exactly the
answer the fixture declares. The real /ext/v1 replays the same files later (B2)."""

import json
from typing import Any
from uuid import uuid4

import pytest
from conftest import bearer, load_fixtures, sign_in
from fastapi.testclient import TestClient


def _send(client: TestClient, fixture: dict[str, Any], tokens: dict[str, Any]) -> Any:
    method, path = fixture["endpoint"].split(" ", 1)
    body = fixture["payload"]
    if fixture["contract"] == "ext-metadata-event":
        body = {"events": [body]}
    headers = {"Idempotency-Key": str(uuid4())}
    if not path.startswith("/ext/v1/oauth/"):
        headers.update(bearer(tokens))
    return client.request(method, path, content=json.dumps(body), headers=headers)


@pytest.mark.parametrize("fixture", load_fixtures(), ids=lambda f: f["id"])
def test_mock_answers_as_the_fixture_declares(client: TestClient, fixture: dict[str, Any]) -> None:
    tokens = sign_in(client)
    context = {k: v for k, v in fixture["context"].items() if k != "expected_retained_data_policy"}
    if context:
        assert client.post("/_/state", json=context).status_code == 204

    expect = fixture["expect"]
    response = _send(client, fixture, tokens)
    assert response.status_code == expect["http_status"], response.text
    body = response.json() if response.content else None

    if expect["event_status"] is not None:
        results = body["results"]
        assert {r["status"] for r in results} == {expect["event_status"]}
        if expect["code"] is not None:
            assert {r["code"] for r in results} == {expect["code"]}
    elif expect["code"] is not None:
        assert response.headers["content-type"].startswith("application/problem+json")
        assert body["code"] == expect["code"]

    audit = client.get("/_/inspect").json()["audit"]
    if expect["audit"] is None:
        assert audit == []
    else:
        assert [a["type"] for a in audit] == [expect["audit"]]

    if "expected_retained_data_policy" in fixture["context"]:
        assert body["retained_data_policy"] == fixture["context"]["expected_retained_data_policy"]

    if fixture["replay"]:
        again = _send(client, fixture, tokens)
        assert again.status_code == expect["http_status"]
        replayed = again.json()
        statuses = (
            [r["status"] for r in replayed["results"]]
            if "results" in replayed
            else [replayed["status"]]
        )
        assert set(statuses) == {"duplicate"}
