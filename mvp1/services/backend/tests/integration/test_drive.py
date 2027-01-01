"""MVP2 4 Google Drive: incremental consent, Picker selection, fetch, changes and disconnect.

Runs the real API, worker dispatcher, sync runner and database roles against the mock Google
provider (Drive v3 with the ``drive.file`` boundary) on a local port.
"""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from autonoetic_contracts.enums import DataClass
from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockServer, MockState
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.api.routes_drive import DRIVE_CONSENT_TEXT
from autonoetic.calendar.schedule import claim_and_request
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.connectors.sdk.runner import SyncOutcome
from autonoetic.db.engine import tenant_transaction
from autonoetic.drive.service import DriveRuntime
from autonoetic.drive.service import sync_source as sync_drive_source
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.ingestion.service import DuplicateUploadError, upload_document
from autonoetic.policy.context import AuthContext
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic.projections.relay import relay_once
from autonoetic.workers.dispatch import WorkerDeps, dispatch
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

PRIMARY = "student@example.edu"
CALENDAR_SCOPES = {
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
    "https://www.googleapis.com/auth/calendar.events.readonly",
}
DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"
PLAN, BUDGET, NOTES, THESIS, PRIVATE = (
    "1PlanDocA",
    "1BudgetSheetB",
    "1MeetingNotesC",
    "1ThesisDraftD",
    "1PrivateE",
)


@pytest.fixture(scope="module")
def mock() -> Iterator[MockServer]:
    with MockServer(MockState.from_world(SMOKE_WORLD)) as server:
        yield server


@pytest.fixture(autouse=True)
def _reset_mock(mock: MockServer) -> None:
    mock.state.reset()


@pytest.fixture(scope="module")
def keyring() -> Keyring:
    return Keyring.from_spec(f"k1:{new_key()}", "k1")


class Drive:
    """API + worker + mock Google, sharing one simulated clock."""

    def __init__(
        self, db: Database, mock: MockServer, keyring: Keyring, chroma_url: str, root: Path
    ) -> None:
        self.db, self.mock = db, mock
        self.clock = SimulatedClock(START)
        self.http = httpx.Client(timeout=2.0)
        self.sleeps: list[float] = []
        oauth = OAuthClientConfig(
            provider="google",
            client_id="mock-client-id",
            client_secret=SecretStr("mock-client-secret"),
            authorize_url=f"{mock.base_url}/o/oauth2/v2/auth",
            token_url=f"{mock.base_url}/token",
            revoke_url=f"{mock.base_url}/revoke",
            redirect_uri="http://testserver/api/v1/connections/google/callback",
        )
        self.calendar = CalendarRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{mock.base_url}/calendar/v3",
            sleep=self.sleeps.append,
        )
        self.runtime = DriveRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{mock.base_url}/drive/v3",
            sleep=self.sleeps.append,
        )
        self.objects = FilesystemObjectStore(root)
        self.deps = WorkerDeps(
            db.sync,
            self.objects,
            ChromaVectorStore(chroma_url),
            HashingEmbedder(),
            self.clock,
            calendar=self.calendar,
            drive=self.runtime,
        )
        self.ran: list[str] = []
        self.settings = Settings(
            environment="test",
            google_client_id="mock-client-id",
            google_picker_api_key="browser-key",
            google_cloud_project_number="123456789012",
            google_picker_url=f"{mock.base_url}/picker",
        )

    def client(self, tenant: Tenant) -> TestClient:
        app = create_app(
            settings=self.settings, engine=self.db.app, clock=self.clock, calendar=self.calendar
        )
        client = TestClient(app)
        login = {"email": tenant.email, "password": PASSWORD}
        assert client.post("/api/v1/auth/login", json=login).status_code == 204
        return client

    def drain(self) -> None:
        for _ in range(20):
            result = relay_once(
                self.db.relay,
                lambda e: self.ran.extend(dispatch(self.deps, e)),
                now=self.clock.now(),
            )
            if result.published == 0:
                return
        raise AssertionError("outbox did not drain")

    def consent(self, client: TestClient, start_path: str, **body: Any) -> httpx.Response:
        """Start a Google consent, let the mock "user" agree, and call the callback."""
        start = client.post(start_path, json=body or None)
        assert start.status_code == 200, start.text
        url = start.json()["authorization_url"]
        consent = self.http.get(url, follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        return client.get(
            "/api/v1/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )

    def connect(self, client: TestClient) -> dict[str, Any]:
        """Google connected for Calendar, then Drive added by incremental consent."""
        calendar = self.consent(client, "/api/v1/connections/google/start")
        assert calendar.status_code == 200, calendar.text
        drive = self.consent(client, "/api/v1/connections/google_drive/start")
        assert drive.status_code == 200, drive.text
        body: dict[str, Any] = drive.json()
        return body

    def pick(self, client: TestClient, *file_ids: str, **extra: Any) -> dict[str, Any]:
        """What the web app does: the Picker grants the files, then the API records them."""
        self.mock.state.drive.pick(list(file_ids))
        response = client.post(
            "/api/v1/connections/drive/picker", json={"file_ids": list(file_ids), **extra}
        )
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    def sync(self, tenant: Tenant, file_id: str, kind: str = "poll") -> SyncOutcome | None:
        source_id = self.drive_rows(tenant)[file_id]["source_id"]
        outcome = sync_drive_source(
            self.db.sync,
            self.runtime,
            self.objects,
            self.clock,
            user_id=tenant.user_id,
            source_id=source_id,
            kind=kind,
        )
        self.drain()  # parse, project and extract what the sync produced
        return outcome

    def file_requests(self, file_id: str) -> list[str]:
        """Every request the app made for one file (path and query), from the mock's log."""
        return [
            f"{method} {path}?{query}"
            for method, path, query in self.mock.state.query_log
            if file_id in path or file_id in query
        ]

    def versions(self, tenant: Tenant, file_id: str) -> list[dict[str, Any]]:
        rows = owner_rows(
            self.db,
            "SELECT v.version_no, v.parse_status, v.provider_revision_id, v.content_hash,"
            " a.mime, a.origin, a.object_key, a.id AS artifact_id, i.status AS item_status,"
            " i.title"
            " FROM document_versions v JOIN source_items i ON i.id = v.source_item_id"
            " JOIN artifacts a ON a.id = v.artifact_id JOIN drive_files d ON d.source_id = i.source_id"
            " WHERE d.user_id = :u AND d.file_id = :f ORDER BY v.version_no",
            u=tenant.user_id,
            f=file_id,
        )
        return [dict(r._mapping) for r in rows]

    def chunks(self, tenant: Tenant, file_id: str) -> list[tuple[int, str, bool]]:
        """(version, chunk text, eligible for chat now) for every chunk of one picked file."""
        with tenant_transaction(self.db.app, tenant.user_id) as session:
            rows = session.execute(
                text(
                    "SELECT v.version_no, c.text, chunk_eligible(c.id, 'chat', false)"
                    " FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
                    " JOIN source_items i ON i.id = v.source_item_id"
                    " JOIN drive_files d ON d.source_id = i.source_id"
                    " WHERE d.file_id = :f ORDER BY v.version_no, c.ordinal"
                ),
                {"f": file_id},
            ).all()
        return [(r[0], r[1], r[2]) for r in rows]

    def drive_rows(self, tenant: Tenant) -> dict[str, dict[str, Any]]:
        rows = owner_rows(
            self.db,
            "SELECT d.file_id, d.content_status, d.content_error, d.trashed, d.authority_tag,"
            " d.authority_set_at, d.name, d.provider_checksum, s.connection_status,"
            " s.retained_data_policy, s.retrieval_blocked_reason, s.id AS source_id"
            " FROM drive_files d JOIN sources s ON s.id = d.source_id WHERE d.user_id = :u",
            u=tenant.user_id,
        )
        return {r.file_id: dict(r._mapping) for r in rows}


@pytest.fixture
def drive(
    database: Database, mock: MockServer, keyring: Keyring, chroma_url: str, tmp_path: Path
) -> Iterator[Drive]:
    with database.owner.begin() as conn:  # only this test's events and schedules
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
        conn.execute(text("UPDATE sync_schedule SET next_poll_at = 'infinity'"))
    harness = Drive(database, mock, keyring, chroma_url, tmp_path / "objects")
    yield harness
    harness.http.close()


def _drive_tenant(database: Database, label: str) -> Tenant:
    """A tenant whose only live Google connection is the one the test makes (``make_tenant``
    adds a placeholder account for the isolation suite; Drive would ask which one to use)."""
    tenant = make_tenant(database.app, START, label=label)
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE connected_accounts SET status = 'disconnected' WHERE id = :a"),
            {"a": tenant.account_id},
        )
    return tenant


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return _drive_tenant(database, "gdrive")


@pytest.fixture
def client(drive: Drive, tenant: Tenant) -> Iterator[TestClient]:
    with drive.client(tenant) as c:
        yield c


# --- incremental consent ---------------------------------------------------------------------------


def test_drive_is_added_to_the_google_connection_by_incremental_consent(
    drive: Drive, client: TestClient
) -> None:
    calendar = drive.consent(client, "/api/v1/connections/google/start").json()
    assert set(calendar["scopes"]) == CALENDAR_SCOPES
    assert calendar["drive_granted"] is False and calendar["drive_files"] == []

    start = client.post("/api/v1/connections/google_drive/start")
    query = parse_qs(urlparse(start.json()["authorization_url"]).query)
    assert query["scope"] == [DRIVE_FILE]  # only the new scope is asked for
    assert query["include_granted_scopes"] == ["true"]

    added = drive.connect(client)
    assert added["id"] == calendar["id"]  # the same Google connection, not a second one
    assert set(added["scopes"]) == CALENDAR_SCOPES | {DRIVE_FILE}
    assert added["drive_granted"] is True
    assert len(added["calendars"]) == 3  # Calendar keeps working on the widened grant


def test_a_grant_without_drive_is_refused_and_changes_nothing(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    account = drive.consent(client, "/api/v1/connections/google/start").json()
    drive.mock.state.oauth.granted_scopes = " ".join(sorted(CALENDAR_SCOPES))  # Drive unticked
    refused = drive.consent(client, "/api/v1/connections/google_drive/start")
    assert refused.status_code == 403
    assert refused.json()["code"] == "precondition_failed"
    after = client.get(f"/api/v1/connections/{account['id']}").json()
    assert set(after["scopes"]) == CALENDAR_SCOPES and after["drive_granted"] is False


def test_drive_needs_a_connected_google_account(drive: Drive, client: TestClient) -> None:
    started = client.post("/api/v1/connections/google_drive/start")
    assert started.status_code == 409 and started.json()["code"] == "precondition_failed"
    picked = client.post("/api/v1/connections/drive/picker", json={"file_ids": [PLAN]})
    assert picked.status_code == 409


# --- Picker -----------------------------------------------------------------------------------------


def test_picker_config_gives_the_browser_what_the_picker_needs(
    drive: Drive, client: TestClient
) -> None:
    account = drive.consent(client, "/api/v1/connections/google/start").json()
    before = client.get("/api/v1/connections/drive/picker").json()
    assert before["drive_granted"] is False
    drive.connect(client)
    config = client.get("/api/v1/connections/drive/picker").json()
    assert config == {
        "account_id": account["id"],
        "drive_granted": True,
        "available": True,
        "developer_key": "browser-key",
        "app_id": "123456789012",
        "client_id": "mock-client-id",
        "scope": DRIVE_FILE,
        "picker_url": f"{drive.mock.base_url}/picker",
        "consent": {"version": "1.0", "text": DRIVE_CONSENT_TEXT},
    }


def test_picking_needs_drive_consent_first(drive: Drive, client: TestClient) -> None:
    drive.consent(client, "/api/v1/connections/google/start")
    response = client.post("/api/v1/connections/drive/picker", json={"file_ids": [PLAN]})
    assert response.status_code == 403 and response.json()["code"] == "precondition_failed"


def test_picked_files_become_sources_with_consent_schedule_and_a_first_sync(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    drive.connect(client)
    body = drive.pick(client, PLAN, NOTES, authority_tag="authoritative")
    assert [f["file_id"] for f in body["files"]] == [NOTES, PLAN]  # same pick time: by ID
    assert all(f["status"] == "pending" and f["selected"] for f in body["files"])
    assert all(f["authority_tag"] == "authoritative" for f in body["files"])

    rows = drive.drive_rows(tenant)
    assert set(rows) == {PLAN, NOTES}
    assert rows[PLAN]["authority_set_at"] == START
    sources = [rows[PLAN]["source_id"], rows[NOTES]["source_id"]]
    consents = owner_rows(
        drive.db,
        "SELECT consent_type FROM consents WHERE user_id = :u AND consent_type LIKE 'source:%'",
        u=tenant.user_id,
    )
    assert {c.consent_type for c in consents} == {f"source:{s}" for s in sources}
    schedules = owner_rows(
        drive.db, "SELECT source_id FROM sync_schedule WHERE user_id = :u", u=tenant.user_id
    )
    assert {s.source_id for s in schedules} == set(sources)
    requests = owner_rows(
        drive.db,
        "SELECT payload FROM outbox_events WHERE user_id = :u AND published_at IS NULL"
        " AND event_type = 'source.connection_changed'",
        u=tenant.user_id,
    )
    assert sorted((r.payload["source_id"], r.payload["kind"]) for r in requests) == sorted(
        (str(s), "initial") for s in sources
    )
    audit = owner_rows(
        drive.db,
        "SELECT details FROM audit_log WHERE user_id = :u"
        " AND action = 'connection.drive_files_picked'",
        u=tenant.user_id,
    )
    assert audit[0].details["authority_tag"] == "authoritative"


def test_picking_again_keeps_the_tag_unless_a_new_one_is_given(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    drive.connect(client)
    drive.pick(client, PLAN, authority_tag="authoritative")
    drive.pick(client, PLAN)
    assert drive.drive_rows(tenant)[PLAN]["authority_tag"] == "authoritative"
    drive.pick(client, PLAN, authority_tag="normal")
    assert drive.drive_rows(tenant)[PLAN]["authority_tag"] == "normal"
    sources = owner_rows(
        drive.db,
        "SELECT count(*) AS n FROM sources WHERE user_id = :u AND source_type = 'gdrive_file'",
        u=tenant.user_id,
    )
    assert sources[0].n == 1  # one source per file, however often it is picked


@pytest.mark.parametrize(
    "body",
    [
        {"file_ids": []},
        {"file_ids": ["../etc/passwd"]},
        {"file_ids": ["a" * 129]},
        {"file_ids": [f"f{i}" for i in range(51)]},
        {"file_ids": [PLAN], "authority_tag": "supreme"},
        {"file_ids": [PLAN], "name": "not accepted"},
    ],
)
def test_picker_input_is_validated(drive: Drive, client: TestClient, body: dict[str, Any]) -> None:
    drive.connect(client)
    response = client.post("/api/v1/connections/drive/picker", json=body)
    assert response.status_code == 422


def test_another_user_cannot_use_or_see_the_drive_connection(
    drive: Drive, client: TestClient, database: Database
) -> None:
    account = drive.connect(client)
    drive.pick(client, PLAN)
    other = _drive_tenant(database, "gdrive-other")
    with drive.client(other) as intruder:
        listed = [c["id"] for c in intruder.get("/api/v1/connections").json()]
        assert account["id"] not in listed
        pick = intruder.post(
            "/api/v1/connections/drive/picker",
            json={"account_id": account["id"], "file_ids": [PLAN]},
        )
        assert pick.status_code == 404
        config = intruder.get(
            "/api/v1/connections/drive/picker", params={"account_id": account["id"]}
        )
        assert config.status_code == 404
        disconnect = intruder.post(
            "/api/v1/connections/google_drive/disconnect", json={"account_id": account["id"]}
        )
        assert disconnect.status_code == 404


# --- disconnect -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("choice", "policy", "blocked"),
    [
        ("stop_collection", "usable", "none"),
        ("stop_and_exclude", "excluded", "excluded"),
        ("stop_and_delete", "delete_requested", "deleting"),
    ],
)
def test_drive_disconnect_choices_stop_collection_of_the_chosen_files(
    drive: Drive, client: TestClient, tenant: Tenant, choice: str, policy: str, blocked: str
) -> None:
    account = drive.connect(client)
    drive.pick(client, PLAN, NOTES)
    plan_source = drive.drive_rows(tenant)[PLAN]["source_id"]
    response = client.post(
        "/api/v1/connections/google_drive/disconnect",
        json={"choice": choice, "source_ids": [str(plan_source)]},
    )
    assert response.status_code == 200, response.text
    rows = drive.drive_rows(tenant)
    assert rows[PLAN]["connection_status"] == "disconnected"
    assert rows[PLAN]["retained_data_policy"] == policy
    assert rows[PLAN]["retrieval_blocked_reason"] == blocked
    assert rows[NOTES]["connection_status"] == "connected"  # only the chosen file
    after = client.get(f"/api/v1/connections/{account['id']}").json()
    assert after["status"] == "connected" and DRIVE_FILE in after["scopes"]  # grant kept

    drive.pick(client, PLAN)  # picking again collects it again
    again = drive.drive_rows(tenant)[PLAN]
    assert (again["connection_status"], again["retained_data_policy"]) == ("connected", "usable")
    assert again["retrieval_blocked_reason"] == "none"


def test_drive_disconnect_rejects_unknown_files(drive: Drive, client: TestClient) -> None:
    drive.connect(client)
    response = client.post(
        "/api/v1/connections/google_drive/disconnect",
        json={"source_ids": ["01890000-0000-7000-8000-000000000000"]},
    )
    assert response.status_code == 404


# --- fetch, export and versioning ------------------------------------------------------------------


def _picked(drive: Drive, client: TestClient, *file_ids: str) -> None:
    drive.connect(client)
    drive.pick(client, *file_ids)
    drive.drain()  # the first sync of each file, then parsing


def test_picked_files_are_fetched_exported_and_parsed_like_uploads(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN, BUDGET, NOTES)
    rows = drive.drive_rows(tenant)
    assert {f: rows[f]["content_status"] for f in rows} == {
        PLAN: "fetched",
        BUDGET: "fetched",
        NOTES: "fetched",
    }
    assert rows[PLAN]["name"] == "FYP project plan"
    assert rows[NOTES]["provider_checksum"].startswith("md5:")  # binary: Drive's checksum
    assert rows[PLAN]["provider_checksum"].startswith("sha256:")  # Docs: the export's hash

    plan = drive.versions(tenant, PLAN)
    assert [(v["version_no"], v["mime"], v["origin"], v["parse_status"]) for v in plan] == [
        (1, "text/plain", "drive", "parsed")
    ]
    assert plan[0]["object_key"].startswith(f"users/{tenant.user_id}/drive/")
    assert drive.versions(tenant, BUDGET)[0]["mime"] == "text/csv"
    assert any("10 December 2025" in t for _, t, ok in drive.chunks(tenant, PLAN) if ok)
    assert any("GPU cloud credits | 15000" in t for _, t, _ in drive.chunks(tenant, BUDGET))
    assert any("literature review" in t for _, t, _ in drive.chunks(tenant, NOTES))

    observations = owner_rows(
        drive.db,
        "SELECT o.role, o.email, o.is_self FROM identity_observations o"
        " JOIN source_items i ON i.id = o.source_item_id JOIN drive_files d"
        " ON d.source_id = i.source_id WHERE d.file_id = :f",
        f=NOTES,
    )
    assert [(o.role, o.email, o.is_self) for o in observations] == [
        ("owner", "sana.javed@example.edu", False)
    ]
    listed = client.get("/api/v1/connections").json()
    files = {f["file_id"]: f for c in listed for f in c["drive_files"]}
    assert files[PLAN]["versions"] == 1 and files[PLAN]["sync"]["state"] == "up_to_date"


def test_an_export_over_10_mb_is_too_large_with_a_visible_reason(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, THESIS)
    row = drive.drive_rows(tenant)[THESIS]
    assert (row["content_status"], row["content_error"]) == ("too_large", "export_over_10mb")
    assert drive.versions(tenant, THESIS) == []
    listed = client.get("/api/v1/connections").json()
    thesis = next(f for c in listed for f in c["drive_files"] if f["file_id"] == THESIS)
    assert (thesis["status"], thesis["reason"]) == ("too_large", "export_over_10mb")
    assert thesis["sync"]["state"] == "up_to_date"  # the sync itself succeeded


def test_an_edit_makes_a_new_version_and_an_invisible_change_does_not(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN)
    drive.mock.state.drive.apply_change(
        {"op": "rename", "file_id": PLAN, "name": "FYP project plan"}
    )
    drive.sync(tenant, PLAN)  # Drive's version moved; the content did not
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1]

    drive.mock.state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    drive.sync(tenant, PLAN)
    versions = drive.versions(tenant, PLAN)
    assert [v["version_no"] for v in versions] == [1, 2]
    assert versions[1]["provider_revision_id"] != versions[0]["provider_revision_id"]
    chunks = drive.chunks(tenant, PLAN)
    assert any(n == 2 and "12 December 2025" in t for n, t, _ in chunks)
    assert any(n == 1 and "10 December 2025" in t for n, t, _ in chunks)  # history kept

    drive.mock.state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 1})
    drive.sync(tenant, PLAN)  # edited back: a new version on the earlier artifact
    versions = drive.versions(tenant, PLAN)
    assert [v["version_no"] for v in versions] == [1, 2, 3]
    assert versions[2]["artifact_id"] == versions[0]["artifact_id"]


def test_a_rename_updates_the_title_without_a_new_version(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, NOTES)
    drive.mock.state.drive.apply_change(
        {"op": "rename", "file_id": NOTES, "name": "Supervisor notes.txt"}
    )
    drive.sync(tenant, NOTES)
    versions = drive.versions(tenant, NOTES)
    assert [v["version_no"] for v in versions] == [1]
    assert versions[0]["title"] == "Supervisor notes.txt"
    assert drive.drive_rows(tenant)[NOTES]["name"] == "Supervisor notes.txt"


def test_a_drive_file_may_hold_the_same_bytes_as_an_upload(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    notes = (SMOKE_WORLD / "drive" / "content" / NOTES / "v1.txt").read_bytes()
    ctx = AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)
    uploaded = upload_document(drive.db.app, drive.objects, ctx, notes, "notes.txt", now=START)
    _picked(drive, client, NOTES)
    assert drive.drive_rows(tenant)[NOTES]["content_status"] == "fetched"
    picked = drive.versions(tenant, NOTES)[0]
    assert picked["object_key"] != f"users/{tenant.user_id}/artifacts/{uploaded.sha256}"
    # Uploading the bytes once more is a duplicate of the upload, never of the Drive file.
    with pytest.raises(DuplicateUploadError) as duplicate:
        upload_document(drive.db.app, drive.objects, ctx, notes, "again.txt", now=START)
    assert duplicate.value.existing_item_id == uploaded.item_id


# --- change cursor, trash and permission loss ------------------------------------------------------


def _cursor(drive: Drive, tenant: Tenant, file_id: str) -> str | None:
    source_id = drive.drive_rows(tenant)[file_id]["source_id"]
    rows = owner_rows(drive.db, "SELECT value FROM sync_cursors WHERE source_id = :s", s=source_id)
    return rows[0].value if rows else None


def _item_status(drive: Drive, tenant: Tenant, file_id: str) -> str:
    source_id = drive.drive_rows(tenant)[file_id]["source_id"]
    rows = owner_rows(drive.db, "SELECT status FROM source_items WHERE source_id = :s", s=source_id)
    return str(rows[0].status)


def test_a_poll_reads_the_file_only_when_its_own_change_is_listed(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN, NOTES)
    reads = len(drive.file_requests(PLAN))
    drive.sync(tenant, PLAN)  # no change at all
    drive.mock.state.drive.apply_change({"op": "rename", "file_id": NOTES, "name": "n.txt"})
    drive.sync(tenant, PLAN)  # another picked file changed
    assert len(drive.file_requests(PLAN)) == reads  # only the change list was read
    assert _cursor(drive, tenant, PLAN) == str(drive.mock.state.drive.seq + 1)

    drive.mock.state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    outcome = drive.sync(tenant, PLAN)
    assert outcome is not None and outcome.status == "succeeded"
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1, 2]


def test_change_pages_are_followed_and_the_token_moves_on(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    drive.runtime.page_size = 1  # one change per page
    _picked(drive, client, PLAN, NOTES, BUDGET)
    for change in (
        {"op": "edit", "file_id": PLAN, "version": 2},
        {"op": "rename", "file_id": NOTES, "name": "n.txt"},
        {"op": "rename", "file_id": BUDGET, "name": "Budget"},
    ):
        drive.mock.state.drive.apply_change(change)
    pages = sum(1 for _, path, _ in drive.mock.state.query_log if path.endswith("/changes"))
    drive.sync(tenant, PLAN)
    pages = sum(1 for _, path, _ in drive.mock.state.query_log if path.endswith("/changes")) - pages
    assert pages == 3
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1, 2]
    assert _cursor(drive, tenant, PLAN) == str(drive.mock.state.drive.seq + 1)


def test_a_refused_change_token_means_one_full_resync(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN)
    with drive.db.owner.begin() as conn:
        conn.execute(
            text("UPDATE sync_cursors SET value = '999999' WHERE source_id = :s"),
            {"s": drive.drive_rows(tenant)[PLAN]["source_id"]},
        )
    outcome = drive.sync(tenant, PLAN)
    assert outcome is not None and outcome.resynced and outcome.status == "succeeded"
    assert _cursor(drive, tenant, PLAN) == str(drive.mock.state.drive.seq + 1)
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1]  # nothing duplicated


def _listed(client: TestClient, file_id: str) -> dict[str, Any]:
    """One picked file as ``GET /connections`` shows it to the web app."""
    listed = client.get("/api/v1/connections").json()
    return next(f for c in listed for f in c["drive_files"] if f["file_id"] == file_id)


def test_trash_leaves_retrieval_and_a_restore_brings_the_file_back(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN)
    assert all(ok for _, _, ok in drive.chunks(tenant, PLAN))
    drive.mock.state.drive.apply_change({"op": "trash", "file_id": PLAN})
    drive.sync(tenant, PLAN)
    assert _item_status(drive, tenant, PLAN) == "deleted_at_provider"
    assert drive.drive_rows(tenant)[PLAN]["trashed"] is True
    assert not any(ok for _, _, ok in drive.chunks(tenant, PLAN))
    listed = _listed(client, PLAN)
    assert (listed["trashed"], listed["deleted_at_provider"]) == (True, True)
    tombstones = owner_rows(
        drive.db, "SELECT count(*) AS n FROM tombstones WHERE user_id = :u", u=tenant.user_id
    )
    assert tombstones[0].n == 0  # a provider deletion is not the user's

    drive.mock.state.drive.apply_change({"op": "restore", "file_id": PLAN})
    drive.sync(tenant, PLAN)
    assert _item_status(drive, tenant, PLAN) == "active"
    assert drive.drive_rows(tenant)[PLAN]["trashed"] is False
    assert all(ok for _, _, ok in drive.chunks(tenant, PLAN))
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1]  # same content
    listed = _listed(client, PLAN)
    assert (listed["trashed"], listed["deleted_at_provider"]) == (False, False)


@pytest.mark.parametrize("status", [404, 403])
def test_lost_access_is_a_provider_deletion_then_permission_lost(
    drive: Drive, client: TestClient, tenant: Tenant, status: int
) -> None:
    drive.mock.state.drive.set_unshared_status(status)
    _picked(drive, client, NOTES)
    drive.mock.state.drive.apply_change({"op": "unshare", "file_id": NOTES})
    drive.sync(tenant, NOTES)  # the change list reports it removed
    assert _item_status(drive, tenant, NOTES) == "deleted_at_provider"
    row = drive.drive_rows(tenant)[NOTES]
    assert row["trashed"] is False and row["retrieval_blocked_reason"] == "none"
    assert _listed(client, NOTES)["deleted_at_provider"] is True  # the screen says so

    outcome = drive.sync(tenant, NOTES, "reconcile")  # reading the file now fails
    assert outcome is not None and outcome.status == "failed"
    assert drive.drive_rows(tenant)[NOTES]["retrieval_blocked_reason"] == "permission_lost"
    notes = _listed(client, NOTES)
    assert (notes["sync"]["state"], notes["sync"]["error_code"]) == ("error", "permission_lost")

    drive.mock.state.drive.apply_change({"op": "reshare", "file_id": NOTES})
    drive.pick(client, NOTES)  # picked again through the Picker
    drive.drain()
    assert drive.drive_rows(tenant)[NOTES]["retrieval_blocked_reason"] == "none"
    assert _item_status(drive, tenant, NOTES) == "active"


@pytest.mark.parametrize("status", [404, 403])
def test_a_file_that_cannot_be_read_at_its_first_fetch_is_permission_lost(
    drive: Drive, client: TestClient, tenant: Tenant, status: int
) -> None:
    drive.connect(client)
    drive.mock.state.drive.set_unshared_status(status)
    drive.mock.state.drive.pick([NOTES])
    drive.mock.state.drive.apply_change({"op": "unshare", "file_id": NOTES})
    drive.pick(client, NOTES)
    drive.drain()
    row = drive.drive_rows(tenant)[NOTES]
    assert row["retrieval_blocked_reason"] == "permission_lost"
    assert row["content_status"] == "pending"
    assert drive.versions(tenant, NOTES) == []


def test_rate_limits_are_retried_with_retry_after(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN)
    drive.mock.state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    drive.mock.state.faults.append(
        Fault(kind="rate_limit_429", path="/drive/v3/changes$", retry_after_s=7)
    )
    drive.mock.state.faults.append(Fault(kind="rate_limit_403", path="/export$"))
    outcome = drive.sync(tenant, PLAN)
    assert outcome is not None and outcome.status == "succeeded"
    assert 7 in drive.sleeps
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1, 2]


# --- reconnecting after a lost grant -----------------------------------------------------------------


def _lose_grant(drive: Drive, tenant: Tenant) -> str:
    """Google drops the grant (revoked, or the 7-day Testing expiry): the next poll finds out."""
    drive.mock.state.revoke_refresh_tokens()
    drive.mock.state.expire_access_tokens()
    drive.sync(tenant, PLAN)
    rows = owner_rows(
        drive.db,
        "SELECT a.id, a.status FROM connected_accounts a JOIN sources s"
        " ON s.connected_account_id = a.id WHERE s.id = :s",
        s=drive.drive_rows(tenant)[PLAN]["source_id"],
    )
    assert rows[0].status == "reauth_required"
    assert drive.drive_rows(tenant)[PLAN]["connection_status"] == "reauth_required"
    return str(rows[0].id)


def _reauthorize(drive: Drive, client: TestClient, account: str) -> httpx.Response:
    return drive.consent(client, f"/api/v1/connections/{account}/reauthorize")


def test_reconnecting_asks_for_drive_again_and_the_files_resume(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN)
    account = _lose_grant(drive, tenant)
    start = client.post(f"/api/v1/connections/{account}/reauthorize")
    scopes = parse_qs(urlparse(start.json()["authorization_url"]).query)["scope"][0].split()
    assert set(scopes) == CALENDAR_SCOPES | {DRIVE_FILE}

    reconnected = _reauthorize(drive, client, account)
    assert reconnected.status_code == 200, reconnected.text
    assert reconnected.json()["drive_granted"] is True
    drive.drain()  # the restored file's poll
    assert drive.drive_rows(tenant)[PLAN]["connection_status"] == "connected"
    drive.mock.state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    drive.sync(tenant, PLAN)
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1, 2]


def test_a_reconnect_without_drive_keeps_calendar_and_the_files_wait(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN, NOTES)
    account = _lose_grant(drive, tenant)  # PLAN noticed; NOTES is still "connected"
    drive.mock.state.oauth.granted_scopes = " ".join(sorted(CALENDAR_SCOPES))  # Drive unticked
    reconnected = _reauthorize(drive, client, account)
    assert reconnected.status_code == 200, reconnected.text
    body = reconnected.json()
    assert body["status"] == "connected" and body["drive_granted"] is False
    rows = drive.drive_rows(tenant)
    assert rows[PLAN]["connection_status"] == rows[NOTES]["connection_status"] == "reauth_required"
    assert rows[NOTES]["retrieval_blocked_reason"] == "none"  # waiting, not a permission loss

    drive.mock.state.oauth.granted_scopes = None
    added = drive.consent(client, "/api/v1/connections/google_drive/start")
    assert added.status_code == 200, added.text
    rows = drive.drive_rows(tenant)
    assert rows[PLAN]["connection_status"] == rows[NOTES]["connection_status"] == "connected"


# --- fixture scenarios (MVP2 4 "Done when") ---------------------------------------------------------


def _drive_paths(drive: Drive) -> list[str]:
    """Every Drive file path the app asked for (``/drive/v3/files/<id>...``)."""
    return [p for _, p, _ in drive.mock.state.query_log if p.startswith("/drive/v3/files/")]


def test_an_unpicked_file_is_never_requested_through_a_whole_timeline(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN, NOTES)
    timeline = [
        {"op": "edit", "file_id": PRIVATE, "version": 1},  # unpicked files change too
        {"op": "rename", "file_id": BUDGET, "name": "Budget v2"},
        {"op": "edit", "file_id": PLAN, "version": 2},
        {"op": "trash", "file_id": PRIVATE},
        {"op": "trash", "file_id": NOTES},
        {"op": "restore", "file_id": NOTES},
        {"op": "restore", "file_id": PRIVATE},
        {"op": "delete", "file_id": BUDGET},
    ]
    for change in timeline:
        drive.mock.state.drive.apply_change(change)
        drive.sync(tenant, PLAN)
        drive.sync(tenant, NOTES)
    drive.sync(tenant, PLAN, "reconcile")
    drive.sync(tenant, NOTES, "reconcile")

    assert drive.file_requests(PRIVATE) == [] and drive.file_requests(BUDGET) == []
    assert drive.file_requests(THESIS) == [] and drive.file_requests(PLAN)
    asked = {path.split("/")[4] for path in _drive_paths(drive)}
    assert asked == {PLAN, NOTES}  # files.get, export and download: picked files only
    sources = owner_rows(
        drive.db,
        "SELECT provider_container_id FROM sources WHERE user_id = :u"
        " AND source_type = 'gdrive_file'",
        u=tenant.user_id,
    )
    assert {s.provider_container_id for s in sources} == {PLAN, NOTES}
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1, 2]
    assert _item_status(drive, tenant, NOTES) == "active"


def test_stop_and_delete_removes_the_files_from_every_store(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN, NOTES)
    drive.mock.state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    drive.sync(tenant, PLAN)
    keys = [v["object_key"] for f in (PLAN, NOTES) for v in drive.versions(tenant, f)]
    assert len(keys) == 3 and all(drive.objects.exists(k) for k in keys)

    response = client.post(
        "/api/v1/connections/google_drive/disconnect", json={"choice": "stop_and_delete"}
    )
    assert response.status_code == 200, response.text
    assert not any(ok for f in (PLAN, NOTES) for _, _, ok in drive.chunks(tenant, f))  # at once
    drive.drain()  # the deletion coordinator

    requests = owner_rows(
        drive.db,
        "SELECT scope, status, report FROM deletion_requests WHERE user_id = :u",
        u=tenant.user_id,
    )
    # One source request per file (REQ-4.21-01), each running its file's item request.
    assert sorted(r.scope for r in requests) == ["item", "item", "source", "source"]
    assert {r.status for r in requests} == {"completed"}
    assert all(sum(r.report["residue"].values()) == 0 for r in requests)  # E12
    left = owner_rows(
        drive.db,
        "SELECT (SELECT count(*) FROM source_items i JOIN drive_files d"
        "  ON d.source_id = i.source_id WHERE d.user_id = :u) AS items,"
        " (SELECT count(*) FROM identity_observations WHERE user_id = :u) AS observations,"
        " (SELECT count(*) FROM artifacts WHERE user_id = :u AND origin = 'drive') AS artifacts",
        u=tenant.user_id,
    )
    assert (left[0].items, left[0].observations, left[0].artifacts) == (0, 0, 0)
    assert not any(drive.objects.exists(k) for k in keys)
    rows = drive.drive_rows(tenant)
    assert rows[PLAN]["retained_data_policy"] == "delete_requested"
    assert rows[PLAN]["retrieval_blocked_reason"] == "deleting"

    drive.pick(client, PLAN)  # the user may pick it again: a fresh copy
    drive.drain()
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1]
    assert all(ok for _, _, ok in drive.chunks(tenant, PLAN))


def test_stop_and_exclude_blocks_retrieval_at_once_and_keeps_the_data(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN)
    client.post("/api/v1/connections/google_drive/disconnect", json={"choice": "stop_and_exclude"})
    chunks = drive.chunks(tenant, PLAN)
    assert chunks and not any(ok for _, _, ok in chunks)
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1]


def test_stop_collection_keeps_the_data_usable_and_stops_the_polls(
    drive: Drive, client: TestClient, tenant: Tenant
) -> None:
    _picked(drive, client, PLAN, NOTES)
    plan_source = drive.drive_rows(tenant)[PLAN]["source_id"]
    client.post(
        "/api/v1/connections/google_drive/disconnect",
        json={"choice": "stop_collection", "source_ids": [str(plan_source)]},
    )
    assert all(ok for _, _, ok in drive.chunks(tenant, PLAN))
    drive.clock.advance(timedelta(minutes=16))
    claims = claim_and_request(drive.db.sync, now=drive.clock.now())
    claimed = {c.source_id for c in claims}
    assert drive.drive_rows(tenant)[NOTES]["source_id"] in claimed  # still polled
    assert plan_source not in claimed  # stopped


def test_the_scheduler_polls_picked_files(drive: Drive, client: TestClient, tenant: Tenant) -> None:
    _picked(drive, client, PLAN)
    drive.mock.state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    drive.clock.advance(timedelta(minutes=16))
    claims = claim_and_request(drive.db.sync, now=drive.clock.now())
    assert [c.kind for c in claims if c.user_id == tenant.user_id] == ["poll"]
    drive.drain()
    assert [v["version_no"] for v in drive.versions(tenant, PLAN)] == [1, 2]
    jobs = owner_rows(
        drive.db,
        "SELECT kind, status FROM sync_jobs WHERE source_id = :s ORDER BY started_at",
        s=drive.drive_rows(tenant)[PLAN]["source_id"],
    )
    assert [(j.kind, j.status) for j in jobs] == [
        ("initial", "succeeded"),
        ("incremental", "succeeded"),
    ]
