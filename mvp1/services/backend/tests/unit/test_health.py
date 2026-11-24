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
