"""OpenID Connect for Google Sign-In (AU1, REQ-4.1-15, ADR 008): discovery, keys, ID tokens.

The provider is described by its discovery document (``/.well-known/openid-configuration``):
the browser goes to its ``authorization_endpoint``; the backend exchanges the code at its
``token_endpoint`` and checks the ID token with the keys at its ``jwks_uri``. The document's
``issuer`` must be the configured issuer, so a wrong or spoofed discovery URL is refused.

An ID token is accepted only if all of these hold (OpenID Connect Core §3.1.3.7):

* three parts; the header names ``RS256`` (never ``none`` or an HMAC algorithm) and a key in
  the provider's JWKS, and the signature verifies with that key (keys are cached for the JWKS
  response's ``max-age``, an hour when absent, and fetched again, at most once a minute, for a
  key ID not in the cache: Google rotates);
* ``iss`` is the provider's issuer (for Google also its bare ``accounts.google.com`` form);
* ``aud`` contains this deployment's sign-in client ID; with several audiences, or any ``azp``,
  ``azp`` is that client ID;
* ``exp`` is in the future and ``iat`` not in it (30 s leeway for clock skew);
* ``nonce`` is the one this browser's authorization request sent;
* ``sub`` is a non-empty string, ``email`` is a string and ``email_verified`` is ``true``.

A failure raises ``TokenRejectedError`` with a short code that is logged and audited; the
token itself never is. If the provider can't be reached, ``ProviderUnavailableError``.
"""

import base64
import binascii
import hmac
import json
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

LEEWAY = timedelta(seconds=30)
KEYS_TTL = timedelta(hours=1)  # when the JWKS answer gives no max-age
DISCOVERY_TTL = timedelta(hours=1)
REFETCH_AT_MOST_EVERY = timedelta(minutes=1)
MAX_TOKEN_LENGTH = 8192
GOOGLE_ISSUER = "https://accounts.google.com"
_MAX_AGE = re.compile(r"max-age=(\d+)")


class TokenRejectedError(Exception):
    """The ID token is not a valid sign-in token for this deployment. ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ProviderUnavailableError(Exception):
    """The identity provider (discovery, keys or token endpoint) could not be reached."""


class ProviderRefusedError(Exception):
    """The token endpoint refused the code (``error`` holds the OAuth error code)."""

    def __init__(self, error: str) -> None:
        super().__init__(error)
        self.error = error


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


def _http_url(value: Any) -> str:
    if not isinstance(value, str):
        raise ProviderUnavailableError("discovery document incomplete")
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.netloc:
        raise ProviderUnavailableError("discovery document incomplete")
    return value


@dataclass(frozen=True)
class ProviderMetadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str


@dataclass(frozen=True)
class VerifiedIdentity:
    """What sign-in keeps from a verified ID token."""

    issuer: str
    subject: str
    email: str
    name: str | None


@dataclass
class OidcProvider:
    """One identity provider and one sign-in client: discovery, keys and ID token checks."""

    issuer: str
    discovery_url: str
    client_id: str
    http: httpx.Client
    _metadata: ProviderMetadata | None = field(default=None, init=False)
    _metadata_until: datetime | None = field(default=None, init=False)
    _keys: dict[str, rsa.RSAPublicKey] = field(default_factory=dict, init=False)
    _keys_until: datetime | None = field(default=None, init=False)
    _keys_fetched_at: datetime | None = field(default=None, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    # --- discovery ------------------------------------------------------------------------

    def metadata(self, now: datetime) -> ProviderMetadata:
        with self._lock:
            if (
                self._metadata is None
                or self._metadata_until is None
                or now >= self._metadata_until
            ):
                self._metadata = self._discover()
                self._metadata_until = now + DISCOVERY_TTL
            return self._metadata

    def _discover(self) -> ProviderMetadata:
        try:
            response = self.http.get(self.discovery_url)
            response.raise_for_status()
            doc = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailableError(type(exc).__name__) from exc
        if not isinstance(doc, dict):
            raise ProviderUnavailableError("discovery document malformed")
        if doc.get("issuer") != self.issuer:
            # A discovery document for another issuer is a misconfiguration or a spoof.
            raise ProviderUnavailableError("discovery issuer mismatch")
        return ProviderMetadata(
            issuer=self.issuer,
            authorization_endpoint=_http_url(doc.get("authorization_endpoint")),
            token_endpoint=_http_url(doc.get("token_endpoint")),
            jwks_uri=_http_url(doc.get("jwks_uri")),
        )

    # --- the code exchange ------------------------------------------------------------------

    def exchange_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        code_verifier: str,
        client_secret: str | None,
        now: datetime,
    ) -> str:
        """Exchange the authorization code; return the ID token and nothing else.

        The access token that comes with it is dropped here: sign-in keeps no provider token
        (ADR 008). A refresh token is never asked for (no ``access_type=offline``), and if one
        came it would be dropped too."""
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self.client_id,
            "code_verifier": code_verifier,
        }
        if client_secret:
            form["client_secret"] = client_secret
        endpoint = self.metadata(now).token_endpoint
        try:
            response = self.http.post(endpoint, data=form, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(type(exc).__name__) from exc
        if response.status_code >= 500:
            raise ProviderUnavailableError(f"token endpoint {response.status_code}")
        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderUnavailableError("token response malformed") from exc
        if not isinstance(body, dict):
            raise ProviderUnavailableError("token response malformed")
        if response.status_code >= 400:
            error = body.get("error")
            raise ProviderRefusedError(error if isinstance(error, str) else "invalid_request")
        id_token = body.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise TokenRejectedError("missing_id_token")
        return id_token

    # --- ID tokens ------------------------------------------------------------------------

    def verify(self, token: str, *, nonce: str, now: datetime) -> VerifiedIdentity:
        """The identity in ``token`` if it passes every check; raises ``TokenRejectedError``."""
        if len(token) > MAX_TOKEN_LENGTH:
            raise TokenRejectedError("malformed")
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
        except (InvalidSignature, UnicodeEncodeError) as exc:
            raise TokenRejectedError("bad_signature") from exc
        return self._check_claims(claims, nonce=nonce, now=now)

    def _issuers(self) -> frozenset[str]:
        if self.issuer == GOOGLE_ISSUER:
            return frozenset({GOOGLE_ISSUER, "accounts.google.com"})
        return frozenset({self.issuer})

    def _check_claims(
        self, claims: dict[str, Any], *, nonce: str, now: datetime
    ) -> VerifiedIdentity:
        if claims.get("iss") not in self._issuers():
            raise TokenRejectedError("wrong_issuer")
        audience = claims.get("aud")
        audiences = audience if isinstance(audience, list) else [audience]
        if self.client_id not in audiences:
            raise TokenRejectedError("wrong_audience")
        azp = claims.get("azp")
        if (len(audiences) > 1 or azp is not None) and azp != self.client_id:
            raise TokenRejectedError("wrong_audience")
        stamp = now.timestamp()
        if _int(claims.get("exp")) <= stamp - LEEWAY.total_seconds():
            raise TokenRejectedError("expired")
        if _int(claims.get("iat")) > stamp + LEEWAY.total_seconds():
            raise TokenRejectedError("not_yet_valid")
        token_nonce = claims.get("nonce")
        if not isinstance(token_nonce, str) or not hmac.compare_digest(
            token_nonce.encode(), nonce.encode()
        ):
            raise TokenRejectedError("wrong_nonce")
        subject = claims.get("sub")
        if not isinstance(subject, str) or not 1 <= len(subject) <= 255:
            raise TokenRejectedError("malformed")
        email = claims.get("email")
        if not isinstance(email, str) or not 3 <= len(email) <= 320 or "@" not in email:
            raise TokenRejectedError("missing_email")
        if claims.get("email_verified") is not True:
            raise TokenRejectedError("email_unverified")
        name = claims.get("name")
        return VerifiedIdentity(
            issuer=self.issuer,  # one stored form even when Google sends the bare one
            subject=subject,
            email=email,
            name=name[:200] if isinstance(name, str) and name.strip() else None,
        )

    # --- keys -----------------------------------------------------------------------------

    def _key(self, kid: str, now: datetime) -> rsa.RSAPublicKey:
        jwks_uri = self.metadata(now).jwks_uri
        with self._lock:
            stale = self._keys_until is None or now >= self._keys_until
            if (stale or kid not in self._keys) and self._may_refetch(now):
                self._fetch_keys(jwks_uri, now)
            key = self._keys.get(kid)
        if key is None:
            raise TokenRejectedError("unknown_key")
        return key

    def _may_refetch(self, now: datetime) -> bool:
        return self._keys_fetched_at is None or now - self._keys_fetched_at >= REFETCH_AT_MOST_EVERY

    def _fetch_keys(self, jwks_uri: str, now: datetime) -> None:
        try:
            response = self.http.get(jwks_uri)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            if self._keys:
                self._keys_fetched_at = now  # keep the keys we have; ask again in a minute
                return
            raise ProviderUnavailableError(type(exc).__name__) from exc
        keys: dict[str, rsa.RSAPublicKey] = {}
        for entry in body.get("keys", []) if isinstance(body, dict) else []:
            if (
                isinstance(entry, dict)
                and entry.get("kty") == "RSA"
                and entry.get("alg", "RS256") == "RS256"
                and entry.get("use", "sig") == "sig"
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
                self._keys_fetched_at = now
                return
            raise ProviderUnavailableError("no usable keys")
        match = _MAX_AGE.search(response.headers.get("cache-control", ""))
        ttl = timedelta(seconds=int(match.group(1))) if match else KEYS_TTL
        self._keys, self._keys_fetched_at, self._keys_until = keys, now, now + ttl
