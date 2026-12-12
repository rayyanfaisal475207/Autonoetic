"""Google Sign-In, separate from connector authorization (AU1, REQ-4.1-15, ADR 008).

The flow (OpenID Connect authorization code with PKCE):

1. ``start``: a random ``state``, ``nonce`` and PKCE verifier are sealed (AES-256-GCM) into a
   short-lived HttpOnly cookie scoped to ``/api/v1/auth/google``, and the browser is sent to
   the provider with the S256 challenge and the ``openid email profile`` scopes only. Never
   ``access_type=offline`` or ``include_granted_scopes``: sign-in must not pick up a Calendar,
   Drive or Gmail grant the user gave the connector client.
2. ``complete``: the web app's callback page posts ``code`` and ``state``. ``state`` must match
   the cookie (so a code minted in another browser is refused: login CSRF), the code is
   exchanged with the verifier, and the ID token is checked (``autonoetic.auth.oidc``: issuer,
   audience, expiry, signature, nonce, ``email_verified``). Only the ID token is used; the
   provider's access token is dropped and no token is ever stored.
3. The verified identity then:
   * signs in the account it is linked to;
   * or, for a new person, waits (sealed in a second cookie) for the same product-terms screen
     as email sign-up, then creates the account (``register``);
   * or, when an account with that email already exists, waits for that account's password:
     an existing account is linked only after reauthentication, never by email alone
     (``link_with_password``);
   * or, when the flow was started from Settings (``link``, which itself needs the password),
     is linked to the signed-in account.

Nothing here touches ``connected_accounts``, ``sources`` (beyond the upload source every new
account gets) or ``secrets.oauth_tokens``: Calendar, Drive and Gmail still start from Sources
with their own consent.
"""

import base64
import binascii
import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import httpx
from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.ids import uuid7
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autonoetic.auth.oidc import OidcProvider, VerifiedIdentity
from autonoetic.auth.passwords import hash_client_value
from autonoetic.auth.service import (
    EmailTakenError,
    IssuedSession,
    LockoutPolicy,
    RealDataNotAllowedError,
    check_password,
    open_session,
)
from autonoetic.config import Settings
from autonoetic.db.engine import anonymous_transaction, set_tenant, tenant_transaction
from autonoetic.db.models import GoogleIdentity, User
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext
from autonoetic.policy.sources import register_upload_source

SIGN_IN_SCOPES = ("openid", "email", "profile")
FLOW_COOKIE = "autonoetic_google_flow"
PENDING_COOKIE = "autonoetic_google_pending"
COOKIE_PATH = "/api/v1/auth/google"
FLOW_TTL = timedelta(minutes=10)
PENDING_TTL = timedelta(minutes=15)
MAX_NEXT_LENGTH = 512


class Intent(StrEnum):
    SIGN_IN = "sign_in"
    LINK = "link"  # started from Settings by a signed-in user who reauthenticated


class Outcome(StrEnum):
    SIGNED_IN = "signed_in"
    LINKED = "linked"
    SIGNUP_REQUIRED = "signup_required"  # new person: accept the product terms first
    LINK_REQUIRED = "link_required"  # the email has an account: its password first


class PendingKind(StrEnum):
    SIGNUP = "signup"
    LINK = "link"


class FlowError(Exception):
    """The sign-in attempt can't be completed: no, expired or tampered cookie, or a state
    that doesn't match. ``code`` says which (audited, never shown in detail)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class AlreadyLinkedError(Exception):
    """This account already has a Google identity, or this Google account is linked to
    another Autonoetic account."""


class NoPasswordError(Exception):
    """Unlinking would leave the account with no way to sign in."""


def safe_next(value: str | None) -> str:
    """Only same-site paths are followed after sign-in (no open redirects)."""
    if (
        value
        and len(value) <= MAX_NEXT_LENGTH
        and value.startswith("/")
        and not value.startswith("//")
        and not value.startswith("/\\")
    ):
        return value
    return "/"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def flow_key(spec: str) -> bytes:
    """Decode ``AUTONOETIC_GOOGLE_SIGNIN_FLOW_KEY`` (base64url, 32 bytes)."""
    try:
        key = _unb64(spec.strip())
    except (binascii.Error, ValueError) as exc:
        raise ValueError("the Google Sign-In flow key is not base64url") from exc
    if len(key) != 32:
        raise ValueError("the Google Sign-In flow key must be 32 bytes")
    return key


class CookieSealer:
    """AES-256-GCM sealed, expiring cookie values. The purpose is authenticated data, so a
    value sealed for one cookie can't be replayed as the other."""

    def __init__(self, key: bytes) -> None:
        self._aead = AESGCM(key)

    def seal(self, purpose: str, payload: dict[str, Any], *, now: datetime, ttl: timedelta) -> str:
        body = json.dumps(
            {**payload, "exp": int((now + ttl).timestamp())}, separators=(",", ":")
        ).encode()
        nonce = secrets.token_bytes(12)
        return _b64(nonce + self._aead.encrypt(nonce, body, purpose.encode()))

    def open(self, purpose: str, value: str | None, *, now: datetime) -> dict[str, Any] | None:
        """The payload, or None when missing, tampered with, sealed for another purpose or
        expired."""
        if not value or len(value) > 4096:
            return None
        try:
            raw = _unb64(value)
            body = self._aead.decrypt(raw[:12], raw[12:], purpose.encode())
            payload = json.loads(body)
        except (binascii.Error, ValueError, InvalidTag):
            return None
        if not isinstance(payload, dict) or not isinstance(payload.get("exp"), int):
            return None
        if payload["exp"] <= now.timestamp():
            return None
        return payload


@dataclass(frozen=True)
class Flow:
    intent: Intent
    user_id: UUID | None  # the signed-in user, for Intent.LINK
    next_path: str


def _pkce_challenge(verifier: str) -> str:
    return _b64(hashlib.sha256(verifier.encode("ascii")).digest())


@dataclass
class GoogleSignIn:
    """The sign-in client: provider, cookie sealing and the redirect back to the web app."""

    provider: OidcProvider
    sealer: CookieSealer
    redirect_uri: str
    client_secret: str | None

    def start(
        self,
        intent: Intent,
        *,
        now: datetime,
        user_id: UUID | None = None,
        next_path: str | None = None,
    ) -> tuple[str, str]:
        """The provider's authorization URL and the sealed flow cookie value."""
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)  # 64 characters (RFC 7636: 43 to 128)
        authorize = self.provider.metadata(now).authorization_endpoint
        params = {
            "client_id": self.provider.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": " ".join(SIGN_IN_SCOPES),
            "state": state,
            "nonce": nonce,
            "code_challenge": _pkce_challenge(verifier),
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        cookie = self.sealer.seal(
            FLOW_COOKIE,
            {
                "intent": intent.value,
                "state": state,
                "nonce": nonce,
                "verifier": verifier,
                "uid": str(user_id) if user_id else None,
                "next": safe_next(next_path),
            },
            now=now,
            ttl=FLOW_TTL,
        )
        separator = "&" if "?" in authorize else "?"
        return f"{authorize}{separator}{urlencode(params)}", cookie

    def complete(
        self, flow_cookie: str | None, *, code: str, state: str, now: datetime
    ) -> tuple[Flow, VerifiedIdentity]:
        """Check ``state`` against the flow cookie, exchange the code and verify the ID token.

        Raises ``FlowError``, ``TokenRejectedError``, ``ProviderRefusedError`` or
        ``ProviderUnavailableError``."""
        payload = self.sealer.open(FLOW_COOKIE, flow_cookie, now=now)
        if payload is None:
            raise FlowError("flow_missing" if not flow_cookie else "flow_invalid")
        expected = payload.get("state")
        if not isinstance(expected, str) or not secrets.compare_digest(
            expected.encode(), state.encode()
        ):
            raise FlowError("state_mismatch")
        try:
            intent = Intent(str(payload.get("intent")))
            uid = UUID(payload["uid"]) if payload.get("uid") else None
        except (ValueError, TypeError) as exc:
            raise FlowError("flow_invalid") from exc
        if intent is Intent.LINK and uid is None:
            raise FlowError("flow_invalid")
        id_token = self.provider.exchange_code(
            code=code,
            redirect_uri=self.redirect_uri,
            code_verifier=str(payload.get("verifier", "")),
            client_secret=self.client_secret,
            now=now,
        )
        identity = self.provider.verify(id_token, nonce=str(payload.get("nonce", "")), now=now)
        return Flow(intent, uid, safe_next(payload.get("next"))), identity

    def seal_pending(self, kind: PendingKind, identity: VerifiedIdentity, *, now: datetime) -> str:
        return self.sealer.seal(
            PENDING_COOKIE,
            {
                "kind": kind.value,
                "iss": identity.issuer,
                "sub": identity.subject,
                "email": identity.email,
                "name": identity.name,
            },
            now=now,
            ttl=PENDING_TTL,
        )

    def open_pending(
        self, value: str | None, kind: PendingKind, *, now: datetime
    ) -> VerifiedIdentity | None:
        payload = self.sealer.open(PENDING_COOKIE, value, now=now)
        if payload is None or payload.get("kind") != kind.value:
            return None
        if payload.get("iss") != self.provider.issuer:
            return None  # sealed for another provider configuration
        subject, email, name = payload.get("sub"), payload.get("email"), payload.get("name")
        if not isinstance(subject, str) or not isinstance(email, str):
            return None
        return VerifiedIdentity(
            issuer=self.provider.issuer,
            subject=subject,
            email=email,
            name=name if isinstance(name, str) else None,
        )


def google_signin_from(settings: Settings, http: httpx.Client | None = None) -> GoogleSignIn | None:
    """The sign-in client from settings, or None when Google Sign-In isn't configured."""
    if not settings.google_signin_client_id:
        return None
    configured = settings.google_signin_flow_key
    if configured is not None and configured.get_secret_value().strip():
        key = flow_key(configured.get_secret_value())
    elif settings.environment in ("local", "test"):
        key = secrets.token_bytes(32)  # one process only; settings require a key elsewhere
    else:
        raise ValueError("set AUTONOETIC_GOOGLE_SIGNIN_FLOW_KEY to enable Google Sign-In")
    issuer = settings.google_signin_issuer.rstrip("/")
    secret = settings.google_signin_client_secret
    return GoogleSignIn(
        provider=OidcProvider(
            issuer=issuer,
            discovery_url=settings.google_signin_discovery_url
            or f"{issuer}/.well-known/openid-configuration",
            client_id=settings.google_signin_client_id,
            http=http or httpx.Client(timeout=settings.provider_timeout_s),
        ),
        sealer=CookieSealer(key),
        redirect_uri=settings.google_signin_redirect_uri,
        client_secret=secret.get_secret_value() if secret else None,
    )


# --- accounts ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class SignInResult:
    outcome: Outcome
    session: IssuedSession | None = None


def sign_in(
    engine: Engine,
    identity: VerifiedIdentity,
    *,
    now: datetime,
    ttl: timedelta,
    ip: str | None = None,
    user_agent: str | None = None,
) -> SignInResult:
    """Sign in the account this Google identity is linked to; otherwise say what is needed."""
    with anonymous_transaction(engine) as session:
        row = session.execute(
            text("SELECT user_id FROM auth_google_lookup(:iss, :sub)"),
            {"iss": identity.issuer, "sub": identity.subject},
        ).first()
        if row is not None:
            set_tenant(session, row.user_id)
            linked = session.scalar(select(GoogleIdentity))
            if linked is not None:
                linked.email = identity.email
                linked.last_sign_in_at = now
            issued = open_session(
                session,
                row.user_id,
                now=now,
                ttl=ttl,
                ip=ip,
                user_agent=user_agent,
                method="google",
            )
            return SignInResult(Outcome.SIGNED_IN, issued)
        # An account with this email exists (it has a password): link only after its password.
        existing = session.execute(
            text("SELECT user_id FROM auth_login_state(:email, :now)"),
            {"email": identity.email.strip(), "now": now},
        ).first()
    return SignInResult(Outcome.LINK_REQUIRED if existing else Outcome.SIGNUP_REQUIRED)


def _link(
    session: Session, user_id: UUID, identity: VerifiedIdentity, *, now: datetime, ip: str | None
) -> GoogleIdentity:
    """Link in a transaction whose tenant is ``user_id``; audit it."""
    if session.scalar(select(GoogleIdentity)) is not None:
        raise AlreadyLinkedError("this account already has a linked Google account")
    owner = session.execute(
        text("SELECT user_id FROM auth_google_lookup(:iss, :sub)"),
        {"iss": identity.issuer, "sub": identity.subject},
    ).first()
    if owner is not None:
        raise AlreadyLinkedError("this Google account is linked to another account")
    linked = GoogleIdentity(
        id=uuid7(now),
        user_id=user_id,
        issuer=identity.issuer,
        subject=identity.subject,
        email=identity.email,
        email_verified=True,
        linked_at=now,
    )
    session.add(linked)
    session.flush()
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="identity.google_linked",
        user_id=user_id,
        target_type="google_identity",
        target_id=str(linked.id),
        ip_hash=hash_client_value(ip),
    )
    return linked


@dataclass(frozen=True)
class GoogleRegistration:
    display_name: str
    timezone: str
    product_consent_version: str
    product_consent_text: str
    data_class: DataClass = DataClass.SYNTHETIC


def register(
    engine: Engine,
    identity: VerifiedIdentity,
    registration: GoogleRegistration,
    *,
    now: datetime,
    ttl: timedelta,
    allow_real_data: bool,
    ip: str | None = None,
    user_agent: str | None = None,
) -> IssuedSession:
    """Create an account for a new Google identity, after the product terms (REQ-4.1-01), and
    sign it in. The account has no password; the email is Google's verified one."""
    if registration.data_class is DataClass.REAL and not allow_real_data:
        raise RealDataNotAllowedError("real-data accounts are disabled in this environment")
    user_id, identity_id = uuid7(now), uuid7(now)
    try:
        with anonymous_transaction(engine) as session:
            session.execute(
                text(
                    "SELECT auth_register_google_user(:uid, :iid, :email, :name, :tz,"
                    " :data_class, :iss, :sub, :at)"
                ),
                {
                    "uid": user_id,
                    "iid": identity_id,
                    "email": identity.email.strip(),
                    "name": registration.display_name,
                    "tz": registration.timezone,
                    "data_class": registration.data_class.value,
                    "iss": identity.issuer,
                    "sub": identity.subject,
                    "at": now,
                },
            )
            set_tenant(session, user_id)
            ctx = AuthContext(user_id, user_id, registration.data_class)
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="account.registered",
                user_id=user_id,
                target_type="user",
                target_id=str(user_id),
                details={"data_class": registration.data_class.value, "method": "google"},
            )
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="identity.google_linked",
                user_id=user_id,
                target_type="google_identity",
                target_id=str(identity_id),
                ip_hash=hash_client_value(ip),
            )
            register_upload_source(session, user_id, now=now)
            grant_consent(
                session,
                ctx,
                consent_type="product",
                version=registration.product_consent_version,
                consent_text=registration.product_consent_text,
                at=now,
            )
            issued = open_session(
                session,
                user_id,
                now=now,
                ttl=ttl,
                ip=ip,
                user_agent=user_agent,
                method="google",
            )
    except IntegrityError as exc:
        # The email has an account, or this Google identity was registered meanwhile.
        raise EmailTakenError("an account with this email already exists") from exc
    return issued


def link_with_password(
    engine: Engine,
    identity: VerifiedIdentity,
    password: str,
    *,
    now: datetime,
    ttl: timedelta,
    lockout: LockoutPolicy,
    ip: str | None = None,
    user_agent: str | None = None,
) -> IssuedSession | None:
    """Link the Google identity to the existing account with its email, after that account's
    password (reauthentication), and sign it in. None for a wrong password or a locked
    account (the failure counts towards the sign-in lockout)."""
    try:
        with anonymous_transaction(engine) as session:
            user_id = check_password(
                session, identity.email, password, now=now, lockout=lockout, ip=ip
            )
            if user_id is None:
                return None
            linked = _link(session, user_id, identity, now=now, ip=ip)
            linked.last_sign_in_at = now
            return open_session(
                session,
                user_id,
                now=now,
                ttl=ttl,
                ip=ip,
                user_agent=user_agent,
                method="google",
            )
    except IntegrityError as exc:
        raise AlreadyLinkedError("this Google account is already linked") from exc


def link_signed_in(
    engine: Engine,
    ctx: AuthContext,
    identity: VerifiedIdentity,
    *,
    now: datetime,
    ip: str | None = None,
) -> None:
    """Link the Google identity to the signed-in account (Settings; reauthenticated at start)."""
    try:
        with tenant_transaction(engine, ctx.user_id) as session:
            _link(session, ctx.user_id, identity, now=now, ip=ip)
    except IntegrityError as exc:
        raise AlreadyLinkedError("this Google account is already linked") from exc


def reauthenticate(
    engine: Engine,
    ctx: AuthContext,
    password: str,
    *,
    now: datetime,
    lockout: LockoutPolicy,
    ip: str | None = None,
) -> bool:
    """Whether ``password`` is the signed-in account's own password (counts towards the
    lockout when it isn't). False for an account without a password."""
    with tenant_transaction(engine, ctx.user_id) as session:
        email = session.scalar(select(User.email))
    if email is None:
        return False
    with anonymous_transaction(engine) as session:
        user_id = check_password(session, email, password, now=now, lockout=lockout, ip=ip)
    return user_id == ctx.user_id


@dataclass(frozen=True)
class SignInMethods:
    password_set: bool
    google: list[GoogleIdentity]


def sign_in_methods(engine: Engine, ctx: AuthContext) -> SignInMethods:
    with tenant_transaction(engine, ctx.user_id) as session:
        password_set = bool(session.execute(text("SELECT auth_password_set()")).scalar_one())
        google = list(session.scalars(select(GoogleIdentity).order_by(GoogleIdentity.linked_at)))
        session.expunge_all()
    return SignInMethods(password_set, google)


def has_google_identity(engine: Engine, ctx: AuthContext) -> bool:
    with tenant_transaction(engine, ctx.user_id) as session:
        return session.scalar(select(GoogleIdentity.id)) is not None


def find_identity(engine: Engine, ctx: AuthContext, identity_id: UUID) -> tuple[bool, bool]:
    """(the identity is the caller's, the caller has a password)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        mine = session.get(GoogleIdentity, identity_id) is not None
        password_set = bool(session.execute(text("SELECT auth_password_set()")).scalar_one())
    return mine, password_set


def unlink(
    engine: Engine, ctx: AuthContext, identity_id: UUID, *, now: datetime, ip: str | None = None
) -> bool:
    """Remove the caller's Google identity (the caller has reauthenticated and has a password).
    False when it is no longer there."""
    with tenant_transaction(engine, ctx.user_id) as session:
        if not session.execute(text("SELECT auth_password_set()")).scalar_one():
            raise NoPasswordError("set a password before unlinking Google")
        linked = session.get(GoogleIdentity, identity_id)
        if linked is None:
            return False
        session.delete(linked)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="identity.google_unlinked",
            user_id=ctx.user_id,
            target_type="google_identity",
            target_id=str(identity_id),
            ip_hash=hash_client_value(ip),
        )
    return True


def audit_rejection(
    engine: Engine, reason: str, *, now: datetime, user_id: UUID | None, ip: str | None
) -> None:
    """Record a refused sign-in attempt: the reason code only, never the token or email."""
    with anonymous_transaction(engine) as session:
        if user_id is not None:
            set_tenant(session, user_id)
        write_audit(
            session,
            at=now,
            actor=Actor.SYSTEM,
            action="auth.google_rejected",
            user_id=user_id,
            details={"reason": reason[:64]},
            ip_hash=hash_client_value(ip),
        )
