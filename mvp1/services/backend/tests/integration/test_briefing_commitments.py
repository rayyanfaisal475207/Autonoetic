"""MVP3 M3-18: the daily briefing and commitment tracking, the two demonstration workflows
(SRS REQ-4.19-01, -04, -05; SAFE-06; test plan TC-4.19-01's briefing steps, TC-4.19-02).

TC-4.19-01's catch-up step is MVP 4 (REQ-4.19-02) and its weekly reflection MVP 5
(REQ-4.19-08): WORK_PLAN §6, decision D-01. The model is the scripted stub of ``test_memory``.
"""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.events import TaskChange
from autonoetic_contracts.notifications import NotificationChannel, notification_id_for
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.briefing.service import briefing_residue
from autonoetic.commitments.evidence import reply_sent
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import GmailMessage, TaskRow
from autonoetic.deletion.service import request_document_deletion
from autonoetic.scheduling.config import default_config
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.jobs import claim_due, execute_run, provision_user
from autonoetic.tasks.hooks import after_change
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_commitments import (  # noqa: F401 - fixtures
    Outbound,
    listed,
    outbound,
    plant,
    reminders,
)
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    client,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline
from tests.integration.test_suggestions import add_event

pytestmark = pytest.mark.integration

CONFIG = default_config()
SLOT = datetime.fromisoformat("2026-01-06T03:00:00+00:00")  # 08:00 on 6 January in Karachi
TABLES = {
    "calendar_event": "calendar_events",
    "goal": "goals",
    "milestone": "milestones",
    "task": "tasks",
    "commitment": "commitments",
    "conflict": "conflict_groups",
    "evidence": "evidence",
}
SECTIONS = ("schedule", "priorities", "deadlines", "commitments", "conflicts", "focus")


def _owner(pipe: Pipeline, sql: str, **params: Any) -> None:
    with pipe.db.owner.begin() as conn:
        conn.execute(text(sql), params)


def confirm_all(client: TestClient) -> None:
    for item in client.get("/api/v1/memory/confirmations").json():
        if item["kind"] == "commitment":
            path = f"/api/v1/memory/confirmations/{item['proposal_id']}/confirm"
            assert client.post(path).status_code == 200


def add_goal(client: TestClient, title: str, priority: str, target: str | None) -> str:
    body: dict[str, Any] = {
        "title": title,
        "priority": priority,
        "completion_condition": f"{title}: done",
    }
    if target:
        body["target_date"] = target
    made = client.post("/api/v1/goals", json=body)
    assert made.status_code == 201, made.text
    goal_id = str(made.json()["goal"]["goal_id"])
    confirmed = client.post(
        f"/api/v1/goals/{goal_id}/confirm", json={"confirm_completion_condition": True}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["goal"]["status"] == "active"
    return goal_id


def add_task(pipe: Pipeline, tenant: Tenant, title: str, due: str) -> UUID:
    task_id = uuid4()
    _owner(
        pipe,
        "INSERT INTO tasks (id, user_id, title, status, due_date, due_precision, created_at,"
        " updated_at) VALUES (:i, :u, :t, 'open', CAST(:d AS date), 'date', :n, :n)",
        i=task_id,
        u=tenant.user_id,
        t=title,
        d=due,
        n=pipe.clock.now(),
    )
    return task_id


def the_day(pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script) -> dict[str, Any]:
    """TC-4.19-01's world: commitments (the user's, Sara's, one with an unclear owner), four
    goals, a task due tomorrow and tomorrow's calendar with two overlapping events."""
    names = plant(pipe, tenant, script)
    confirm_all(client)
    sara = listed(client)["Send the vendor quote"]
    confirmed = client.post(
        f"/api/v1/commitments/{sara['id']}/confirm", json={"owner_entity_id": sara["owner"]["id"]}
    )
    assert confirmed.json()["state"] == "awaiting_others"
    goals = {
        "fyp": add_goal(client, "Submit the FYP proposal", "high", "2026-01-08"),
        "ielts": add_goal(client, "Prepare for IELTS", "normal", "2026-03-01"),
        "gym": add_goal(client, "Go to the gym", "low", None),
        "read": add_goal(client, "Read two papers", "normal", "2026-02-01"),
    }
    task = add_task(pipe, tenant, "Print the proposal", "2026-01-06")
    events = []
    for title, start, end in (
        ("Supervisor meeting", "2026-01-06T05:00:00Z", "2026-01-06T06:00:00Z"),
        ("Lab demo", "2026-01-06T05:30:00Z", "2026-01-06T06:30:00Z"),
    ):
        pipe.clock.advance(timedelta(milliseconds=5))  # its provider ID is time-based
        events.append(add_event(pipe, tenant, title, start, end))
    return {"commitments": names, "goals": goals, "task": task, "events": events}


def _claim(pipe: Pipeline, tenant: Tenant, now: datetime) -> list[Any]:
    """Claim due jobs until this tenant's come up: other test modules' users share the database
    and claims are oldest first, capped per round."""
    for _ in range(20):
        batch = claim_due(pipe.db.sync, CONFIG, now=now)
        mine = [c for c in batch if c.user_id == tenant.user_id]
        if mine or len(batch) < CONFIG.claim_limit:
            return mine
    return []


def run_briefing_job(pipe: Pipeline, tenant: Tenant, at: datetime) -> list[tuple[str, str | None]]:
    """M3-01 claims the user's ``daily_briefing`` job at ``at`` and runs it."""
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        provision_user(session, CONFIG, user_id=tenant.user_id, now=pipe.clock.now())
    pipe.clock.set(at)
    for claimed in _claim(pipe, tenant, at):
        if claimed.job_kind == "daily_briefing":
            execute_run(
                pipe.db.sync,
                default_registry(),
                pipe.clock,
                CONFIG,
                user_id=tenant.user_id,
                run_id=claimed.run_id,
            )
    return [
        (str(r[0]), r[1])
        for r in owner_rows(
            pipe.db,
            "SELECT status, outcome FROM scheduled_job_runs"
            " WHERE user_id = :u AND job_kind = 'daily_briefing' ORDER BY scheduled_for",
            u=tenant.user_id,
        )
    ]


def assert_cited(pipe: Pipeline, tenant: Tenant, briefing: dict[str, Any]) -> None:
    """Every item has a citation, and every citation is a record of this user's."""
    for section in SECTIONS:
        for item in briefing[section]:
            assert item["citations"], (section, item)
            for c in item["citations"]:
                table = TABLES[c["kind"]]
                rows = owner_rows(
                    pipe.db,
                    f"SELECT count(*) FROM {table} WHERE id = :i AND user_id = :u",  # noqa: S608
                    i=c["id"],
                    u=tenant.user_id,
                )
                assert rows[0][0] == 1, (section, c)


def texts(briefing: dict[str, Any], section: str) -> list[str]:
    return [i["text"] for i in briefing[section]]


# --- TC-4.19-01: the daily briefing (briefing steps; D-01) -----------------------------------


def test_tc_4_19_01_the_briefing_at_08_00_lists_the_day_all_cited_and_reaches_the_feed(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    world = the_day(pipe, tenant, client, script)
    assert run_briefing_job(pipe, tenant, SLOT + timedelta(seconds=30)) == [
        ("succeeded", "briefed:full")
    ]
    got = client.get("/api/v1/briefing")
    assert got.status_code == 200, got.text
    briefing = got.json()
    assert (briefing["trigger"], briefing["scope"], briefing["local_date"]) == (
        "scheduled",
        "full",
        "2026-01-06",
    )
    assert briefing["disclosure"] is None and briefing["demonstration"] is True
    # The schedule, at most three priorities, deadlines, commitments, conflicts and a focus.
    assert texts(briefing, "schedule") == [
        "10:00–11:00 Supervisor meeting",
        "10:30–11:30 Lab demo",
    ]
    assert texts(briefing, "priorities") == [
        "Submit the FYP proposal",
        "Read two papers",
        "Prepare for IELTS",
    ]
    deadlines = texts(briefing, "deadlines")
    assert "Print the proposal (due today)" in deadlines
    assert "Submit the FYP proposal (due 2026-01-08)" in deadlines
    assert set(texts(briefing, "commitments")) >= {
        "Awaiting Sara: Send the vendor quote",
        "Book the demo room",
        "Owner unclear: Share the revised charter",
    }
    assert texts(briefing, "conflicts") == ["Supervisor meeting (10:00) overlaps Lab demo (10:30)"]
    [focus] = briefing["focus"]
    assert focus["text"] == "Focus on Submit the FYP proposal in your free time 11:30–18:00"
    assert_cited(pipe, tenant, briefing)
    cited_events = {c["id"] for i in briefing["schedule"] for c in i["citations"]}
    assert cited_events == {str(e) for e in world["events"]}
    # Delivered through M3-13's feed: one in-app item, its ID derived from the briefing, the
    # channel and the slot; counts only, never a source's words.
    nid = notification_id_for(UUID(briefing["id"]), NotificationChannel.IN_APP, SLOT)
    assert briefing["notification_id"] == str(nid)
    feed = client.get("/api/v1/notifications").json()
    [item] = [i for i in feed["items"] if i["kind"] == "daily_briefing"]
    assert item["id"] == str(nid) and item["interrupt"] is False
    assert "Sara" not in item["body"] and "vendor" not in item["body"]
    assert owner_rows(
        pipe.db,
        "SELECT status FROM delivery_receipts WHERE notification_id = :n ORDER BY at, status",
        n=nid,
    )[0] == ("sent",)


def test_the_scheduled_briefing_is_made_once_a_day_and_on_demand_any_time(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    the_day(pipe, tenant, client, script)
    run_briefing_job(pipe, tenant, SLOT + timedelta(seconds=30))
    # The same day's run again (a redelivered or manual run): nothing new.
    from autonoetic.briefing.service import build, deliver

    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        again = build(session, user_id=tenant.user_id, now=pipe.clock.now(), trigger="scheduled")
        assert again.notification_id is not None
        deliver(session, again, SLOT, pipe.clock.now())
    counts = owner_rows(
        pipe.db,
        "SELECT (SELECT count(*) FROM daily_briefings WHERE user_id = :u),"
        " (SELECT count(*) FROM notifications WHERE user_id = :u AND kind = 'daily_briefing')",
        u=tenant.user_id,
    )
    assert counts == [(1, 1)]
    # On demand: a fresh one, shown and not put in the feed.
    pipe.clock.advance(timedelta(hours=3))
    made = client.post("/api/v1/briefing")
    assert made.status_code == 201, made.text
    assert (made.json()["trigger"], made.json()["notification_id"]) == ("on_demand", None)
    assert client.get("/api/v1/briefing").json()["id"] == made.json()["id"]
    assert owner_rows(
        pipe.db,
        "SELECT count(*) FROM notifications WHERE user_id = :u AND kind = 'daily_briefing'",
        u=tenant.user_id,
    ) == [(1,)]


def test_mode_off_makes_no_scheduled_briefing_but_on_demand_still_works(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    the_day(pipe, tenant, client, script)
    _owner(
        pipe,
        "UPDATE user_profiles SET notification_mode = 'off' WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert run_briefing_job(pipe, tenant, SLOT + timedelta(seconds=30)) == [
        ("succeeded", "skipped:mode_off")
    ]
    assert client.get("/api/v1/briefing").status_code == 404
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM notifications WHERE user_id = :u", u=tenant.user_id
    ) == [(0,)]
    assert client.post("/api/v1/briefing").status_code == 201  # the user asked


def test_without_a_calendar_the_briefing_lists_goals_only_with_a_disclosure(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    plant(pipe, tenant, script)
    confirm_all(client)
    add_goal(client, "Submit the FYP proposal", "high", "2026-01-08")
    add_task(pipe, tenant, "Print the proposal", "2026-01-06")
    _owner(pipe, "UPDATE sources SET source_type = 'upload' WHERE user_id = :u", u=tenant.user_id)
    assert run_briefing_job(pipe, tenant, SLOT + timedelta(seconds=30)) == [
        ("succeeded", "briefed:goals_only")
    ]
    briefing = client.get("/api/v1/briefing").json()
    assert briefing["scope"] == "goals_only"
    assert briefing["disclosure"].startswith("No calendar is connected")
    assert texts(briefing, "priorities") == ["Submit the FYP proposal"]
    assert all(briefing[s] == [] for s in SECTIONS if s != "priorities")
    feed = client.get("/api/v1/notifications").json()["items"]
    assert [i["body"] for i in feed if i["kind"] == "daily_briefing"] == [
        "1 priority. Goals only: no calendar is connected."
    ]


def test_the_configured_time_moves_the_briefing(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    settings = client.get("/api/v1/briefing/settings").json()
    assert (settings["local_time"], settings["enabled"]) == ("08:00", True)
    changed = client.put("/api/v1/briefing/settings", json={"local_time": "07:30"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["local_time"] == "07:30"
    assert changed.json()["next_run_at"] == "2026-01-06T02:30:00Z"  # 07:30 in Karachi
    off = client.put("/api/v1/briefing/settings", json={"enabled": False}).json()
    assert (off["enabled"], off["next_run_at"]) == (False, None)


def test_deleting_a_cited_document_deletes_the_briefing(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    the_day(pipe, tenant, client, script)
    made = client.post("/api/v1/briefing").json()
    [sara] = [i for i in made["commitments"] if i["text"].startswith("Awaiting Sara")]
    email = UUID(next(c["source_item_id"] for c in sara["citations"] if c["kind"] == "evidence"))
    request_document_deletion(pipe.db.app, pipe.ctx(tenant), email, now=pipe.clock.now())
    pipe.drain()
    report = owner_rows(
        pipe.db, "SELECT status, report FROM deletion_requests WHERE target = :t", t=str(email)
    )[0]
    assert report[0] == "completed" and report[1]["residue"]["postgres"] == 0
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        assert briefing_residue(session, email) == 0
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM daily_briefings WHERE id = :i", i=made["id"]
    ) == [(0,)]


# --- TC-4.19-02: commitment tracking ---------------------------------------------------------


def test_tc_4_19_02_a_third_partys_is_awaiting_others_and_no_reminder_for_an_unclear_owner(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script, outbound: Outbound
) -> None:
    """Sara's commitment is tracked as awaiting others without contacting anyone; the one whose
    owner is unconfirmed gets no reminder (REQ-4.19-04, -05; SAFE-06)."""
    plant(pipe, tenant, script)  # ingestion indexes into Chroma over HTTP: before arming
    confirm_all(client)
    outbound.arm()
    before = owner_rows(
        pipe.db,
        "SELECT (SELECT count(*) FROM outbox_events WHERE user_id = :u),"
        " (SELECT count(*) FROM notifications WHERE user_id = :u)",
        u=tenant.user_id,
    )
    shown = listed(client)
    sara, charter = shown["Send the vendor quote"], shown["Share the revised charter"]
    confirmed = client.post(
        f"/api/v1/commitments/{sara['id']}/confirm", json={"owner_entity_id": sara["owner"]["id"]}
    ).json()
    assert (confirmed["state"], confirmed["reminders"], confirmed["demonstration"]) == (
        "awaiting_others",
        False,
        True,
    )
    assert charter["state"] == "owner_unclear" and charter["reminders"] is False
    assert reminders(pipe, tenant) == ["Book the demo room"]  # the user's own only
    assert set(listed(client, view="awaiting_others")) == {"Send the vendor quote"}
    briefing = client.post("/api/v1/briefing").json()
    assert "Awaiting Sara: Send the vendor quote" in texts(briefing, "commitments")
    assert "Owner unclear: Share the revised charter" in texts(briefing, "commitments")
    assert outbound.attempts == []
    after = owner_rows(
        pipe.db,
        "SELECT (SELECT count(*) FROM outbox_events WHERE user_id = :u),"
        " (SELECT count(*) FROM notifications WHERE user_id = :u)",
        u=tenant.user_id,
    )
    assert after[0][1] == before[0][1]  # nobody notified, the user included
    events = owner_rows(
        pipe.db,
        "SELECT DISTINCT event_type FROM outbox_events WHERE user_id = :u AND created_at >= :t",
        u=tenant.user_id,
        t=pipe.clock.now(),
    )
    assert all(not str(e[0]).startswith(("email.", "message.")) for e in events)


def test_a_commitment_links_to_a_goal_and_a_completed_task_settles_it(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    plant(pipe, tenant, script)
    confirm_all(client)
    room = listed(client)["Book the demo room"]
    goal_id = add_goal(client, "Run the demo", "normal", None)
    task_id = add_task(pipe, tenant, "Book room 4", "2026-01-07")
    _owner(pipe, "UPDATE tasks SET goal_id = :g WHERE id = :t", g=goal_id, t=task_id)
    linked = client.put(f"/api/v1/commitments/{room['id']}/links", json={"task_id": str(task_id)})
    assert linked.status_code == 200, linked.text
    # The task rests on the goal: the goal is linked too.
    assert (linked.json()["goal_id"], linked.json()["task_id"]) == (goal_id, str(task_id))
    foreign = client.put(
        f"/api/v1/commitments/{room['id']}/links", json={"goal_id": str(UUID(int=7))}
    )
    assert foreign.status_code == 422
    # The task is completed (the sync's hook): the commitment is done, from evidence.
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        task = session.get(TaskRow, task_id)
        assert task is not None
        task.status, task.completed_at = "done", pipe.clock.now()
        after_change(session, task, TaskChange.COMPLETED, pipe.clock.now())
    done = listed(client, status="done")["Book the demo room"]
    assert (done["status"], done["status_set_by"], done["status_evidence"]) == (
        "done",
        "evidence",
        "task_completed",
    )
    assert reminders(pipe, tenant) == []
    audit = owner_rows(
        pipe.db,
        "SELECT action FROM audit_log WHERE target_id = :t ORDER BY seq",
        t=room["id"],
    )
    assert ("commitment.status_from_evidence",) in audit


def test_a_status_the_user_set_is_kept_against_later_evidence(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    plant(pipe, tenant, script)
    confirm_all(client)
    room = listed(client)["Book the demo room"]
    task_id = add_task(pipe, tenant, "Book room 4", "2026-01-07")
    client.put(f"/api/v1/commitments/{room['id']}/links", json={"task_id": str(task_id)})
    cancelled = client.patch(f"/api/v1/commitments/{room['id']}", json={"status": "cancelled"})
    assert cancelled.json()["status_evidence"] == "user_mark"
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        task = session.get(TaskRow, task_id)
        assert task is not None
        task.status, task.completed_at = "done", pipe.clock.now()
        after_change(session, task, TaskChange.COMPLETED, pipe.clock.now())
    kept = listed(client, status="all")["Book the demo room"]
    assert (kept["status"], kept["status_set_by"]) == ("cancelled", "user")


def test_a_reply_the_user_sent_settles_their_commitment_from_that_thread(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    plant(pipe, tenant, script)
    confirm_all(client)
    room = listed(client)["Book the demo room"]
    reply = upload(pipe, tenant, "Booked room 4 for Wednesday.\n", "reply.txt")
    notes = owner_rows(
        pipe.db,
        "SELECT e.source_item_id FROM evidence e JOIN commitment_evidence c"
        " ON c.evidence_id = e.id WHERE c.commitment_id = :c",
        c=room["id"],
    )[0][0]
    for item, labels, at in ((notes, ["INBOX"], 1), (reply, ["SENT"], 2)):
        _owner(
            pipe,
            "INSERT INTO gmail_messages (source_item_id, user_id, source_id, message_id, thread_id,"
            " label_ids, internal_at, updated_at, row_version)"
            " VALUES (:i, :u, :s, :m, 'thread-1', :l, :a, :a, 1)",
            i=item,
            u=tenant.user_id,
            s=tenant.source_id,
            m=f"m{at}",
            l=labels,
            a=pipe.clock.now() + timedelta(minutes=at),
        )
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        message = session.get(GmailMessage, reply)
        assert message is not None
        assert reply_sent(session, message, pipe.clock.now()) == 1
    done = listed(client, status="done")["Book the demo room"]
    assert (done["status_set_by"], done["status_evidence"]) == ("evidence", "reply_sent")


def test_delete_removes_a_commitment_from_the_list_and_the_briefing(
    pipe: Pipeline, tenant: Tenant, client: TestClient, script: Script
) -> None:
    plant(pipe, tenant, script)
    confirm_all(client)
    room = listed(client)["Book the demo room"]
    assert client.delete(f"/api/v1/commitments/{room['id']}").status_code == 204
    assert "Book the demo room" not in listed(client, status="all")
    assert client.delete(f"/api/v1/commitments/{room['id']}").status_code == 404
    briefing = client.post("/api/v1/briefing").json()
    assert all("Book the demo room" not in t for t in texts(briefing, "commitments"))
    assert reminders(pipe, tenant) == []


def test_the_migration_keeps_every_kind_and_need_type_already_allowed(pipe: Pipeline) -> None:
    """0053 extends list CHECKs that earlier migrations already rewrote as one array literal;
    every value in force before it stays allowed."""
    definitions = {
        name: definition
        for name, definition in owner_rows(
            pipe.db,
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conname IN"
            " ('notifications_kind_check', 'notifications_need_type_check',"
            " 'commitments_status_set_by_check')",
        )
    }
    for value in ("suggestion", "goal_checkin", "daily_briefing"):
        assert value in definitions["notifications_kind_check"]
    for value in ("deadline_at_risk", "commitment_due", "schedule_conflict", "identity_review"):
        assert value in definitions["notifications_need_type_check"]
    assert "daily_briefing" in definitions["notifications_need_type_check"]
    for value in ("extraction", "user", "evidence"):
        assert f"'{value}'" in definitions["commitments_status_set_by_check"]
