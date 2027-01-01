"""Accounts, sessions, consent, audit, outbox and configuration against a real database."""

import hashlib
from datetime import timedelta

import pytest
from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from autonoetic.api.app import create_app
from autonoetic.auth.service import (
    EmailTakenError,
    RealDataNotAllowedError,
    Registration,
    login,
    register,
    resolve_session,
)
from autonoetic.auth.terms import product_terms
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.outbox import add_event
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext
from autonoetic.projections.relay import relay_once
from tests.integration.helpers import PASSWORD, START, Database, make_tenant, owner_rows

pytestmark = pytest.mark.integration

TTL = timedelta(hours=1)


def _registration(email: str, data_class: DataClass = DataClass.SYNTHETIC) -> Registration:
    return Registration(
        email=email,
        password=PASSWORD,
        display_name="Sara Ahmed",
        timezone="Europe/London",
        data_class=data_class,
    )


# --- accounts and sessions ------------------------------------------------------------------


def test_register_creates_user_profile_identity_consent_and_audit(database: Database) -> None:
    user_id = register(
        database.app, _registration("sara@example.edu"), now=START, allow_real_data=False
    )
    assert (
        owner_rows(database, "SELECT data_class FROM users WHERE id = :u", u=user_id)[0][0]
        == "synthetic"
    )
    assert (
        owner_rows(database, "SELECT count(*) FROM user_profiles WHERE user_id = :u", u=user_id)[0][
            0
        ]
        == 1
    )
    identity = owner_rows(
        database, "SELECT password_hash FROM auth_identities WHERE user_id = :u", u=user_id
    )
    assert identity[0][0].startswith("$argon2id$")
    consent = owner_rows(
        database, "SELECT consent_type, text_hash FROM consents WHERE user_id = :u", u=user_id
    )
    # The server's own current terms, not text a client sent (REQ-4.1-01).
    expected = "sha256:" + hashlib.sha256(product_terms().text.encode()).hexdigest()
    assert consent == [("product", expected)]
    actions = [
        r[0]
        for r in owner_rows(
            database, "SELECT action FROM audit_log WHERE user_id = :u ORDER BY seq", u=user_id
        )
    ]
    assert actions == ["account.registered", "source.registered", "consent.granted"]


def test_duplicate_email_is_rejected_case_insensitively(database: Database) -> None:
    register(database.app, _registration("dup@example.edu"), now=START, allow_real_data=False)
    with pytest.raises(EmailTakenError):
        register(database.app, _registration("DUP@example.edu"), now=START, allow_real_data=False)


def test_real_data_accounts_need_the_real_data_gate(database: Database) -> None:
    with pytest.raises(RealDataNotAllowedError):
        register(
            database.app,
            _registration("real@example.edu", DataClass.REAL),
            now=START,
            allow_real_data=False,
        )
    assert (
        owner_rows(database, "SELECT count(*) FROM users WHERE email = 'real@example.edu'")[0][0]
        == 0
    )


def test_login_resolve_expire_and_wrong_password(database: Database) -> None:
    register(database.app, _registration("login@example.edu"), now=START, allow_real_data=False)
    assert login(database.app, "login@example.edu", "wrong password!!", now=START, ttl=TTL) is None
    assert login(database.app, "nobody@example.edu", PASSWORD, now=START, ttl=TTL) is None
    issued = login(database.app, "Login@Example.edu", PASSWORD, now=START, ttl=TTL)
    assert issued is not None
    used = START + timedelta(minutes=5)
    resolved = resolve_session(database.app, issued.token, now=used, ttl=TTL)
    assert resolved is not None and resolved.context == issued.context
    assert resolved.expires_at == used + TTL  # sliding: each use moves the expiry ahead
    still = resolve_session(database.app, issued.token, now=START + TTL, ttl=TTL)
    assert still is not None  # past the original expiry, but used since
    last_use = START + TTL
    assert resolve_session(database.app, issued.token, now=last_use + TTL, ttl=TTL) is None
    assert resolve_session(database.app, "not-a-real-token", now=START, ttl=TTL) is None
    stored = owner_rows(
        database, "SELECT token_hash FROM sessions WHERE id = :s", s=issued.context.session_id
    )
    assert stored[0][0] != issued.token  # only the hash is stored


def test_api_session_flow(database: Database) -> None:
    clock = SimulatedClock(START)
    client = TestClient(
        create_app(settings=Settings(environment="test"), engine=database.app, clock=clock)
    )
    body = {
        "email": "api@example.edu",
        "password": PASSWORD,
        "display_name": "Api User",
        "accept_product_consent": True,
        "product_consent_version": product_terms().version,
    }
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    assert client.post("/api/v1/auth/register", json=body).status_code == 409
    assert client.get("/api/v1/me").status_code == 401
    bad = client.post(
        "/api/v1/auth/login", json={"email": "api@example.edu", "password": "nope-nope-nope"}
    )
    unknown = client.post(
        "/api/v1/auth/login", json={"email": "who@example.edu", "password": "nope-nope-nope"}
    )
    assert bad.status_code == unknown.status_code == 401
    assert bad.json()["detail"] == unknown.json()["detail"]
    login_response = client.post(
        "/api/v1/auth/login", json={"email": "api@example.edu", "password": PASSWORD}
    )
    assert login_response.status_code == 204
    cookie = login_response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/api/v1/me").json()["email"] == "api@example.edu"
    consent_id = client.get("/api/v1/consents").json()[0]["id"]
    assert client.post(f"/api/v1/consents/{consent_id}/withdraw").status_code == 204
    assert client.get(f"/api/v1/consents/{consent_id}").json()["withdrawn_at"] is not None
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/me").status_code == 401


def test_weak_password_and_real_data_are_rejected_by_the_api(database: Database) -> None:
    client = TestClient(create_app(settings=Settings(environment="test"), engine=database.app))
    base = {
        "email": "weak@example.edu",
        "display_name": "Weak",
        "accept_product_consent": True,
        "product_consent_version": product_terms().version,
    }
    assert (
        client.post("/api/v1/auth/register", json={**base, "password": "short"}).status_code == 422
    )
    response = client.post(
        "/api/v1/auth/register", json={**base, "password": PASSWORD, "data_class": "real"}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "real_data_blocked"


def test_registration_refuses_common_passwords_on_the_server(database: Database) -> None:
    """REQ-4.1-02: a common password, or one with a few characters added, is refused by the
    API whatever the form checked; a long uncommon one is accepted."""
    client = TestClient(create_app(settings=Settings(environment="test"), engine=database.app))
    for i, password in enumerate(("password1234", "P@ssw0rd2024!", "qwertyqwerty", "123456789012")):
        body = {
            "email": f"common-{i}@example.edu",
            "password": password,
            "display_name": "Common",
            "accept_product_consent": True,
        }
        response = client.post("/api/v1/auth/register", json=body)
        assert response.status_code == 422, password
        assert response.json()["code"] == "validation_failed"
        assert "too common" in response.json()["detail"]
    assert owner_rows(database, "SELECT 1 FROM users WHERE email LIKE 'common-%'") == []
    ok = {
        "email": "uncommon@example.edu",
        "password": "Meeting-notes-v3!",
        "display_name": "Uncommon",
        "accept_product_consent": True,
    }
    assert client.post("/api/v1/auth/register", json=ok).status_code == 201


def test_registration_takes_the_terms_from_the_server_and_checks_the_zone(
    database: Database,
) -> None:
    """REQ-4.1-01: the terms recorded are the server's current ones; a client that showed
    another version or text is refused (412) before any account exists. The time zone must
    be an IANA zone, as on the profile."""
    client = TestClient(create_app(settings=Settings(environment="test"), engine=database.app))
    terms = client.get("/api/v1/terms/product").json()
    assert terms == {"version": product_terms().version, "text": product_terms().text}
    base = {
        "password": PASSWORD,
        "display_name": "Terms",
        "accept_product_consent": True,
        "timezone": "Asia/Karachi",
    }
    refused = [
        {"product_consent_version": "0.9"},
        {"product_consent_version": terms["version"], "product_consent_text": "other terms"},
    ]
    for i, stale in enumerate(refused):
        response = client.post(
            "/api/v1/auth/register", json={**base, "email": f"stale-{i}@example.edu", **stale}
        )
        assert response.status_code == 412 and response.json()["code"] == "precondition_failed"
    for zone in ("Mars/Olympus", "GMT+5", "../etc"):
        response = client.post(
            "/api/v1/auth/register",
            json={**base, "email": "zone@example.edu", "timezone": zone},
        )
        assert response.status_code == 422, zone
    assert owner_rows(database, "SELECT 1 FROM users WHERE email LIKE 'stale-%'") == []
    assert owner_rows(database, "SELECT 1 FROM users WHERE email = 'zone@example.edu'") == []
    created = client.post(
        "/api/v1/auth/register",
        json={**base, "email": "current@example.edu", "product_consent_version": terms["version"]},
    )
    assert created.status_code == 201
    consent = owner_rows(
        database,
        "SELECT version, text_hash FROM consents WHERE user_id = :u",
        u=created.json()["user_id"],
    )
    assert [tuple(c) for c in consent] == [(terms["version"], product_terms().text_hash)]


# --- audit ----------------------------------------------------------------------------------


def test_audit_is_insert_only_and_hash_chained(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="audit")
    with tenant_transaction(database.app, tenant.user_id) as session:
        write_audit(
            session, at=START, actor=Actor.SYSTEM, action="test.event", user_id=tenant.user_id
        )
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(database.app, tenant.user_id) as session:
            session.execute(text("SELECT * FROM audit_log")).all()
    with pytest.raises(DBAPIError, match="append-only"), database.owner.begin() as conn:
        conn.execute(text("UPDATE audit_log SET action = 'tampered'"))
    rows = owner_rows(database, "SELECT seq, prev_hash, row_hash FROM audit_log ORDER BY seq")
    assert all(len(r.row_hash) == 64 for r in rows)
    for previous, current in zip(rows, rows[1:], strict=False):
        assert current.prev_hash == previous.row_hash


def test_audit_details_must_be_ids_only(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="audit2")
    with pytest.raises(ValueError, match="IDs and codes only"):
        with tenant_transaction(database.app, tenant.user_id) as session:
            write_audit(
                session,
                at=START,
                actor=Actor.USER,
                action="x",
                user_id=tenant.user_id,
                details={"note": "x" * 200},
            )


def test_tenant_cannot_write_audit_for_another_user(database: Database) -> None:
    a = make_tenant(database.app, START, label="audit-a")
    b = make_tenant(database.app, START, label="audit-b")
    with pytest.raises(ProgrammingError, match="row-level security"):
        with tenant_transaction(database.app, a.user_id) as session:
            write_audit(session, at=START, actor=Actor.USER, action="x", user_id=b.user_id)


# --- transactional outbox -------------------------------------------------------------------


def _event(user_id, aggregate_id, version: int = 1) -> EventEnvelope:  # type: ignore[no-untyped-def]
    return EventEnvelope.create(
        event_id=uuid7(START),
        event_type=EventType.SOURCE_ITEM_CHANGED,
        user_id=user_id,
        aggregate_type="consent",
        aggregate_id=aggregate_id,
        aggregate_version=version,
        occurred_at=START,
    )


def test_outbox_event_commits_and_rolls_back_with_the_canonical_write(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="outbox")
    ctx = AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)

    class BoomError(Exception):
        pass

    with pytest.raises(BoomError):
        with tenant_transaction(database.app, tenant.user_id) as session:
            consent = grant_consent(
                session,
                ctx,
                consent_type="research_participation",
                version="1",
                consent_text="t",
                at=START,
            )
            add_event(session, _event(tenant.user_id, consent.id), created_at=START)
            raise BoomError
    assert (
        owner_rows(
            database,
            "SELECT count(*) FROM consents WHERE user_id = :u AND consent_type = 'research_participation'",
            u=tenant.user_id,
        )[0][0]
        == 0
    )
    assert (
        owner_rows(
            database, "SELECT count(*) FROM outbox_events WHERE user_id = :u", u=tenant.user_id
        )[0][0]
        == 0
    )

    with tenant_transaction(database.app, tenant.user_id) as session:
        consent = grant_consent(
            session,
            ctx,
            consent_type="research_participation",
            version="1",
            consent_text="t",
            at=START,
        )
        add_event(session, _event(tenant.user_id, consent.id), created_at=START)
    assert (
        owner_rows(
            database, "SELECT count(*) FROM outbox_events WHERE aggregate_id = :a", a=consent.id
        )[0][0]
        == 1
    )


def test_outbox_rejects_events_for_another_tenant(database: Database) -> None:
    a = make_tenant(database.app, START, label="ob-a")
    b = make_tenant(database.app, START, label="ob-b")
    with pytest.raises(ProgrammingError, match="row-level security"):
        with tenant_transaction(database.app, a.user_id) as session:
            add_event(session, _event(b.user_id, b.source_id), created_at=START)


def test_relay_publishes_every_tenant_once_and_records_failures(database: Database) -> None:
    a = make_tenant(database.app, START, label="relay-a")
    b = make_tenant(database.app, START, label="relay-b")
    for tenant in (a, b):
        with tenant_transaction(database.app, tenant.user_id) as session:
            add_event(session, _event(tenant.user_id, tenant.source_id, 3), created_at=START)
    seen: list[EventEnvelope] = []
    fail_for = {b.source_id}

    def publish(event: EventEnvelope) -> None:
        if event.aggregate_id in fail_for:
            raise RuntimeError("queue unavailable")
        seen.append(event)

    later = START + timedelta(seconds=1)
    first = relay_once(database.relay, publish, now=later, limit=1000)
    assert {e.user_id for e in seen} >= {a.user_id}
    assert first.failed >= 1
    failed = owner_rows(
        database,
        "SELECT publish_attempts, last_error, published_at FROM outbox_events WHERE aggregate_id = :a",
        a=b.source_id,
    )[0]
    assert (
        failed.publish_attempts == 1
        and "queue unavailable" in failed.last_error
        and failed.published_at is None
    )

    fail_for.clear()
    seen.clear()
    relay_once(database.relay, publish, now=later, limit=1000)
    assert b.user_id in {e.user_id for e in seen}
    assert a.user_id not in {e.user_id for e in seen}  # already published, not sent again
    assert (
        owner_rows(database, "SELECT count(*) FROM outbox_events WHERE published_at IS NULL")[0][0]
        == 0
    )


def test_relay_role_cannot_read_user_tables(database: Database) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        with database.relay.connect() as conn:
            conn.execute(text("SELECT * FROM users")).all()


# --- configuration --------------------------------------------------------------------------


def test_frozen_config_cannot_change(database: Database) -> None:
    with database.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO config_versions (id, content, content_hash, created_by, created_at, frozen, frozen_at)"
                " VALUES ('cfg_test_frozen', '{}', 'h', 'test', now(), true, now())"
            )
        )
    with pytest.raises(DBAPIError, match="frozen"):
        with database.owner.begin() as conn:
            conn.execute(
                text(
                    "UPDATE config_versions SET content = '{\"x\": 1}' WHERE id = 'cfg_test_frozen'"
                )
            )
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(
            database.app, make_tenant(database.app, START, label="cfg").user_id
        ) as session:
            session.execute(text("UPDATE config_versions SET created_by = 'x'"))
