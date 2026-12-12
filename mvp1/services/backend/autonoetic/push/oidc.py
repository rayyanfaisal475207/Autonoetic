"""Verify the OIDC token on a Pub/Sub push (Gmail, MVP2 11; docs/connectors/gmail-checklist.md).

Pub/Sub sends ``Authorization: Bearer <JWT>``, signed RS256 by Google. The token is accepted
only if all of these hold:

* the header names ``RS256`` and a key in Google's published JWKS, and the signature verifies
  with that key (the keys are cached for the JWKS response's ``max-age``, one hour when absent,
  and fetched again, at most once a minute, for a key ID not in the cache: Google rotates);
* ``iss`` is ``accounts.google.com`` or ``https://accounts.google.com``;
* ``aud`` is this deployment's push audience;
* ``exp`` is in the future and ``iat`` not in it (30 s leeway for clock skew);
* ``email`` is the push subscription's service account, and ``email_verified`` is true.

A failure raises ``TokenRejectedError`` with a short code (logged and audited; never the token).
If the keys can't be fetched, ``KeysUnavailableError``: the webhook answers 503, so Pub/Sub
retries instead of the push being lost or a bad one accepted.
"""

import base64
import binascii
import json
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
LEEWAY = timedelta(seconds=30)
KEYS_TTL = timedelta(hours=1)  # when the JWKS answer gives no max-age
REFETCH_AT_MOST_EVERY = timedelta(minutes=1)
MAX_TOKEN_LENGTH = 4096
_MAX_AGE = re.compile(r"max-age=(\d+)")


class TokenRejectedError(Exception):
    """The push token is not a valid token for this deployment. ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class KeysUnavailableError(Exception):
    """Google's public keys could not be fetched; the push can't be checked now."""


def _b64url(part: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
    except (binascii.Error, ValueError) as exc:
        raise TokenRejectedError("malformed") from exc


def _json(part: str) -> dict[str, Any]:
    try:
        value = json.loads(_b64url(part))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TokenRejectedError("malformed") from exc
    if not isinstance(value, dict):
        raise TokenRejectedError("malformed")
    return value


def _int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TokenRejectedError("malformed")
    return int(value)


def bearer_token(authorization: str | None) -> str:
    """The token of an ``Authorization: Bearer`` header."""
    if not authorization:
        raise TokenRejectedError("missing_token")
    scheme, _, token = authorization.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise TokenRejectedError("missing_token")
    if len(token) > MAX_TOKEN_LENGTH:
        raise TokenRejectedError("malformed")
    return token


@dataclass
class OidcVerifier:
    """Checks Pub/Sub push tokens for one audience and one push service account."""

    jwks_url: str
    audience: str
    service_account: str
    http: httpx.Client
    _keys: dict[str, rsa.RSAPublicKey] = field(default_factory=dict, init=False)
    _fresh_until: datetime | None = field(default=None, init=False)
    _fetched_at: datetime | None = field(default=None, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    def verify(self, token: str, now: datetime) -> dict[str, Any]:
        """The token's claims if it passes every check; raises ``TokenRejectedError``."""
        parts = token.split(".")
        if len(parts) != 3:
            raise TokenRejectedError("malformed")
        header, claims = _json(parts[0]), _json(parts[1])
        if header.get("alg") != "RS256":
            raise TokenRejectedError("bad_algorithm")
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise TokenRejectedError("unknown_key")
        key = self._key(kid, now)
        try:
            key.verify(
                _b64url(parts[2]),
                f"{parts[0]}.{parts[1]}".encode("ascii"),
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
        except InvalidSignature as exc:
            raise TokenRejectedError("bad_signature") from exc
        self._check_claims(claims, now)
        return claims

    def _check_claims(self, claims: dict[str, Any], now: datetime) -> None:
        if claims.get("iss") not in GOOGLE_ISSUERS:
            raise TokenRejectedError("wrong_issuer")
        audience = claims.get("aud")
        audiences = audience if isinstance(audience, list) else [audience]
        if self.audience not in audiences:
            raise TokenRejectedError("wrong_audience")
        stamp = now.timestamp()
        if _int(claims.get("exp")) <= stamp - LEEWAY.total_seconds():
            raise TokenRejectedError("expired")
        if _int(claims.get("iat")) > stamp + LEEWAY.total_seconds():
            raise TokenRejectedError("not_yet_valid")
        email = claims.get("email")
        if not isinstance(email, str) or email.lower() != self.service_account.lower():
            raise TokenRejectedError("wrong_email")
        if claims.get("email_verified") is not True:
            raise TokenRejectedError("email_unverified")

    def _key(self, kid: str, now: datetime) -> rsa.RSAPublicKey:
        with self._lock:
            stale = self._fresh_until is None or now >= self._fresh_until
            if (stale or kid not in self._keys) and self._may_refetch(now):
                self._fetch(now)
            key = self._keys.get(kid)
        if key is None:
            raise TokenRejectedError("unknown_key")
        return key

    def _may_refetch(self, now: datetime) -> bool:
        return self._fetched_at is None or now - self._fetched_at >= REFETCH_AT_MOST_EVERY

    def _fetch(self, now: datetime) -> None:
        try:
            response = self.http.get(self.jwks_url)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            if self._keys:
                self._fetched_at = now  # keep the keys we have; ask again in a minute
                return
            raise KeysUnavailableError(type(exc).__name__) from exc
        keys: dict[str, rsa.RSAPublicKey] = {}
        for entry in body.get("keys", []) if isinstance(body, dict) else []:
            if (
                isinstance(entry, dict)
                and entry.get("kty") == "RSA"
                and entry.get("alg", "RS256") == "RS256"
                and isinstance(entry.get("kid"), str)
            ):
                try:
                    n = int.from_bytes(_b64url(str(entry["n"])), "big")
                    e = int.from_bytes(_b64url(str(entry["e"])), "big")
                    keys[entry["kid"]] = rsa.RSAPublicNumbers(e, n).public_key()
                except (KeyError, ValueError, TokenRejectedError):
                    continue
        if not keys:
            if self._keys:
                self._fetched_at = now
                return
            raise KeysUnavailableError("no usable keys")
        match = _MAX_AGE.search(response.headers.get("cache-control", ""))
        ttl = timedelta(seconds=int(match.group(1))) if match else KEYS_TTL
        self._keys, self._fetched_at, self._fresh_until = keys, now, now + ttl
