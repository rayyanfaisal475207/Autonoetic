"""MVP3 M3-02 Google Tasks: incremental consent, list selection, sync, deletion and disconnect.

TC-4.6-01 (REQ-4.6-01 to -03) and the per-purpose source permissions of SRS 4.2 (REQ-4.2-02 to
-04), against the real API, worker dispatcher, sync runner and database roles, with the mock
Google provider (Tasks v1) on a local port. The invalid-cursor class of SRS Table 15 is tested
for both answers Google might give (400 and 410).
"""

from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
import pytest
from autonoetic_contracts.enums import DataClass
from autonoetic_mock_providers import SMOKE_WORLD, MockServer, MockState
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.connectors.google_tasks.connector import TASKS_READONLY_SCOPE
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.connectors.sdk.runner import SyncOutcome
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.policy.context import AuthContext
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projections.relay import relay_once
from autonoetic.tasks.service import TasksRuntime, sync_tasks_source
from autonoetic.workers.dispatch import WorkerDeps, dispatch
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

API = "/api/v1"
MAIN, ERRANDS = "MDk3NTY0MzIxMHNtb2tlLW1haW4", "MDk3NTY0MzIxMHNtb2tlLWVycmFuZHM"
REPORT, CHAPTER, VIVA, CLEARED, DELETED = (
    "c21va2UtcmVwb3J0",
    "c21va2UtY2hhcHRlcg",
    "c21va2Utdml2YS1yb29t",
    "c21va2UtY2xlYXJlZA",
    "c21va2UtZGVsZXRlZA",
)
INK = "c21va2UtaW5r"  # the one task on the unselected list


class NoVectors:
    """A vector store that keeps nothing: these tests are about the canonical store."""

    def upsert(self, *args: Any, **kwargs: Any) -> None:
        return None

    def delete(self, collection: str, ids: Sequence[str]) -> None:
        return None

    def list_ids(self, collection: str) -> set[str]:
        return set()

    def get(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {}

    def drop(self, collection: str) -> None:
        return None

    def query(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []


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


class TasksWorld:
    """API + worker + mock Google, sharing one simulated clock."""

    def __init__(self, db: Database, mock: MockServer, keyring: Keyring, root: Path) -> None:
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
        self.runtime = TasksRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{mock.base_url}/tasks/v1",
            sleep=self.sleeps.append,
        )
        self.deps = WorkerDeps(
            db.sync,
            FilesystemObjectStore(root),
            NoVectors(),
            HashingEmbedder(),
            self.clock,
            calendar=self.calendar,
            tasks=self.runtime,
        )
        self.settings = Settings(
            environment="test",
            google_client_id="mock-client-id",
            google_tasks_api_base=f"{mock.base_url}/tasks/v1",
        )

    def client(self, tenant: Tenant) -> TestClient:
        app = create_app(
            settings=self.settings, engine=self.db.app, clock=self.clock, calendar=self.calendar
        )
        client = TestClient(app)
        login = {"email": tenant.email, "password": PASSWORD}
        assert client.post(f"{API}/auth/login", json=login).status_code == 204
        return client

    def drain(self) -> None:
        for _ in range(30):
            result = relay_once(
                self.db.relay, lambda e: dispatch(self.deps, e), now=self.clock.now()
            )
            if result.published == 0:
                return
        raise AssertionError("outbox did not drain")

    def consent(self, client: TestClient, start_path: str) -> httpx.Response:
        """Start a Google consent, let the mock "user" agree, and call the callback."""
        start = client.post(start_path)
        assert start.status_code == 200, start.text
        consent = self.http.get(start.json()["authorization_url"], follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        return client.get(
            f"{API}/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )

    def connect(self, client: TestClient) -> dict[str, Any]:
        """Google connected for Calendar, then Tasks added by incremental consent."""
        calendar = self.consent(client, f"{API}/connections/google/start")
        assert calendar.status_code == 200, calendar.text
        tasks = self.consent(client, f"{API}/connections/google_tasks/start")
        assert tasks.status_code == 200, tasks.text
        body: dict[str, Any] = tasks.json()
        return body

    def select(self, client: TestClient, *list_ids: str, status: int = 200) -> dict[str, Any]:
        response = client.put(
            f"{API}/connections/google_tasks/lists", json={"list_ids": list(list_ids)}
        )
        assert response.status_code == status, response.text
        body: dict[str, Any] = response.json()
        return body

    def source_of(self, tenant: Tenant, list_id: str) -> UUID:
        rows = owner_rows(
            self.db,
            "SELECT id FROM sources WHERE user_id = :u AND source_type = 'gtasks_list'"
            " AND provider_container_id = :c",
            u=tenant.user_id,
            c=list_id,
        )
        source_id: UUID = rows[0][0]
        return source_id

    def sync(self, tenant: Tenant, list_id: str = MAIN, kind: str = "poll") -> SyncOutcome:
        outcome = sync_tasks_source(
            self.db.sync,
            self.runtime,
            self.clock,
            user_id=tenant.user_id,
            source_id=self.source_of(tenant, list_id),
            kind=kind,
        )
        assert outcome is not None
        self.drain()
        return outcome

    def tasks(self, tenant: Tenant) -> dict[str, Any]:
        """The user's canonical tasks by Google task ID, as the owner sees them."""
        rows = owner_rows(
            self.db,
            "SELECT * FROM tasks WHERE user_id = :u AND provider_task_id IS NOT NULL",
            u=tenant.user_id,
        )
        return {r.provider_task_id: r for r in rows}

    def versions(self, task_id: UUID) -> list[tuple[str, str]]:
        return [
            (r[0], r[1])
            for r in owner_rows(
                self.db,
                "SELECT change, status FROM task_versions WHERE task_id = :t ORDER BY version_no",
                t=task_id,
            )
        ]

    def events(self, tenant: Tenant, event_type: str) -> list[dict[str, Any]]:
        return [
            r[0]
            for r in owner_rows(
                self.db,
                "SELECT payload FROM outbox_events WHERE user_id = :u AND event_type = :e"
                " ORDER BY created_at",
                u=tenant.user_id,
                e=event_type,
            )
        ]

    def list_requests(self, list_id: str) -> list[str]:
        return [
            f"{path}?{query}" for _, path, query in self.mock.state.query_log if list_id in path
        ]

    def change(self, change: dict[str, Any]) -> None:
        """A change at Google, an hour on, stamped by the mock's own clock."""
        self.clock.advance(timedelta(hours=1))
        self.mock.state.now = self.clock.now()
        self.mock.state.tasks.apply_change({"list_id": MAIN, **change})


@pytest.fixture
def world(
    database: Database, mock: MockServer, keyring: Keyring, tmp_path: Path
) -> Iterator[TasksWorld]:
    with database.owner.begin() as conn:  # only this test's events and schedules
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
        conn.execute(text("UPDATE sync_schedule SET next_poll_at = 'infinity'"))
    harness = TasksWorld(database, mock, keyring, tmp_path / "objects")
    mock.state.now = START  # Google's clock and ours agree, after every fixture change
    yield harness
    harness.http.close()


def tasks_tenant(database: Database, label: str) -> Tenant:
    """A tenant whose only live Google connection is the one the test makes (``make_tenant``
    adds a placeholder account for the isolation suite; Tasks would ask which one to use)."""
    tenant = make_tenant(database.app, START, label=label)
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE connected_accounts SET status = 'disconnected' WHERE id = :a"),
            {"a": tenant.account_id},
        )
    return tenant


@pytest.fixture
def owner(database: Database) -> Tenant:
    return tasks_tenant(database, "tasks")


def connected(world: TasksWorld, owner: Tenant) -> TestClient:
    """Signed in, Tasks granted, the main list selected and synced once."""
    client = world.client(owner)
    world.connect(client)
    world.select(client, MAIN)
    world.drain()  # the first sync, requested by the selection
    return client


# --- TC-4.6-01 -----------------------------------------------------------------------------------


def test_tc_4_6_01_only_the_selected_list_syncs_with_dates_kept_as_dates(
    world: TasksWorld, owner: Tenant
) -> None:
    client = world.client(owner)
    body = world.connect(client)
    # Granting lists the task lists and selects none (REQ-4.2-02); nothing is read yet.
    assert body["tasks"]["granted"] is True
    lists = {entry["list_id"]: entry for entry in body["tasks"]["lists"]}
    assert set(lists) == {MAIN, ERRANDS}
    assert not any(entry["selected"] for entry in lists.values())
    assert world.list_requests(MAIN) == [] and world.list_requests(ERRANDS) == []

    chosen = world.select(client, MAIN)
    world.drain()
    assert [e["list_id"] for e in chosen["lists"] if e["selected"]] == [MAIN]
    tasks = world.tasks(owner)
    # The deleted task was never seen before, so it is not stored.
    assert set(tasks) == {REPORT, CHAPTER, VIVA, CLEARED}
    report = tasks[REPORT]
    assert (report.status, report.due_date, report.due_at, report.due_precision) == (
        "open",
        date(2026, 1, 12),
        None,
        "date",
    )  # a date-only due stays a date: no time is inferred (REQ-4.6-02)
    assert tasks[CHAPTER].provider_parent_id == REPORT
    viva = tasks[VIVA]
    assert viva.status == "done" and viva.completed_at == datetime(2026, 1, 3, 15, 30, tzinfo=UTC)
    assert tasks[CLEARED].hidden is True and tasks[CLEARED].status == "done"
    # Nothing outside the selected list was ever requested (REQ-4.6-01).
    assert world.list_requests(ERRANDS) == []
    assert INK not in str(world.mock.state.query_log)
    # Each selected list has its own updated-time cursor.
    cursor = owner_rows(
        world.db,
        "SELECT cursor_type, value, full_sync_required FROM sync_cursors WHERE source_id = :s",
        s=world.source_of(owner, MAIN),
    )[0]
    assert (cursor.cursor_type, cursor.value, cursor.full_sync_required) == (
        "tasks_updated_min",
        "2026-01-03T15:30:00.000Z",
        False,
    )
    # Canonical tasks through the API, as the Task contract.
    listed = client.get(f"{API}/tasks").json()
    assert {t["provider_task_id"] for t in listed} == {REPORT, CHAPTER, VIVA, CLEARED}
    assert listed[0]["status"] == "open"  # open tasks first
    one = client.get(f"{API}/tasks/{report.id}").json()
    assert (one["due"], one["due_precision"]) == ("2026-01-12", "date")
    # The connection shows the counts and the status of the selected list.
    lists_now = client.get(f"{API}/connections/google_tasks/lists").json()["lists"]
    main = next(e for e in lists_now if e["list_id"] == MAIN)
    assert (main["open_tasks"], main["done_tasks"]) == (2, 2)
    assert main["sync"] is not None


def test_changes_at_google_become_versions_and_deletions_cancel(
    world: TasksWorld, owner: Tenant
) -> None:
    connected(world, owner)
    before = world.tasks(owner)
    world.change(
        {
            "op": "patch",
            "task_id": REPORT,
            "fields": {"status": "completed", "completed": "2026-01-05T10:00:00.000Z"},
        }
    )
    world.change({"op": "patch", "task_id": CHAPTER, "fields": {"due": "2026-01-20T00:00:00.000Z"}})
    world.change({"op": "delete", "task_id": VIVA})
    outcome = world.sync(owner)
    assert outcome.status == "succeeded" and not outcome.resynced
    after = world.tasks(owner)
    assert after[REPORT].status == "done"
    assert after[REPORT].completed_at == datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
    assert after[CHAPTER].due_date == date(2026, 1, 20)
    # REQ-4.6-03: Google's deletion cancels the task and takes its item out of use.
    assert after[VIVA].status == "cancelled" and after[VIVA].completed_at is None
    item = owner_rows(
        world.db, "SELECT status FROM source_items WHERE id = :i", i=after[VIVA].source_item_id
    )[0]
    assert item.status == "deleted_at_provider"
    assert world.versions(after[REPORT].id) == [("created", "open"), ("completed", "done")]
    assert world.versions(after[CHAPTER].id) == [("created", "open"), ("due_changed", "open")]
    assert world.versions(after[VIVA].id) == [("created", "done"), ("cancelled", "cancelled")]
    assert after[CLEARED].row_version == before[CLEARED].row_version  # untouched
    changes = {(p["task_id"], p["change"]) for p in world.events(owner, "task.changed")}
    assert {
        (str(after[REPORT].id), "completed"),
        (str(after[CHAPTER].id), "due_changed"),
        (str(after[VIVA].id), "cancelled"),
    } <= changes
    deleted = world.events(owner, "source_item.deleted")
    assert [p["source_item_id"] for p in deleted] == [str(after[VIVA].source_item_id)]
    # The cancelled task is no longer offered for planning.
    client = world.client(owner)
    assert VIVA not in {t["provider_task_id"] for t in client.get(f"{API}/tasks").json()}


def test_a_redelivered_task_adds_no_version(world: TasksWorld, owner: Tenant) -> None:
    connected(world, owner)
    before = {k: v.row_version for k, v in world.tasks(owner).items()}
    outcome = world.sync(owner)  # the cursor's overlap reads the newest task again
    assert outcome.status == "succeeded" and outcome.items_changed == 0
    assert {k: v.row_version for k, v in world.tasks(owner).items()} == before


@pytest.mark.parametrize("refusal", [400, 410])
def test_an_invalid_cursor_forces_one_full_resync(
    world: TasksWorld, owner: Tenant, refusal: int
) -> None:
    """SRS Table 15, cursor invalid: Google refuses the updatedMin, the runner lists the whole
    list once, and what Google no longer has is cancelled; nothing is duplicated."""
    connected(world, owner)
    before = world.tasks(owner)
    world.mock.state.tasks.apply_change({"op": "purge", "list_id": MAIN, "task_id": CHAPTER})
    world.mock.state.now = datetime(2026, 3, 1, tzinfo=UTC)
    world.clock.advance(timedelta(days=30))
    world.mock.state.tasks.set_cursor_status(refusal)
    world.mock.state.tasks.invalidate_cursors()
    outcome = world.sync(owner)
    assert outcome.status == "succeeded" and outcome.resynced
    assert outcome.error_code == "cursor_invalid"
    assert outcome.items_changed == 0 and outcome.items_deleted == 1
    after = world.tasks(owner)
    assert set(after) == set(before)  # no duplicates
    assert after[CHAPTER].status == "cancelled"
    assert after[REPORT].row_version == before[REPORT].row_version
    queries = [q for q in world.list_requests(MAIN) if "/tasks/v1/lists/" in q]
    assert "updatedMin" in queries[-2] and "updatedMin" not in queries[-1]  # refused, then full
    jobs = owner_rows(
        world.db,
        "SELECT kind FROM sync_jobs WHERE source_id = :s ORDER BY started_at",
        s=world.source_of(owner, MAIN),
    )
    assert [j[0] for j in jobs][-1] in ("incremental", "initial")
    cursor = owner_rows(
        world.db,
        "SELECT full_sync_required FROM sync_cursors WHERE source_id = :s",
        s=world.source_of(owner, MAIN),
    )[0]
    assert cursor.full_sync_required is False


def test_reconciliation_cancels_a_task_google_dropped(world: TasksWorld, owner: Tenant) -> None:
    connected(world, owner)
    world.mock.state.tasks.apply_change({"op": "purge", "list_id": MAIN, "task_id": REPORT})
    world.mock.state.tasks.lists.append(
        {"kind": "tasks#taskList", "id": "bmV3LWxpc3Q", "title": "New"}
    )
    world.clock.advance(timedelta(hours=2))
    world.mock.state.now = world.clock.now()
    outcome = world.sync(owner, kind="reconcile")
    assert outcome.status == "succeeded" and outcome.items_deleted == 1
    assert world.tasks(owner)[REPORT].status == "cancelled"
    client = world.client(owner)
    listed = client.get(f"{API}/connections/google_tasks/lists").json()["lists"]
    assert "bmV3LWxpc3Q" in {e["list_id"] for e in listed}  # the lists were listed again
    assert "bmV3LWxpc3Q" not in {e["list_id"] for e in listed if e["selected"]}


# --- selection, consent and permissions ------------------------------------------------------------


def test_lists_need_the_tasks_grant_and_must_be_known(world: TasksWorld, owner: Tenant) -> None:
    client = world.client(owner)
    assert world.consent(client, f"{API}/connections/google/start").status_code == 200
    world.select(client, MAIN, status=403)  # Calendar only: Tasks not granted yet
    world.connect(client)
    world.select(client, "bm90LWEtbGlzdA", status=422)
    world.select(client, MAIN)
    consent = owner_rows(
        world.db,
        "SELECT version FROM consents WHERE user_id = :u AND consent_type = :t",
        u=owner.user_id,
        t=f"source:{world.source_of(owner, MAIN)}",
    )
    assert [c[0] for c in consent] == ["1.0"]
    granted = client.get(f"{API}/connections/google_tasks/lists").json()
    assert granted["granted"] is True and granted["consent"]["version"] == "1.0"
    assert TASKS_READONLY_SCOPE in str(
        owner_rows(
            world.db,
            "SELECT scopes_granted FROM connected_accounts WHERE id = :a",
            a=granted["account_id"],
        )[0][0]
    )


def test_deselecting_a_list_stops_collection_and_keeps_its_tasks(
    world: TasksWorld, owner: Tenant
) -> None:
    client = connected(world, owner)
    body = world.select(client)
    main = next(e for e in body["lists"] if e["list_id"] == MAIN)
    assert main["selected"] is False and main["retained_data"] == "usable"
    assert len(client.get(f"{API}/tasks").json()) == 4  # what was read stays usable
    world.mock.state.query_log.clear()
    assert (
        sync_tasks_source(
            world.db.sync,
            world.runtime,
            world.clock,
            user_id=owner.user_id,
            source_id=world.source_of(owner, MAIN),
        )
        is None
    )
    assert world.list_requests(MAIN) == []


def test_each_purpose_is_permitted_per_list(world: TasksWorld, owner: Tenant) -> None:
    """REQ-4.2-03, -04: a list's tasks are used only for the purposes it is permitted for."""
    client = connected(world, owner)
    source_id = world.source_of(owner, MAIN)
    assert len(client.get(f"{API}/tasks").json()) == 4  # planning is on by default
    assert client.get(f"{API}/tasks", params={"purpose": "research_export"}).json() == []
    denied = client.post(f"{API}/sources/{source_id}/permissions/planning/deny")
    assert denied.status_code in (200, 204), denied.text
    assert client.get(f"{API}/tasks").json() == []
    task_id = world.tasks(owner)[REPORT].id
    assert client.get(f"{API}/tasks/{task_id}").status_code == 404
    assert len(client.get(f"{API}/tasks", params={"purpose": "chat"}).json()) == 4
    allowed = client.post(f"{API}/sources/{source_id}/permissions/planning/allow")
    assert allowed.status_code in (200, 204), allowed.text
    assert len(client.get(f"{API}/tasks").json()) == 4


def test_a_completion_is_recorded_as_behaviour_activity(world: TasksWorld, owner: Tenant) -> None:
    connected(world, owner)
    world.change(
        {
            "op": "patch",
            "task_id": REPORT,
            "fields": {"status": "completed", "completed": "2026-01-05T11:00:00.000Z"},
        }
    )
    world.sync(owner)
    rows = owner_rows(
        world.db,
        "SELECT event_type, source_id FROM activity_events WHERE user_id = :u"
        " AND event_type = 'task.completed'",
        u=owner.user_id,
    )
    # The viva task (done at the first sync), the cleared one, and the report just now.
    assert len(rows) == 3
    assert {r.source_id for r in rows} == {world.source_of(owner, MAIN)}


# --- RLS, deletion and disconnect ------------------------------------------------------------------


def test_another_user_sees_none_of_the_tasks(
    world: TasksWorld, owner: Tenant, database: Database
) -> None:
    connected(world, owner)
    other = tasks_tenant(database, "tasks-other")
    with tenant_transaction(database.app, other.user_id) as session:
        for table in ("tasks", "task_versions", "task_list_candidates"):
            assert session.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
    client = world.client(other)
    assert client.get(f"{API}/tasks").json() == []
    task_id = world.tasks(owner)[REPORT].id
    assert client.get(f"{API}/tasks/{task_id}").status_code == 404


def test_deleting_a_task_item_leaves_no_residue(world: TasksWorld, owner: Tenant) -> None:
    connected(world, owner)
    task = world.tasks(owner)[REPORT]
    ctx = AuthContext(owner.user_id, owner.user_id, DataClass.SYNTHETIC)
    request_id = request_document_deletion(
        world.db.app, ctx, task.source_item_id, now=world.clock.now()
    )
    world.drain()
    assert REPORT not in world.tasks(owner)
    for sql in (
        "SELECT count(*) FROM task_versions WHERE task_id = :t",
        "SELECT count(*) FROM tasks WHERE id = :t",
    ):
        assert owner_rows(world.db, sql, t=task.id)[0][0] == 0
    status = owner_rows(
        world.db, "SELECT status FROM deletion_requests WHERE id = :r", r=request_id
    )[0][0]
    assert status == "completed"
    assert len(world.tasks(owner)) == 3  # the rest of the list is untouched


@pytest.mark.parametrize("choice", ["stop_collection", "stop_and_exclude", "stop_and_delete"])
def test_disconnecting_tasks_with_each_choice(
    world: TasksWorld, owner: Tenant, choice: str
) -> None:
    client = connected(world, owner)
    response = client.post(f"{API}/connections/google_tasks/disconnect", json={"choice": choice})
    assert response.status_code == 200, response.text
    world.drain()
    source = owner_rows(
        world.db,
        "SELECT connection_status, retained_data_policy FROM sources WHERE id = :s",
        s=world.source_of(owner, MAIN),
    )[0]
    assert source.connection_status == "disconnected"
    listed = client.get(f"{API}/tasks").json()
    if choice == "stop_collection":
        assert len(listed) == 4 and source.retained_data_policy == "usable"
    elif choice == "stop_and_exclude":
        assert listed == [] and len(world.tasks(owner)) == 4  # kept, never used
    else:
        assert listed == [] and world.tasks(owner) == {}
    # The Google grant is shared with Calendar: the token stays.
    account_id = client.get(f"{API}/connections/google_tasks/lists").json()["account_id"]
    tokens = owner_rows(
        world.db,
        "SELECT count(*) FROM secrets.oauth_tokens WHERE connected_account_id = :a",
        a=account_id,
    )
    assert tokens[0][0] == 1
