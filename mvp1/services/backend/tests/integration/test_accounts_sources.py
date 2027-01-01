"""MVP1 1: profile, sessions, source registration, forbidden sources and consent withdrawal."""

import json
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID

import pytest
from autonoetic_contracts.enums import DataClass, SourcePurpose
from autonoetic_contracts.ids import content_hash
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.auth.terms import PRODUCT_TERMS_ENV, product_terms
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import anonymous_transaction, tenant_transaction
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="acct")


def _client(database: Database) -> TestClient:
    return TestClient(
        create_app(
            settings=Settings(environment="test"), engine=database.app, clock=SimulatedClock(START)
        )
    )


@pytest.fixture
def client(database: Database, tenant: Tenant) -> Iterator[TestClient]:
    with _client(database) as c:
        assert (
            c.post(
                "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
            ).status_code
            == 204
        )
        yield c


def _enforcer_ids(database: Database, tenant: Tenant, purpose: SourcePurpose) -> set[UUID]:
    with tenant_transaction(database.app, tenant.user_id) as session:
        return PolicyEnforcer(
            session, AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)
        ).eligible_source_ids(purpose)


def _audit_actions(database: Database, tenant: Tenant) -> list[str]:
    return [
        r[0]
        for r in owner_rows(
            database,
            "SELECT action FROM audit_log WHERE user_id = :u ORDER BY seq",
            u=tenant.user_id,
        )
    ]


def _upload_source(client: TestClient) -> dict[str, object]:
    return next(s for s in client.get("/api/v1/sources").json() if s["source_type"] == "upload")


# --- profile ---------------------------------------------------------------------------------


def test_profile_read_and_update(client: TestClient, database: Database, tenant: Tenant) -> None:
    profile = client.get("/api/v1/profile").json()
    assert profile["timezone"] == "Asia/Karachi" and profile["notification_mode"] == "balanced"
    updated = client.patch(
        "/api/v1/profile",
        json={
            "timezone": "Europe/London",
            "notification_mode": "minimal",
            "quiet_hours": {"start": "22:00", "end": "07:30"},
            "language_prefs": ["en", "ur-Latn"],
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["timezone"] == "Europe/London" and body["quiet_hours"] == {
        "start": "22:00",
        "end": "07:30",
    }
    assert body["language_prefs"] == ["en", "ur-Latn"]
    assert "profile.updated" in _audit_actions(database, tenant)


@pytest.mark.parametrize(
    "patch",
    [
        {},
        {"timezone": "Mars/Olympus_Mons"},
        {"quiet_hours": {"start": "25:00", "end": "07:00"}},
        {"language_prefs": ["ur"]},  # Urdu script is out of scope (Spec §15)
        {"notification_mode": "always"},
        {"data_class": "real"},  # cannot be changed by the user
    ],
)
def test_invalid_profile_updates_are_rejected(client: TestClient, patch: dict[str, object]) -> None:
    assert client.patch("/api/v1/profile", json=patch).status_code == 422


# --- sessions --------------------------------------------------------------------------------


def test_sessions_list_revoke_one_and_revoke_others(
    database: Database, tenant: Tenant, client: TestClient
) -> None:
    with _client(database) as laptop, _client(database) as phone:
        for other in (laptop, phone):
            other.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
        sessions = client.get("/api/v1/sessions").json()
        assert len(sessions) >= 3 and sum(s["current"] for s in sessions) == 1
        laptop_id = next(s["id"] for s in laptop.get("/api/v1/sessions").json() if s["current"])
        assert client.post(f"/api/v1/sessions/{laptop_id}/revoke").status_code == 204
        assert laptop.get("/api/v1/me").status_code == 401
        assert phone.get("/api/v1/me").status_code == 200
        assert client.post("/api/v1/sessions/revoke-others").json()["revoked"] >= 1
        assert phone.get("/api/v1/me").status_code == 401
        assert client.get("/api/v1/me").status_code == 200  # the current session survives
    actions = _audit_actions(database, tenant)
    assert "session.revoked" in actions and "sessions.revoked_others" in actions


# --- source registration ---------------------------------------------------------------------


def test_upload_source_is_created_at_registration(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    upload = _upload_source(client)
    assert upload["display_name"] == "Uploaded documents"
    assert upload["permissions"] == {
        "chat": True,
        "proactive": True,
        "planning": True,
        "actions": False,
        "research_export": False,
    }
    assert upload["eligible"]["chat"] is True and upload["eligible"]["actions"] is False
    assert "source.registered" in _audit_actions(database, tenant)


# --- forbidden sources -----------------------------------------------------------------------


def test_denied_purpose_makes_a_source_ineligible(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    upload_id = str(_upload_source(client)["id"])
    assert UUID(upload_id) in _enforcer_ids(database, tenant, SourcePurpose.CHAT)
    denied = client.post(f"/api/v1/sources/{upload_id}/permissions/chat/deny").json()
    assert denied["permissions"]["chat"] is False and denied["eligible"]["chat"] is False
    assert UUID(upload_id) not in _enforcer_ids(database, tenant, SourcePurpose.CHAT)
    assert UUID(upload_id) in _enforcer_ids(
        database, tenant, SourcePurpose.PLANNING
    )  # other purposes unaffected
    client.post(f"/api/v1/sources/{upload_id}/permissions/chat/allow")
    assert UUID(upload_id) in _enforcer_ids(database, tenant, SourcePurpose.CHAT)
    assert "source.permission_changed" in _audit_actions(database, tenant)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("retrieval_blocked_reason", "permission_lost"),
        ("retrieval_blocked_reason", "deleting"),
        ("retained_data_policy", "excluded"),
        ("retained_data_policy", "delete_requested"),
    ],
)
def test_blocked_or_excluded_sources_are_never_eligible(
    database: Database, tenant: Tenant, column: str, value: str
) -> None:
    with database.owner.begin() as conn:
        conn.execute(
            text(f"UPDATE sources SET {column} = :v WHERE id = :s"),
            {"v": value, "s": tenant.source_id},
        )
    for purpose in SourcePurpose:
        assert tenant.source_id not in _enforcer_ids(database, tenant, purpose)


def test_another_users_source_is_never_eligible(
    database: Database, tenant: Tenant, client: TestClient
) -> None:
    other = make_tenant(database.app, START, label="acct-other")
    with tenant_transaction(database.app, tenant.user_id) as session:
        enforcer = PolicyEnforcer(
            session, AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)
        )
        assert enforcer.source_eligible(other.source_id, SourcePurpose.CHAT) is False
        assert other.source_id not in enforcer.eligible_source_ids(SourcePurpose.CHAT)
    response = client.post(
        "/api/v1/consents",
        json={"consent_type": f"source:{other.source_id}", "version": "1", "consent_text": "t"},
    )
    assert response.status_code == 404  # cannot consent on behalf of someone else's source


def test_withdrawn_source_consent_blocks_the_source(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    grant = client.post(
        "/api/v1/consents",
        json={
            "consent_type": f"source:{tenant.source_id}",
            "version": "1",
            "consent_text": "Calendar access v1",
        },
    )
    assert grant.status_code == 201
    assert tenant.source_id in _enforcer_ids(database, tenant, SourcePurpose.CHAT)
    client.post(f"/api/v1/consents/{grant.json()['id']}/withdraw")
    assert tenant.source_id not in _enforcer_ids(database, tenant, SourcePurpose.CHAT)
    client.post(
        "/api/v1/consents",
        json={
            "consent_type": f"source:{tenant.source_id}",
            "version": "2",
            "consent_text": "Calendar access v2",
        },
    )
    assert tenant.source_id in _enforcer_ids(database, tenant, SourcePurpose.CHAT)


# --- product consent withdrawal --------------------------------------------------------------


def test_product_consent_withdrawal_blocks_data_but_not_account_management(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    product = next(
        c for c in client.get("/api/v1/consents").json() if c["consent_type"] == "product"
    )
    assert client.post(f"/api/v1/consents/{product['id']}/withdraw").status_code == 204

    blocked = client.get("/api/v1/sources")
    assert blocked.status_code == 403 and blocked.json()["code"] == "consent_required"
    assert client.get(f"/api/v1/sources/{tenant.source_id}").status_code == 403
    assert _enforcer_ids(database, tenant, SourcePurpose.CHAT) == set()
    for path in ("/api/v1/me", "/api/v1/profile", "/api/v1/consents", "/api/v1/sessions"):
        assert client.get(path).status_code == 200, path  # account management still works

    # Only the current product terms can be accepted (REQ-4.1-01): another version or text is
    # refused, and the server records its own text.
    terms = client.get("/api/v1/terms/product").json()
    for stale in (
        {"version": "0.9"},
        {"version": terms["version"], "consent_text": "Autonoetic product terms v1.1"},
    ):
        refused = client.post("/api/v1/consents", json={"consent_type": "product", **stale})
        assert refused.status_code == 412 and refused.json()["code"] == "precondition_failed"
    assert client.get("/api/v1/sources").status_code == 403
    regrant = client.post(
        "/api/v1/consents", json={"consent_type": "product", "version": terms["version"]}
    )
    assert regrant.status_code == 201
    assert regrant.json()["version"] == terms["version"]
    assert client.get("/api/v1/sources").status_code == 200
    assert _enforcer_ids(database, tenant, SourcePurpose.CHAT)


def test_a_user_who_accepted_older_terms_accepts_the_new_version_first(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-4.1-01: the product terms are versioned. After they change (1.0 to 1.1, decisions
    2027-01-01), a user who accepted 1.0 gets consent_required on every data route, and the
    policy functions stop using their data, until they accept the current version; the server
    records 1.1 and its own text. Account routes keep working meanwhile."""
    older = tmp_path / "product-terms-1.0.json"
    older.write_text(json.dumps({"version": "1.0", "paragraphs": ["The older terms."]}))
    monkeypatch.setenv(PRODUCT_TERMS_ENV, str(older))
    tenant = make_tenant(database.app, START, label="terms")  # accepts 1.0 at registration
    monkeypatch.delenv(PRODUCT_TERMS_ENV)
    current = product_terms()
    assert current.version == "1.1"
    assert owner_rows(
        database,
        "SELECT version, withdrawn_at FROM consents WHERE user_id = :u AND consent_type = 'product'",
        u=tenant.user_id,
    ) == [("1.0", None)]

    with _client(database) as client:
        login = {"email": tenant.email, "password": PASSWORD}
        assert client.post("/api/v1/auth/login", json=login).status_code == 204
        for path in (
            "/api/v1/sources",
            f"/api/v1/sources/{tenant.source_id}",
            "/api/v1/documents",
            "/api/v1/chat/sessions",
        ):
            blocked = client.get(path)
            assert blocked.status_code == 403, path
            assert blocked.json()["code"] == "consent_required", path
        assert _enforcer_ids(database, tenant, SourcePurpose.CHAT) == set()
        for path in ("/api/v1/me", "/api/v1/profile", "/api/v1/consents", "/api/v1/sessions"):
            assert client.get(path).status_code == 200, path
        # A session with no terms version set (no tenant transaction) still counts any active
        # product consent, as before migration 0063.
        with anonymous_transaction(database.app) as session:
            session.execute(
                text("SELECT set_config('app.user_id', :u, true)"), {"u": str(tenant.user_id)}
            )
            assert session.execute(text("SELECT product_consent_active()")).scalar_one()

        terms = client.get("/api/v1/terms/product").json()
        assert terms == {"version": "1.1", "text": current.text}
        refused = client.post(
            "/api/v1/consents", json={"consent_type": "product", "version": "1.0"}
        )
        assert refused.status_code == 412 and refused.json()["code"] == "precondition_failed"
        accepted = client.post(
            "/api/v1/consents", json={"consent_type": "product", "version": terms["version"]}
        )
        assert accepted.status_code == 201 and accepted.json()["version"] == "1.1"
        assert [
            tuple(r)
            for r in owner_rows(
                database,
                "SELECT version, text_hash FROM consents WHERE user_id = :u"
                " AND consent_type = 'product' AND withdrawn_at IS NULL ORDER BY version",
                u=tenant.user_id,
            )
        ] == [("1.0", content_hash("The older terms.")), ("1.1", current.text_hash)]
        assert client.get("/api/v1/sources").status_code == 200
        assert client.get("/api/v1/documents").status_code == 200
        assert tenant.source_id in _enforcer_ids(database, tenant, SourcePurpose.CHAT)

        # Withdrawing the product terms withdraws every acceptance still active, the older too.
        assert client.post(f"/api/v1/consents/{accepted.json()['id']}/withdraw").status_code == 204
        assert owner_rows(
            database,
            "SELECT count(*) FROM consents WHERE user_id = :u AND consent_type = 'product'"
            " AND withdrawn_at IS NULL",
            u=tenant.user_id,
        ) == [(0,)]
        assert _audit_actions(database, tenant).count("consent.withdrawn") == 2
        assert client.get("/api/v1/sources").status_code == 403


def test_unknown_consent_type_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/consents", json={"consent_type": "marketing", "version": "1", "consent_text": "x"}
    )
    assert response.status_code == 422
