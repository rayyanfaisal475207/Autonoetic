import base64
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mock_ext_backend import create_app
from mock_ext_backend.clock import MockClock

FIXTURES = Path(__file__).resolve().parents[3] / "packages" / "contracts-py" / "fixtures" / "ext"
INSTALL_ID = "3f2b8c1e-5d4a-4e6f-9a7b-1c2d3e4f5a6b"
REDIRECT = "https://jbmbojfpioapmohcmcncpefdggpmknnf.chromiumapp.org/cb"
VERIFIER = "x" * 43 + "verifier-0123456789"


def challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


@pytest.fixture
def clock() -> MockClock:
    # The shared fixtures live on 1 December 2026 (consent epoch 10:00 UTC).
    return MockClock(fixed=datetime(2026, 12, 1, 12, 0, tzinfo=UTC))


@pytest.fixture
def client(clock: MockClock) -> TestClient:
    return TestClient(create_app(clock))


def authorize(client: TestClient, verifier: str = VERIFIER, state: str = "state-1234") -> str:
    response = client.get(
        "/ext/v1/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": "autonoetic-extension",
            "redirect_uri": REDIRECT,
            "code_challenge": challenge(verifier),
            "code_challenge_method": "S256",
            "state": state,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302, response.text
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["state"] == [state]
    return query["code"][0]


def sign_in(client: TestClient, install_id: str = INSTALL_ID) -> dict[str, Any]:
    code = authorize(client)
    response = client.post(
        "/ext/v1/oauth/token",
        json={
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": VERIFIER,
            "redirect_uri": REDIRECT,
            "install_id": install_id,
            "ext_version": "0.1.0",
            "contract_version": "1.0.0",
        },
    )
    assert response.status_code == 200, response.text
    tokens: dict[str, Any] = response.json()
    return tokens


def bearer(tokens: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def post(client: TestClient, path: str, body: Any, tokens: dict[str, Any] | None = None) -> Any:
    headers = {"Idempotency-Key": str(uuid4())}
    if tokens is not None:
        headers.update(bearer(tokens))
    return client.post(path, content=json.dumps(body), headers=headers)


def load_fixtures() -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(FIXTURES.glob("*.json"))]
