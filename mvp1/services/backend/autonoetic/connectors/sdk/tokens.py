"""Encrypted token storage and the token source used during sync.

* ``store_tokens`` runs as the API (``app_rw``) and calls ``store_oauth_tokens``: it can write
  tokens for the tenant's own account but cannot read any back.
* ``StoredTokenSource`` runs in the sync worker (``connector_rw``): it decrypts tokens, refreshes
  them shortly before expiry, and on ``invalid_grant`` marks the account ``reauth_required``
  without touching any synced data. Tokens that no configured key can decrypt (a key removed
  from ``AUTONOETIC_TOKEN_KEYS``, or a damaged row) are handled the same way, with the code
  ``token_unreadable``: only reconnecting can replace them.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

import httpx
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from autonoetic.clock import Clock
from autonoetic.connectors.sdk.accounts import mark_reauth_required
from autonoetic.connectors.sdk.crypto import DecryptionError, Keyring, token_aad
from autonoetic.connectors.sdk.errors import AuthProviderError
from autonoetic.connectors.sdk.oauth import OAuthClientConfig, refresh_access_token
from autonoetic.connectors.sdk.types import TokenSet
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import OAuthTokens

REFRESH_SKEW = timedelta(seconds=60)
TOKEN_UNREADABLE = "token_unreadable"  # noqa: S105 (an error code, not a secret)


def store_tokens(
    session: Session, account_id: UUID, tokens: TokenSet, *, keyring: Keyring, now: datetime
) -> None:
    """Encrypt and store tokens for one of the current tenant's connected accounts."""
    key_id, enc_access = keyring.encrypt(tokens.access_token, token_aad(account_id, "access"))
    enc_refresh = None
    if tokens.refresh_token:
        _, enc_refresh = keyring.encrypt(tokens.refresh_token, token_aad(account_id, "refresh"))
    session.execute(
        text(
            "SELECT store_oauth_tokens(:account, :key_id, :access, :refresh, :expires, :hint, :now)"
        ),
        {
            "account": account_id,
            "key_id": key_id,
            "access": enc_access,
            "refresh": enc_refresh,
            "expires": tokens.expires_at,
            "hint": tokens.refresh_expiry_hint,
            "now": now,
        },
    )


@dataclass(frozen=True)
class _Decrypted:
    access_token: str
    refresh_token: str | None
    access_expires_at: datetime | None


def _decrypt(row: OAuthTokens, keyring: Keyring) -> _Decrypted:
    account = row.connected_account_id
    refresh = None
    if row.enc_refresh is not None:
        refresh = keyring.decrypt(row.key_id, row.enc_refresh, token_aad(account, "refresh"))
    return _Decrypted(
        access_token=keyring.decrypt(row.key_id, row.enc_access, token_aad(account, "access")),
        refresh_token=refresh,
        access_expires_at=row.access_expires_at,
    )


class StoredTokenSource:
    """Supplies a valid access token for one connected account inside the sync worker."""

    def __init__(
        self,
        engine: Engine,
        *,
        user_id: UUID,
        account_id: UUID,
        keyring: Keyring,
        oauth: OAuthClientConfig,
        http: httpx.Client,
        clock: Clock,
    ) -> None:
        self._engine = engine
        self._user_id = user_id
        self._account_id = account_id
        self._keyring = keyring
        self._oauth = oauth
        self._http = http
        self._clock = clock

    def _load(self) -> _Decrypted:
        with tenant_transaction(self._engine, self._user_id) as session:
            row = session.get(OAuthTokens, self._account_id)
            if row is None:
                raise AuthProviderError("no_tokens", "account has no stored tokens")
            try:
                return _decrypt(row, self._keyring)
            except DecryptionError:
                pass  # marked below, in its own transaction
        self._mark_reauth_required(TOKEN_UNREADABLE)
        raise AuthProviderError(
            TOKEN_UNREADABLE, "stored tokens cannot be decrypted with the configured keys"
        )

    def access_token(self) -> str:
        tokens = self._load()
        expires = tokens.access_expires_at
        if expires is not None and expires - REFRESH_SKEW <= self._clock.now():
            return self.refresh()
        return tokens.access_token

    def refresh(self) -> str:
        tokens = self._load()
        if not tokens.refresh_token:
            self._mark_reauth_required("no_refresh_token")
            raise AuthProviderError("no_refresh_token", "reconnect the account")
        now = self._clock.now()
        try:
            fresh = refresh_access_token(self._http, self._oauth, tokens.refresh_token, now=now)
        except AuthProviderError as exc:
            self._mark_reauth_required(exc.code)
            raise
        with tenant_transaction(self._engine, self._user_id) as session:
            row = session.get(OAuthTokens, self._account_id)
            if row is None:
                raise AuthProviderError("no_tokens", "account has no stored tokens")
            key_id, enc_access = self._keyring.encrypt(
                fresh.access_token, token_aad(self._account_id, "access")
            )
            if fresh.refresh_token:  # rotation: providers may return a new refresh token
                row.enc_refresh = self._keyring.encrypt(
                    fresh.refresh_token, token_aad(self._account_id, "refresh")
                )[1]
            elif row.enc_refresh is not None and self._keyring.needs_rotation(row.key_id):
                row.enc_refresh = self._keyring.encrypt(
                    tokens.refresh_token, token_aad(self._account_id, "refresh")
                )[1]
            row.key_id, row.enc_access = key_id, enc_access
            row.access_expires_at = fresh.expires_at
            row.rotated_at = row.updated_at = now
        return fresh.access_token

    def _mark_reauth_required(self, code: str) -> None:
        with tenant_transaction(self._engine, self._user_id) as session:
            mark_reauth_required(
                session,
                user_id=self._user_id,
                account_id=self._account_id,
                code=code,
                now=self._clock.now(),
            )


@dataclass(frozen=True)
class PlainTokens:
    access_token: str
    refresh_token: str | None


def load_tokens(
    engine: Engine, user_id: UUID, account_id: UUID, keyring: Keyring
) -> PlainTokens | None:
    """Decrypt one account's tokens (sync worker role only), e.g. to revoke them."""
    with tenant_transaction(engine, user_id) as session:
        row = session.get(OAuthTokens, account_id)
        if row is None:
            return None
        plain = _decrypt(row, keyring)
    return PlainTokens(plain.access_token, plain.refresh_token)


def rotate_token_keys(engine: Engine, user_id: UUID, keyring: Keyring, *, now: datetime) -> int:
    """Re-encrypt every token of one user that still uses a non-active key."""
    rotated = 0
    with tenant_transaction(engine, user_id) as session:
        for row in session.scalars(select(OAuthTokens).with_for_update()):
            if not keyring.needs_rotation(row.key_id):
                continue
            plain = _decrypt(row, keyring)
            account = row.connected_account_id
            row.key_id, row.enc_access = keyring.encrypt(
                plain.access_token, token_aad(account, "access")
            )
            if plain.refresh_token is not None:
                row.enc_refresh = keyring.encrypt(
                    plain.refresh_token, token_aad(account, "refresh")
                )[1]
            row.rotated_at = row.updated_at = now
            rotated += 1
    return rotated


def delete_tokens(engine: Engine, user_id: UUID, account_id: UUID) -> None:
    """Remove stored tokens (every disconnect choice, after a revocation attempt)."""
    with tenant_transaction(engine, user_id) as session:
        row = session.get(OAuthTokens, account_id)
        if row is not None:
            session.delete(row)
