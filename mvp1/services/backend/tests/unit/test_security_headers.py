"""MC1: security headers on API responses (SRS SEC-07)."""

from fastapi.testclient import TestClient

from autonoetic.api.app import create_app
from autonoetic.config import Settings


def _get(settings: Settings, path: str = "/api/v1/health") -> dict[str, str]:
    with TestClient(create_app(settings=settings)) as client:
        return dict(client.get(path).headers)


def test_every_api_response_carries_the_headers() -> None:
    headers = _get(Settings(environment="test"))
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    csp = headers["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp


def test_error_responses_carry_them_too() -> None:
    with TestClient(create_app(settings=Settings(environment="test"))) as client:
        missing = client.get("/api/v1/no-such-route")
        signed_out = client.get("/api/v1/me")
    assert missing.status_code == 404 and signed_out.status_code == 401
    for response in (missing, signed_out):
        assert response.headers["x-frame-options"] == "DENY"
        assert "content-security-policy" in response.headers


def test_hsts_only_where_cookies_are_secure() -> None:
    assert "strict-transport-security" not in _get(Settings(environment="local"))
    assert "strict-transport-security" not in _get(Settings(environment="test"))
    staging = _get(Settings(environment="staging"))
    assert staging["strict-transport-security"].startswith("max-age=31536000")


def test_the_api_docs_page_keeps_working() -> None:
    docs = _get(Settings(environment="test"), "/docs")
    assert "content-security-policy" not in docs  # Swagger UI loads its scripts from a CDN
    assert docs["x-frame-options"] == "DENY"
