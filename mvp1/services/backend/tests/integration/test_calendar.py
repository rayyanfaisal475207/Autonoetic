"""MVP1 7 Google Calendar read: connect, select, sync, schedule, status and disconnect.

Runs the real API, worker dispatcher, sync runner and database roles against the mock Google
provider on a local port (fixture scenarios from the plan's "Done when").
"""

import html
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
import pytest
from autonoetic_contracts.ids import uuid7
from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockServer, MockState
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.calendar.schedule import claim_and_request
from autonoetic.calendar.service import CalendarRuntime, sync_source
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.connectors import expiry
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.db.engine import tenant_transaction
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic.projections.relay import relay_once
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.registry import JobContext
from autonoetic.workers.dispatch import WorkerDeps, dispatch
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

PRIMARY = "student@example.edu"
GROUP = "fyp-group@group.calendar.example.edu"
FAMILY = "family@group.calendar.example.com"
NARROW = (
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly "
    "https://www.googleapis.com/auth/calendar.events.readonly"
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


class Calendar:
    """API + worker + mock Google, sharing one simulated clock."""

    def __init__(
        self, db: Database, mock: MockServer, keyring: Keyring, chroma_url: str, root: Path
    ) -> None:
        self.db, self.mock = db, mock
        self.clock = SimulatedClock(START)
        self.http = httpx.Client(timeout=2.0)
        self.sleeps: list[float] = []
        self.runtime = CalendarRuntime(
            keyring=keyring,
            oauth=OAuthClientConfig(
                provider="google",
                client_id="mock-client-id",
                client_secret=SecretStr("mock-client-secret"),
                authorize_url=f"{mock.base_url}/o/oauth2/v2/auth",
                token_url=f"{mock.base_url}/token",
                revoke_url=f"{mock.base_url}/revoke",
                redirect_uri="http://testserver/api/v1/connections/google/callback",
            ),
            http=self.http,
            api_base=f"{mock.base_url}/calendar/v3",
            page_size=2,
            sleep=self.sleeps.append,
        )
        self.deps = WorkerDeps(
            db.sync,
            FilesystemObjectStore(root),
            ChromaVectorStore(chroma_url),
            HashingEmbedder(),
            self.clock,
            calendar=self.runtime,
        )
        self.ran: list[str] = []

    def client(self, tenant: Tenant, settings: Settings | None = None) -> TestClient:
        app = create_app(
            settings=settings or Settings(environment="test"),
            engine=self.db.app,
            clock=self.clock,
            calendar=self.runtime,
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

    def connect(self, client: TestClient) -> dict[str, Any]:
        start = client.post("/api/v1/connections/google/start")
        assert start.status_code == 200, start.text
        consent = self.http.get(start.json()["authorization_url"], follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        callback = client.get(
            "/api/v1/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )
        assert callback.status_code == 200, callback.text
        body: dict[str, Any] = callback.json()
        return body

    def select(self, client: TestClient, account: str, *calendars: str) -> dict[str, Any]:
        response = client.put(
            f"/api/v1/connections/{account}/calendars", json={"calendar_ids": list(calendars)}
        )
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    def requests_to(self, fragment: str) -> int:
        return sum(1 for _, path in self.mock.state.requests if fragment in path)

    def events(self, tenant: Tenant) -> dict[str, dict[str, Any]]:
        rows = owner_rows(
            self.db,
            "SELECT e.provider_event_id, e.status, e.title, e.start_at, e.end_at, e.start_date,"
            " e.end_date, e.all_day, e.time_zone, e.recurrence, e.recurring_event_id,"
            " e.original_start_at, i.status AS item_status, e.id"
            " FROM calendar_events e JOIN source_items i ON i.id = e.source_item_id"
            " WHERE e.user_id = :u",
            u=tenant.user_id,
        )
        return {r.provider_event_id: dict(r._mapping) for r in rows}

    def eligible(self, tenant: Tenant, event_id: UUID) -> bool:
        with tenant_transaction(self.db.app, tenant.user_id) as session:
            return bool(
                session.execute(
                    text("SELECT calendar_event_eligible(:e, 'chat')"), {"e": event_id}
                ).scalar_one()
            )

    def chunk_states(self, tenant: Tenant, event_id: str) -> list[tuple[str, bool]]:
        """(chunk text, eligible for chat now) for every description chunk of one event."""
        with tenant_transaction(self.db.app, tenant.user_id) as session:
            rows = session.execute(
                text(
                    "SELECT c.text, chunk_eligible(c.id, 'chat', false) FROM chunks c"
                    " JOIN document_versions v ON v.id = c.document_version_id"
                    " JOIN calendar_events e ON e.source_item_id = v.source_item_id"
                    " WHERE e.provider_event_id = :p AND e.user_id = :u ORDER BY v.version_no, c.ordinal"
                ),
                {"p": event_id, "u": tenant.user_id},
            ).all()
        return [(r[0], r[1]) for r in rows]


@pytest.fixture
def cal(
    database: Database, mock: MockServer, keyring: Keyring, chroma_url: str, tmp_path: Path
) -> Iterator[Calendar]:
    with database.owner.begin() as conn:  # only this test's events and schedules
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
        conn.execute(text("UPDATE sync_schedule SET next_poll_at = 'infinity'"))
    harness = Calendar(database, mock, keyring, chroma_url, tmp_path / "objects")
    yield harness
    harness.http.close()


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="gcal")


@pytest.fixture
def client(cal: Calendar, tenant: Tenant) -> Iterator[TestClient]:
    with cal.client(tenant) as c:
        yield c


def _connected(cal: Calendar, client: TestClient, *calendars: str) -> str:
    account = cal.connect(client)["id"]
    cal.select(client, account, *calendars)
    cal.drain()
    return str(account)


# --- connect and select ------------------------------------------------------------------------


def test_connect_lists_calendars_but_syncs_nothing_until_selected(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = cal.connect(client)
    assert account["status"] == "connected" and account["oauth_mode"] == "testing"
    assert sorted(account["scopes"]) == sorted(NARROW.split())  # the narrow read pair only
    reauth_by = datetime.fromisoformat(account["reauth_by"])
    assert reauth_by == START + timedelta(days=7)  # Testing-mode refresh tokens
    assert [c["calendar_id"] for c in account["calendars"]] == [PRIMARY, GROUP, FAMILY]
    assert not any(c["selected"] for c in account["calendars"])
    assert account["calendars"][0]["time_zone"] == "Asia/Karachi"
    assert cal.requests_to("/events") == 0  # listing never syncs
    assert account["display_email"] == PRIMARY
    tokens = owner_rows(
        cal.db,
        "SELECT count(*) FROM secrets.oauth_tokens WHERE connected_account_id = :a",
        a=account["id"],
    )
    assert tokens[0][0] == 1


def test_missing_scopes_are_refused(cal: Calendar, client: TestClient) -> None:
    cal.mock.state.oauth.granted_scopes = (
        "https://www.googleapis.com/auth/calendar.calendarlist.readonly"
    )
    start = client.post("/api/v1/connections/google/start").json()["authorization_url"]
    query = parse_qs(
        urlparse(cal.http.get(start, follow_redirects=False).headers["location"]).query
    )
    callback = client.get(
        "/api/v1/connections/google/callback",
        params={"code": query["code"][0], "state": query["state"][0]},
    )
    assert callback.status_code == 403 and callback.json()["code"] == "precondition_failed"
    assert all(c["calendars"] == [] for c in client.get("/api/v1/connections").json())


def test_selected_calendars_sync_and_unselected_is_never_read(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY, GROUP)
    assert cal.requests_to(f"/calendars/{FAMILY}") == 0
    events = cal.events(tenant)
    assert set(events) == {
        "lecture-ml",
        "lecture-ml_20260119T040000Z",
        "supervisor-meeting-1",
        "assignment-2-due",
        "society-meetup",
        "fyp-standup",
    }
    lecture = events["lecture-ml"]
    assert lecture["start_at"] == datetime(2026, 1, 5, 4, 0, tzinfo=UTC)  # 09:00 +05:00
    assert lecture["recurrence"] == ["RRULE:FREQ=WEEKLY;COUNT=14;BYDAY=MO"]
    moved = events["lecture-ml_20260119T040000Z"]
    assert moved["recurring_event_id"] == "lecture-ml"
    assert moved["original_start_at"] == datetime(2026, 1, 19, 4, 0, tzinfo=UTC)
    due = events["assignment-2-due"]
    assert due["all_day"] and str(due["start_date"]) == "2026-01-23" and due["start_at"] is None
    # Status: both selected calendars up to date, family listed but not selected.
    status = client.get(f"/api/v1/connections/{account}").json()
    by_id = {c["calendar_id"]: c for c in status["calendars"]}
    assert by_id[PRIMARY]["sync"]["state"] == "up_to_date" and by_id[PRIMARY]["sync"]["events"] == 5
    assert by_id[GROUP]["sync"]["events"] == 1
    assert by_id[FAMILY]["selected"] is False and by_id[FAMILY]["sync"] is None
    assert by_id[PRIMARY]["sync"]["next_sync_at"] is not None
    consents = [c["consent_type"] for c in client.get("/api/v1/consents").json()]
    assert f"source:{by_id[PRIMARY]['source_id']}" in consents


def test_attendees_are_raw_observations_and_links_are_dropped(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    _connected(cal, client, PRIMARY, GROUP)
    people = owner_rows(
        cal.db,
        "SELECT o.role, o.email, o.display_name, o.response_status, o.is_self"
        " FROM identity_observations o JOIN calendar_events e ON e.source_item_id = o.source_item_id"
        " WHERE e.provider_event_id = 'supervisor-meeting-1' AND o.user_id = :u"
        " ORDER BY o.role DESC, o.email",
        u=tenant.user_id,
    )
    assert [tuple(p) for p in people] == [
        ("organizer", "supervisor@example.edu", "Dr. Ayesha Malik", None, False),
        ("attendee", "ali.khan@example.edu", "Ali Khan", "needsAction", False),
        ("attendee", "student@example.edu", None, "accepted", True),
        ("attendee", "supervisor@example.edu", "Dr. Ayesha Malik", "accepted", False),
    ]
    # Two "Ali Khan" observations with different emails stay separate (no merging in MVP 1).
    alis = owner_rows(
        cal.db,
        "SELECT DISTINCT email FROM identity_observations WHERE user_id = :u AND display_name = 'Ali Khan'",
        u=tenant.user_id,
    )
    assert {a[0] for a in alis} == {"ali.khan@example.edu", "ali.khan@example.org"}
    stored = owner_rows(
        cal.db, "SELECT count(*) FROM calendar_events WHERE title LIKE '%meet.example%'"
    )
    assert stored[0][0] == 0


def test_description_becomes_searchable_chunks(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    _connected(cal, client, PRIMARY)
    chunks = cal.chunk_states(tenant, "supervisor-meeting-1")
    assert len(chunks) == 1 and chunks[0][1]
    assert chunks[0][0] == "FYP supervisor meeting\n\nBring the revised project charter."
    assert "chroma_projector" in cal.ran  # projected like document chunks
    hits = owner_rows(
        cal.db,
        "SELECT count(*) FROM chunks WHERE user_id = :u AND tsv @@ websearch_to_tsquery('english', 'charter')",
        u=tenant.user_id,
    )
    assert hits[0][0] == 1


def test_minimization_window_drops_old_one_off_events(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    cal.mock.state.apply_change(
        PRIMARY,
        {
            "id": "old-exam",
            "summary": "Old exam",
            "start": {"dateTime": "2025-09-01T09:00:00+05:00"},
            "end": {"dateTime": "2025-09-01T11:00:00+05:00"},
        },
    )
    _connected(cal, client, PRIMARY)
    assert "old-exam" not in cal.events(tenant)  # 90-day window before START


# --- changes ----------------------------------------------------------------------------------


def _poll(cal: Calendar, minutes: int = 16) -> list[str]:
    cal.clock.advance(timedelta(minutes=minutes))
    claims = claim_and_request(cal.db.sync, now=cal.clock.now())
    cal.drain()
    return sorted(c.kind for c in claims)


def test_incremental_update_moves_event_and_versions_description(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    _connected(cal, client, PRIMARY)
    cal.mock.state.apply_change(
        PRIMARY,
        {
            "id": "supervisor-meeting-1",
            "start": {"dateTime": "2026-01-08T15:00:00+05:00"},
            "end": {"dateTime": "2026-01-08T15:45:00+05:00"},
            "description": "Bring the charter <b>and</b> the Gantt chart.",
        },
    )
    assert _poll(cal) == ["poll"]
    event = cal.events(tenant)["supervisor-meeting-1"]
    assert event["start_at"] == datetime(2026, 1, 8, 10, 0, tzinfo=UTC)
    chunks = cal.chunk_states(tenant, "supervisor-meeting-1")
    assert [c[1] for c in chunks] == [False, True]  # the old description is no longer current
    assert chunks[1][0].endswith("Bring the charter and the Gantt chart.")  # HTML stripped
    jobs = owner_rows(
        cal.db,
        "SELECT kind, status FROM sync_jobs WHERE user_id = :u ORDER BY started_at",
        u=tenant.user_id,
    )
    assert [tuple(j) for j in jobs] == [("initial", "succeeded"), ("incremental", "succeeded")]


def test_cancelled_recurring_instance_and_cancelled_event(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    _connected(cal, client, PRIMARY)
    cal.mock.state.apply_change(
        PRIMARY,
        {
            "id": "lecture-ml_20260126T040000Z",
            "status": "cancelled",
            "recurringEventId": "lecture-ml",
            "originalStartTime": {
                "dateTime": "2026-01-26T09:00:00+05:00",
                "timeZone": "Asia/Karachi",
            },
        },
    )
    cal.mock.state.apply_change(PRIMARY, {"id": "supervisor-meeting-1", "status": "cancelled"})
    _poll(cal)
    events = cal.events(tenant)
    instance = events["lecture-ml_20260126T040000Z"]
    assert instance["status"] == "cancelled" and instance["recurring_event_id"] == "lecture-ml"
    assert instance["original_start_at"] == datetime(2026, 1, 26, 4, 0, tzinfo=UTC)
    assert instance["item_status"] == "active" and cal.eligible(tenant, instance["id"])
    assert events["lecture-ml"]["status"] == "confirmed"  # the series is untouched
    meeting = events["supervisor-meeting-1"]
    assert meeting["status"] == "cancelled" and meeting["item_status"] == "deleted_at_provider"
    assert not cal.eligible(tenant, meeting["id"])
    assert [c[1] for c in cal.chunk_states(tenant, "supervisor-meeting-1")] == [False]
    listed = client.get(
        "/api/v1/calendar/events",
        params={"start": "2026-01-26T00:00:00Z", "end": "2026-01-27T00:00:00Z"},
    ).json()
    titles = {(e["title"], e["status"]) for e in listed}
    assert (None, "cancelled") in titles  # the cancelled occurrence, next to its series
    assert ("CS-401 Machine Learning lecture", "confirmed") in titles


def test_a_cancelled_occurrence_is_found_by_its_day_and_series_title(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    """A cancelled occurrence has no start and often no title of its own; retrieval finds it by
    the day it would have been and its series' title, in the user's time zone."""
    from autonoetic.retrieval.query import plan_query
    from autonoetic.retrieval.retrievers import structured_events

    _connected(cal, client, PRIMARY)
    cal.mock.state.apply_change(
        PRIMARY,
        {
            "id": "lecture-ml_20260126T040000Z",
            "status": "cancelled",
            "recurringEventId": "lecture-ml",
            "originalStartTime": {
                "dateTime": "2026-01-26T09:00:00+05:00",
                "timeZone": "Asia/Karachi",
            },
        },
    )
    _poll(cal)
    series = cal.events(tenant)["lecture-ml"]["title"]
    plan = plan_query(
        f"Is the {series} on 26 January still on?",
        now=datetime(2026, 1, 20, tzinfo=UTC),
        timezone="Asia/Karachi",
    )
    with tenant_transaction(cal.db.app, tenant.user_id) as session:
        found = structured_events(session, plan)
    cancelled = [c for c in found if c.meta.get("status") == "cancelled"]
    assert cancelled, [c.text for c in found]
    text = cancelled[0].text
    assert series in text and "Monday 26 January 2026, 09:00 (Asia/Karachi)" in text
    assert "one occurrence of a repeating event" in text


def test_stale_sync_token_triggers_one_full_resync(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    _connected(cal, client, PRIMARY)
    before = cal.events(tenant)
    cal.mock.state.invalidate_sync_tokens()
    _poll(cal)
    after = cal.events(tenant)
    assert {k: v["id"] for k, v in after.items()} == {k: v["id"] for k, v in before.items()}
    jobs = owner_rows(
        cal.db,
        "SELECT error_code FROM sync_jobs WHERE user_id = :u ORDER BY started_at DESC LIMIT 1",
        u=tenant.user_id,
    )
    assert jobs[0][0] == "cursor_invalid"
    assert (
        owner_rows(
            cal.db,
            "SELECT count(*) FROM source_items WHERE user_id = :u AND item_kind = 'calendar_event'",
            u=tenant.user_id,
        )[0][0]
        == 5
    )


def test_dst_boundary_times_land_on_the_right_instant(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    ny = "America/New_York"
    for change in (
        {  # spans the 2026-03-08 spring-forward gap: 01:30 EST to 03:30 EDT is one hour
            "id": "dst-night-shift",
            "summary": "Night shift",
            "start": {"dateTime": "2026-03-08T01:30:00", "timeZone": ny},
            "end": {"dateTime": "2026-03-08T03:30:00", "timeZone": ny},
        },
        {  # weekly 09:00 New York series across the change, kept as a master
            "id": "ny-sync",
            "summary": "NY office sync",
            "start": {"dateTime": "2026-03-02T09:00:00-05:00", "timeZone": ny},
            "end": {"dateTime": "2026-03-02T09:30:00-05:00", "timeZone": ny},
            "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=4"],
        },
        {  # the first occurrence after the change, moved by 30 minutes
            "id": "ny-sync_20260309T130000Z",
            "summary": "NY office sync (late)",
            "recurringEventId": "ny-sync",
            "originalStartTime": {"dateTime": "2026-03-09T09:00:00-04:00", "timeZone": ny},
            "start": {"dateTime": "2026-03-09T09:30:00-04:00", "timeZone": ny},
            "end": {"dateTime": "2026-03-09T10:00:00-04:00", "timeZone": ny},
        },
    ):
        cal.mock.state.apply_change(PRIMARY, change)
    _connected(cal, client, PRIMARY)
    events = cal.events(tenant)
    night = events["dst-night-shift"]
    assert night["start_at"] == datetime(2026, 3, 8, 6, 30, tzinfo=UTC)
    assert night["end_at"] == datetime(2026, 3, 8, 7, 30, tzinfo=UTC)
    assert night["end_at"] - night["start_at"] == timedelta(hours=1)
    series = events["ny-sync"]
    assert series["start_at"] == datetime(2026, 3, 2, 14, 0, tzinfo=UTC)
    assert series["time_zone"] == ny and series["recurrence"] == [
        "RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=4"
    ]
    late = events["ny-sync_20260309T130000Z"]
    assert late["original_start_at"] == datetime(2026, 3, 9, 13, 0, tzinfo=UTC)  # EDT, not EST
    assert late["start_at"] == datetime(2026, 3, 9, 13, 30, tzinfo=UTC)


def test_deleted_calendar_is_permission_lost(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY)
    meeting = cal.events(tenant)["supervisor-meeting-1"]
    cal.mock.state.deleted_calendars.add(PRIMARY)
    _poll(cal)
    status = client.get(f"/api/v1/connections/{account}").json()
    primary = next(c for c in status["calendars"] if c["calendar_id"] == PRIMARY)
    assert (
        primary["sync"]["state"] == "error" and primary["sync"]["error_code"] == "permission_lost"
    )
    assert not cal.eligible(tenant, meeting["id"])
    assert _poll(cal) == []  # a blocked calendar is not polled again


# --- schedule and reconciliation ---------------------------------------------------------------


def test_polls_every_15_minutes_and_reconciles_hourly(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    _connected(cal, client, PRIMARY, GROUP)
    assert claim_and_request(cal.db.sync, now=cal.clock.now()) == []  # just synced
    assert _poll(cal, minutes=5) == []
    assert _poll(cal, minutes=11) == ["poll", "poll"]
    assert _poll(cal, minutes=1) == []  # claimed runs are not handed out twice
    # An event removed upstream without a change notice is caught by reconciliation.
    del cal.mock.state.events[PRIMARY]["society-meetup"]
    assert _poll(cal, minutes=15) == ["poll", "poll"]
    assert cal.events(tenant)["society-meetup"]["item_status"] == "active"  # polls can't see it
    assert _poll(cal, minutes=30) == ["reconcile", "reconcile"]
    assert cal.events(tenant)["society-meetup"]["item_status"] == "deleted_at_provider"
    kinds = owner_rows(cal.db, "SELECT kind FROM sync_jobs WHERE user_id = :u", u=tenant.user_id)
    assert "reconcile" in {k[0] for k in kinds}


def test_testing_mode_expiry_needs_reauth_then_resumes(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY)
    cal.clock.advance(timedelta(days=7, minutes=1))
    cal.mock.state.revoke_refresh_tokens()  # what Google does to a 7-day Testing token
    cal.mock.state.expire_access_tokens()
    claim_and_request(cal.db.sync, now=cal.clock.now())
    cal.drain()
    client.close()
    client = cal.client(tenant)  # the week-old login session has expired too
    status = client.get(f"/api/v1/connections/{account}").json()
    assert status["status"] == "reauth_required"
    assert status["calendars"][0]["sync"]["state"] == "reauth_required"
    assert client.post(f"/api/v1/connections/{account}/sync").status_code == 409
    assert _poll(cal) == []  # no syncs while the grant is gone
    # Reconnecting the same Google account resumes: same account, same calendars, no new
    # selection. The claim that failed was the hourly reconciliation (a full listing), so
    # that full listing is still owed and runs first; nothing is duplicated.
    cal.mock.state.apply_change(PRIMARY, {"id": "society-meetup", "summary": "Coding society AGM"})
    again = cal.connect(client)
    assert again["id"] == account and again["status"] == "connected"
    cal.drain()
    assert cal.events(tenant)["society-meetup"]["title"] == "Coding society AGM"
    last = owner_rows(
        cal.db,
        "SELECT kind FROM sync_jobs WHERE user_id = :u ORDER BY started_at DESC LIMIT 1",
        u=tenant.user_id,
    )
    assert last[0][0] == "initial"
    items = owner_rows(
        cal.db,
        "SELECT count(*) FROM source_items WHERE user_id = :u AND item_kind = 'calendar_event'",
        u=tenant.user_id,
    )
    assert items[0][0] == 5
    client.close()


def _expiry_job(cal: Calendar, tenant: Tenant) -> str:
    handler = default_registry().handler(expiry.JOB_KIND)
    assert handler is not None
    now = cal.clock.now()
    return str(
        handler(
            JobContext(
                engine=cal.db.sync,
                clock=cal.clock,
                user_id=tenant.user_id,
                run_id=uuid7(now),
                job_id=uuid7(now),
                job_kind=expiry.JOB_KIND,
                job_key="",
                source_id=None,
                trigger="schedule",
                scheduled_for=now,
                time_zone="Asia/Karachi",
                attempt=1,
                config_version="scheduling-v1",
            )
        )
    )


def _warnings(cal: Calendar, tenant: Tenant) -> list[Any]:
    return owner_rows(
        cal.db,
        "SELECT id, status, scheduled_for, interrupt FROM notifications"
        " WHERE user_id = :u AND kind = 'connection_expiry' ORDER BY created_at",
        u=tenant.user_id,
    )


def _access(cal: Calendar, tenant: Tenant) -> tuple[Any, ...]:
    scopes = owner_rows(
        cal.db, "SELECT scopes_granted FROM connected_accounts WHERE user_id = :u", u=tenant.user_id
    )
    sources = owner_rows(
        cal.db,
        "SELECT provider_container_id, connection_status FROM sources WHERE user_id = :u"
        " ORDER BY provider_container_id",
        u=tenant.user_id,
    )
    with tenant_transaction(cal.db.app, tenant.user_id) as session:
        eligible = session.execute(
            text("SELECT count(*) FROM sources s WHERE source_eligible(s.id, 'chat')")
        ).scalar_one()
    return (sorted(map(tuple, scopes)), [tuple(r) for r in sources], eligible)


def test_testing_mode_expiry_is_warned_24_hours_before_and_a_failure_widens_nothing(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    """TC-4.2-06 (REQ-4.2-16, REQ-4.2-17): one quiet feed warning from 24 hours before the
    Testing-mode expiry; a provider read failure at that time never widens access, switches
    source or becomes a write; reconnecting withdraws the warning."""
    account = _connected(cal, client, PRIMARY)
    reauth_by = datetime.fromisoformat(
        client.get(f"/api/v1/connections/{account}").json()["reauth_by"]
    )
    cal.clock.advance(reauth_by - timedelta(hours=24, minutes=1) - cal.clock.now())
    assert _expiry_job(cal, tenant) == "none_due" and _warnings(cal, tenant) == []

    before = _access(cal, tenant)
    cal.mock.state.requests.clear()
    cal.mock.state.faults.append(Fault(kind="server_error", path="/events$", times=5))
    cal.clock.advance(timedelta(minutes=2))  # now inside the last 24 hours
    claim_and_request(cal.db.sync, now=cal.clock.now())
    cal.drain()  # the poll fails after its retries
    assert _expiry_job(cal, tenant) == f"warned:{account}"
    assert _expiry_job(cal, tenant) == "none_due"  # once per expiry
    warnings = _warnings(cal, tenant)
    assert len(warnings) == 1 and warnings[0].status == "unread"
    assert warnings[0].scheduled_for == reauth_by and warnings[0].interrupt is False
    assert _access(cal, tenant) == before  # nothing widened, no source switched
    writes = [
        p for m, p in cal.mock.state.requests if m != "GET" and p not in ("/token", "/revoke")
    ]
    assert writes == []  # a read failure never becomes a write

    client.close()
    client = cal.client(tenant)  # the six-day-old login session has expired
    feed = client.get("/api/v1/notifications").json()["items"]
    shown = [i for i in feed if i["kind"] == "connection_expiry"]
    assert len(shown) == 1 and shown[0]["topic_key"] == f"connection:{account}"
    assert "Reconnect" in shown[0]["title"]

    again = cal.connect(client)  # reconnecting moves the expiry on
    assert again["id"] == account
    assert _expiry_job(cal, tenant) == "none_due"
    assert [w.status for w in _warnings(cal, tenant)] == ["withdrawn"]
    client.close()


def test_sync_progress_and_failed_items_with_retry_and_discard(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    """REQ-4.2-08: the status counts the current full read. REQ-4.2-12: an item that couldn't
    be processed is counted on the card, and retried (one full sync) or discarded."""
    account = _connected(cal, client, PRIMARY)
    calendar = client.get(f"/api/v1/connections/{account}").json()["calendars"][0]
    progress = calendar["sync"]["progress"]
    assert progress["initial_complete"] is True and progress["runs"] == 1
    assert progress["items_seen"] >= progress["items_stored"] > 0
    assert calendar["sync"]["failed_items"] == 0
    source = calendar["source_id"]

    cal.mock.state.faults.append(Fault(kind="server_error", path="/events$", times=5))
    _poll(cal)  # retries exhausted: one dead-lettered failure
    status = client.get(f"/api/v1/connections/{account}").json()["calendars"][0]["sync"]
    assert status["failed_items"] == 1 and status["progress"]["runs"] == 2
    failures = client.get(f"/api/v1/sources/{source}/failures").json()["failures"]
    assert len(failures) == 1 and failures[0]["error_class"] == "retryable"

    cal.clock.advance(timedelta(minutes=1))  # the user looks, then retries
    retried = client.post(f"/api/v1/sources/{source}/failures/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json() == {"resolved": 1, "sync_requested": True}
    cal.drain()  # the full sync reads every event again; nothing is duplicated
    status = client.get(f"/api/v1/connections/{account}").json()["calendars"][0]["sync"]
    assert status["failed_items"] == 0 and status["state"] == "up_to_date"
    last = owner_rows(
        cal.db,
        "SELECT kind, status FROM sync_jobs WHERE source_id = :s ORDER BY started_at DESC LIMIT 1",
        s=source,
    )[0]
    assert (last.kind, last.status) == ("initial", "succeeded")
    assert status["progress"]["runs"] == 1  # a new full read began

    cal.mock.state.faults.append(Fault(kind="server_error", path="/events$", times=5))
    _poll(cal)
    discarded = client.post(f"/api/v1/sources/{source}/failures/discard", json={})
    assert discarded.json() == {"resolved": 1, "sync_requested": False}
    assert client.get(f"/api/v1/sources/{source}/failures").json()["failures"] == []
    resolutions = owner_rows(
        cal.db,
        "SELECT f.resolution FROM sync_failures f JOIN sync_jobs j ON j.id = f.sync_job_id"
        " WHERE j.source_id = :s ORDER BY f.created_at",
        s=source,
    )
    assert [r[0] for r in resolutions] == ["retried", "discarded"]

    client.post(f"/api/v1/connections/{account}/disconnect", json={})
    cal.mock.state.faults.append(Fault(kind="server_error", path="/events$", times=5))
    stopped = client.post(f"/api/v1/sources/{source}/failures/retry", json={})
    assert stopped.status_code == 409  # a source not being collected is not read again


def _make_tokens_unreadable(cal: Calendar, account: str) -> None:
    """As if the key that encrypted them had been removed from AUTONOETIC_TOKEN_KEYS."""
    with cal.db.owner.begin() as conn:
        conn.execute(
            text("UPDATE secrets.oauth_tokens SET key_id = 'k0' WHERE connected_account_id = :a"),
            {"a": account},
        )


def test_unreadable_tokens_need_reauth_instead_of_failing_every_poll(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY)
    _make_tokens_unreadable(cal, account)
    requests_before = cal.requests_to("/events")
    assert _poll(cal) == ["poll"]  # the claim runs and fails cleanly, without raising
    status = client.get(f"/api/v1/connections/{account}").json()
    assert status["status"] == "reauth_required"
    assert status["calendars"][0]["sync"]["state"] == "reauth_required"
    code = owner_rows(
        cal.db, "SELECT last_error_code FROM connected_accounts WHERE id = :a", a=account
    )[0][0]
    assert code == "token_unreadable"
    assert cal.requests_to("/events") == requests_before  # nothing was sent to Google
    assert _poll(cal) == []  # and nothing is claimed again until the user reconnects


def test_disconnect_completes_when_tokens_are_unreadable(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY)
    _make_tokens_unreadable(cal, account)
    out = client.post(f"/api/v1/connections/{account}/disconnect", json={})
    assert out.status_code == 200
    cal.drain()  # cannot revoke what it cannot read, but the tokens are deleted all the same
    remaining = owner_rows(
        cal.db,
        "SELECT count(*) FROM secrets.oauth_tokens WHERE connected_account_id = :a",
        a=account,
    )
    assert remaining[0][0] == 0


def test_the_move_to_reauth_required_is_audited_once(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY, GROUP)
    cal.mock.state.revoke_refresh_tokens()
    cal.mock.state.expire_access_tokens()
    assert _poll(cal) == ["poll", "poll"]  # both calendars fail; the account changes once
    assert _poll(cal) == []
    rows = owner_rows(
        cal.db,
        "SELECT actor, target_id, details->>'code' FROM audit_log"
        " WHERE user_id = :u AND action = 'connection.reauth_required'",
        u=tenant.user_id,
    )
    assert [(r[0], r[1], r[2]) for r in rows] == [("system", account, "invalid_grant")]


def test_reconciliation_refreshes_the_calendar_list(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY, GROUP)
    listed = cal.requests_to("/calendarList")
    cal.mock.state.deleted_calendars.add(FAMILY)  # never selected: it simply leaves the list
    assert _poll(cal, minutes=61) == ["reconcile", "reconcile"]
    assert cal.requests_to("/calendarList") == listed + 1  # once for the account, not per calendar
    shown = {
        c["calendar_id"] for c in client.get(f"/api/v1/connections/{account}").json()["calendars"]
    }
    assert shown == {PRIMARY, GROUP}
    # A selected calendar that leaves the list keeps its row, so its state stays visible.
    cal.mock.state.deleted_calendars.add(GROUP)
    _poll(cal, minutes=61)
    status = client.get(f"/api/v1/connections/{account}").json()
    group = next(c for c in status["calendars"] if c["calendar_id"] == GROUP)
    assert group["sync"]["error_code"] == "permission_lost"
    assert {c["calendar_id"] for c in status["calendars"]} == {PRIMARY, GROUP}
    assert (
        client.put(  # and a calendar that left the list can no longer be selected
            f"/api/v1/connections/{account}/calendars", json={"calendar_ids": [PRIMARY, FAMILY]}
        ).status_code
        == 422
    )


def test_manual_refresh(cal: Calendar, client: TestClient, tenant: Tenant) -> None:
    account = _connected(cal, client, PRIMARY, GROUP)
    cal.mock.state.apply_change(GROUP, {"id": "fyp-standup", "location": "Lab 4"})
    requested = client.post(f"/api/v1/connections/{account}/sync")
    assert requested.status_code == 202 and requested.json() == {"requested": 2}
    cal.drain()
    assert (
        owner_rows(
            cal.db,
            "SELECT location FROM calendar_events WHERE provider_event_id = 'fyp-standup' AND user_id = :u",
            u=tenant.user_id,
        )[0][0]
        == "Lab 4"
    )


# --- deselect and disconnect -------------------------------------------------------------------


def test_deselected_calendar_stops_collecting(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY, GROUP)
    cal.select(client, account, PRIMARY)
    requests_before = cal.requests_to(f"/calendars/{GROUP}")
    assert _poll(cal) == ["poll"]
    assert cal.requests_to(f"/calendars/{GROUP}") == requests_before
    standup = cal.events(tenant)["fyp-standup"]
    assert cal.eligible(tenant, standup["id"])  # stop collection keeps data usable (MVP 1 default)


def test_disconnect_revokes_tokens_and_stops_syncing(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY)
    meeting = cal.events(tenant)["supervisor-meeting-1"]
    out = client.post(f"/api/v1/connections/{account}/disconnect", json={})
    assert out.status_code == 200 and out.json()["status"] == "disconnected"
    cal.drain()  # the worker revokes at Google and deletes the tokens
    assert not cal.mock.state.refresh_tokens
    assert (
        owner_rows(
            cal.db,
            "SELECT count(*) FROM secrets.oauth_tokens WHERE connected_account_id = :a",
            a=account,
        )[0][0]
        == 0
    )
    assert _poll(cal) == []
    assert cal.eligible(tenant, meeting["id"])  # stop_collection: retained data stays usable
    actions = [
        r[0]
        for r in owner_rows(
            cal.db, "SELECT action FROM audit_log WHERE user_id = :u", u=tenant.user_id
        )
    ]
    assert "connection.disconnected" in actions and "connection.connected" in actions


def test_disconnect_and_exclude_blocks_retained_data(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    account = _connected(cal, client, PRIMARY)
    meeting = cal.events(tenant)["supervisor-meeting-1"]
    out = client.post(
        f"/api/v1/connections/{account}/disconnect", json={"choice": "stop_and_exclude"}
    )
    assert out.status_code == 200
    assert not cal.eligible(tenant, meeting["id"])
    assert all(not ok for _, ok in cal.chunk_states(tenant, "supervisor-meeting-1"))
    assert (
        client.get("/api/v1/calendar/events", params={"start": "2026-01-01T00:00:00Z"}).json() == []
    )


def test_stop_and_delete_removes_every_event_from_every_store(
    cal: Calendar, client: TestClient, tenant: Tenant
) -> None:
    """REQ-4.2-14: Calendar's Stop and Delete, the other connectors' path. Retrieval is blocked
    at once; one source request per calendar deletes every event, verified at zero residue
    (E12); selecting the calendar again collects it afresh."""
    account = _connected(cal, client, PRIMARY, GROUP)
    before = cal.events(tenant)
    on_primary = _events_of(cal, tenant, PRIMARY)
    assert on_primary and len(on_primary) < len(before)
    meeting = before["supervisor-meeting-1"]
    out = client.post(
        f"/api/v1/connections/{account}/disconnect", json={"choice": "stop_and_delete"}
    )
    assert out.status_code == 200, out.text
    assert not cal.eligible(tenant, meeting["id"])  # at once
    assert all(not ok for _, ok in cal.chunk_states(tenant, "supervisor-meeting-1"))
    cal.drain()  # the revocation and the deletion coordinator
    requests = owner_rows(
        cal.db,
        "SELECT scope, status, report FROM deletion_requests WHERE user_id = :u",
        u=tenant.user_id,
    )
    sources = [r for r in requests if r.scope == "source"]
    assert len(sources) == 2 and {r.status for r in sources} == {"completed"}
    assert all(sum(r.report["residue"].values()) == 0 for r in sources)  # E12
    items = [r for r in requests if r.scope == "item"]
    assert len(items) == len(before) and {r.status for r in items} == {"completed"}
    left = owner_rows(
        cal.db,
        "SELECT (SELECT count(*) FROM calendar_events WHERE user_id = :u) AS events,"
        " (SELECT count(*) FROM source_items WHERE user_id = :u"
        "   AND item_kind = 'calendar_event') AS items,"
        " (SELECT count(*) FROM chunks c JOIN document_versions v"
        "   ON v.id = c.document_version_id JOIN source_items i ON i.id = v.source_item_id"
        "   WHERE i.user_id = :u AND i.item_kind = 'calendar_event') AS chunks",
        u=tenant.user_id,
    )
    assert (left[0].events, left[0].items, left[0].chunks) == (0, 0, 0)
    deletion = client.get("/api/v1/deletions").json()
    assert {d["scope"] for d in deletion} >= {"source"}
    assert all(not d["retryable"] for d in deletion)

    again = cal.connect(client)  # reconnect, then select again: collected from the start
    cal.select(client, again["id"], PRIMARY)
    cal.drain()
    assert _events_of(cal, tenant, PRIMARY) == on_primary
    assert set(cal.events(tenant)) == on_primary  # the group calendar stays deleted


def _events_of(cal: Calendar, tenant: Tenant, calendar_id: str) -> set[str]:
    rows = owner_rows(
        cal.db,
        "SELECT e.provider_event_id FROM calendar_events e JOIN sources s ON s.id = e.source_id"
        " WHERE e.user_id = :u AND s.provider_container_id = :c",
        u=tenant.user_id,
        c=calendar_id,
    )
    return {r[0] for r in rows}


# --- isolation -------------------------------------------------------------------------------


def test_another_user_sees_no_connections_or_events(
    cal: Calendar, client: TestClient, tenant: Tenant, database: Database
) -> None:
    account = _connected(cal, client, PRIMARY)
    other = make_tenant(database.app, START, label="gcal-other")
    with cal.client(other) as theirs:
        listed = theirs.get("/api/v1/connections").json()
        assert all(c["id"] != account for c in listed)
        assert theirs.get(f"/api/v1/connections/{account}").status_code == 404
        assert (
            theirs.put(
                f"/api/v1/connections/{account}/calendars", json={"calendar_ids": [PRIMARY]}
            ).status_code
            == 404
        )
        assert (
            theirs.get("/api/v1/calendar/events", params={"start": "2026-01-01T00:00:00Z"}).json()
            == []
        )


def test_worker_refuses_another_users_source(
    cal: Calendar, client: TestClient, tenant: Tenant, database: Database
) -> None:
    _connected(cal, client, PRIMARY)
    source_id = owner_rows(
        cal.db,
        "SELECT id FROM sources WHERE user_id = :u AND provider_container_id = :c",
        u=tenant.user_id,
        c=PRIMARY,
    )[0][0]
    other = make_tenant(database.app, START, label="gcal-intruder")
    # RLS: under another tenant the source simply does not exist.
    assert (
        sync_source(cal.db.sync, cal.runtime, cal.clock, user_id=other.user_id, source_id=source_id)
        is None
    )


def test_rate_limits_are_retried(cal: Calendar, client: TestClient, tenant: Tenant) -> None:
    account = cal.connect(client)["id"]
    cal.mock.state.faults.append(Fault("rate_limit_403", path=r"/events", times=2))
    cal.select(client, account, PRIMARY)
    cal.drain()
    assert len(cal.events(tenant)) == 5
    assert len(cal.sleeps) == 2


# --- returning to the web app ----------------------------------------------------------------


def test_callback_from_another_site_bounces_once_to_carry_the_session(
    cal: Calendar, tenant: Tenant
) -> None:
    """Google's redirect is cross-site, so the browser drops the SameSite=Strict session cookie.
    The callback answers with a same-site page that reloads it once, which carries the cookie."""
    web = Settings(environment="test", connections_return_url="http://web.test/calendar")
    with cal.client(tenant, web) as client:
        start = client.post("/api/v1/connections/google/start").json()["authorization_url"]
        consent = cal.http.get(start, follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        params = {"code": query["code"][0], "state": query["state"][0]}
        with TestClient(client.app) as cross_site:  # the same browser, cookie withheld
            bounce = cross_site.get(
                "/api/v1/connections/google/callback", params=params, follow_redirects=False
            )
            assert bounce.status_code == 200
            assert bounce.headers["content-type"].startswith("text/html")
            assert bounce.headers["cache-control"] == "no-store"
            assert bounce.headers["referrer-policy"] == "no-referrer"
            refresh = re.search(r'http-equiv="refresh" content="0;url=([^"]+)"', bounce.text)
            assert refresh is not None
            target = html.unescape(refresh.group(1))
            assert target.startswith("?") and "same_site=1" in target
            assert parse_qs(target[1:])["state"] == [params["state"]]
            # Still signed out after the bounce: an ordinary sign-in failure, no second bounce.
            again = cross_site.get(
                "/api/v1/connections/google/callback" + target, follow_redirects=False
            )
            assert again.status_code == 303
            assert again.headers["location"] == "http://web.test/calendar?error=unauthenticated"
        # The reload from our own site carries the cookie and completes the flow.
        done = client.get("/api/v1/connections/google/callback" + target, follow_redirects=False)
        assert done.status_code == 303
        assert done.headers["location"].startswith("http://web.test/calendar?account_id=")


def test_callback_returns_to_the_web_app_on_success_and_failure(
    cal: Calendar, tenant: Tenant
) -> None:
    web = Settings(environment="test", connections_return_url="http://web.test/calendar")
    with cal.client(tenant, web) as client:
        start = client.post("/api/v1/connections/google/start").json()["authorization_url"]
        consent = cal.http.get(start, follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        ok = client.get(
            "/api/v1/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
            follow_redirects=False,
        )
        assert ok.status_code == 303
        assert ok.headers["location"].startswith("http://web.test/calendar?account_id=")
        account = ok.headers["location"].split("=", 1)[1]
        body = client.get(f"/api/v1/connections/{account}").json()
        assert body["selection_consent"]["version"] == "1.0"
        assert body["selection_consent"]["text"].startswith("Autonoetic may read the events")
        denied = client.get(
            "/api/v1/connections/google/callback",
            params={"error": "access_denied"},
            follow_redirects=False,
        )
        assert denied.status_code == 303
        assert denied.headers["location"] == "http://web.test/calendar?error=validation_failed"
        reused = client.get(
            "/api/v1/connections/google/callback",
            params={"code": "x", "state": query["state"][0]},
            follow_redirects=False,
        )
        assert reused.headers["location"] == "http://web.test/calendar?error=validation_failed"
