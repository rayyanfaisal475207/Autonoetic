"""M3-05: goals, milestones, checkpoints and onboarding against PostgreSQL and the API.

TC-4.13-01 (REQ-4.13-01, -02; BR-02), the interview of TC-4.13-02 (REQ-4.13-04), checkpoints
(REQ-4.13-12), the property that a passed deadline never completes anything (REQ-4.13-13) and
the deletion of a goal's evidence (REQ-4.21-06).
"""

import random
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.goals import Task, TaskStatus
from autonoetic_contracts.planning import (
    PlanSession,
    PlanSessionStatus,
    SessionDecision,
)
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from autonoetic.api.app import create_app
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.goals import checkpoints, milestones
from autonoetic.goals.errors import GoalStateError
from autonoetic.goals.rules import Draft
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.registry import JobContext
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 (pytest fixtures)
    Script,
    client,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline
from tests.integration.test_tasks import MAIN as TASKS_MAIN
from tests.integration.test_tasks import REPORT as TASKS_REPORT
from tests.integration.test_tasks import VIVA as TASKS_VIVA
from tests.integration.test_tasks import (  # noqa: F401 (pytest fixtures)
    TasksWorld,
    keyring,
    mock,
    owner,
    world,
)

pytestmark = pytest.mark.integration

API = "/api/v1"


class Api:
    """One signed-in user of the API on a clock the test moves; sessions outlast it."""

    def __init__(self, database: Database, owner: Tenant, clock: SimulatedClock) -> None:
        self.database, self.owner, self.clock = database, owner, clock
        app = create_app(settings=Settings(environment="test"), engine=database.app, clock=clock)
        self.http = TestClient(app)
        self.sign_in()

    def sign_in(self) -> None:
        body = {"email": self.owner.email, "password": PASSWORD}
        assert self.http.post(f"{API}/auth/login", json=body).status_code == 204

    def call(self, method: str, path: str, body: Any = None, *, status: int = 200) -> Any:
        response = self.http.request(method, API + path, json=body)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def goal(self, title: str = "Finish the thesis", *, start: bool = True, **fields: Any) -> str:
        made = self.call("POST", "/goals", {"title": title, **fields}, status=201)
        goal_id = made["goal"]["goal_id"]
        if start:
            self.call("PUT", f"/goals/{goal_id}", {"completion_condition": "It is submitted"})
            self.call("POST", f"/goals/{goal_id}/confirm", {"confirm_completion_condition": True})
        return str(goal_id)

    def milestone(self, goal_id: str, title: str, **fields: Any) -> str:
        body = {"milestones": [{"title": title, **fields}]}
        made = self.call("POST", f"/goals/{goal_id}/milestones", body)
        assert made["rejected"] == [], made
        return str(made["created"][0]["milestone"]["milestone_id"])

    def run_job(self) -> str | None:
        """The hourly job, as the maintenance worker runs it."""
        handler = default_registry().handler("goal_checkins")
        assert handler is not None
        return handler(
            JobContext(
                engine=self.database.sync,
                clock=self.clock,
                user_id=self.owner.user_id,
                run_id=uuid4(),
                job_id=uuid4(),
                job_kind="goal_checkins",
                job_key="",
                source_id=None,
                trigger="schedule",
                scheduled_for=self.clock.now(),
                time_zone="Asia/Karachi",
                attempt=1,
                config_version="scheduling-v1",
            )
        )

    def checkins(self) -> list[tuple[str, str]]:
        return [
            (r[0], r[1])
            for r in owner_rows(
                self.database,
                "SELECT status, title FROM notifications WHERE user_id = :u"
                " AND kind = 'goal_checkin' ORDER BY created_at, title",
                u=self.owner.user_id,
            )
        ]


@pytest.fixture
def api(database: Database, clock: SimulatedClock) -> Iterator[Api]:
    yield Api(database, make_tenant(database.app, START, label="goals"), clock)


def history(api: Api, goal_id: str) -> list[tuple[str, str]]:
    detail = api.call("GET", f"/goals/{goal_id}")
    return [(h["event"], h["actor"]) for h in reversed(detail["history"])]


def events(api: Api, event_type: str) -> list[dict[str, Any]]:
    return [
        r[0]
        for r in owner_rows(
            api.database,
            "SELECT payload FROM outbox_events WHERE user_id = :u AND event_type = :t"
            " ORDER BY aggregate_version, created_at",
            u=api.owner.user_id,
            t=event_type,
        )
    ]


# --- TC-4.13-01: the lifecycle and its history ----------------------------------------------------


def test_tc_4_13_01_a_goal_starts_only_when_confirmed_and_every_change_is_kept(api: Api) -> None:
    goal_id = api.goal(start=False)
    confirm = f"/goals/{goal_id}/confirm"
    # No completion condition; then one that is not confirmed; then no shortcut by status.
    assert "COMPLETION_CONDITION_MISSING" in api.call(
        "POST", confirm, {"confirm_completion_condition": True}, status=409
    )["detail"]  # fmt: skip
    api.call("PUT", f"/goals/{goal_id}", {"completion_condition": "The thesis is submitted"})
    assert "UNCONFIRMED" in api.call("POST", confirm, {}, status=409)["detail"]
    api.call("POST", confirm, status=409)
    api.call("POST", f"/goals/{goal_id}/status", {"status": "active"}, status=409)
    api.call("POST", f"/goals/{goal_id}/status", {"status": "completed"}, status=409)
    assert api.call("GET", f"/goals/{goal_id}")["goal"]["status"] == "draft"

    started = api.call("POST", confirm, {"confirm_completion_condition": True})["goal"]
    assert (started["status"], started["completion_condition_confirmed"]) == ("active", True)

    # The user edits it: a detail, the date, and what "done" means (which stops planning
    # until they confirm the new text).
    api.call("PUT", f"/goals/{goal_id}", {"title": "Finish my thesis", "target_date": "2026-05-01"})
    changed = api.call("PUT", f"/goals/{goal_id}", {"completion_condition": "It is accepted"})
    assert changed["goal"]["status"] == "changed"
    assert changed["goal"]["completion_condition_confirmed"] is False
    api.call("POST", confirm, {"confirm_completion_condition": True})
    api.call("POST", f"/goals/{goal_id}/status", {"status": "completed"})

    assert history(api, goal_id) == [
        ("created", "user"),
        ("condition_changed", "user"),
        ("condition_confirmed", "user"),
        ("status_changed", "user"),
        ("details_changed", "user"),
        ("target_changed", "user"),
        ("status_changed", "user"),
        ("condition_changed", "user"),
        ("condition_confirmed", "user"),
        ("status_changed", "user"),
        ("status_changed", "user"),
    ]
    latest_first = api.call("GET", f"/goals/{goal_id}")["history"]
    title = next(h for h in latest_first if h["event"] == "details_changed")
    assert title["before"] == {"title": "Finish the thesis"}
    assert title["after"] == {"title": "Finish my thesis"}
    assert [(e["from_status"], e["to_status"]) for e in events(api, "goal.status_changed")] == [
        ("draft", "active"),
        ("active", "changed"),
        ("changed", "active"),
        ("active", "completed"),
    ]
    # A closed goal stays closed.
    for status in ("active", "paused", "abandoned"):
        api.call("POST", f"/goals/{goal_id}/status", {"status": status}, status=409)
    api.call("PUT", f"/goals/{goal_id}", {"target_date": "2026-06-01"}, status=409)


def test_tc_4_13_01_a_linked_google_task_completed_at_the_provider(
    world: TasksWorld, owner: Tenant
) -> None:
    """The last step of TC-4.13-01 end to end: complete the task in Google Tasks, sync, and see
    its milestone done by ``provider_verified`` (REQ-4.13-02, -12), with no question asked."""
    world.mock.state.reset()
    world.mock.state.now = START
    client = world.client(owner)
    world.connect(client)
    world.select(client, TASKS_MAIN)
    world.drain()

    def call(method: str, path: str, body: Any = None) -> Any:
        response = client.request(method, API + path, json=body)
        assert response.status_code in (200, 201), response.text
        return response.json()

    goal_id = call("POST", "/goals", {"title": "Finish the thesis"})["goal"]["goal_id"]
    call("PUT", f"/goals/{goal_id}", {"completion_condition": "It is submitted"})
    call("POST", f"/goals/{goal_id}/confirm", {"confirm_completion_condition": True})
    made = call("POST", f"/goals/{goal_id}/milestones", {"milestones": [{"title": "Report"}]})
    milestone_id = made["created"][0]["milestone"]["milestone_id"]
    task = world.tasks(owner)[TASKS_REPORT]
    linked = call("PUT", f"/tasks/{task.id}/link", {"milestone_id": milestone_id})
    assert (linked["goal_id"], linked["milestone_id"]) == (goal_id, milestone_id)
    assert call("GET", f"/goals/{goal_id}")["milestones_done"] == 0  # open at Google

    world.change(
        {
            "op": "patch",
            "task_id": TASKS_REPORT,
            "fields": {"status": "completed", "completed": "2026-01-05T09:45:00.000Z"},
        }
    )
    world.sync(owner)
    detail = call("GET", f"/goals/{goal_id}")
    assert detail["milestones_done"] == 1
    assert detail["goal"]["status"] == "active"  # the goal stays the user's to complete
    assert ("milestone_changed", "provider_verified") in [
        (h["event"], h["actor"]) for h in detail["history"]
    ]
    (answer,) = call("GET", "/checkpoints?status=all")
    assert answer["checkpoint"]["report_source"] == "provider_verified"
    evidence = owner_rows(
        world.db,
        "SELECT source_item_id FROM evidence WHERE id = :e",
        e=answer["checkpoint"]["evidence_id"],
    )
    assert evidence[0][0] == task.source_item_id  # cited from the task's own record
    # A second sync of the same state changes nothing.
    world.sync(owner)
    assert len(call("GET", "/checkpoints?status=all")) == 1

    # A task already done at Google finishes the milestone it is linked to at once.
    second = call("POST", f"/goals/{goal_id}/milestones", {"milestones": [{"title": "Viva"}]})
    viva_milestone = second["created"][0]["milestone"]["milestone_id"]
    done = world.tasks(owner)[TASKS_VIVA]
    call("PUT", f"/tasks/{done.id}/link", {"milestone_id": viva_milestone})
    assert call("GET", f"/goals/{goal_id}")["milestones_done"] == 2


def test_the_history_is_append_only_in_the_database(api: Api) -> None:
    goal_id = api.goal()
    who = api.owner.user_id
    for change in (
        "UPDATE goal_events SET event = 'created'",
        'UPDATE goal_events SET after = \'{"status": "completed"}\'::jsonb',
        "UPDATE goal_events SET actor = 'agent'",
        "DELETE FROM goal_events",
    ):
        with pytest.raises(DBAPIError), tenant_transaction(api.database.app, who) as session:
            session.execute(text(change + " WHERE goal_id = :g"), {"g": goal_id})
    # BR-02: neither an agent nor the system can be recorded as changing a status.
    for actor in ("agent", "system"):
        with (
            pytest.raises(IntegrityError),
            tenant_transaction(api.database.app, who) as session,
        ):
            session.execute(
                text(
                    "INSERT INTO goal_events (id, user_id, goal_id, event, actor, created_at)"
                    " VALUES (gen_random_uuid(), :u, :g, 'status_changed', :a, now())"
                ),
                {"u": who, "g": goal_id, "a": actor},
            )


def test_the_database_refuses_an_unconfirmed_active_goal(api: Api) -> None:
    goal_id = api.goal(start=False, completion_condition="Done")
    with (
        pytest.raises(IntegrityError),
        tenant_transaction(api.database.app, api.owner.user_id) as session,
    ):
        session.execute(text("UPDATE goals SET status = 'active' WHERE id = :g"), {"g": goal_id})


def test_pausing_editing_and_removing(api: Api) -> None:
    goal_id = api.goal()
    api.call("POST", f"/goals/{goal_id}/status", {"status": "paused"})
    new = {"completion_condition": "Two chapters are done"}
    api.call("PUT", f"/goals/{goal_id}", new, status=409)  # confirm it in the same step
    kept = api.call("PUT", f"/goals/{goal_id}", new | {"confirm_completion_condition": True})
    assert kept["goal"]["status"] == "paused" and kept["goal"]["completion_condition_confirmed"]
    api.call("POST", f"/goals/{goal_id}/status", {"status": "active"})
    api.call("PUT", f"/goals/{goal_id}", {"target_date": "2026-01-04"}, status=422)
    api.call("PUT", f"/goals/{goal_id}", {"title": "  "}, status=422)
    api.call("PUT", f"/goals/{goal_id}", {}, status=422)
    api.call("DELETE", f"/goals/{goal_id}", status=409)  # only a draft is removed

    draft = api.goal("Learn to swim", start=False)
    api.call("DELETE", f"/goals/{draft}", status=204)
    api.call("GET", f"/goals/{draft}", status=404)
    assert [g["goal"]["goal_id"] for g in api.call("GET", "/goals")] == [goal_id]
    api.call("POST", f"/goals/{goal_id}/status", {"status": "abandoned"})
    assert api.call("GET", "/goals") == []
    assert len(api.call("GET", "/goals?status=all")) == 1
    assert len(api.call("GET", "/goals?status=abandoned")) == 1


def test_a_stale_edit_is_refused(api: Api) -> None:
    goal_id = api.goal()
    path = f"{API}/goals/{goal_id}"
    etag = api.http.get(path).headers["ETag"]
    first = api.http.put(path, json={"priority": "high"}, headers={"If-Match": etag})
    assert first.status_code == 200 and first.headers["ETag"] != etag
    second = api.http.put(path, json={"priority": "low"}, headers={"If-Match": etag})
    assert second.status_code == 412


# --- Milestones -----------------------------------------------------------------------------------


def test_tc_4_13_02_invalid_milestones_come_back_with_reasons(api: Api) -> None:
    goal_id = api.goal(target_date="2026-03-01")
    body = {
        "milestones": [
            {"ref": "read", "title": "Read the papers", "due": "2026-01-20", "estimate_hours": 6},
            {"ref": "write", "title": "Write", "depends_on": ["read"]},
            {"ref": "x", "title": "X", "depends_on": ["y"]},
            {"ref": "y", "title": "Y", "depends_on": ["x"]},
            {"title": "Submit", "due": "2026-03-02"},
            {"title": "Review", "estimate_hours": 0},
            {"title": "read the papers"},
        ]
    }
    added = api.call("POST", f"/goals/{goal_id}/milestones", body)
    read, write = (m["milestone"] for m in added["created"])
    assert (read["title"], read["due"], read["due_precision"]) == (
        "Read the papers",
        "2026-01-20",
        "date",
    )
    assert write["depends_on"] == [read["milestone_id"]] and write["status"] == "planned"
    found = {r["title"]: [x["code"] for x in r["reasons"]] for r in added["rejected"]}
    assert found == {
        "X": ["DEPENDENCY_CYCLE"],
        "Y": ["DEPENDENCY_CYCLE"],
        "Submit": ["OUTSIDE_GOAL_WINDOW"],
        "Review": ["ESTIMATE_NOT_POSITIVE"],
        "read the papers": ["DUPLICATE_TITLE"],
    }
    assert all(x["message"] for r in added["rejected"] for x in r["reasons"])
    api.call("POST", f"/goals/{goal_id}/milestones", {"milestones": []}, status=422)

    # An edit is checked the same way.
    path = f"/milestones/{read['milestone_id']}"
    loop = api.call("PUT", path, {"depends_on": [write["milestone_id"]]}, status=422)
    assert "DEPENDENCY_CYCLE" in loop["detail"]
    api.call("PUT", path, {"due": "2026-04-01"}, status=422)
    edited = api.call(
        "PUT", path, {"title": "Read ten papers", "due": None, "estimate_hours": 8}
    )["milestone"]  # fmt: skip
    assert (edited["title"], edited["due"], edited["estimate_hours"]) == (
        "Read ten papers",
        None,
        8.0,
    )
    changes = [e["change"] for e in events(api, "milestone.changed")]
    assert changes == ["confirmed", "confirmed", "due_changed", "estimate_changed"]


def test_an_agents_milestones_wait_for_the_user(api: Api) -> None:
    goal_id = api.goal()
    with tenant_transaction(api.database.app, api.owner.user_id) as session:
        added = milestones.propose(
            session,
            goal_id=UUID(goal_id),
            drafts=[Draft("a", "Outline"), Draft("b", "Bad", estimate_hours=0)],
            now=api.clock.now(),
        )
        assert len(added.rejected) == 1
        proposed = str(added.created[0].id)
    listed = api.call("GET", f"/goals/{goal_id}/milestones")
    assert listed[0]["milestone"]["status"] == "proposed"
    assert api.call("GET", f"/goals/{goal_id}")["milestones_total"] == 0
    api.call("POST", f"/milestones/{proposed}/status", {"status": "done"}, status=409)
    done = api.call("POST", f"/milestones/{proposed}/confirm")
    assert done["milestone"]["status"] == "planned"
    assert [e["change"] for e in events(api, "milestone.changed")] == ["proposed", "confirmed"]


def test_finishing_reopening_and_removing_milestones(api: Api) -> None:
    goal_id = api.goal()
    first = api.milestone(goal_id, "Outline")
    second = api.milestone(goal_id, "Draft", depends_on=[first])
    done = api.call("POST", f"/milestones/{first}/status", {"status": "done"})["milestone"]
    assert (done["status"], done["status_actor"]) == ("done", "user")
    assert api.call("GET", f"/goals/{goal_id}")["milestones_done"] == 1
    # Every milestone done, and the goal is still the user's to complete.
    api.call("POST", f"/milestones/{second}/status", {"status": "done"})
    assert api.call("GET", f"/goals/{goal_id}")["goal"]["status"] == "active"
    again = api.call("POST", f"/milestones/{first}/status", {"status": "planned"})["milestone"]
    assert again["status_actor"] is None

    api.call("DELETE", f"/milestones/{first}", status=204)
    left = api.call("GET", f"/goals/{goal_id}/milestones")
    assert [(m["milestone"]["title"], m["milestone"]["depends_on"]) for m in left] == [
        ("Draft", [])
    ]
    assert api.milestone(goal_id, "Outline") != first  # its title is free again


def test_the_database_refuses_a_dependency_cycle(api: Api) -> None:
    goal_id = api.goal()
    first = api.milestone(goal_id, "Outline")
    second = api.milestone(goal_id, "Draft", depends_on=[first])
    other = api.milestone(api.goal("Another goal"), "Elsewhere")
    for needs in (second, other, str(uuid4())):
        with (
            pytest.raises(DBAPIError, match="cycle|not in its goal"),
            tenant_transaction(api.database.app, api.owner.user_id) as session,
        ):
            session.execute(
                text("UPDATE milestones SET depends_on = ARRAY[CAST(:d AS uuid)] WHERE id = :m"),
                {"d": needs, "m": first},
            )


# --- Checkpoints and passed dates -----------------------------------------------------------------


def session_of(goal_id: str, milestone_id: str | None, end: datetime, **over: Any) -> PlanSession:
    values: dict[str, Any] = {
        "session_id": uuid4(),
        "goal_id": goal_id,
        "milestone_id": milestone_id,
        "start": end - timedelta(hours=1),
        "end": end,
        "reason_codes": ["DEADLINE_RISK"],
        "evidence_ids": [uuid4()],
        "status": PlanSessionStatus.SCHEDULED,
        "decision": SessionDecision.ACCEPT,
        "decided_at": end - timedelta(days=1),
    }
    return PlanSession(**values | over)


def test_a_session_end_is_asked_about_once(api: Api) -> None:
    goal_id = api.goal()
    milestone_id = api.milestone(goal_id, "Outline")
    plan = session_of(goal_id, milestone_id, START + timedelta(hours=2))

    def ask(which: PlanSession) -> UUID | None:
        with tenant_transaction(api.database.app, api.owner.user_id) as session:
            row = checkpoints.open_session_checkpoint(
                session, plan_session=which, now=api.clock.now()
            )
            return row.id if row else None

    assert ask(plan) is None  # not over yet
    api.clock.advance(timedelta(hours=2))
    asked = ask(plan)
    assert asked is not None and ask(plan) == asked
    undecided = session_of(goal_id, None, START, status="proposed", decision=None, decided_at=None)
    assert ask(undecided) is None

    (question,) = api.call("GET", "/checkpoints")
    assert question["checkpoint"]["trigger"] == "session_end"
    assert (question["goal_title"], question["milestone_title"]) == ("Finish the thesis", "Outline")
    path = f"/checkpoints/{asked}"
    api.call("POST", path, {}, status=422)
    api.call("POST", path, {"report": "partly", "milestone_done": True}, status=409)
    answered = api.call("POST", path, {"report": "done"})["checkpoint"]
    assert (answered["status"], answered["report_source"]) == ("met", "user")
    # The session's work is done; the milestone is finished only when the user says so.
    assert api.call("GET", f"/goals/{goal_id}")["milestones_done"] == 0
    api.call("POST", path, {"report": "done"}, status=409)
    assert api.call("GET", "/checkpoints") == []
    assert len(api.call("GET", f"/checkpoints?status=all&goal_id={goal_id}")) == 1
    assert [e["status"] for e in events(api, "checkpoint.reported")] == ["met"]


@pytest.mark.parametrize(
    ("answer", "status", "milestone"),
    [
        ("done", "met", "done"),
        ("partly", "partially_met", "planned"),
        ("not_done", "missed", "planned"),
        ("skip", "not_applicable", "planned"),
    ],
)
def test_a_due_date_is_asked_about_and_the_answer_decides(
    api: Api, answer: str, status: str, milestone: str
) -> None:
    goal_id = api.goal()
    milestone_id = api.milestone(goal_id, "Outline", due="2026-01-06")
    assert api.run_job() == "asked:0,raised:0"
    api.clock.set(datetime.fromisoformat("2026-01-05T19:00+00:00"))  # the 6th begins in Karachi
    assert api.run_job() == "asked:1,raised:0"
    assert api.run_job() == "asked:0,raised:0"
    (question,) = api.call("GET", "/checkpoints")
    assert question["checkpoint"]["trigger"] == "milestone_due"
    path = f"/checkpoints/{question['checkpoint']['checkpoint_id']}"
    assert api.call("POST", path, {"report": answer})["checkpoint"]["status"] == status
    (row,) = api.call("GET", f"/goals/{goal_id}/milestones")
    assert (row["milestone"]["milestone_id"], row["milestone"]["status"]) == (
        milestone_id,
        milestone,
    )


def test_a_passed_date_is_overdue_and_raises_one_check_in(api: Api) -> None:
    goal_id = api.goal(target_date="2026-01-08")
    milestone_id = api.milestone(goal_id, "Outline", due="2026-01-06")
    api.clock.advance(timedelta(days=1, hours=11))  # 7 January, 01:00 in Karachi
    assert api.run_job() == "asked:1,raised:1"
    assert api.run_job() == "asked:0,raised:0"
    assert api.checkins() == [("unread", "Past its date: Outline")]
    api.sign_in()
    detail = api.call("GET", f"/goals/{goal_id}")
    assert (detail["overdue"], detail["milestones_overdue"]) == (False, 1)
    assert detail["milestones"][0]["milestone"]["status"] == "planned"
    feed = api.call("GET", "/notifications")
    assert feed["items"][0]["kind"] == "goal_checkin" and feed["unread"] == 1
    assert "6 January 2026" in feed["items"][0]["body"]

    # A new date withdraws the check-in and its question; it can become overdue again.
    api.call("PUT", f"/milestones/{milestone_id}", {"due": "2026-01-08"})
    assert api.checkins() == [("withdrawn", "Withdrawn check-in")]
    assert api.call("GET", "/checkpoints") == []
    api.clock.advance(timedelta(days=2))
    assert api.run_job() == "asked:1,raised:2"  # the milestone and the goal
    api.sign_in()
    assert api.call("GET", f"/goals/{goal_id}")["overdue"] is True
    # Pausing the goal takes its questions and check-ins away; resuming brings them back.
    api.call("POST", f"/goals/{goal_id}/status", {"status": "paused"})
    assert {s for s, _ in api.checkins()} == {"withdrawn"}
    assert api.run_job() == "asked:0,raised:0"
    api.call("POST", f"/goals/{goal_id}/status", {"status": "active"})
    assert api.run_job() == "asked:1,raised:2"


def test_check_ins_respect_off_and_snooze(api: Api) -> None:
    goal_id = api.goal()
    first = api.milestone(goal_id, "Outline", due="2026-01-06")
    api.clock.advance(timedelta(days=3))
    api.sign_in()
    api.call("PATCH", "/profile", {"notification_mode": "off"})
    assert api.run_job() == "asked:1,raised:0"
    api.call("PATCH", "/profile", {"notification_mode": "balanced"})
    snooze = {"scope": "topic", "target": f"goal:{first}", "hours": 2}
    api.call("POST", "/snoozes", snooze, status=201)
    assert api.run_job() == "asked:0,raised:0"
    api.clock.advance(timedelta(hours=3))
    assert api.run_job() == "asked:0,raised:1"


def test_property_a_passed_deadline_never_completes_anything(
    database: Database, clock: SimulatedClock
) -> None:
    """REQ-4.13-13. Random goals, milestones and dates; time runs on well past every date with
    the job running, and only what the user did themselves has changed a status."""
    rng = random.Random(20261226)  # noqa: S311 (reproducible, not secret)
    api = Api(database, make_tenant(database.app, START, label="prop"), clock)
    today = date(2026, 1, 5)
    expected: dict[str, str] = {}
    steps: dict[str, str] = {}
    for g in range(12):
        target = today + timedelta(days=rng.randint(1, 25)) if rng.random() < 0.8 else None
        state = rng.choice(["draft", "active", "active", "active", "paused", "changed"])
        goal_id = api.goal(
            f"Goal {g}",
            start=state != "draft",
            target_date=target.isoformat() if target else None,
        )
        last = target or today + timedelta(days=25)
        for m in range(rng.randint(0, 4)):
            day = today + timedelta(days=rng.randint(0, (last - today).days))
            due: str | None = day.isoformat()
            if rng.random() < 0.3:
                due = None
            elif rng.random() < 0.4:
                due = f"{due}T{rng.randint(10, 18)}:00:00+05:00"
            mid = api.milestone(goal_id, f"Step {m}", due=due)
            steps[mid] = rng.choice(["planned", "planned", "in_progress", "done", "skipped"])
            if steps[mid] != "planned":
                api.call("POST", f"/milestones/{mid}/status", {"status": steps[mid]})
        if state in ("paused", "changed"):
            api.call("POST", f"/goals/{goal_id}/status", {"status": state})
        expected[goal_id] = state

    raised = 0
    for _ in range(12):
        api.clock.advance(timedelta(hours=rng.randint(30, 80)))
        outcome = api.run_job()
        assert outcome is not None
        raised += int(outcome.rsplit(":", 1)[1])
    api.sign_in()

    goals = {g["goal"]["goal_id"]: g for g in api.call("GET", "/goals?status=all")}
    assert {i: g["goal"]["status"] for i, g in goals.items()} == expected
    found = owner_rows(
        database, "SELECT id, status FROM milestones WHERE user_id = :u", u=api.owner.user_id
    )
    assert {str(i): s for i, s in found} == steps
    # Every active goal past its date says so, and check-ins were raised for them.
    assert raised > 0
    for i, g in goals.items():
        dated = g["goal"]["target_date"] is not None
        assert g["overdue"] is (dated and expected[i] == "active")
    assert owner_rows(
        database,
        "SELECT count(*) FROM goal_events WHERE user_id = :u AND actor <> 'user'",
        u=api.owner.user_id,
    ) == [(0,)]


# --- Onboarding (REQ-4.13-04) ---------------------------------------------------------------------


def test_tc_4_13_02_the_interview_can_be_skipped(api: Api) -> None:
    first = api.call("GET", "/onboarding")
    assert first["status"] == "not_started" and 5 <= len(first["questions"]) <= 10
    assert all(q["skippable"] for q in first["questions"])
    before = api.call("GET", "/profile")
    assert api.call("POST", "/onboarding", {"skip": True})["status"] == "skipped"
    # Submitting without a single answer is skipping every question.
    assert api.call("POST", "/onboarding", {})["status"] == "skipped"
    assert api.call("GET", "/goals") == [] and api.call("GET", "/profile") == before


def test_the_interview_seeds_draft_goals_and_settings(api: Api) -> None:
    answers = {
        "goal": "Finish the thesis",
        "goal_date": "2026-05-01",
        "second_goal": "Learn Urdu calligraphy",
        "work_times": ["evening", "morning"],
        "quiet_hours": {"start": "22:00", "end": "07:00"},
    }
    taken = api.call("POST", "/onboarding", {"answers": answers})
    assert taken["status"] == "completed" and len(taken["goal_ids"]) == 2
    assert taken["skipped"] == ["goal_done_when", "notification_mode"]
    goals = [g["goal"] for g in api.call("GET", "/goals")]
    assert [(g["title"], g["status"], g["origin"], g["target_date"]) for g in goals] == [
        ("Finish the thesis", "draft", "onboarding", "2026-05-01"),
        ("Learn Urdu calligraphy", "draft", "onboarding", None),
    ]
    profile = api.call("GET", "/profile")
    assert profile["preferred_work_times"] == ["morning", "evening"]
    assert profile["quiet_hours"] == {"start": "22:00", "end": "07:00"}
    assert profile["notification_mode"] == "balanced"  # skipped: unchanged

    again = api.call("POST", "/onboarding", {"answers": {"goal": "finish the THESIS "}})
    assert again["goal_ids"] == [goals[0]["goal_id"]] and len(api.call("GET", "/goals")) == 2
    api.call("POST", "/onboarding", {"skip": True})
    assert api.call("GET", "/onboarding")["status"] == "completed"
    api.call("POST", "/onboarding", {"answers": {"goal_date": "2026-05-01"}}, status=422)
    past = {"goal": "Too late", "goal_date": "2026-01-01"}
    api.call("POST", "/onboarding", {"answers": past}, status=422)
    api.call("PATCH", "/profile", {"preferred_work_times": []})
    assert api.call("GET", "/profile")["preferred_work_times"] == []


# --- Goals from sources, and deleting the source --------------------------------------------------

NOTES = "Term plan\n\nMy goal is to publish the survey paper by 1 May 2026.\n\nRevise weekly."
QUOTE = "My goal is to publish the survey paper by 1 May 2026."


def goal_draft(description: str = "Publish the survey paper", **extra: Any) -> dict[str, Any]:
    return {
        "document_kind": "personal",
        "goals": [
            {
                "description": description,
                "target_text": "1 May 2026",
                "chunk": "C1",
                "quote": QUOTE,
                "confidence": 0.8,
                **extra,
            }
        ],
    }


def offered(client: TestClient) -> list[dict[str, Any]]:
    response = client.get(f"{API}/goals/proposals")
    assert response.status_code == 200, response.text
    return list(response.json())


def accept(client: TestClient, proposal: dict[str, Any], **edits: Any) -> dict[str, Any]:
    response = client.post(f"{API}/goals/proposals/{proposal['proposal_id']}/accept", json=edits)
    assert response.status_code == 200, response.text
    return dict(response.json())


def delete_item(pipe: Pipeline, tenant: Tenant, item_id: UUID) -> None:
    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item_id, now=pipe.clock.now())
    pipe.drain()
    status, report = owner_rows(
        pipe.db, "SELECT status, report FROM deletion_requests WHERE target = :t", t=str(item_id)
    )[0]
    assert status == "completed", report
    assert report["residue"] == {"postgres": 0, "chroma": 0, "neo4j": 0, "object": 0}


def test_an_extracted_goal_is_offered_and_becomes_a_draft(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("Term plan", goal_draft())
    upload(pipe, tenant, NOTES, "notes.txt")
    assert client.get(f"{API}/goals").json() == []  # a proposal is not a goal
    (proposal,) = offered(client)
    assert (proposal["title"], proposal["target_date"]) == (
        "Publish the survey paper",
        "2026-05-01",
    )
    assert proposal["evidence"]["quote"] == QUOTE
    made = accept(client, proposal)
    assert (made["goal"]["status"], made["goal"]["origin"]) == ("draft", "extraction_confirmed")
    assert made["goal"]["evidence_ids"] == [proposal["evidence"]["evidence_id"]]
    assert offered(client) == []
    path = f"{API}/goals/proposals/{proposal['proposal_id']}"
    assert client.post(f"{path}/accept").status_code == 409
    # Removing the draft is the user's "not a goal of mine": it is not offered again.
    assert client.delete(f"{API}/goals/{made['goal']['goal_id']}").status_code == 204
    assert offered(client) == []


def test_an_offer_can_be_rejected_or_confirmed_in_the_memory_queue(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("Term plan", goal_draft())
    upload(pipe, tenant, NOTES, "notes.txt")
    script.on("Second plan", goal_draft("Win the chess cup"))
    upload(pipe, tenant, NOTES.replace("Term", "Second"), "second.txt")
    first, second = offered(client)
    path = f"{API}/goals/proposals/{first['proposal_id']}/reject"
    assert client.post(path).status_code == 204
    assert client.post(path).status_code == 409
    confirm = f"{API}/memory/confirmations/{second['proposal_id']}/confirm"
    decided = client.post(confirm).json()
    goal = client.get(f"{API}/goals/{decided['goal_id']}").json()["goal"]
    assert (goal["title"], goal["status"]) == ("Win the chess cup", "draft")
    assert offered(client) == []


def start(client: TestClient, goal_id: str) -> None:
    done = {"completion_condition": "It is published"}
    assert client.put(f"{API}/goals/{goal_id}", json=done).status_code == 200
    confirm = client.post(
        f"{API}/goals/{goal_id}/confirm", json={"confirm_completion_condition": True}
    )
    assert confirm.status_code == 200, confirm.text


def test_deleting_a_goals_only_evidence_removes_what_rests_on_it(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """REQ-4.21-06: the goal, its milestones, questions, history and check-ins go."""
    script.on("Term plan", goal_draft())
    item_id = upload(pipe, tenant, NOTES, "notes.txt")
    goal_id = accept(client, offered(client)[0])["goal"]["goal_id"]
    start(client, goal_id)
    body = {"milestones": [{"title": "Outline the survey paper", "due": "2026-01-05"}]}
    assert client.post(f"{API}/goals/{goal_id}/milestones", json=body).json()["rejected"] == []
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        checked = checkpoints.check_due(
            session, user_id=tenant.user_id, now=START + timedelta(days=2)
        )
        assert (checked.asked, checked.raised) == (1, 1)

    delete_item(pipe, tenant, item_id)
    assert client.get(f"{API}/goals/{goal_id}").status_code == 404
    for table in ("goals", "goal_evidence", "goal_events", "milestones", "checkpoints"):
        assert owner_rows(
            pipe.db, f"SELECT count(*) FROM {table} WHERE user_id = :u", u=tenant.user_id
        ) == [(0,)], table
    assert owner_rows(
        pipe.db,
        "SELECT status, title FROM notifications WHERE user_id = :u AND kind = 'goal_checkin'",
        u=tenant.user_id,
    ) == [("withdrawn", "Withdrawn check-in")]


def test_a_goal_with_other_evidence_or_the_users_own_words_survives(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("Term plan", goal_draft())
    first = upload(pipe, tenant, NOTES, "notes.txt")
    goal_id = accept(client, offered(client)[0])["goal"]["goal_id"]
    script.on("Second plan", goal_draft())
    second = upload(pipe, tenant, NOTES.replace("Term", "Second"), "second.txt")
    merged = accept(client, offered(client)[0])  # the same goal gains the evidence
    assert merged["goal"]["goal_id"] == goal_id and len(merged["goal"]["evidence_ids"]) == 2
    start(client, goal_id)

    delete_item(pipe, tenant, first)
    kept = client.get(f"{API}/goals/{goal_id}").json()
    assert kept["goal"]["status"] == "active" and len(kept["goal"]["evidence_ids"]) == 1

    own = client.put(f"{API}/goals/{goal_id}", json={"title": "Get my survey published"})
    assert own.status_code == 200
    delete_item(pipe, tenant, second)
    mine = client.get(f"{API}/goals/{goal_id}").json()
    assert (mine["goal"]["title"], mine["goal"]["origin"]) == ("Get my survey published", "user")
    assert mine["goal"]["evidence_ids"] == [] and mine["goal"]["status"] == "active"
    assert "Publish the survey paper" not in str(mine)  # nor in its history


def test_a_verified_provider_completion_finishes_the_milestone(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """What M3-02's sync will call (TC-4.13-01, REQ-4.13-12): verified state, no question."""
    script.on("Term plan", goal_draft())
    item_id = upload(pipe, tenant, NOTES, "notes.txt")
    made = accept(client, offered(client)[0], title="Get my survey published")
    goal_id, evidence_id = made["goal"]["goal_id"], UUID(made["goal"]["evidence_ids"][0])
    start(client, goal_id)
    body = {"milestones": [{"title": "Submit it", "due": "2026-01-05"}]}
    added = client.post(f"{API}/goals/{goal_id}/milestones", json=body).json()
    milestone_id = added["created"][0]["milestone"]["milestone_id"]
    now = pipe.clock.now()
    values: dict[str, Any] = {
        "task_id": uuid4(),
        "title": "Submit it",
        "milestone_id": milestone_id,
        "due": date(2026, 1, 5),
        "due_precision": "date",
        "source_item_id": item_id,
        "provider_task_id": "task-1",
        "created_at": now,
        "updated_at": now,
    }
    late = Task(**values)
    done = Task(**values | {"status": TaskStatus.DONE, "completed_at": now})
    unlinked = done.model_copy(update={"source_item_id": None, "provider_task_id": None})
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        for task, evidence in ((late, evidence_id), (unlinked, evidence_id), (done, uuid4())):
            with pytest.raises(GoalStateError):  # overdue, not at the provider, no evidence
                checkpoints.complete_from_provider(
                    session, task=task, evidence_id=evidence, now=now
                )
        checkpoints.check_due(session, user_id=tenant.user_id, now=now)  # a pending question
        row = checkpoints.complete_from_provider(
            session, task=done, evidence_id=evidence_id, now=now
        )
        assert row is not None and (row.status, row.status_actor) == ("done", "provider_verified")
        again = checkpoints.complete_from_provider(
            session, task=done, evidence_id=evidence_id, now=now
        )
        assert again is None
    (answer,) = client.get(f"{API}/checkpoints?status=all").json()
    assert answer["checkpoint"]["report_source"] == "provider_verified"
    assert answer["checkpoint"]["evidence_id"] == str(evidence_id)
    detail = client.get(f"{API}/goals/{goal_id}").json()
    assert detail["goal"]["status"] == "active"  # the goal is the user's to complete
    assert ("milestone_changed", "provider_verified") in [
        (h["event"], h["actor"]) for h in detail["history"]
    ]
    # Deleting the task removes the verified report; finished work stays finished.
    delete_item(pipe, tenant, item_id)
    assert client.get(f"{API}/checkpoints?status=all").json() == []
    assert client.get(f"{API}/goals/{goal_id}").json()["milestones_done"] == 1
