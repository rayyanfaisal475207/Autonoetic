"""SEC-11: the user's own activity history, ``GET /api/v1/audit-events``."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from autonoetic.api.app import create_app
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.policy.audit_events import SECURITY_ONLY, USER_VISIBLE
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="audit")


@pytest.fixture
def client(database: Database, tenant: Tenant) -> Iterator[TestClient]:
    app = create_app(
        settings=Settings(environment="test"), engine=database.app, clock=SimulatedClock(START)
    )
    with TestClient(app) as c:
        login = {"email": tenant.email, "password": PASSWORD}
        assert c.post("/api/v1/auth/login", json=login).status_code == 204
        yield c


def test_the_history_lists_the_users_own_actions_in_plain_language(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    assert client.patch("/api/v1/profile", json={"notification_mode": "minimal"}).status_code == 200
    events = client.get("/api/v1/audit-events").json()
    actions = [e["action"] for e in events["items"]]
    # Newest first: the profile change, then the consent and account from registration.
    assert actions[0] == "profile.updated"
    assert {"account.registered", "consent.granted"} <= set(actions)
    assert all(e["label"] == USER_VISIBLE[e["action"]] for e in events["items"])
    assert events["items"][0]["actor"] == "you"
    assert events["next_cursor"] is None
    # Signing in wrote session.created; it is a security record and never listed.
    written = {
        r.action
        for r in owner_rows(
            database, "SELECT action FROM audit_log WHERE user_id = :u", u=tenant.user_id
        )
    }
    assert "session.created" in written
    assert not (set(actions) & SECURITY_ONLY)
    assert set(actions) == written & set(USER_VISIBLE)
    for event in events["items"]:
        assert set(event) == {"id", "action", "label", "actor", "target_type", "target_id", "at"}


def test_the_history_is_cursor_paged(client: TestClient) -> None:
    for mode in ("minimal", "balanced", "high"):
        assert client.patch("/api/v1/profile", json={"notification_mode": mode}).status_code == 200
    seen: list[str] = []
    cursor: str | None = None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = client.get("/api/v1/audit-events", params=params).json()
        assert len(page["items"]) <= 2
        seen += [e["id"] for e in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    everything = [e["id"] for e in client.get("/api/v1/audit-events").json()["items"]]
    assert seen == everything and len(seen) >= 5
    assert [int(i) for i in seen] == sorted((int(i) for i in seen), reverse=True)
    assert client.get("/api/v1/audit-events", params={"cursor": "abc"}).status_code == 422
    assert client.get("/api/v1/audit-events", params={"limit": 101}).status_code == 422


def test_the_history_stays_readable_while_the_terms_are_withdrawn(client: TestClient) -> None:
    product = next(
        c for c in client.get("/api/v1/consents").json() if c["consent_type"] == "product"
    )
    assert client.post(f"/api/v1/consents/{product['id']}/withdraw").status_code == 204
    events = client.get("/api/v1/audit-events")
    assert events.status_code == 200
    assert events.json()["items"][0]["action"] == "consent.withdrawn"


def test_the_application_role_still_cannot_read_the_audit_log(
    database: Database, tenant: Tenant
) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(database.app, tenant.user_id) as session:
            session.execute(text("SELECT * FROM audit_log")).all()
    # Without a tenant, the reader returns nothing at all.
    with database.app.begin() as conn:
        rows = conn.execute(
            text("SELECT * FROM user_audit_events(ARRAY['account.registered'], NULL, 50)")
        ).all()
    assert rows == []


def test_the_history_needs_a_signed_in_user(database: Database) -> None:
    app = create_app(settings=Settings(environment="test"), engine=database.app)
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/audit-events").status_code == 401
