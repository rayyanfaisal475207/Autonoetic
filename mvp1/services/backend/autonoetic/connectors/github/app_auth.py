"""GitHub App authentication: the App's JWT and short-lived installation tokens (MVP3 M3-04).

A GitHub App has no refresh token to store. The App signs a JWT (RS256, ``iss`` = its App ID,
nine minutes long, ``iat`` 60 s in the past for clock drift, as GitHub recommends) with its
private key, and exchanges it for an **installation token** (one hour). This module mints one
per sync worker when needed and keeps it in memory only: no GitHub token is ever written to the
database, the logs or the audit log.

Every token is asked for with :data:`READ_PERMISSIONS` only: metadata, issues, pull requests and
contents, each ``read``. GitHub refuses (422) a token with more than the installation was
granted, and grants nothing beyond what is asked, so even an App registered with wider
permissions reads through a read-only token here. ``contents: read`` is GitHub's only permission
for commits and releases; the connector never calls an endpoint that returns code.

The installation the user connected is checked with :func:`check_read_only` too: one granted
anything above ``read`` is refused at connection.
"""

import base64
import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from autonoetic.connectors.sdk.errors import (
    AuthProviderError,
    MalformedResponseError,
    PermissionProviderError,
    RetryableProviderError,
)
from autonoetic.github.normalize import parse_time

READ_PERMISSIONS: Mapping[str, str] = {
    "metadata": "read",
    "issues": "read",
    "pull_requests": "read",
    "contents": "read",
}
JWT_LIFETIME = timedelta(minutes=9)  # GitHub allows at most 10
JWT_BACKDATE = timedelta(seconds=60)
REFRESH_MARGIN = timedelta(minutes=5)  # a token this close to expiry is replaced
API_VERSION = "2022-11-28"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def load_private_key(pem: str) -> rsa.RSAPrivateKey:
    key = serialization.load_pem_private_key(pem.encode("ascii"), password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("the GitHub App private key must be an RSA key")
    return key


def app_jwt(app_id: str, key: rsa.RSAPrivateKey, now: datetime) -> str:
    """The App's JWT (RS256), valid from a minute ago for nine minutes."""
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {
        "iat": int((now - JWT_BACKDATE).timestamp()),
        "exp": int((now + JWT_LIFETIME).timestamp()),
        "iss": app_id,
    }
    signing_input = ".".join(
        _b64url(json.dumps(part, separators=(",", ":")).encode("utf-8"))
        for part in (header, claims)
    )
    signature = key.sign(signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_b64url(signature)}"


def github_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
    }


def check_read_only(permissions: Mapping[str, Any]) -> list[str]:
    """The granted permissions above ``read``; empty when the installation only reads. A
    missing read permission the connector needs is reported as ``missing:<name>``."""
    problems = [f"{name}:{level}" for name, level in sorted(permissions.items()) if level != "read"]
    problems += [f"missing:{name}" for name in READ_PERMISSIONS if name not in permissions]
    return problems


@dataclass
class InstallationTokens:
    """The ``TokenSource`` of one installation: an installation token minted on demand."""

    http: httpx.Client
    api_base: str
    app_id: str
    key: rsa.RSAPrivateKey
    installation_id: int
    now: Callable[[], datetime]
    _token: str | None = None
    _expires_at: datetime | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def access_token(self) -> str:
        with self._lock:
            now = self.now()
            if self._token and self._expires_at and self._expires_at - REFRESH_MARGIN > now:
                return self._token
            return self._mint(now)

    def refresh(self) -> str:
        with self._lock:
            return self._mint(self.now())

    def _mint(self, now: datetime) -> str:
        url = f"{self.api_base}/app/installations/{self.installation_id}/access_tokens"
        try:
            response = self.http.post(
                url,
                json={"permissions": dict(READ_PERMISSIONS)},
                headers=github_headers(app_jwt(self.app_id, self.key, now)),
            )
        except httpx.TimeoutException as exc:
            raise RetryableProviderError("timeout", "GitHub timed out") from exc
        except httpx.TransportError as exc:
            raise RetryableProviderError("transport_error", type(exc).__name__) from exc
        status = response.status_code
        if status == 404:
            raise AuthProviderError("installation_removed")  # uninstalled at GitHub
        if status == 403:
            raise AuthProviderError("installation_suspended")
        if status == 401:
            raise AuthProviderError("app_jwt_rejected")  # wrong key or App ID, or clock skew
        if status == 422:
            raise PermissionProviderError("read_permissions_missing")
        if status == 429 or status >= 500:
            raise RetryableProviderError(f"http_{status}")
        try:
            body = response.json()
        except ValueError as exc:
            raise MalformedResponseError("malformed_token_response") from exc
        token = body.get("token") if isinstance(body, dict) else None
        expires = parse_time(body.get("expires_at")) if isinstance(body, dict) else None
        if status != 201 or not isinstance(token, str) or not token or expires is None:
            raise MalformedResponseError("malformed_token_response")
        granted = body.get("permissions") or {}
        if not isinstance(granted, dict) or check_read_only(granted):
            # Never use a token that can do more than read, whatever GitHub answered.
            raise PermissionProviderError("token_not_read_only")
        self._token, self._expires_at = token, expires
        return token
