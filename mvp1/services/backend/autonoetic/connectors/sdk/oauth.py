"""OAuth 2.0 authorization code flow with PKCE (RFC 7636, S256).

* ``begin_authorization`` stores a one-time attempt: the SHA-256 of ``state`` and the encrypted
  ``code_verifier``, tied to the signed-in user and expiring after ten minutes.
* ``complete_authorization`` accepts a callback only for an unexpired, unused attempt of the
  same user (RLS hides other users' attempts), marks it used before exchanging the code, and
  sends the verifier so a stolen code alone is useless.

The provider endpoints come from configuration, so tests point them at the mock provider.
"""

import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from autonoetic_contracts.ids import uuid7
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.connectors.sdk.crypto import Keyring, pending_aad
from autonoetic.connectors.sdk.errors import (
    AuthProviderError,
    MalformedResponseError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.types import AuthRedirect, TokenSet
from autonoetic.db.models import OAuthPending
from autonoetic.policy.context import AuthContext

PENDING_TTL = timedelta(minutes=10)


class OAuthStateError(Exception):
    """Unknown, reused, expired or foreign authorization state."""


@dataclass(frozen=True)
class OAuthClientConfig:
    provider: str  # connected_accounts.provider: google | github | atlassian
    client_id: str
    client_secret: SecretStr | None
    authorize_url: str
    token_url: str
    revoke_url: str | None
    redirect_uri: str
    extra_authorize_params: tuple[tuple[str, str], ...] = (
        ("access_type", "offline"),
        ("include_granted_scopes", "true"),
        ("prompt", "consent"),
    )


def pkce_pair() -> tuple[str, str]:
    """Return ``(code_verifier, code_challenge)``. The verifier is 86 URL-safe characters."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def _state_hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def begin_authorization(
    session: Session,
    ctx: AuthContext,
    config: OAuthClientConfig,
    scopes: list[str],
    *,
    keyring: Keyring,
    now: datetime,
) -> AuthRedirect:
    """Record a PKCE attempt in the caller's tenant transaction and return the consent URL."""
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(32)
    pending_id = uuid7(now)
    key_id, enc_verifier = keyring.encrypt(verifier, pending_aad(pending_id))
    session.add(
        OAuthPending(
            id=pending_id,
            user_id=ctx.user_id,
            provider=config.provider,
            state_hash=_state_hash(state),
            key_id=key_id,
            enc_verifier=enc_verifier,
            redirect_uri=config.redirect_uri,
            scopes=scopes,
            created_at=now,
            expires_at=now + PENDING_TTL,
        )
    )
    session.flush()
    params = [
        ("response_type", "code"),
        ("client_id", config.client_id),
        ("redirect_uri", config.redirect_uri),
        ("scope", " ".join(scopes)),
        ("state", state),
        ("code_challenge", challenge),
        ("code_challenge_method", "S256"),
        *config.extra_authorize_params,
    ]
    return AuthRedirect(url=f"{config.authorize_url}?{urlencode(params)}", state=state)


def requested_scopes(session: Session, *, state: str) -> list[str] | None:
    """The scopes an authorization attempt asked for, read before it is completed (None for an
    unknown state). With incremental consent the answer lists every scope granted so far, so the
    request is the only way to tell which new scope the user was asked for."""
    pending = session.scalar(
        select(OAuthPending).where(OAuthPending.state_hash == _state_hash(state))
    )
    return list(pending.scopes) if pending is not None else None


def complete_authorization(
    session: Session,
    config: OAuthClientConfig,
    *,
    code: str,
    state: str,
    keyring: Keyring,
    http: httpx.Client,
    now: datetime,
) -> TokenSet:
    """Validate the callback and exchange the code for tokens."""
    pending = session.scalar(
        select(OAuthPending).where(OAuthPending.state_hash == _state_hash(state)).with_for_update()
    )
    if pending is None or pending.provider != config.provider:
        raise OAuthStateError("unknown authorization state")
    if pending.consumed_at is not None:
        raise OAuthStateError("authorization state was already used")
    if pending.expires_at <= now:
        raise OAuthStateError("authorization state expired")
    pending.consumed_at = now  # single use, even if the exchange below fails
    session.flush()
    verifier = keyring.decrypt(pending.key_id, pending.enc_verifier, pending_aad(pending.id))
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": pending.redirect_uri,
        "client_id": config.client_id,
        "code_verifier": verifier,
    }
    if config.client_secret is not None:
        form["client_secret"] = config.client_secret.get_secret_value()
    return _token_request(http, config.token_url, form, now=now, default_scopes=pending.scopes)


def refresh_access_token(
    http: httpx.Client, config: OAuthClientConfig, refresh_token: str, *, now: datetime
) -> TokenSet:
    form = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": config.client_id,
    }
    if config.client_secret is not None:
        form["client_secret"] = config.client_secret.get_secret_value()
    return _token_request(http, config.token_url, form, now=now, default_scopes=[])


def revoke_token(http: httpx.Client, config: OAuthClientConfig, token: str) -> bool:
    """Best-effort revocation. Returns False if the provider could not be reached or refused."""
    if config.revoke_url is None:
        return False
    try:
        response = http.post(config.revoke_url, data={"token": token})
    except httpx.HTTPError:
        return False
    return response.status_code == 200


def _token_request(
    http: httpx.Client, url: str, form: dict[str, str], *, now: datetime, default_scopes: list[str]
) -> TokenSet:
    try:
        response = http.post(url, data=form, headers={"Accept": "application/json"})
    except httpx.TimeoutException as exc:
        raise RetryableProviderError("timeout", "token endpoint timed out") from exc
    except httpx.TransportError as exc:
        raise RetryableProviderError("transport_error", str(exc)) from exc
    try:
        body: dict[str, Any] = response.json()
    except ValueError as exc:
        raise MalformedResponseError("malformed_token_response") from exc
    if response.status_code >= 500 or response.status_code == 429:
        raise RetryableProviderError(f"token_http_{response.status_code}")
    if response.status_code != 200:
        error = str(body.get("error", "token_error"))
        # invalid_grant: expired, revoked or reused code/refresh token -> user must reconnect.
        raise AuthProviderError(error, f"token endpoint refused: {error}")
    access = body.get("access_token")
    if not isinstance(access, str) or not access:
        raise MalformedResponseError("malformed_token_response", "no access_token")
    expires_in = body.get("expires_in")
    refresh_expires_in = body.get("refresh_token_expires_in")
    scope = body.get("scope")
    return TokenSet(
        access_token=access,
        refresh_token=body.get("refresh_token"),
        expires_at=now + timedelta(seconds=int(expires_in)) if expires_in else None,
        scopes=tuple(scope.split()) if isinstance(scope, str) else tuple(default_scopes),
        refresh_expiry_hint=(
            now + timedelta(seconds=int(refresh_expires_in)) if refresh_expires_in else None
        ),
    )
