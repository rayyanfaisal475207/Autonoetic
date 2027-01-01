"""M3-07: the behaviour observation service against PostgreSQL and the API.

TC-4.14-04 (REQ-4.14-07, -08; E12): the user corrects, suppresses and deletes an observation,
and deleting a source document recomputes what it supported with no residue. TC-4.14-05
(REQ-4.14-09, -10): no feature or observation is about a third party, and nothing comes from a
source that is not approved or not eligible. Also the change trigger (REQ-4.14-02: a refresh
within 5 minutes) and the nightly job. Synthetic users only (ADR 004).
"""

from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from autonoetic.api.app import create_app
from autonoetic.behaviour import jobs as behaviour_jobs
from autonoetic.behaviour import service
from autonoetic.behaviour.cleanup import behaviour_residue
from autonoetic.behaviour.triggers import on_event
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion, run_deletion
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.policy.context import AuthContext
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.registry import JobContext
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

API = "/api/v1"
ZONE = "Asia/Karachi"
# Names of other people in the synthetic data: none may reach a behaviour row (REQ-4.14-09).
THIRD_PARTY = ("Sara Ahmed", "Sara", "Ahmed", "sara@example.edu", "Bilal Raza", "Bilal", "Raza")
# Tuesday to Friday of four ISO weeks, from START (Monday 2026-01-05).
WEEKS = [
    [START.replace(hour=4) + timedelta(days=7 * week + day) for day in range(1, 5)]
    for week in range(4)
]


class NoVectors:
    """A vector store with nothing in it: these documents were never projected."""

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


class World:
    """One synthetic user with Drive documents they revise, on a clock the test moves."""

    def __init__(self, database: Database, clock: SimulatedClock, *, label: str) -> None:
        self.db, self.clock = database, clock
        self.tenant: Tenant = make_tenant(database.app, START, label=label)
        self.user_id = self.tenant.user_id
        self.drive = self.source("gdrive_file", "drive-root", "My Drive")
        self._http: TestClient | None = None
        self.docs: tuple[UUID, ...] = ()

    # --- records, written as the connectors would --------------------------------------------

    def sql(self, statement: str, **params: Any) -> None:
        with self.db.owner.begin() as conn:
            conn.execute(text(statement), params)

    def source(self, kind: str, container: str, name: str) -> UUID:
        source_id = uuid7(START)
        self.sql(
            "INSERT INTO sources (id, user_id, connected_account_id, source_type,"
            " provider_container_id, display_name, connection_status, retained_data_policy,"
            " retrieval_blocked_reason, default_authority, default_reliability,"
            " default_sensitivity, created_at, row_version)"
            " VALUES (:id, :u, :a, :kind, :container, :name, 'connected', 'usable', 'none',"
            " 'system_of_record', 0.9, 'normal', :now, 1)",
            id=source_id,
            u=self.user_id,
            a=self.tenant.account_id,
            kind=kind,
            container=container,
            name=name,
            now=START,
        )
        return source_id

    def item(self, source_id: UUID, kind: str, title: str, *, at: datetime) -> UUID:
        item_id = uuid4()
        self.sql(
            "INSERT INTO source_items (id, user_id, source_id, provider_item_id, item_kind,"
            " title, provider_modified_at, first_seen_at, last_seen_at, origin_fingerprint,"
            " data_class, row_version)"
            " VALUES (:id, :u, :s, :p, :kind, :title, :at, :at, :at, :fp, 'synthetic', 1)",
            id=item_id,
            u=self.user_id,
            s=source_id,
            p=f"provider-{item_id}",
            kind=kind,
            title=title,
            at=at,
            fp=f"fp-{item_id}",
        )
        return item_id

    def person(
        self,
        item_id: UUID,
        role: str,
        *,
        is_self: bool,
        name: str | None = None,
        email: str | None = None,
        response: str | None = None,
    ) -> None:
        self.sql(
            "INSERT INTO identity_observations (id, user_id, source_item_id, role, email,"
            " display_name, response_status, is_self, observed_at)"
            " VALUES (:id, :u, :i, :role, :email, :name, :response, :me, :at)",
            id=uuid4(),
            u=self.user_id,
            i=item_id,
            role=role,
            email=email,
            name=name,
            response=response,
            me=is_self,
            at=START,
        )

    def document(
        self,
        title: str,
        *,
        source_id: UUID | None = None,
        by_self: bool = True,
        author: str | None = None,
    ) -> UUID:
        """A Drive file with its first version (not a revision)."""
        item_id = self.item(source_id or self.drive, "file", title, at=START)
        self.person(item_id, "author", is_self=by_self, name=author)
        self.version(item_id, 1, at=START)
        return item_id

    def version(self, item_id: UUID, number: int, *, at: datetime) -> None:
        self.sql(
            "INSERT INTO document_versions (id, user_id, source_item_id, version_no,"
            " content_hash, created_at, updated_at)"
            " VALUES (:id, :u, :i, :n, :h, :at, :at)",
            id=uuid4(),
            u=self.user_id,
            i=item_id,
            n=number,
            h=f"sha-{item_id}-{number}",
            at=at,
        )

    def revise(self, item_id: UUID, *, at: datetime) -> None:
        """A new version of the file, as the Drive connector records one."""
        number = owner_rows(
            self.db,
            "SELECT max(version_no) FROM document_versions WHERE source_item_id = :i",
            i=item_id,
        )[0][0]
        self.version(item_id, number + 1, at=at)
        self.sql(
            "UPDATE source_items SET provider_modified_at = :at, last_seen_at = :at WHERE id = :i",
            at=at,
            i=item_id,
        )

    def meeting(
        self,
        title: str,
        *,
        start: datetime,
        minutes: int = 60,
        all_day: bool = False,
        attendee: tuple[str, str] | None = None,
        self_response: str = "accepted",
    ) -> UUID:
        item_id = self.item(self.tenant.source_id, "calendar_event", title, at=start)
        self.sql(
            "INSERT INTO calendar_events (id, user_id, source_id, source_item_id,"
            " provider_event_id, status, title, all_day, start_at, end_at, start_date,"
            " end_date, updated_at)"
            " VALUES (:id, :u, :s, :i, :p, 'confirmed', :title, :all_day, :start, :end,"
            " :day, :day, :at)",
            id=uuid4(),
            u=self.user_id,
            s=self.tenant.source_id,
            i=item_id,
            p=f"event-{item_id}",
            title=title,
            all_day=all_day,
            start=None if all_day else start,
            end=None if all_day else start + timedelta(minutes=minutes),
            day=start.date() if all_day else None,
            at=start,
        )
        self.person(item_id, "attendee", is_self=True, response=self_response)
        if attendee is not None:
            self.person(item_id, "attendee", is_self=False, name=attendee[0], email=attendee[1])
        return item_id

    # --- the nightly job and the API ----------------------------------------------------------

    def nightly(self, at: datetime) -> str | None:
        """The nightly features job, as the maintenance worker runs it."""
        self.clock.set(at)
        self._http = None  # sign in again after the jump
        handler = default_registry().handler(behaviour_jobs.NIGHTLY)
        assert handler is not None
        return handler(
            JobContext(
                engine=self.db.sync,
                clock=self.clock,
                user_id=self.user_id,
                run_id=uuid4(),
                job_id=uuid4(),
                job_kind=behaviour_jobs.NIGHTLY,
                job_key="",
                source_id=None,
                trigger="schedule",
                scheduled_for=at,
                time_zone=ZONE,
                attempt=1,
                config_version="scheduling-v1",
            )
        )

    def revise_weeks(self, documents: Sequence[UUID]) -> None:
        """Each document in turn is revised at 09:00 local, four days a week; the nightly job
        runs after each revision (it reads the newest version of each file)."""
        for week, days in enumerate(WEEKS):
            item_id = documents[week * len(documents) // len(WEEKS)]
            for day in days:
                self.revise(item_id, at=day)
                self.nightly(day + timedelta(hours=1))

    @property
    def http(self) -> TestClient:
        """Signed in now (a fresh session, so the clock jumps never make a long app session)."""
        if self._http is None:
            app = create_app(
                settings=Settings(environment="test"), engine=self.db.app, clock=self.clock
            )
            self._http = TestClient(app)
            body = {"email": self.tenant.email, "password": PASSWORD}
            assert self._http.post(f"{API}/auth/login", json=body).status_code == 204
        return self._http

    def call(self, method: str, path: str, body: Any = None, *, status: int = 200) -> Any:
        response = self.http.request(method, API + path, json=body)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def observations(self, query: str = "") -> list[dict[str, Any]]:
        return list(self.call("GET", f"/observations{query}"))

    def work_window(self) -> dict[str, Any]:
        found = [
            o
            for o in self.observations("?status=all")
            if o["observation"]["observation_type"] == "preferred_work_window"
        ]
        assert len(found) == 1, found
        return found[0]

    def count(self, table: str, where: str = "true", **params: Any) -> int:
        return int(
            owner_rows(
                self.db,
                f"SELECT count(*) FROM {table} WHERE user_id = :u AND {where}",  # noqa: S608
                u=self.user_id,
                **params,
            )[0][0]
        )


@pytest.fixture
def world(database: Database, clock: SimulatedClock) -> Iterator[World]:
    """Four weeks of morning revisions: thesis.docx in weeks 1-2, notes.docx in weeks 3-4."""
    made = World(database, clock, label="behaviour")
    made.docs = (made.document("thesis.docx"), made.document("notes.docx"))
    made.revise_weeks(made.docs)
    yield made


# --- the pattern itself ---------------------------------------------------------------------------


def test_four_weeks_of_mornings_make_an_active_observation(world: World) -> None:
    found = world.work_window()
    observation = found["observation"]
    assert observation["status"] == "active"
    assert observation["parameters"]["part_of_day"] == "morning"
    assert observation["support_count"] == 16 and observation["distinct_periods"] == 4
    parts = observation["confidence_components"]
    assert observation["confidence"] == pytest.approx(
        parts["support"] * parts["consistency"] * parts["recency"], abs=1e-6
    )
    assert observation["confidence"] >= 0.5
    assert found["usable_for_scheduling"] and not found["suppressed"]
    assert "morning" in observation["display_text"] and "4 weeks" in observation["display_text"]

    detail = world.call("GET", f"/observations/{observation['observation_id']}")
    assert [(s["activity_type"], s["events"]) for s in detail["support"]] == [("doc.revised", 16)]
    assert {f["feature_key"] for f in detail["features"]} >= {"work_window_hist"}
    assert detail["preference"] is None

    # Each activity row keeps no content and says when it may be removed (SRS 6.6).
    rows = owner_rows(
        world.db,
        "SELECT attributes, privacy_level, retention_expires_at > occurred_at"
        " FROM activity_events WHERE user_id = :u",
        u=world.user_id,
    )
    assert len(rows) == 16 and all(r[1] == "metadata_only" and r[2] for r in rows)
    assert all("thesis" not in str(r[0]) and "notes" not in str(r[0]) for r in rows)

    # The scheduler reads only active, unsuppressed observations.
    with tenant_transaction(world.db.app, world.user_id) as session:
        usable = service.scheduling_observations(session)
    assert [str(o.observation_id) for o in usable] == [observation["observation_id"]]


def test_the_nightly_job_is_idempotent(world: World) -> None:
    before = world.work_window()["observation"]
    events = world.count("activity_events")
    world.nightly(world.clock.now() + timedelta(minutes=5))
    after = world.work_window()["observation"]
    assert world.count("activity_events") == events  # one event per deduplication key
    assert after["observation_id"] == before["observation_id"]
    assert after["support_count"] == before["support_count"]


# --- TC-4.14-04: correct, suppress, delete, and a deleted source --------------------------------


def test_a_correction_wins_and_blocks_reactivation_for_30_days(world: World) -> None:
    observation_id = world.work_window()["observation"]["observation_id"]
    world.call(
        "POST", f"/observations/{observation_id}/correct", {"value": {}}, status=422
    )  # a correction says what is right
    detail = world.call(
        "POST", f"/observations/{observation_id}/correct", {"value": {"part_of_day": "evening"}}
    )
    assert detail["observation"]["status"] == "user_corrected"
    assert detail["preference"]["value"] == {"part_of_day": "evening"}
    assert not detail["usable_for_scheduling"]
    blocked = datetime.fromisoformat(detail["observation"]["reactivation_blocked_until"])
    assert blocked == world.clock.now() + timedelta(days=30)
    assert [p["value"] for p in world.call("GET", "/observations/preferences")] == [
        {"part_of_day": "evening"}
    ]
    assert owner_rows(
        world.db,
        "SELECT preferred_work_times FROM user_profiles WHERE user_id = :u",
        u=world.user_id,
    )[0][0] == ["evening"]

    # More mornings do not reactivate it while the block lasts...
    last = WEEKS[-1][-1]
    for day in (last + timedelta(days=4), last + timedelta(days=5)):
        world.revise(world.docs[1], at=day)
        world.nightly(day + timedelta(hours=1))
    assert world.work_window()["observation"]["status"] == "user_corrected"
    # ...and after it, passive evidence counts again (the preference stays).
    world.nightly(blocked + timedelta(days=1))
    assert world.work_window()["observation"]["status"] != "user_corrected"
    assert len(world.call("GET", "/observations/preferences")) == 1


def test_a_suppressed_observation_is_kept_but_never_used(world: World) -> None:
    observation_id = world.work_window()["observation"]["observation_id"]
    out = world.call("POST", f"/observations/{observation_id}/suppress")
    assert out["suppressed"] and not out["usable_for_scheduling"]
    assert out["observation"]["status"] == "active"  # still visible to the user
    assert world.call("POST", f"/observations/{observation_id}/suppress")["suppressed"]  # again
    with tenant_transaction(world.db.app, world.user_id) as session:
        assert service.scheduling_observations(session) == []
    world.nightly(world.clock.now() + timedelta(hours=1))
    assert world.work_window()["suppressed"]

    rule = world.call("GET", "/observations/suppressions")
    assert [(r["mode"], r["observation_id"]) for r in rule] == [("suppress", observation_id)]
    world.call("DELETE", f"/observations/suppressions/{rule[0]['suppression_id']}", status=204)
    assert world.work_window()["usable_for_scheduling"]


def test_a_deleted_observation_is_not_derived_again_until_the_rule_is_lifted(
    world: World,
) -> None:
    observation_id = world.work_window()["observation"]["observation_id"]
    rule = world.call("POST", f"/observations/{observation_id}/delete")
    assert rule["mode"] == "delete" and rule["observation_type"] == "preferred_work_window"
    assert world.observations("?status=all") == []
    world.call("GET", f"/observations/{observation_id}", status=404)

    world.nightly(world.clock.now() + timedelta(hours=1))  # the activity still supports it
    assert world.observations("?status=all") == []
    assert world.count("behaviour_observations") == 0

    world.call("DELETE", f"/observations/suppressions/{rule['suppression_id']}", status=204)
    again = world.work_window()["observation"]
    assert again["observation_id"] != observation_id and again["status"] == "active"
    assert world.call("GET", "/observations/suppressions") == []


def test_deleting_a_document_recomputes_with_no_residue(world: World, tmp_path: Any) -> None:
    """E12: notes.docx supported weeks 3-4. Once it is deleted its activity, feature support
    and contribution go, and two weeks of mornings are below the minimum: a candidate."""
    notes = world.docs[1]
    assert world.count("activity_events", "source_item_id = :i", i=notes) == 8
    assert world.count("feature_support", "source_item_id = :i", i=notes) > 0

    ctx = AuthContext(world.user_id, world.user_id, DataClass.SYNTHETIC)
    now = world.clock.now() + timedelta(minutes=1)
    world.clock.set(now)
    request_id = request_document_deletion(world.db.app, ctx, notes, now=now)
    outcome = run_deletion(
        world.db.sync,
        FilesystemObjectStore(tmp_path),
        NoVectors(),
        user_id=world.user_id,
        request_id=request_id,
        model_versions=[],
        now=now,
    )
    assert outcome.status == "completed", outcome
    assert outcome.residue["postgres"] == 0

    with tenant_transaction(world.db.app, world.user_id) as session:
        assert behaviour_residue(session, notes) == 0
    assert world.count("activity_events", "source_item_id = :i", i=notes) == 0
    assert world.count("feature_support", "source_item_id = :i", i=notes) == 0
    # No feature still names an event that is gone.
    assert (
        world.count(
            "behaviour_features f",
            "EXISTS (SELECT 1 FROM unnest(f.source_event_ids) e"
            " WHERE NOT EXISTS (SELECT 1 FROM activity_events a WHERE a.id = e))",
        )
        == 0
    )

    observation = world.work_window()["observation"]
    assert observation["status"] == "candidate"
    assert observation["support_count"] == 8 and observation["distinct_periods"] == 2
    detail = world.call("GET", f"/observations/{observation['observation_id']}")
    assert [(s["activity_type"], s["events"]) for s in detail["support"]] == [("doc.revised", 8)]
    hist = owner_rows(
        world.db,
        "SELECT support_count FROM behaviour_features WHERE user_id = :u"
        " AND feature_key = 'work_window_hist'",
        u=world.user_id,
    )
    assert hist == [(8,)]


# --- TC-4.14-05: never a third party, never an unapproved source ---------------------------------


def test_no_third_party_and_no_unapproved_source(database: Database, clock: SimulatedClock) -> None:
    world = World(database, clock, label="behaviour-third-party")
    mine = world.document("thesis.docx")
    theirs = world.document("Bilal Raza - review.docx", by_self=False, author="Bilal Raza")
    blocked_source = world.source("gdrive_file", "shared-drive", "Shared drive")
    world.sql(
        "INSERT INTO source_permissions (source_id, purpose, user_id, allowed, updated_at)"
        " VALUES (:s, 'planning', :u, false, :at)",
        s=blocked_source,
        u=world.user_id,
        at=START,
    )
    blocked = world.document("blocked.docx", source_id=blocked_source)
    gmail = world.source("gmail_label", "INBOX", "Inbox")
    world.item(gmail, "email_message", "Re: Sara Ahmed's notes", at=START)
    meetings = []
    for days in WEEKS:
        for day in days:
            for item_id in (mine, theirs, blocked):
                world.revise(item_id, at=day)
            meetings.append(
                world.meeting(
                    "1:1 with Sara Ahmed",
                    start=day + timedelta(hours=5),
                    attendee=("Sara Ahmed", "sara@example.edu"),
                )
            )
            world.meeting(
                "Sara Ahmed's talk",
                start=day + timedelta(hours=6),
                self_response="declined",
            )
            world.meeting("Holiday", start=day, all_day=True)
            world.nightly(day + timedelta(hours=8))

    events = owner_rows(
        world.db,
        "SELECT source_item_id, event_type FROM activity_events WHERE user_id = :u",
        u=world.user_id,
    )
    by_item: dict[UUID, set[str]] = {}
    for item_id, event_type in events:
        by_item.setdefault(item_id, set()).add(event_type)
    # Only the user's own revisions and the meetings they attended (scheduled time only).
    assert set(by_item) == {mine, *meetings}
    assert by_item[mine] == {"doc.revised"}
    assert all(by_item[m] == {"calendar.event_elapsed"} for m in meetings)
    assert world.count("activity_events", "source_type NOT IN ('drive', 'calendar', 'app')") == 0

    # Subjects are the user (or their own goal or project), never a person.
    for table in ("behaviour_features", "behaviour_observations"):
        assert (
            world.count(
                table,
                "subject_kind IS NOT NULL AND subject_kind <> 'project' AND subject_kind <> 'goal'",
            )
            == 0
        )
    assert world.count("behaviour_observations") >= 1
    # No other person's name or address anywhere in a behaviour row.
    for table in (
        "activity_events",
        "behaviour_features",
        "feature_support",
        "behaviour_observations",
        "behaviour_suppressions",
        "behaviour_preferences",
    ):
        rows = owner_rows(
            world.db,
            f"SELECT row_to_json(t)::text FROM {table} t WHERE user_id = :u",  # noqa: S608
            u=world.user_id,
        )
        text_of = " ".join(r[0] for r in rows)
        assert not [name for name in THIRD_PARTY if name in text_of], table
        assert "1:1" not in text_of and "review.docx" not in text_of


def _valid_activity(world: World, **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "id": uuid4(),
        "u": world.user_id,
        "source_type": "app",
        "event_type": "app.session",
        "at": START,
        "duration_kind": "none",
        "duration_s": None,
        "attributes": "{}",
        "project": None,
        "key": f"probe:{uuid4()}",
    }
    values.update(overrides)
    return values


def _insert_activity(world: World, values: dict[str, Any]) -> None:
    with tenant_transaction(world.db.app, world.user_id) as session:
        session.execute(
            text(
                "INSERT INTO activity_events (id, user_id, source_type, event_type, occurred_at,"
                " observed_at, user_tz, duration_s, duration_kind, project_entity_id,"
                " attributes, privacy_level, evidence_id, dedup_key, config_version,"
                " retention_expires_at, created_at)"
                " VALUES (:id, :u, :source_type, :event_type, :at, :at, 'Asia/Karachi',"
                " :duration_s, :duration_kind, :project, CAST(:attributes AS jsonb),"
                " 'metadata_only', :id, :key, 'behaviour-v1', :at + interval '180 days', :at)"
            ),
            values,
        )


def test_the_database_refuses_browser_activity_and_person_subjects(
    database: Database, clock: SimulatedClock
) -> None:
    world = World(database, clock, label="behaviour-refusals")
    _insert_activity(world, _valid_activity(world))  # the probe itself is valid
    person = uuid4()
    project = uuid4()
    for entity_id, kind, name in ((person, "person", "Sara Ahmed"), (project, "project", "Thesis")):
        world.sql(
            "INSERT INTO entities (id, user_id, entity_type, display_name, name_key, created_at)"
            " VALUES (:id, :u, :kind, :name, :key, :at)",
            id=entity_id,
            u=world.user_id,
            kind=kind,
            name=name,
            key=name.lower(),
            at=START,
        )
    _insert_activity(world, _valid_activity(world, project=project))  # the user's own project
    refused = [
        {"source_type": "extension", "event_type": "app.session"},
        {"source_type": "app", "event_type": "browser.page_visit"},
        {"source_type": "drive", "event_type": "app.session"},  # a type of another source
        {"attributes": '{"with": "sara@example.edu"}'},
        {"attributes": '"a sentence of content"'},
        {"duration_kind": "scheduled", "duration_s": None},
        {"project": person},  # a person is never a subject (REQ-4.14-09)
    ]
    for override in refused:
        with pytest.raises(DBAPIError):
            _insert_activity(world, _valid_activity(world, **override))

    with pytest.raises(DBAPIError), tenant_transaction(world.db.app, world.user_id) as session:
        session.execute(
            text(
                "INSERT INTO behaviour_suppressions (id, user_id, mode, observation_type,"
                " subject_kind, subject_project_id, subject_key, created_at)"
                " VALUES (:id, :u, 'delete', 'project_inactivity', 'project', :p,"
                " 'project:' || :p, :at)"
            ),
            {"id": uuid4(), "u": world.user_id, "p": person, "at": START},
        )
    with pytest.raises(DBAPIError), tenant_transaction(world.db.app, world.user_id) as session:
        session.execute(
            text(
                "INSERT INTO behaviour_suppressions (id, user_id, mode, observation_type,"
                " subject_key, created_at)"
                " VALUES (:id, :u, 'delete', 'browser_interest', 'user', :at)"
            ),
            {"id": uuid4(), "u": world.user_id, "at": START},
        )


# --- REQ-4.14-02: a relevant change refreshes within 5 minutes ----------------------------------


def _changed(world: World, item_id: UUID, now: datetime) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=EventType.SOURCE_ITEM_CHANGED,
        user_id=world.user_id,
        aggregate_type="source_item",
        aggregate_id=item_id,
        aggregate_version=2,
        occurred_at=now,
        payload={"source_item_id": str(item_id)},
    )


def test_a_revision_pulls_the_refresh_forward(database: Database, clock: SimulatedClock) -> None:
    world = World(database, clock, label="behaviour-trigger")
    doc = world.document("thesis.docx")
    upload = owner_rows(  # every user has one, from registration
        database,
        "SELECT id FROM sources WHERE user_id = :u AND source_type = 'upload'",
        u=world.user_id,
    )[0][0]
    uploaded = world.item(upload, "file", "slides.pdf", at=START)
    now = START + timedelta(hours=2)
    clock.set(now)
    world.revise(doc, at=now)

    assert on_event(database.app, _changed(world, uploaded, now), now=now) is None  # not approved
    due = on_event(database.app, _changed(world, doc, now), now=now)
    assert due is not None and now < due <= now + timedelta(minutes=5)
    job = owner_rows(
        database,
        "SELECT next_run_at FROM scheduled_jobs WHERE user_id = :u AND job_kind = :k",
        u=world.user_id,
        k=behaviour_jobs.REFRESH,
    )
    assert job == [(due,)]
    # A second change in the same minute does not push the run later.
    assert on_event(database.app, _changed(world, doc, now), now=now) == due

    handler = default_registry().handler(behaviour_jobs.REFRESH)
    assert handler is not None
    clock.set(due)
    handler(
        JobContext(
            engine=database.sync,
            clock=clock,
            user_id=world.user_id,
            run_id=uuid4(),
            job_id=uuid4(),
            job_kind=behaviour_jobs.REFRESH,
            job_key="",
            source_id=None,
            trigger="schedule",
            scheduled_for=due,
            time_zone=ZONE,
            attempt=1,
            config_version="scheduling-v1",
        )
    )
    assert world.count("activity_events", "source_item_id = :i", i=doc) == 1


# --- R6 (REQ-4.14-02): the features read from the product's own records -------------------------


def test_the_record_features_read_the_users_own_rows_under_rls(
    database: Database, clock: SimulatedClock
) -> None:
    """Suggestion outcomes, notification receptiveness and open commitments come from the
    product's own rows, read under the user's tenant: another user's rows never count."""
    world = World(database, clock, label="r6-records")
    other = World(database, clock, label="r6-other")
    at = START + timedelta(days=20)

    def seed(w: World, outcome: str) -> None:
        w.sql(
            "INSERT INTO suggestions (id, user_id, auth_session_id, rule, topic_key, state_hash,"
            " title, body, why_now, score, components, status, due_at, delivered_at, updated_at)"
            " VALUES (gen_random_uuid(), :u, gen_random_uuid(), 'goal_stalled',"
            " gen_random_uuid()::text, 'sha256:g', 'Your project', 'No activity.', 'Why now.',"
            " 0.7, '{}'::jsonb, :s, :at, :at, :at)",
            u=w.user_id,
            s=outcome,
            at=at - timedelta(days=2),
        )
        w.sql(
            "INSERT INTO notifications (id, user_id, kind, need_type, topic_key, title, body,"
            " channel, status, created_at, interrupt, scheduled_for, delivered_at, read_at)"
            " VALUES (gen_random_uuid(), :u, 'suggestion', 'deadline_at_risk',"
            " gen_random_uuid()::text, 'Due soon', 'Due soon', 'in_app', 'read', :d, true, :d,"
            " :d, :r)",
            u=w.user_id,
            d=at - timedelta(days=2),
            r=at - timedelta(days=2) + timedelta(minutes=15),
        )
        w.sql(
            "INSERT INTO commitments (id, user_id, description, description_key, due_precision,"
            " status, uncertain, confirmation, confidence, owner_confidence, created_at,"
            " updated_at) VALUES (gen_random_uuid(), :u, 'Send the draft', :k,"
            " 'none', 'uncertain', true, 'proposed', 0.8, 0.4, :c, :c)",
            u=w.user_id,
            k=f"send the draft {uuid4()}",
            c=at - timedelta(days=4),
        )

    seed(world, "accepted")
    seed(other, "dismissed")
    seed(other, "dismissed")
    world.nightly(at)

    rows = {
        r[0]: (r[1], r[2])
        for r in owner_rows(
            database,
            "SELECT feature_key, value, support_count FROM behaviour_features WHERE user_id = :u",
            u=world.user_id,
        )
    }
    value, support = rows["suggestion_outcome_rate"]
    assert (value["shown"], value["accepted_share"], support) == (1, 1.0, 1)
    value, support = rows["notification_receptiveness"]
    assert (value["delivered"], value["responded_within_60_min"]) == (1, 1)
    value, support = rows["open_commitments"]
    assert value == {"open": 1, "median_age_days": 4.0, "past_due": 0}

    # With product-use consent withdrawn, nothing is read (REQ-4.14-10).
    world.sql(
        "UPDATE consents SET withdrawn_at = :at WHERE user_id = :u AND consent_type = 'product'",
        u=world.user_id,
        at=at,
    )
    with tenant_transaction(database.app, world.user_id) as session:
        assert (
            service.product_records(
                session, user_id=world.user_id, now=at, config=service.default_config()
            )
            == service.feature_rules.Records()
        )
