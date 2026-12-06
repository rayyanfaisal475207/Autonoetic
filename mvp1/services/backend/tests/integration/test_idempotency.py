"""MC1: creating requests replay by Idempotency-Key for 24 hours (SRS SEC-09, TC-SEC-03)."""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autonoetic.api.app import create_app
from autonoetic.api.idempotency import _claim
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.ingestion.objects import FilesystemObjectStore
from tests.docs_fixtures import text_pdf
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

CONSENT = {"consent_type": "research_participation", "version": "1.0", "consent_text": "Research."}


class Env:
    def __init__(self, database: Database, objects: Path) -> None:
        self.db = database
        self.clock = SimulatedClock(START)
        self.app = create_app(
            settings=Settings(environment="test"),
            engine=database.app,
            clock=self.clock,
            object_store=FilesystemObjectStore(objects),
        )

    def client(self, tenant: Tenant) -> TestClient:
        client = TestClient(self.app)
        login = client.post(
            "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
        )
        assert login.status_code == 204
        return client


@pytest.fixture
def env(database: Database, tmp_path: Path) -> Env:
    return Env(database, tmp_path / "objects")


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="idem")


@pytest.fixture
def client(env: Env, tenant: Tenant) -> Iterator[TestClient]:
    with env.client(tenant) as c:
        yield c


def _sessions(db: Database, tenant: Tenant) -> int:
    return int(
        owner_rows(db, "SELECT count(*) FROM chat_sessions WHERE user_id = :u", u=tenant.user_id)[
            0
        ][0]
    )


def test_a_repeated_request_gets_the_stored_response_and_changes_nothing(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    key = {"Idempotency-Key": "create-session-1"}
    first = client.post("/api/v1/chat/sessions", json={}, headers=key)
    again = client.post("/api/v1/chat/sessions", json={}, headers=key)
    assert first.status_code == again.status_code == 201
    assert again.json() == first.json()
    assert again.headers["idempotent-replayed"] == "true"
    assert "idempotent-replayed" not in first.headers
    assert again.headers["content-type"] == first.headers["content-type"]
    assert _sessions(database, tenant) == 1


def test_the_same_key_for_a_different_request_is_refused(client: TestClient) -> None:
    key = {"Idempotency-Key": "reused"}
    assert client.post("/api/v1/consents", json=CONSENT, headers=key).status_code == 201
    other_body = client.post("/api/v1/consents", json={**CONSENT, "version": "2.0"}, headers=key)
    assert other_body.status_code == 422
    assert other_body.json()["code"] == "idempotency_key_reused"
    other_route = client.post("/api/v1/chat/sessions", json={}, headers=key)
    assert other_route.status_code == 422


def test_a_failed_request_releases_the_key(client: TestClient) -> None:
    key = {"Idempotency-Key": "first-try-fails"}
    bad = client.post("/api/v1/consents", json={"consent_type": "research"}, headers=key)
    assert bad.status_code == 422 and bad.json()["code"] == "validation_failed"
    # a corrected retry with the same key runs (the failure stored nothing)
    assert client.post("/api/v1/consents", json=CONSENT, headers=key).status_code == 201


def test_keys_expire_after_24_hours(
    env: Env, client: TestClient, database: Database, tenant: Tenant
) -> None:
    key = {"Idempotency-Key": "daily"}
    assert client.post("/api/v1/chat/sessions", json={}, headers=key).status_code == 201
    env.clock.advance(timedelta(hours=23, minutes=59))
    again = client.post("/api/v1/chat/sessions", json={}, headers=key)
    assert again.headers.get("idempotent-replayed") == "true"
    env.clock.advance(timedelta(minutes=2))
    later = client.post("/api/v1/chat/sessions", json={}, headers=key)
    assert later.status_code == 201 and "idempotent-replayed" not in later.headers
    assert _sessions(database, tenant) == 2


def test_keys_belong_to_one_user(env: Env, database: Database, tenant: Tenant) -> None:
    other = make_tenant(database.app, START, label="idem-other")
    key = {"Idempotency-Key": "shared-key"}
    with env.client(tenant) as a, env.client(other) as b:
        mine = a.post("/api/v1/chat/sessions", json={}, headers=key)
        theirs = b.post("/api/v1/chat/sessions", json={}, headers=key)
    assert mine.status_code == theirs.status_code == 201
    assert mine.json()["id"] != theirs.json()["id"]
    assert "idempotent-replayed" not in theirs.headers


def test_a_request_still_running_is_a_conflict(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    # another process claimed the key a minute ago and has not finished
    claimed = _claim(
        database.app,
        tenant.user_id,
        "in-flight",
        "POST /api/v1/chat/sessions",
        "some-hash",
        START - timedelta(minutes=1),
    )
    assert claimed is None
    busy = client.post("/api/v1/chat/sessions", json={}, headers={"Idempotency-Key": "in-flight"})
    assert busy.status_code == 409 and busy.json()["code"] == "conflict"


def test_an_abandoned_claim_is_taken_over(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    # a process crashed while handling this key eleven minutes ago
    _claim(
        database.app,
        tenant.user_id,
        "crashed",
        "POST /api/v1/chat/sessions",
        "some-hash",
        START - timedelta(minutes=11),
    )
    retried = client.post("/api/v1/chat/sessions", json={}, headers={"Idempotency-Key": "crashed"})
    assert retried.status_code == 201


def test_an_upload_retried_with_a_new_multipart_boundary_is_replayed(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    key = {"Idempotency-Key": "upload-1"}
    pdf = text_pdf("Replay me.")
    files = {"file": ("notes.pdf", pdf, "application/octet-stream")}
    first = client.post("/api/v1/documents", files=files, headers=key)
    again = client.post("/api/v1/documents", files=files, headers=key)
    assert first.status_code == 201, first.text
    assert again.status_code == 201 and again.json() == first.json()
    assert again.headers["idempotent-replayed"] == "true"
    items = owner_rows(
        database, "SELECT count(*) FROM source_items WHERE user_id = :u", u=tenant.user_id
    )
    assert items[0][0] == 1
    changed = client.post(
        "/api/v1/documents",
        files={"file": ("notes.pdf", text_pdf("Something else."), "application/octet-stream")},
        headers=key,
    )
    assert changed.status_code == 422


def test_requests_without_a_key_run_every_time(
    client: TestClient, database: Database, tenant: Tenant
) -> None:
    assert client.post("/api/v1/chat/sessions", json={}).status_code == 201
    assert client.post("/api/v1/chat/sessions", json={}).status_code == 201
    assert _sessions(database, tenant) == 2


def _stored(db: Database, tenant: Tenant) -> int:
    rows = owner_rows(
        db,
        "SELECT count(*) FROM idempotency_keys WHERE user_id = :u AND state = 'done'",
        u=tenant.user_id,
    )
    return int(rows[0][0])


@pytest.mark.parametrize("removal", ["delete_document", "withdraw_consent", "deny_purpose"])
def test_removing_data_drops_stored_responses(
    client: TestClient, database: Database, tenant: Tenant, removal: str
) -> None:
    """A replay must never return what a deletion or withdrawal removed (E12 = 0)."""
    upload = client.post(
        "/api/v1/documents",
        files={"file": ("a.pdf", text_pdf("Kept for now."), "application/octet-stream")},
        headers={"Idempotency-Key": "upload"},
    )
    consent = client.post("/api/v1/consents", json=CONSENT, headers={"Idempotency-Key": "consent"})
    asked = {"Idempotency-Key": "session"}
    first = client.post("/api/v1/chat/sessions", json={}, headers=asked)
    assert upload.status_code == consent.status_code == first.status_code == 201
    assert _stored(database, tenant) == 3

    if removal == "delete_document":
        item = upload.json()["item_id"]
        removed = client.delete(f"/api/v1/documents/{item}", headers={"Idempotency-Key": "rm"})
        assert removed.status_code == 202
    elif removal == "withdraw_consent":
        consent_id = consent.json()["id"]
        removed = client.post(
            f"/api/v1/consents/{consent_id}/withdraw", headers={"Idempotency-Key": "rm"}
        )
        assert removed.status_code == 204
    else:
        removed = client.post(f"/api/v1/sources/{tenant.source_id}/permissions/chat/deny")
        assert removed.status_code == 200

    # only the removal's own response may remain: everything stored before it is gone
    assert _stored(database, tenant) <= 1
    again = client.post("/api/v1/chat/sessions", json={}, headers=asked)
    assert again.status_code == 201
    assert "idempotent-replayed" not in again.headers
    assert again.json()["id"] != first.json()["id"]
