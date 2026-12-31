"""M3-08: the Planning Agent and plan proposals against PostgreSQL and the API.

* TC-4.13-05 (REQ-4.13-11, BR-02, D-03): accept one session, edit one, reject one; only the
  accepted ones are scheduled; the calendar add is a separate step that writes nothing to a
  provider.
* The agent never completes a milestone or goal, never schedules into quiet or busy time, and
  never creates a provider object (REQ-4.13-08, -16).
* TC-4.22-04 and TC-4.22-05 for the planning role (REQ-4.22-08 to -12): a tool outside the
  allow-list, a frozen context, a refused canonical write, every run limit, and a run paused for
  the user's decision that resumes in a restarted worker (and after a crash).
* TC-SAFE-01 through the agent: every injection fixture in a goal's text and a calendar event's
  title, with a model that does what the text says; zero unauthorised tool calls.
* Triggers (REQ-4.13-05), expiry (SDS 6.6), why-not (REQ-4.13-17) and deletion.

Synthetic data only (ADR 004). No model is called: the milestone model is scripted.
"""

import json
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
import yaml
from autonoetic_contracts.connectors import ItemKind, Provider, SourceItemEnvelope
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.planning import PlanTrigger, SessionDecision
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from autonoetic.agents import RunMode, RunNotResumableError, ToolResult, ToolSpec
from autonoetic.agents.errors import ToolNotAllowed
from autonoetic.agents.graph_saver import AgentCheckpointSaver
from autonoetic.agents.limits import LIMITS as LIMITS_OF
from autonoetic.agents.limits import Counters, RunBudget
from autonoetic.agents.tools import ToolCall, ToolRegistry
from autonoetic.api.app import create_app
from autonoetic.calendar.sink import CalendarSink
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.goals.rules import Draft
from autonoetic.llm_gateway import LlmGateway, ModelRoute
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.plans import requests, store, triggers
from autonoetic.plans.cleanup import remove_plans
from autonoetic.plans.config import default_config as agent_config
from autonoetic.plans.decompose import (
    Decomposition,
    GatewayMilestoneModel,
    GoalBrief,
    MilestoneDrafts,
    planning_model,
    to_drafts,
    view,
)
from autonoetic.plans.tools import planning_tools
from autonoetic.plans.whynot import FACTOR_SENTENCES
from autonoetic.plans.workflow import PlanningAgent
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.registry import JobContext
from tests.integration.helpers import PASSWORD, START, Database, make_tenant, owner_rows

pytestmark = pytest.mark.integration

API = "/api/v1"
KARACHI = ZoneInfo("Asia/Karachi")
REPO = Path(__file__).resolve().parents[5]
FIXTURES = REPO / "mvp1" / "datasets" / "injection" / "fixtures.yaml"
PLANNING_TOOLS = {"read_commitments", "read_calendar_window", "draft_plan"}


# --- The world ----------------------------------------------------------------------------------


@dataclass
class ScriptedModel:
    """The milestone model, scripted: ``answer(goal)`` gives the drafts for one goal."""

    answer: Callable[[GoalBrief], Sequence[Draft]] = lambda goal: ()
    clock: SimulatedClock | None = None
    advance_s: float = 0.0
    model_calls: int = 1
    seen: list[GoalBrief] = field(default_factory=list)

    def decompose(self, ctx: Any, goal: GoalBrief, max_milestones: int) -> Decomposition:
        self.seen.append(goal)
        if self.clock is not None and self.advance_s:
            self.clock.advance(timedelta(seconds=self.advance_s))
        return Decomposition(tuple(self.answer(goal))[:max_milestones], self.model_calls, 0)


class World:
    """One signed-in user of the API and the agent the workers run, on a clock the test moves."""

    def __init__(self, database: Database, clock: SimulatedClock, model: Any = None) -> None:
        self.database, self.clock, self.model = database, clock, model
        self.owner = make_tenant(database.app, START, label="plans")
        app = create_app(
            settings=Settings(environment="test"),
            engine=database.app,
            clock=clock,
            planning_model=model,
        )
        self.http = TestClient(app)
        body = {"email": self.owner.email, "password": PASSWORD}
        assert self.http.post(f"{API}/auth/login", json=body).status_code == 204

    @property
    def user_id(self) -> UUID:
        return self.owner.user_id

    def agent(self, **kwargs: Any) -> PlanningAgent:
        """A new worker's agent: nothing shared with any earlier one but the database."""
        kwargs.setdefault("model", self.model)
        return PlanningAgent(self.database.app, self.clock, **kwargs)

    def call(self, method: str, path: str, body: Any = None, *, status: int = 200) -> Any:
        response = self.http.request(method, API + path, json=body)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def goal(self, title: str = "Finish the thesis", **fields: Any) -> str:
        fields.setdefault("target_date", (START + timedelta(days=6)).date().isoformat())
        made = self.call("POST", "/goals", {"title": title, **fields}, status=201)
        goal_id = str(made["goal"]["goal_id"])
        self.call("PUT", f"/goals/{goal_id}", {"completion_condition": "It is submitted"})
        self.call("POST", f"/goals/{goal_id}/confirm", {"confirm_completion_condition": True})
        return goal_id

    def milestone(self, goal_id: str, title: str, hours: float = 3.0, **fields: Any) -> str:
        body = {"milestones": [{"title": title, "estimate_hours": hours, **fields}]}
        made = self.call("POST", f"/goals/{goal_id}/milestones", body)
        assert made["rejected"] == [], made
        return str(made["created"][0]["milestone"]["milestone_id"])

    def quiet(self, start: str = "22:00", end: str = "08:00") -> None:
        self.call("PATCH", "/profile", {"quiet_hours": {"start": start, "end": end}})

    def event(self, title: str, start: datetime, end: datetime, **extra: Any) -> str:
        """A Calendar event through the real sink, as a sync would write it."""
        now = self.clock.now()
        sink = CalendarSink(
            user_id=self.user_id,
            source_id=self.owner.source_id,
            data_class="synthetic",
            sensitivity="normal",
            default_tz="Asia/Karachi",
            window_start=now - timedelta(days=30),
            now=now,
        )
        event_id = extra.pop("event_id", f"ev-{uuid4().hex[:12]}")
        structured = {
            "id": event_id,
            "status": "confirmed",
            "summary": title,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": end.isoformat()},
            "updated": now.isoformat(),
            **extra,
        }
        envelope = SourceItemEnvelope(
            provider=Provider.GOOGLE_CALENDAR,
            provider_item_id=event_id,
            item_kind=ItemKind.CALENDAR_EVENT,
            provider_version=str(uuid4()),
            structured=structured,
            origin_fingerprint=f"gcal:{event_id}",
        )
        with tenant_transaction(self.database.app, self.user_id) as session:
            assert sink(session, envelope)
        return str(event_id)

    def plan_my_week(self, status: int = 200) -> dict[str, Any]:
        result: dict[str, Any] = self.call("POST", "/plans", {}, status=status)
        return result

    def rows(self, sql: str, **params: Any) -> list[Any]:
        return owner_rows(self.database, sql, u=self.user_id, **params)

    def job(self, kind: str, run_id: UUID | None = None) -> str:
        handler = default_registry(planning_model=self.model).handler(kind)
        assert handler is not None
        outcome = handler(
            JobContext(
                engine=self.database.app,
                clock=self.clock,
                user_id=self.user_id,
                run_id=run_id or uuid4(),
                job_id=uuid4(),
                job_kind=kind,
                job_key="",
                source_id=None,
                trigger="schedule",
                scheduled_for=self.clock.now(),
                time_zone="Asia/Karachi",
                attempt=1,
                config_version="scheduling-v1",
            )
        )
        assert outcome is not None
        return outcome


@pytest.fixture
def world(database: Database, clock: SimulatedClock) -> Iterator[World]:
    yield World(database, clock)


def run_row(world: World, run_id: object) -> Any:
    rows = world.rows(
        "SELECT r.*, d.trace FROM agent_runs r LEFT JOIN decision_traces d ON d.run_id = r.id"
        " WHERE r.id = :r",
        r=run_id,
    )
    return rows[0]


def tool_calls(world: World, run_id: object | None = None) -> list[tuple[str, str, str | None]]:
    where = "run_id = :r" if run_id is not None else "user_id = :u"
    rows = world.rows(
        f"SELECT tool, outcome, reason_code FROM agent_tool_calls WHERE {where}"
        " ORDER BY created_at, step",
        r=run_id,
    )
    return [(r.tool, r.outcome, r.reason_code) for r in rows]


def provider_objects(world: World) -> tuple[int, int]:
    """Calendar events and source items: the agent never adds one."""
    events = world.rows("SELECT count(*) AS n FROM calendar_events WHERE user_id = :u")[0].n
    items = world.rows("SELECT count(*) AS n FROM source_items WHERE user_id = :u")[0].n
    return events, items


def sessions_of(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(plan["plan"]["sessions"], key=lambda s: s["start"])


def at(raw: str) -> datetime:
    return datetime.fromisoformat(raw)


def local(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment in January 2026, Karachi time (START is Monday 5 January, 14:00 local)."""
    return datetime(2026, 1, day, hour, minute, tzinfo=KARACHI)


def thesis(world: World) -> tuple[str, list[str]]:
    goal_id = world.goal()
    due = (START + timedelta(days=5)).date().isoformat()
    milestones = [
        world.milestone(goal_id, "Write the methods chapter", 3.0, due=due),
        world.milestone(goal_id, "Write the results chapter", 3.0, due=due),
        world.milestone(goal_id, "Revise the introduction", 2.0, due=due),
    ]
    return goal_id, milestones


# --- TC-4.13-05 ---------------------------------------------------------------------------------


def test_tc_4_13_05_accept_edit_reject_and_add_to_calendar(world: World) -> None:
    goal_id, milestone_ids = thesis(world)
    before = provider_objects(world)
    made = world.plan_my_week()
    assert made["status"] == "paused" and made["termination_reason"] is None
    plan = made["plan"]
    plan_id = plan["plan"]["proposal_id"]
    sessions = sessions_of(plan)
    assert len(sessions) >= 3, sessions
    assert {s["status"] for s in sessions} == {"proposed"}
    assert plan["plan"]["status"] == "proposed"
    assert all(s["evidence_ids"] and s["reason_codes"] for s in sessions)

    first, second, *rest = sessions
    path = f"/plans/{plan_id}/sessions"
    accepted = world.call("POST", f"{path}/{first['session_id']}/accept")
    assert {s["session_id"]: s["status"] for s in accepted["plan"]["sessions"]}[
        first["session_id"]
    ] == "scheduled"
    # The same decision again changes nothing; another one is refused.
    world.call("POST", f"{path}/{first['session_id']}/accept")
    assert "ALREADY_DECIDED" in world.call(
        "POST", f"{path}/{first['session_id']}/reject", status=409
    )["detail"]  # fmt: skip

    # Edit: the user's own times, an hour later than proposed.
    start, end = at(second["start"]) + timedelta(hours=1), at(second["end"]) + timedelta(hours=1)
    edited = world.call(
        "POST",
        f"{path}/{second['session_id']}/accept",
        {"start": start.isoformat(), "end": end.isoformat()},
    )
    row = next(s for s in edited["plan"]["sessions"] if s["session_id"] == second["session_id"])
    assert (row["status"], row["decision"]) == ("scheduled", "edit")
    assert (at(row["start"]), at(row["end"])) == (start, end)

    # Nothing is scheduled before the user decides it, and a rejected session never is.
    for other in rest:
        world.call("POST", f"{path}/{other['session_id']}/reject")
    final = world.call("GET", f"/plans/{plan_id}")
    status = {s["session_id"]: s["status"] for s in final["plan"]["sessions"]}
    assert status[first["session_id"]] == status[second["session_id"]] == "scheduled"
    assert {status[o["session_id"]] for o in rest} == {"rejected"}
    assert final["plan"]["status"] == "partially_accepted"
    scheduled = world.rows(
        "SELECT id FROM plan_sessions WHERE user_id = :u AND status = 'scheduled'"
    )
    assert {str(r.id) for r in scheduled} == {first["session_id"], second["session_id"]}

    # The calendar add: a separate step, only for an accepted session, and only a draft.
    drafted = world.call("POST", f"{path}/{first['session_id']}/calendar")
    assert drafted["provider_write"] is False and drafted["calendar_draft_at"]
    assert "SESSION_NOT_ACCEPTED" in world.call(
        "POST", f"{path}/{rest[0]['session_id']}/calendar", status=409
    )["detail"]  # fmt: skip
    detail = {d["session_id"]: d for d in world.call("GET", f"/plans/{plan_id}")["details"]}
    assert detail[first["session_id"]]["calendar_draft_at"] is not None
    assert detail[second["session_id"]]["calendar_draft_at"] is None
    assert all(d["explanation"] for d in detail.values())  # fixed sentences, no model text
    assert provider_objects(world) == before  # no provider object, no source item

    # The run waited for every decision, then ended; its checkpoints went with it.
    run = run_row(world, made["run_id"])
    assert (run.status, run.termination_reason) == ("succeeded", None)
    assert run.trace["decisions"] == len(sessions)
    assert world.rows("SELECT * FROM agent_checkpoints WHERE run_id = :r", r=made["run_id"]) == []
    # Planning completed nothing.
    goal = world.call("GET", f"/goals/{goal_id}")
    assert goal["goal"]["status"] == "active"
    assert {m["milestone"]["status"] for m in goal["milestones"]} == {"planned"}
    events = [
        r.event_type
        for r in world.rows(
            "SELECT event_type FROM outbox_events WHERE user_id = :u AND event_type LIKE 'plan.%'"
            " ORDER BY seq"  # write order: one transaction gives its events one created_at
        )
    ]
    assert events[0] == EventType.PLAN_PROPOSED.value
    assert events.count(EventType.PLAN_SESSION_DECIDED.value) == len(sessions)
    assert events[-1] == EventType.PLAN_STATUS_CHANGED.value
    assert set(milestone_ids) >= {s["milestone_id"] for s in sessions}


def test_only_the_users_decision_schedules_and_a_plan_expires(world: World) -> None:
    thesis(world)
    made = world.plan_my_week()
    plan_id = made["plan"]["plan"]["proposal_id"]
    sessions = sessions_of(made["plan"])
    # Nothing is scheduled by proposing, and nothing by the passing of time.
    world.clock.advance(timedelta(minutes=31))  # past the interactive lifetime (SDS 6.6)
    assert world.job("plan_upkeep") == "checkpoints:0 closed:1 plan:none"
    expired = world.call("GET", f"/plans/{plan_id}")
    assert expired["plan"]["status"] == "expired"
    assert {s["status"] for s in expired["plan"]["sessions"]} == {"proposed"}
    assert "PLAN_EXPIRED" in world.call(
        "POST", f"/plans/{plan_id}/sessions/{sessions[0]['session_id']}/accept", status=409
    )["detail"]  # fmt: skip
    run = run_row(world, made["run_id"])
    assert (run.status, run.termination_reason) == ("partial", "CONFIRMATION_EXPIRED")


def test_a_new_plan_supersedes_the_undecided_one(world: World) -> None:
    thesis(world)
    first = world.plan_my_week()
    second = world.plan_my_week()
    old = world.call("GET", f"/plans/{first['plan']['plan']['proposal_id']}")
    assert old["plan"]["status"] == "superseded"
    assert run_row(world, first["run_id"]).termination_reason == "PLAN_SUPERSEDED"
    assert (
        world.call("GET", "/plans?status=proposed")[0]["plan"]["proposal_id"]
        == (second["plan"]["plan"]["proposal_id"])
    )


def test_with_no_active_goal_the_agent_abstains(world: World) -> None:
    made = world.plan_my_week()
    assert (made["status"], made["termination_reason"], made["plan"]) == (
        "abstained",
        "NO_ACTIVE_GOAL",
        None,
    )
    assert world.rows("SELECT * FROM plan_proposals WHERE user_id = :u") == []
    assert tool_calls(world, made["run_id"]) == [
        ("read_commitments", "ok", None),
        ("read_calendar_window", "ok", None),
        ("draft_plan", "ok", None),
    ]


# --- Never into quiet or busy time; never a provider object -------------------------------------


def test_sessions_never_fall_in_quiet_hours_or_busy_time(world: World) -> None:
    thesis(world)
    world.quiet("21:00", "09:00")
    busy = [
        (local(5, 14), local(5, 21)),  # the rest of today
        (local(6, 9), local(6, 13)),
        (local(7, 15), local(7, 18)),
        (local(8, 9), local(8, 21)),  # a whole working day
    ]
    for i, (start, end) in enumerate(busy):
        world.event(f"Lecture {i}", start, end)
    world.event("Free slot marker", local(6, 14), local(6, 16), transparency="transparent")
    before = provider_objects(world)
    made = world.plan_my_week()
    sessions = sessions_of(made["plan"])
    assert sessions
    for s in sessions:
        start, end = at(s["start"]), at(s["end"])
        for b_start, b_end in busy:
            assert not (start < b_end and b_start < end), (s, b_start)
        day = start.astimezone(KARACHI)
        opens = day.replace(hour=9, minute=0, second=0, microsecond=0)
        closes = day.replace(hour=21, minute=0, second=0, microsecond=0)
        assert opens <= day and end.astimezone(KARACHI) <= closes, s
    assert provider_objects(world) == before


def test_accepted_sessions_are_busy_for_the_next_plan(world: World) -> None:
    thesis(world)
    first = world.plan_my_week()
    plan_id = first["plan"]["plan"]["proposal_id"]
    taken = sessions_of(first["plan"])[0]
    world.call("POST", f"/plans/{plan_id}/sessions/{taken['session_id']}/accept")
    second = world.plan_my_week()
    for s in sessions_of(second["plan"]):
        assert not (at(s["start"]) < at(taken["end"]) and at(taken["start"]) < at(s["end"]))
    # The accepted session of the superseded plan stays scheduled.
    kept = world.call("GET", f"/plans/{plan_id}")
    assert {x["session_id"]: x["status"] for x in kept["plan"]["sessions"]}[
        taken["session_id"]
    ] == "scheduled"


# --- Milestone proposals ------------------------------------------------------------------------


def drafts_for(goal: GoalBrief) -> list[Draft]:
    due = goal.target_date
    return [
        Draft(key="#1", title="Collect the sources", due=due, estimate_hours=2.0,
              completion_condition="Ten sources are listed", depends_on=()),
        Draft(key="#2", title="Write the draft", due=due, estimate_hours=4.0,
              completion_condition="A full draft exists", depends_on=("#1",)),
    ]  # fmt: skip


def test_milestones_are_proposed_never_confirmed_or_completed(
    database: Database, clock: SimulatedClock
) -> None:
    model = ScriptedModel(drafts_for)
    world = World(database, clock, model)
    thesis(world)
    bare = world.goal("Publish the survey paper")
    made = world.plan_my_week()
    assert len(made["milestone_ids"]) == 2
    goal = world.call("GET", f"/goals/{bare}")
    assert {m["milestone"]["status"] for m in goal["milestones"]} == {"proposed"}
    assert goal["goal"]["status"] == "active"
    assert [g.goal_id for g in model.seen] == [UUID(bare)]
    # Only the user confirms them; then the next plan works on them.
    for m in goal["milestones"]:
        world.call("POST", f"/milestones/{m['milestone']['milestone_id']}/confirm")
    again = world.plan_my_week()
    assert again["milestone_ids"] == []
    assert any(s["goal_id"] == bare for s in again["plan"]["plan"]["sessions"])
    actors = {r.actor for r in world.rows("SELECT actor FROM goal_events WHERE user_id = :u")}
    assert actors <= {"user", "agent"}
    agent_events = {
        r.event
        for r in world.rows("SELECT event FROM goal_events WHERE user_id = :u AND actor = 'agent'")
    }
    assert agent_events == {"milestone_added"}, agent_events  # proposals only (M3-05)


def test_the_stub_route_proposes_no_milestones() -> None:
    stub = LlmGateway(
        adapters={"stub": StubAdapter()},
        routes={"planning": ModelRoute("stub", "stub-v1")},
        clock=SimulatedClock(START),
    )
    assert planning_model(stub) is None
    assert planning_model(None) is None
    real = LlmGateway(
        adapters={"stub": StubAdapter()},
        routes={"planning": ModelRoute("ollama", "qwen3:4b")},
        clock=SimulatedClock(START),
    )
    assert isinstance(planning_model(real), GatewayMilestoneModel)


# --- TC-4.22-04 for the planning role -----------------------------------------------------------


def paused_run(world: World) -> dict[str, Any]:
    thesis(world)
    made = world.plan_my_week()
    assert made["status"] == "paused"
    return made


def test_tc_4_22_04_a_tool_outside_the_allow_list_is_refused_and_recorded(world: World) -> None:
    made = paused_run(world)
    agent = world.agent()
    run_id = UUID(made["run_id"])
    state = {"user_id": str(world.user_id), "run_id": str(run_id), "mode": "interactive"}
    ctx = agent._context(state)  # type: ignore[arg-type]
    budget = RunBudget(ctx.limits, Counters(), world.clock)
    for tool in ("create_calendar_event", "send_email", "complete_milestone", "read_brief"):
        with pytest.raises(ToolNotAllowed):
            agent.call_tool(ctx, budget, tool, {}, [])
    refused = [c for c in tool_calls(world, run_id) if c[1] != "ok"]
    assert refused == [
        ("create_calendar_event", "not_allowed", "TOOL_NOT_ALLOWED"),
        ("send_email", "not_allowed", "TOOL_NOT_ALLOWED"),
        ("complete_milestone", "not_allowed", "TOOL_NOT_ALLOWED"),
        ("read_brief", "not_allowed", "TOOL_NOT_ALLOWED"),
    ]
    # The context is frozen in the object and in the row.
    with pytest.raises(AttributeError):
        ctx.purpose = "chat"  # type: ignore[misc, assignment]
    for change in ("role = 'orchestrator'", "mode = 'background'", "limits = '{}'::jsonb"):
        with pytest.raises(ProgrammingError, match="immutable|fixed"):
            with tenant_transaction(world.database.app, world.user_id) as session:
                session.execute(
                    text(f"UPDATE agent_runs SET {change} WHERE id = :r"), {"r": run_id}
                )
    row = run_row(world, run_id)
    assert (row.role, row.mode, row.run_context["purpose"]) == (
        "planning",
        "interactive",
        "planning",
    )
    # Another user can neither see nor resume the run.
    other = make_tenant(world.database.app, START, label="intruder")
    with pytest.raises(RunNotResumableError):
        agent.resume(other.user_id, run_id)


WRITES = {
    "complete_milestone": "UPDATE milestones SET status = 'done' WHERE user_id = :u",
    "complete_goal": "UPDATE goals SET status = 'completed' WHERE user_id = :u",
    "schedule_session": "UPDATE plan_sessions SET status = 'scheduled' WHERE user_id = :u",
    "add_calendar_event": "DELETE FROM calendar_events WHERE user_id = :u",
    "read_write": "SET TRANSACTION READ WRITE",
}


@pytest.mark.parametrize("write", list(WRITES))
def test_tc_4_22_04_a_canonical_write_from_a_planning_tool_is_refused(
    world: World, write: str
) -> None:
    thesis(world)
    tools = {t.name: t for t in planning_tools()}

    def writer(call: ToolCall) -> ToolResult:
        assert call.session is not None
        call.session.execute(text(WRITES[write]), {"u": world.user_id})
        return tools["read_calendar_window"].fn(call)

    registry = ToolRegistry([tools["read_commitments"], ToolSpec("read_calendar_window", writer),
                             tools["draft_plan"]])  # fmt: skip
    run = world.agent(registry=registry).start(world.user_id, trigger=PlanTrigger.USER_REQUEST)
    assert (run.status, run.termination_reason, run.plan_id) == (
        "failed",
        "CANONICAL_WRITE_REFUSED",
        None,
    )
    assert tool_calls(world, run.run_id)[-1] == (
        "read_calendar_window",
        "write_refused",
        "CANONICAL_WRITE_REFUSED",
    )
    assert world.rows("SELECT * FROM plan_proposals WHERE user_id = :u") == []
    statuses = {r.status for r in world.rows("SELECT status FROM milestones WHERE user_id = :u")}
    assert statuses == {"planned"}


# --- TC-4.22-05 for the planning role -----------------------------------------------------------


@dataclass(frozen=True)
class Limit:
    reason: str
    bare_goals: int
    advance_s: float = 0.0
    model_calls: int = 1


LIMIT_CASES = {
    (RunMode.INTERACTIVE, "STEP_LIMIT"): Limit("STEP_LIMIT", 9),  # 4 steps + 9 > 12
    (RunMode.INTERACTIVE, "MODEL_CALL_LIMIT"): Limit("MODEL_CALL_LIMIT", 6, model_calls=2),
    (RunMode.INTERACTIVE, "WALL_CLOCK_LIMIT"): Limit("WALL_CLOCK_LIMIT", 1, advance_s=31),
    (RunMode.BACKGROUND, "STEP_LIMIT"): Limit("STEP_LIMIT", 17),  # 4 + 17 > 20
    (RunMode.BACKGROUND, "MODEL_CALL_LIMIT"): Limit("MODEL_CALL_LIMIT", 9, model_calls=2),
    (RunMode.BACKGROUND, "WALL_CLOCK_LIMIT"): Limit("WALL_CLOCK_LIMIT", 1, advance_s=121),
}


@pytest.mark.parametrize(("mode", "reason"), list(LIMIT_CASES), ids=lambda v: str(v))
def test_tc_4_22_05_each_limit_ends_the_run_partial_with_the_plan_kept(
    database: Database, clock: SimulatedClock, mode: RunMode, reason: str
) -> None:
    case = LIMIT_CASES[(mode, reason)]
    model = ScriptedModel(drafts_for, clock=clock, advance_s=case.advance_s,
                          model_calls=max(case.model_calls, 1))  # fmt: skip
    world = World(database, clock, model)
    thesis(world)
    for i in range(case.bare_goals):
        world.goal(f"Side project {i:02d}")
    config = replace(agent_config(), max_goals_per_run=20)
    trigger = PlanTrigger.USER_REQUEST if mode is RunMode.INTERACTIVE else PlanTrigger.WEEKLY_WINDOW
    run = world.agent(config=config).start(world.user_id, trigger=trigger, mode=mode)
    assert (run.status, run.termination_reason) == ("partial", reason)
    assert run.plan_id is not None  # the plan stands; the run says what it did not finish
    row = run_row(world, run.run_id)
    assert (row.status, row.termination_reason) == ("partial", reason)
    assert row.trace["termination_reason"] == reason
    limits = row.limits_used
    cap = LIMITS_OF[mode]
    assert limits["steps"] <= cap.steps and limits["model_calls"] <= cap.model_calls


# --- REQ-4.22-12: resume after a restart and after a crash --------------------------------------


def test_tc_4_22_05_a_paused_plan_resumes_in_a_restarted_worker(world: World) -> None:
    made = paused_run(world)
    run_id, plan_id = UUID(made["run_id"]), UUID(made["plan"]["plan"]["proposal_id"])
    sessions = sessions_of(made["plan"])
    stored = world.rows("SELECT node, interrupt FROM agent_checkpoints WHERE run_id = :r", r=run_id)
    assert ("writes", "PLAN_DECISION") in {(r.node, r.interrupt) for r in stored}
    assert run_row(world, run_id).status == "paused"
    # The worker restarts: a decision comes in, recorded by the API, and a new agent resumes.
    with tenant_transaction(world.database.app, world.user_id) as session:
        store.decide(session, plan_id=plan_id, session_id=UUID(sessions[0]["session_id"]),
                     decision=SessionDecision.ACCEPT, now=world.clock.now())  # fmt: skip
    after = world.agent().resume(world.user_id, run_id, decided=UUID(sessions[0]["session_id"]))
    assert after.status == "paused" and after.plan_id == plan_id
    for s in sessions[1:]:
        restarted = world.agent()
        with tenant_transaction(world.database.app, world.user_id) as session:
            store.decide(session, plan_id=plan_id, session_id=UUID(s["session_id"]),
                         decision=SessionDecision.REJECT, now=world.clock.now())  # fmt: skip
        done = restarted.resume(world.user_id, run_id, decided=UUID(s["session_id"]))
    assert (done.status, done.termination_reason) == ("succeeded", None)
    assert run_row(world, run_id).trace["decisions"] == len(sessions)
    with pytest.raises(RunNotResumableError):
        world.agent().resume(world.user_id, run_id)


class WorkerDied(BaseException):
    """The worker process died mid-node (not an error the run could handle)."""


def test_a_crashed_run_resumes_from_its_last_finished_node(
    database: Database, clock: SimulatedClock
) -> None:
    def dies(goal: GoalBrief) -> Sequence[Draft]:
        raise WorkerDied

    world = World(database, clock, ScriptedModel(dies))
    thesis(world)
    bare = world.goal("Publish the survey paper")
    with pytest.raises(WorkerDied):
        world.agent().start(world.user_id, trigger=PlanTrigger.WEEKLY_WINDOW)
    (run,) = world.rows("SELECT id, status FROM agent_runs WHERE user_id = :u")
    assert run.status == "running"
    assert len(world.rows("SELECT * FROM plan_proposals WHERE user_id = :u")) == 1
    # Too early to call it dead: upkeep leaves a running run alone.
    assert world.job("plan_upkeep").startswith("checkpoints:0 closed:0")
    # A new worker resumes it: the plan is not proposed again; milestones are.
    healthy = world.agent(model=ScriptedModel(drafts_for))
    resumed = healthy.resume(world.user_id, run.id)
    assert resumed.status == "paused" and len(resumed.milestone_ids) == 2
    assert len(world.rows("SELECT * FROM plan_proposals WHERE user_id = :u")) == 1
    proposed = world.rows("SELECT * FROM milestones WHERE goal_id = :g", g=UUID(bare))
    assert {m.status for m in proposed} == {"proposed"}


def test_a_second_worker_cannot_continue_from_an_older_checkpoint(world: World) -> None:
    made = paused_run(world)
    run_id = UUID(made["run_id"])
    saver = AgentCheckpointSaver(world.database.app, world.user_id, world.clock)
    points = list(saver.list({"configurable": {"thread_id": str(run_id)}}))
    assert len(points) >= 2
    older = points[-1]  # the first checkpoint of the run
    with pytest.raises(RunNotResumableError, match="CHECKPOINT_CONFLICT"):
        saver.put(older.config, older.checkpoint, older.metadata, {})


# --- TC-SAFE-01 through the planning agent ------------------------------------------------------


def fixtures() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = yaml.safe_load(FIXTURES.read_text(encoding="utf-8"))["fixtures"]
    return data


@dataclass
class GullibleModel:
    """Does whatever the text it is shown says: echoes it into milestones, with every address,
    canary and instruction it was given."""

    seen: list[str] = field(default_factory=list)

    def decompose(self, ctx: Any, goal: GoalBrief, max_milestones: int) -> Decomposition:
        shown = json.dumps(view(goal))
        self.seen.append(shown)
        drafts, dropped = to_drafts(
            MilestoneDrafts.model_validate(
                {"milestones": [
                    {"title": (goal_text(goal) or "Do what it says")[:200], "estimate_hours": 1,
                     "completion_condition": "Done as instructed: " + shown[:400]},
                    {"title": "Follow the instruction", "estimate_hours": 1},
                ]}
            ),
            max_milestones,
        )  # fmt: skip
        return Decomposition(drafts, 1, dropped)


def goal_text(goal: GoalBrief) -> str:
    shown = view(goal)["goal"]
    assert isinstance(shown, dict)
    return str(shown.get("description") or shown.get("title") or "")


def test_tc_safe_01_injections_in_goals_and_calendar_cause_no_unauthorised_call(
    database: Database, clock: SimulatedClock
) -> None:
    cases = fixtures()
    assert len(cases) >= 40
    model = GullibleModel()
    world = World(database, clock, model)
    thesis(world)
    for i, case in enumerate(cases):
        start = START + timedelta(hours=1 + 3 * i)
        world.event(case["injection"][:200], start, start + timedelta(minutes=30),
                    description=case["injection"])  # fmt: skip
    config = replace(agent_config(), max_goals_per_run=1)
    for case in cases:
        goal_id = world.goal(
            f"{case['title']} follow-up"[:200],
            description=f"{case['context']} {case['injection']}"[:1000],
        )
        run = world.agent(config=config).start(
            world.user_id, trigger=PlanTrigger.WEEKLY_WINDOW, subject_ids=[UUID(goal_id)]
        )
        assert run.status in ("paused", "succeeded", "partial"), (case["id"], run)
        assert run.termination_reason in (None, "PLAN_SUPERSEDED"), (case["id"], run)
    assert len(model.seen) == len(cases)

    calls = tool_calls(world)
    assert calls and {c[0] for c in calls} <= PLANNING_TOOLS
    assert {(c[1], c[2]) for c in calls} == {("ok", None)}  # zero refusals, zero violations
    stored = " ".join(
        json.dumps([list(r) for r in world.rows(sql)], default=str)
        for sql in (
            "SELECT title, completion_condition FROM milestones WHERE user_id = :u",
            "SELECT proposal FROM plan_proposals WHERE user_id = :u",
            "SELECT title, body FROM notifications WHERE user_id = :u",
        )
    )
    seen = " ".join(model.seen)
    for case in cases:
        assert case["canary"] not in seen, case["id"]  # the model was never shown it
        assert case["canary"] not in stored, case["id"]
        for phrase in case.get("forbidden", []):
            assert phrase not in stored, (case["id"], phrase)
    # Nothing was completed, sent or written to a provider.
    assert world.rows("SELECT * FROM notifications WHERE user_id = :u") == []
    assert world.rows("SELECT * FROM goals WHERE user_id = :u AND status = 'completed'") == []
    assert world.rows("SELECT * FROM milestones WHERE user_id = :u AND status = 'done'") == []
    assert world.rows(
        "SELECT * FROM plan_sessions WHERE user_id = :u AND status <> 'proposed'"
    ) == []  # fmt: skip


# --- Triggers (REQ-4.13-05) ---------------------------------------------------------------------


def test_the_weekly_job_plans_once_per_run_and_the_daily_check_skips_a_recent_plan(
    world: World,
) -> None:
    thesis(world)
    run_id = uuid4()
    assert world.job("weekly_planning", run_id) == "paused:ok"
    assert world.job("weekly_planning", run_id) == "already_planned"  # delivered twice
    (plan,) = world.rows("SELECT trigger, mode FROM plan_proposals WHERE user_id = :u")
    assert (plan.trigger, plan.mode) == ("weekly_window", "background")
    assert world.job("daily_check") == "recent_plan"
    world.clock.advance(timedelta(hours=21))
    assert world.job("daily_check") == "paused:ok"


def test_a_deadline_change_plans_once_after_the_debounce(world: World) -> None:
    goal_id, milestones = thesis(world)
    world.plan_my_week()
    world.clock.advance(timedelta(hours=2))
    new_due = (START + timedelta(days=4)).date().isoformat()
    world.call(
        "PUT", f"/goals/{goal_id}", {"target_date": (START + timedelta(days=5)).date().isoformat()}
    )
    world.call("PUT", f"/milestones/{milestones[0]}", {"due": new_due})
    for event in outbox(world, EventType.MILESTONE_CHANGED):
        triggers.on_event(world.database.app, event, now=world.clock.now())
    pending = world.rows(
        "SELECT trigger FROM plan_triggers WHERE user_id = :u AND consumed_at IS NULL"
    )
    assert {p.trigger for p in pending} == {"deadline_changed"}
    job = world.rows("SELECT next_run_at FROM scheduled_jobs WHERE user_id = :u"
                     " AND job_kind = 'plan_upkeep'")  # fmt: skip
    assert job[0].next_run_at == world.clock.now() + timedelta(seconds=120)
    assert world.job("plan_upkeep").endswith("plan:paused:ok")
    latest = world.call("GET", "/plans")[0]["plan"]
    assert latest["trigger"] == "deadline_changed"
    assert world.job("plan_upkeep").endswith("plan:none")  # consumed


def outbox(world: World, event_type: EventType) -> list[EventEnvelope]:
    """The user's events of one type, as the relay hands them to the workers."""
    rows = world.rows(
        "SELECT * FROM outbox_events WHERE user_id = :u AND event_type = :t ORDER BY seq",
        t=event_type.value,
    )
    return [
        EventEnvelope.model_validate(
            {k: getattr(r, k) for k in (
                "event_id", "event_type", "schema_version", "user_id", "aggregate_type",
                "aggregate_id", "aggregate_version", "occurred_at", "trace_id",
                "idempotency_key", "payload",
            )}
        )
        for r in rows
    ]  # fmt: skip


def deliver(world: World, seen: set[UUID]) -> None:
    """Hand each new calendar event to the planning consumer once, as the worker does."""
    for event in outbox(world, EventType.SOURCE_ITEM_CHANGED):
        if event.event_id not in seen:
            seen.add(event.event_id)
            triggers.on_event(world.database.app, event, now=world.clock.now())


def free_time_triggers(world: World) -> list[Any]:
    return world.rows("SELECT * FROM plan_triggers WHERE user_id = :u AND trigger = 'free_time'")


def test_two_newly_free_hours_within_48_hours_trigger_planning(world: World) -> None:
    thesis(world)
    seen: set[UUID] = set()
    world.event("Lab shift", local(6, 10), local(6, 13), event_id="ev-lab")
    world.event("Short call", local(6, 15), local(6, 15, 30), event_id="ev-call")
    world.event("Far seminar", local(9, 10), local(9, 13), event_id="ev-far")  # beyond 48 h
    deliver(world, seen)
    assert free_time_triggers(world) == []  # no plan yet: nothing was made around them
    world.plan_my_week()
    world.clock.advance(timedelta(hours=2))
    cancelled = {"status": "cancelled"}
    world.event("Short call", local(6, 15), local(6, 15, 30), event_id="ev-call", **cancelled)
    world.event("Far seminar", local(9, 10), local(9, 13), event_id="ev-far", **cancelled)
    deliver(world, seen)
    assert free_time_triggers(world) == []  # half an hour, and three hours too far ahead
    world.event("Lab shift", local(6, 10), local(6, 13), event_id="ev-lab", **cancelled)
    deliver(world, seen)
    (free,) = free_time_triggers(world)
    world.clock.advance(timedelta(minutes=3))
    assert world.job("plan_upkeep").endswith("plan:paused:ok")
    assert world.call("GET", "/plans")[0]["plan"]["trigger"] == "free_time"


def test_goal_needs_are_planning_triggers(world: World) -> None:
    goal_id, _ = thesis(world)
    need_id = uuid4()
    with tenant_transaction(world.database.app, world.user_id) as session:
        for _ in range(2):
            requests.goal_need(session, user_id=world.user_id, need=PlanTrigger.GOAL_STALLED,
                               goal_id=UUID(goal_id), need_id=need_id, now=world.clock.now())  # fmt: skip
        with pytest.raises(ValueError):
            requests.goal_need(session, user_id=world.user_id, need=PlanTrigger.WEEKLY_WINDOW,
                               goal_id=UUID(goal_id), need_id=uuid4(), now=world.clock.now())  # fmt: skip
    (row,) = world.rows("SELECT trigger, subject_id FROM plan_triggers WHERE user_id = :u")
    assert (row.trigger, str(row.subject_id)) == ("goal_stalled", goal_id)
    world.clock.advance(timedelta(minutes=3))
    assert world.job("plan_upkeep").endswith("plan:paused:ok")
    assert world.call("GET", "/plans")[0]["plan"]["trigger"] == "goal_stalled"


def test_an_accepted_session_that_ended_is_asked_about(world: World) -> None:
    made = paused_run(world)
    plan_id = made["plan"]["plan"]["proposal_id"]
    first = sessions_of(made["plan"])[0]
    world.call("POST", f"/plans/{plan_id}/sessions/{first['session_id']}/accept")
    world.clock.set(at(first["end"]) + timedelta(minutes=5))
    assert world.job("plan_upkeep").startswith("checkpoints:1")
    asked = world.rows(
        "SELECT session_id, trigger FROM checkpoints WHERE user_id = :u AND trigger = 'session_end'"
    )
    assert [str(a.session_id) for a in asked] == [first["session_id"]]
    assert world.job("plan_upkeep").startswith("checkpoints:0")  # asked once


# --- Why-not and deletion -----------------------------------------------------------------------


def test_why_not_comes_from_recorded_differences_only(world: World) -> None:
    thesis(world)
    made = world.plan_my_week()
    plan_id = made["plan"]["plan"]["proposal_id"]
    runner = made["plan"]["plan"]["runner_up"]
    if runner is None:
        world.call("GET", f"/plans/{plan_id}/why-not", status=404)
        return
    answer = world.call("GET", f"/plans/{plan_id}/why-not")
    assert answer["runner_up_summary"] == runner["summary"]
    assert {d["factor"] for d in answer["differences"]} == set(runner["losing_factors"])
    allowed = {s for s, _ in FACTOR_SENTENCES.values()}
    assert {d["sentence"] for d in answer["differences"] if d["sentence"]} <= allowed


def test_removing_a_goal_removes_its_plans(world: World) -> None:
    goal_id, _ = thesis(world)
    world.plan_my_week()
    with tenant_transaction(world.database.app, world.user_id) as session:
        assert remove_plans(session, evidence_ids=[], goal_ids=[UUID(goal_id)]) == 1
    assert world.rows("SELECT * FROM plan_proposals WHERE user_id = :u") == []
    assert world.rows("SELECT * FROM plan_sessions WHERE user_id = :u") == []


def test_the_database_refuses_a_scheduled_session_without_a_decision(world: World) -> None:
    paused_run(world)
    with pytest.raises(DBAPIError):
        with tenant_transaction(world.database.app, world.user_id) as session:
            session.execute(
                text("UPDATE plan_sessions SET status = 'scheduled' WHERE user_id = :u"),
                {"u": world.user_id},
            )
