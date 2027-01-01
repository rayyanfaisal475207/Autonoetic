"""Accounts and sessions: registration, login, session resolution and logout.

Pre-authentication steps call SECURITY DEFINER functions (the application role cannot read
``auth_identities``). Everything after login runs in a tenant transaction.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autonoetic.auth.passwords import (
    hash_client_value,
    hash_password,
    hash_token,
    new_session_token,
    verify_password,
)
from autonoetic.auth.terms import PRODUCT, product_terms
from autonoetic.db.engine import anonymous_transaction, set_tenant, tenant_transaction
from autonoetic.db.models import AppSession
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext
from autonoetic.policy.sources import register_upload_source


class EmailTakenError(Exception):
    pass


class RealDataNotAllowedError(Exception):
    pass


@dataclass(frozen=True)
class Registration:
    email: str
    password: str
    display_name: str
    timezone: str
    data_class: DataClass = DataClass.SYNTHETIC


@dataclass(frozen=True)
class IssuedSession:
    token: str
    context: AuthContext
    expires_at: datetime


def register(
    engine: Engine, registration: Registration, *, now: datetime, allow_real_data: bool
) -> UUID:
    """Create a password account, its profile and the product-use consent in one transaction.
    The consent is to the current product terms, which the server holds (REQ-4.1-01)."""
    if registration.data_class is DataClass.REAL and not allow_real_data:
        raise RealDataNotAllowedError("real-data accounts are disabled in this environment")
    password_hash = hash_password(registration.password)
    terms = product_terms()
    user_id, identity_id = uuid7(now), uuid7(now)
    try:
        with anonymous_transaction(engine) as session:
            session.execute(
                text(
                    "SELECT auth_register_password_user(:uid, :iid, :email, :name, :tz,"
                    " :data_class, :hash, :at)"
                ),
                {
                    "uid": user_id,
                    "iid": identity_id,
                    "email": registration.email.strip(),
                    "name": registration.display_name,
                    "tz": registration.timezone,
                    "data_class": registration.data_class.value,
                    "hash": password_hash,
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
                details={"data_class": registration.data_class.value},
            )
            register_upload_source(session, user_id, now=now)
            grant_consent(
                session,
                ctx,
                consent_type=PRODUCT,
                version=terms.version,
                consent_text=terms.text,
                at=now,
            )
    except IntegrityError as exc:
        raise EmailTakenError("an account with this email already exists") from exc
    return user_id


@dataclass(frozen=True)
class LockoutPolicy:
    """Sign-in lockout (SRS REQ-4.1-05): ``max_failures`` inside ``window`` lock for ``lock``."""

    max_failures: int = 10
    window: timedelta = timedelta(minutes=15)
    lock: timedelta = timedelta(minutes=15)


def login(
    engine: Engine,
    email: str,
    password: str,
    *,
    now: datetime,
    ttl: timedelta,
    lockout: LockoutPolicy | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> IssuedSession | None:
    """Return a new session, or None.

    Unknown email, wrong password and a locked account all look the same to the caller, and
    each runs one argon2 verification, so the response does not reveal which it was.
    """
    with anonymous_transaction(engine) as session:
        user_id = check_password(
            session, email, password, now=now, lockout=lockout or LockoutPolicy(), ip=ip
        )
        if user_id is None:
            return None
        return open_session(session, user_id, now=now, ttl=ttl, ip=ip, user_agent=user_agent)


def check_password(
    session: Session,
    email: str,
    password: str,
    *,
    now: datetime,
    lockout: LockoutPolicy,
    ip: str | None = None,
) -> UUID | None:
    """The account whose password this is, or None (unknown email, wrong password, locked).

    Runs one argon2 verification whatever the outcome. A wrong password counts towards the
    sign-in lockout (REQ-4.1-05) wherever it is checked: sign-in, and reauthentication before
    linking or unlinking Google (AU1). A correct one clears the counter. Leaves the
    transaction's tenant set to the account when it returns one.
    """
    normalized = email.strip()
    row = session.execute(
        text("SELECT user_id, password_hash, locked FROM auth_login_state(:email, :now)"),
        {"email": normalized, "now": now},
    ).first()
    password_ok = verify_password(row.password_hash if row else None, password)
    if row is None:
        return None
    if row.locked:
        return None  # the lock was audited when it was set; it is not extended
    if not password_ok:
        failure = session.execute(
            text(
                "SELECT user_id, newly_locked FROM auth_record_login_failure("
                ":email, :now, :max, :window, :lock)"
            ),
            {
                "email": normalized,
                "now": now,
                "max": lockout.max_failures,
                "window": lockout.window,
                "lock": lockout.lock,
            },
        ).first()
        if failure is not None and failure.newly_locked:
            set_tenant(session, failure.user_id)
            write_audit(
                session,
                at=now,
                actor=Actor.SYSTEM,
                action="account.locked",
                user_id=failure.user_id,
                target_type="user",
                target_id=str(failure.user_id),
                ip_hash=hash_client_value(ip),
                details={"until": (now + lockout.lock).isoformat()},
            )
        return None
    user_id: UUID = row.user_id
    session.execute(text("SELECT auth_record_login_success(:uid)"), {"uid": user_id})
    set_tenant(session, user_id)
    return user_id


def open_session(
    session: Session,
    user_id: UUID,
    *,
    now: datetime,
    ttl: timedelta,
    ip: str | None = None,
    user_agent: str | None = None,
    method: str = "password",
) -> IssuedSession:
    """Create a session for ``user_id`` in a transaction whose tenant is that user, and audit
    it. ``method`` is how the user signed in (``password`` or ``google``)."""
    set_tenant(session, user_id)
    data_class = DataClass(
        session.execute(
            text("SELECT data_class FROM users WHERE id = :id"), {"id": user_id}
        ).scalar_one()
    )
    token, token_hash = new_session_token()
    app_session = AppSession(
        id=uuid7(now),
        user_id=user_id,
        token_hash=token_hash,
        created_at=now,
        last_seen_at=now,
        expires_at=now + ttl,
        ip_hash=hash_client_value(ip),
        ua_hash=hash_client_value(user_agent),
    )
    session.add(app_session)
    session.flush()
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="session.created",
        user_id=user_id,
        target_type="session",
        target_id=str(app_session.id),
        ip_hash=app_session.ip_hash,
        details={} if method == "password" else {"method": method},
    )
    return IssuedSession(token, AuthContext(user_id, app_session.id, data_class), now + ttl)


@dataclass(frozen=True)
class ResolvedSession:
    context: AuthContext
    expires_at: datetime


def resolve_session(
    engine: Engine, token: str, *, now: datetime, ttl: timedelta
) -> ResolvedSession | None:
    """Turn a session cookie into an AuthContext, or None if expired, revoked or unknown.

    Each use moves the expiry ``ttl`` ahead (sliding expiry, SRS REQ-4.1-04).
    """
    with anonymous_transaction(engine) as session:
        row = session.execute(
            text(
                "SELECT session_id, user_id, data_class, expires_at"
                " FROM auth_resolve_session(:h, :now, :ttl)"
            ),
            {"h": hash_token(token), "now": now, "ttl": ttl},
        ).first()
    if row is None:
        return None
    return ResolvedSession(
        AuthContext(row.user_id, row.session_id, DataClass(row.data_class)), row.expires_at
    )


def logout(engine: Engine, ctx: AuthContext, *, now: datetime) -> None:
    with tenant_transaction(engine, ctx.user_id) as session:
        app_session = session.scalar(select(AppSession).where(AppSession.id == ctx.session_id))
        if app_session is not None and app_session.revoked_at is None:
            app_session.revoked_at = now
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="session.revoked",
                user_id=ctx.user_id,
                target_type="session",
                target_id=str(ctx.session_id),
            )
