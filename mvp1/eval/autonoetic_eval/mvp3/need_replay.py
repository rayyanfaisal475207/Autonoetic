"""The need and behaviour stages on a database replay of an MVP 3 world (E17, E14).

Need Detector v1 (``autonoetic.suggestions.needs``) and the behaviour observation service
(``autonoetic.behaviour``) read the user's tables, so the model-free run can't score them. This
replay puts one world into a fresh database as one synthetic user, in time order, through the
product's own write paths, then at every proactive case's ``at`` runs the detector the way the
scheduler's tick does (``triggers.run_pass``) and reads back what it stored (``need_predictions``):

* **sources, facts and commitments**: the MVP 2 world-model replay
  (:class:`autonoetic_eval.mvp2.world_model.WorldModelReplay`): every document version, Gmail
  message, Drive version and calendar description as a source item with a chunk, and every
  ledger statement as a claim (oracle extraction, no model) through ``world_state``; every
  ledger commitment through ``upsert_commitment``;
* **the calendar**: at the world's ``connect_calendar`` step each selected calendar is a source
  and every event is stored by the product's ``CalendarSink`` (events, attendees as identity
  observations, descriptions); each ``calendar_change`` is applied to the mock provider's state
  (which merges it as Google would) and the changed event is stored again. The events are the
  ones the connector would list (``GoogleCalendarConnector.normalize``), without HTTP;
* **Google Tasks**: at the lists' connection each selected list is a source and every task is
  stored by the product's ``TasksSink`` (``GoogleTasksConnector.normalize``), then each later
  change in ``tasks/changes.jsonl``: a completion settles the commitments linked to the task
  and finishes a linked milestone, as a sync would. A task the world's statements say tracks a
  commitment (``tracks.commitment``) is linked to it as the user would
  (``commitments.evidence.link``) once both are stored;
* **goals and milestones**: each version in ``mvp3/goals.jsonl`` at its moment, as the user's
  own edits (``goals.store`` and ``goals.milestones``): created, confirmed, status changes,
  target and due dates. The product has no "remaining hours" field: a milestone's
  ``remaining_hours`` is its estimate (the user re-estimates what is left), and session
  reports are not replayed as checkpoints, so no work is counted twice;
* **planned sessions** (``app_records``): a one-session plan proposal stored and accepted
  (``plans.store``), as the Planning Agent and the user would leave it;
* **commitments the user confirms or completes**: the world records no confirmation, and the
  product reminds only about confirmed commitments (REQ-4.19-05), so the replay acts as the
  user: a commitment the ledger gives to the user, owner certain, is confirmed when it arrives
  (``commitments.actions.confirm``); ``commitment_done`` marks it done;
* **briefs the user opened** (``brief_viewed``): a brief prepared for the event with the
  scripted brief model (``briefs.pipeline.prepare_brief``) and marked viewed. An occurrence of
  a recurring event has no row of its own (the product keeps masters and exceptions), so it
  can't be briefed: counted as skipped;
* **activity** (``mvp3/activity.jsonl``): each ``ActivityEvent`` through
  ``behaviour.ingest.store``, its goal and project mapped to the replay's; an ``app.session``
  is also a sign-in session (``auth.service.open_session``), last seen at its end: what
  ``catchup_due`` measures gaps on.

Not replayed: suggestion outcomes (their counts feed only the drift deferral signal and
dismissed-topic blocks), Contacts and GitHub (no need rule reads them directly; their activity
is in the activity file), and links from tasks to goals or milestones (the world records none
outside its spec; milestone states come from ``goals.jsonl``).

A **counterfactual** case (``counterfactual_of``) is its base case with one change at the
trigger: the change is applied, the pass runs (``triggers.detect``) and both are rolled back in
a savepoint, so the main timeline never sees it.

The **behaviour** stage: at each case, before the pass, the observation service recomputes
(``behaviour.service.recompute``, the hourly refresh), and what scheduling may use at that
moment (``scheduling_observations``, which the planning request behind the goal rules reads)
is recorded as the observations the system used, with their status (E14's ``observations``).
"""

import copy
import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid5

from autonoetic.auth.service import open_session
from autonoetic.behaviour import service as behaviour
from autonoetic.behaviour.config import default_config as behaviour_config
from autonoetic.behaviour.ingest import store as store_activity
from autonoetic.briefs.pipeline import prepare_brief
from autonoetic.briefs.scripted import ScriptedBriefModel
from autonoetic.briefs.store import mark_viewed
from autonoetic.calendar.sink import CalendarSink
from autonoetic.clock import SimulatedClock
from autonoetic.commitments import actions as commitment_actions
from autonoetic.commitments import evidence as commitment_evidence
from autonoetic.connectors.google_calendar.connector import GoogleCalendarConnector
from autonoetic.connectors.google_tasks.connector import SOURCE_TYPE as TASKS_SOURCE_TYPE
from autonoetic.connectors.google_tasks.connector import GoogleTasksConnector
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.types import SourceRef
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    AppSession,
    CalendarEvent,
    ChunkRow,
    Commitment,
    DocumentVersion,
    Evidence,
    FactVersionEvidence,
    GoalEvent,
    MeetingBriefRow,
    Source,
    SourceItem,
    TaskRow,
    User,
    UserProfile,
)
from autonoetic.db.models import (
    NeedPrediction as NeedRow,
)
from autonoetic.goals import milestones as milestone_store
from autonoetic.goals import store as goal_store
from autonoetic.goals.milestones import MilestoneChanges
from autonoetic.goals.rules import Draft
from autonoetic.goals.store import GoalChanges
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.plans import store as plan_store
from autonoetic.plans.workflow import WORKFLOW as PLAN_WORKFLOW
from autonoetic.policy.context import AuthContext
from autonoetic.runs.record import RunSpec, record_run
from autonoetic.suggestions.needs.base import PURPOSE
from autonoetic.suggestions.needs.store import to_contract
from autonoetic.suggestions.needs.triggers import detect, run_pass
from autonoetic.tasks.sink import TasksSink
from autonoetic.world_state import reselect_for_item
from autonoetic_contracts.behaviour import ActivityEvent
from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.goals import (
    GoalOrigin,
    GoalPriority,
    GoalStatus,
    GoalType,
    MilestoneStatus,
)
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.planning import (
    PlanProposal,
    PlanSession,
    PlanTrigger,
    SessionDecision,
)
from autonoetic_contracts.proactive import NeedPrediction, SubjectKind
from autonoetic_mock_providers import MockState
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from autonoetic_eval.mvp2.conflict_replay import Step, timeline
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.mvp2.world_model import WorldModelReplay
from autonoetic_eval.mvp3 import adapters
from autonoetic_eval.mvp3.records import Row, topic_of
from autonoetic_eval.mvp3.world import Mvp3World, at, jsonl

logger = logging.getLogger(__name__)

SESSION_TTL = timedelta(days=30)
PLAN_EXPIRES = timedelta(days=7)
NAMES = uuid5(UUID(int=0), "autonoetic-eval:mvp3:need-replay")
# What a change at one moment is applied after (the base timeline first: a document a case is
# triggered by is there before its pass runs).
RANK = {
    "base": 0,
    "connect": 1,
    "calendar": 2,
    "tasks": 2,
    "task": 2,
    "goal": 3,
    "milestone": 4,
    "record": 5,
    "activity": 6,
}
GOAL_EDITS = ("title", "target_date", "priority")
# The connectors only normalize what the world's files hold: no HTTP is made.
CALENDAR = GoogleCalendarConnector(cast(ProviderHttp, None))
TASKS = GoogleTasksConnector(cast(ProviderHttp, None))


@dataclass(order=True)
class Change:
    moment: datetime
    rank: int
    seq: int
    kind: str = field(compare=False)
    row: Row = field(compare=False, default_factory=dict)
    step: Step | None = field(compare=False, default=None)


@dataclass
class Skipped:
    """What the replay could not apply, by reason: reported with its results."""

    counts: dict[str, int] = field(default_factory=dict)

    def add(self, reason: str) -> None:
        self.counts[reason] = self.counts.get(reason, 0) + 1


def _date(value: Any) -> date | None:
    return date.fromisoformat(str(value)) if value else None


def changes(world: Mvp3World, base: Mvp2World) -> list[Change]:
    """Every change the replay applies, in time order."""
    found: list[Change] = []

    def add(moment: datetime, kind: str, row: Row | None = None, step: Step | None = None) -> None:
        found.append(Change(moment, RANK[kind], len(found), kind, row or {}, step))

    for step in timeline(base):
        add(step.moment, "base", step=step)
    by_change = {str(r["change_id"]): r for r in jsonl(world.path / "calendar" / "changes.jsonl")}
    for entry in base.timeline:
        if entry["kind"] == "connect_calendar":
            add(at(entry["at"]), "connect")
        elif entry["kind"] == "calendar_change" and entry.get("calendar_change") in by_change:
            add(at(entry["at"]), "calendar", by_change[str(entry["calendar_change"])])
    tasks = world.path / "tasks"
    if (tasks / "selection.json").is_file():
        selection = json.loads((tasks / "selection.json").read_text(encoding="utf-8"))
        add(at(selection["connected_at"]), "tasks", {"selected": selection["selected"]})
        for row in jsonl(tasks / "changes.jsonl"):
            if row["kind"] == "task" and row["container"] in selection["selected"]:
                add(at(row["at"]), "task", row)
    for row in world.goals:
        add(at(row["at"]), "goal" if row["record"] == "goal" else "milestone", row)
    for row in world.app_records:
        add(at(row["at"]), "record", row)
    for row in world.activity:
        add(datetime.fromisoformat(row["observed_at"]), "activity", row)
    return sorted(found)


class NeedReplay(WorldModelReplay):
    """One MVP 3 world in one database, as one synthetic user, for the need and behaviour
    stages."""

    def __init__(self, world: Mvp3World, engine: Engine) -> None:
        super().__init__(Mvp2World.load(world.path), engine)
        self.mvp3 = world
        persona = self.world.yaml("persona.yaml")
        me = next(p for p in persona["people"] if p.get("is_self"))
        self.email = str(me["email"])  # the user's own address: they are never "another person"
        self.calendar_state = MockState.from_world(world.path)
        self.selected = {
            str(k): bool(v)
            for k, v in json.loads(
                (world.path / "calendar" / "selection.json").read_text(encoding="utf-8")
            ).items()
        }
        self.calendar_sources: dict[str, UUID] = {}
        self.task_sources: dict[str, UUID] = {}
        task_items = {
            str(r["source"]): str(r["item_id"])
            for r in jsonl(world.path / "mvp3" / "sources.jsonl")
            if r.get("kind") == "task"
        }
        # The commitment each task tracks, by Google task ID (the world's own statements).
        self.task_commitments: dict[str, str] = {
            task_items[str(r["source"])]: str(r["tracks"]["commitment"])
            for r in jsonl(world.path / "mvp3" / "ledger.jsonl")
            if str(r.get("source", "")) in task_items and (r.get("tracks") or {}).get("commitment")
        }
        self.linked: set[str] = set()
        self.task_names = {v: k for k, v in task_items.items()}  # Google task ID -> "tasks:<key>"
        self.versions: dict[tuple[UUID, int], str] = {}  # (item, version) -> "<source>@<n>"
        self.goal_ids: dict[str, UUID] = {}
        self.milestone_ids: dict[str, UUID] = {}
        self.milestone_goal: dict[str, str] = {}
        self.goal_versions: dict[str, Row] = {}
        self.milestone_versions: dict[str, Row] = {}
        self.plan_sessions: dict[str, UUID] = {}
        self.world_commitments: dict[str, Row] = {}
        self.skipped = Skipped()
        self.gateway: LlmGateway | None = None
        self.auth_session: UUID | None = None
        self.queue = changes(world, self.world)
        self.position = 0

    @property
    def uid(self) -> UUID:
        """The replay's user (after :meth:`start`)."""
        if self.user_id is None:
            raise RuntimeError("start the replay first")
        return self.user_id

    # --- setup ------------------------------------------------------------------------------

    def start(self, now: datetime) -> None:
        super().start(now)
        with tenant_transaction(self.engine, self.uid) as session:
            user = session.get(User, self.uid)
            if user is not None:
                user.timezone = self.mvp3.timezone
            profile = session.get(UserProfile, self.uid)
            quiet = self.mvp3.profile.get("quiet_hours") or {}
            if profile is not None and quiet:
                profile.quiet_hours = {
                    "start": str(quiet["start"])[:5],
                    "end": str(quiet["end"])[:5],
                }

    def _brief_gateway(self, clock: SimulatedClock) -> LlmGateway:
        return LlmGateway(
            adapters={"stub": StubAdapter(responder=ScriptedBriefModel())},
            routes=DEFAULT_ROUTES,
            clock=clock,
        )

    # --- the timeline ------------------------------------------------------------------------

    def advance(self, until: datetime) -> None:
        """Apply every change up to and including ``until``."""
        while self.position < len(self.queue) and self.queue[self.position].moment <= until:
            change = self.queue[self.position]
            self.position += 1
            self.apply_change(change)

    def finish(self) -> None:
        while self.position < len(self.queue):
            self.position += 1
            self.apply_change(self.queue[self.position - 1])

    def apply_change(self, change: Change) -> None:
        if change.kind == "base":
            assert change.step is not None  # noqa: S101 - a base change carries its step
            self.apply(change.step)
            return
        if change.kind == "record" and change.row["record"] == "brief_viewed":
            self._brief_viewed(change.row, change.moment)
            return
        with tenant_transaction(self.engine, self.uid) as session:
            if change.kind == "connect":
                self._connect(session, change.moment)
            elif change.kind == "calendar":
                self._calendar_change(session, change.row, change.moment)
            elif change.kind == "tasks":
                self._tasks_connect(session, change.row, change.moment)
            elif change.kind == "task":
                self._task_change(session, change.row, change.moment)
            elif change.kind == "goal":
                self._goal(session, change.row, change.moment)
            elif change.kind == "milestone":
                self._milestone(session, change.row, change.moment)
            elif change.kind == "record":
                self._record(session, change.row, change.moment)
            elif change.kind == "activity":
                self._activity(session, change.row, change.moment)

    # --- calendar ----------------------------------------------------------------------------

    def _calendar_source(self, session: Session, calendar_id: str, now: datetime) -> UUID:
        if calendar_id not in self.calendar_sources:
            source_id = uuid7(now)
            session.add(
                Source(
                    id=source_id,
                    user_id=self.uid,
                    source_type="gcal_calendar",
                    provider_container_id=calendar_id,
                    display_name=calendar_id[:200],
                    connection_status="connected",
                    retained_data_policy="usable",
                    retrieval_blocked_reason="none",
                    default_authority="system_of_record",
                    default_reliability=0.95,
                    default_sensitivity="normal",
                    created_at=now,
                    row_version=1,
                )
            )
            session.flush()
            self.calendar_sources[calendar_id] = source_id
        return self.calendar_sources[calendar_id]

    def _sink_event(self, session: Session, calendar_id: str, raw: Row, now: datetime) -> None:
        source_id = self._calendar_source(session, calendar_id, now)
        ref = SourceRef(
            source_id=source_id,
            user_id=self.uid,
            provider_container_id=calendar_id,
        )
        envelope = CALENDAR.normalize(raw, ref)
        sink = CalendarSink(
            user_id=self.uid,
            source_id=source_id,
            data_class="synthetic",
            sensitivity="normal",
            default_tz=self.mvp3.timezone,
            window_start=now - timedelta(days=90),
            now=now,
        )
        sink(session, envelope)

    def _connect(self, session: Session, now: datetime) -> None:
        for calendar_id, events in sorted(self.calendar_state.events.items()):
            if not self.selected.get(calendar_id):
                continue
            for _, raw in sorted(events.items()):
                self._sink_event(session, calendar_id, copy.deepcopy(raw), now)

    def _calendar_change(self, session: Session, row: Row, now: datetime) -> None:
        calendar_id = str(row["calendar_id"])
        self.calendar_state.apply_change(calendar_id, copy.deepcopy(row["event"]))
        if not self.selected.get(calendar_id) or calendar_id not in self.calendar_sources:
            return
        raw = self.calendar_state.events[calendar_id][str(row["event"]["id"])]
        self._sink_event(session, calendar_id, copy.deepcopy(raw), now)

    def _calendar_of(self, event_id: str) -> str | None:
        for calendar_id, events in self.calendar_state.events.items():
            if event_id in events and self.selected.get(calendar_id):
                return calendar_id
        return None

    # --- Google Tasks --------------------------------------------------------------------------

    def _task_source(self, session: Session, list_id: str, now: datetime) -> UUID:
        if list_id not in self.task_sources:
            source_id = uuid7(now)
            session.add(
                Source(
                    id=source_id,
                    user_id=self.uid,
                    source_type=TASKS_SOURCE_TYPE,
                    provider_container_id=list_id,
                    display_name=list_id[:200],
                    connection_status="connected",
                    retained_data_policy="usable",
                    retrieval_blocked_reason="none",
                    default_authority="system_of_record",
                    default_reliability=0.95,
                    default_sensitivity="normal",
                    created_at=now,
                    row_version=1,
                )
            )
            session.flush()
            self.task_sources[list_id] = source_id
        return self.task_sources[list_id]

    def _sink_task(self, session: Session, list_id: str, raw: Row, now: datetime) -> None:
        source_id = self._task_source(session, list_id, now)
        ref = SourceRef(
            source_id=source_id,
            user_id=self.uid,
            provider_container_id=list_id,
        )
        envelope = TASKS.normalize(raw, ref)
        sink = TasksSink(
            user_id=self.uid,
            source_id=source_id,
            data_class="synthetic",
            sensitivity="normal",
            now=now,
        )
        sink(session, envelope)
        self._link_tasks(session, now)

    def _tasks_connect(self, session: Session, row: Row, now: datetime) -> None:
        for list_id in row["selected"]:
            path = self.mvp3.path / "tasks" / "tasks" / f"{list_id}.json"
            if not path.is_file():
                continue
            for raw in json.loads(path.read_text(encoding="utf-8")).get("items", []):
                self._sink_task(session, str(list_id), raw, now)

    def _task_change(self, session: Session, row: Row, now: datetime) -> None:
        if str(row["container"]) not in self.task_sources:
            return
        raw = dict(row["resource"])
        if row["op"] == "delete":
            raw = {
                "id": raw["id"],
                "deleted": True,
                "etag": raw.get("etag"),
                "updated": raw.get("updated"),
            }
        self._sink_task(session, str(row["container"]), raw, now)

    def _link_tasks(self, session: Session, now: datetime) -> None:
        """Link each task to the commitment it tracks, once both are stored (the user's link)."""
        for task_id, name in self.task_commitments.items():
            if task_id in self.linked:
                continue
            commitment = self._stored_commitment(session, name)
            task = session.scalar(
                select(TaskRow)
                .join(SourceItem, SourceItem.id == TaskRow.source_item_id)
                .where(SourceItem.provider_item_id == task_id)
            )
            if commitment is None or task is None:
                continue
            commitment_evidence.link(
                session,
                commitment=commitment,
                now=now,
                goal_id=commitment.goal_id,
                project_entity_id=commitment.project_entity_id,
                task_id=task.id,
            )
            self.linked.add(task_id)

    # --- goals and milestones -----------------------------------------------------------------

    def _project(self, session: Session, name: str | None, now: datetime) -> UUID | None:
        return self._entity(session, "project", name, now) if name else None

    def _goal(self, session: Session, row: Row, now: datetime) -> None:
        name = str(row["id"])
        before = self.goal_versions.get(name)
        self.goal_versions[name] = row
        if before is None:
            goal = goal_store.create_goal(
                session,
                user_id=self.uid,
                title=str(row.get("title") or name),
                now=now,
                goal_type=GoalType(row.get("goal_type") or "one_off"),
                target_date=_date(row.get("target_date")),
                completion_condition=row.get("completion_condition"),
                project_entity_id=self._project(session, row.get("project"), now),
                priority=GoalPriority(row.get("priority") or "normal"),
                origin=GoalOrigin(row.get("origin") or "user"),
            )
            self.goal_ids[name] = goal.id
            before = {"status": GoalStatus.DRAFT.value}
        goal_id = self.goal_ids[name]
        edits = {
            k: (_date(row.get(k)) if k == "target_date" else row.get(k))
            for k in GOAL_EDITS
            if row.get(k) != before.get(k) and k in before
        }
        if "priority" in edits:
            edits["priority"] = GoalPriority(str(edits["priority"]))
        if edits:
            goal_store.edit_goal(
                session, goal_id=goal_id, changes=GoalChanges(fields=edits), now=now
            )
        status = str(row["status"])
        if status == before.get("status"):
            return
        waiting = (GoalStatus.DRAFT.value, GoalStatus.CHANGED.value)  # the user confirms these
        if before.get("status") in waiting and status == GoalStatus.ACTIVE.value:
            goal_store.confirm_goal(
                session,
                goal_id=goal_id,
                # Starting a goal confirms its completion condition, if it has one.
                confirm_completion_condition=row.get("completion_condition") is not None,
                now=now,
            )
            return
        goal_store.change_status(session, goal_id=goal_id, status=GoalStatus(status), now=now)

    def _milestone(self, session: Session, row: Row, now: datetime) -> None:
        name, goal = str(row["id"]), str(row["goal"])
        if goal not in self.goal_ids:
            self.skipped.add("milestone_without_goal")
            return
        before = self.milestone_versions.get(name)
        self.milestone_versions[name] = row
        hours = row.get("remaining_hours", row.get("estimate_hours"))
        if before is None:
            added = milestone_store.add(
                session,
                goal_id=self.goal_ids[goal],
                drafts=[
                    Draft(
                        key=name,
                        title=str(row.get("title") or name),
                        due=_date(row.get("due")),
                        estimate_hours=float(hours) if hours is not None else None,
                        depends_on=tuple(
                            str(self.milestone_ids[d])
                            for d in row.get("depends_on", [])
                            if d in self.milestone_ids
                        ),
                    )
                ],
                now=now,
            )
            if not added.created:
                self.skipped.add("milestone_refused")
                return
            self.milestone_ids[name] = added.created[0].id
            self.milestone_goal[name] = goal
            before = {**row, "status": MilestoneStatus.PLANNED.value}
        milestone_id = self.milestone_ids.get(name)
        if milestone_id is None:
            return
        fields: dict[str, Any] = {}
        if row.get("due") != before.get("due"):
            fields["due"] = _date(row.get("due"))
        before_hours = before.get("remaining_hours", before.get("estimate_hours"))
        if hours is not None and hours != before_hours and row["status"] != "done":
            fields["estimate_hours"] = float(hours)
        if fields:
            milestone_store.edit(
                session, milestone_id=milestone_id, changes=MilestoneChanges(fields=fields), now=now
            )
        if row["status"] != before.get("status"):
            milestone_store.set_status(
                session, milestone_id=milestone_id, status=MilestoneStatus(row["status"]), now=now
            )

    # --- app records ---------------------------------------------------------------------------

    def _record(self, session: Session, row: Row, now: datetime) -> None:
        kind = row["record"]
        if kind == "planned_session":
            self._planned_session(session, row, now)
        elif kind == "commitment_done":
            commitment = self._stored_commitment(session, str(row["id"]))
            if commitment is None:
                self.skipped.add("commitment_done_unknown")
                return
            commitment_actions.set_status(
                session,
                user_id=self.uid,
                commitment=commitment,
                status="done",
                now=now,
            )
        else:
            self.skipped.add(f"record_{kind}")

    def _planned_session(self, session: Session, row: Row, now: datetime) -> None:
        goal_id = self.goal_ids.get(str(row["goal"]))
        if goal_id is None:
            self.skipped.add("session_without_goal")
            return
        start, end = at(row["start"]), at(row["end"])
        session_id = uuid7(now)
        # What the planning engine cites for a session: the goal's own history record.
        record = session.scalar(
            select(GoalEvent.id)
            .where(GoalEvent.goal_id == goal_id)
            .order_by(GoalEvent.seq.desc())
            .limit(1)
        )
        # A proposal comes from a planning run: the run the user planned this session in.
        run = record_run(
            session,
            RunSpec(
                run_id=uuid7(now),
                user_id=self.uid,
                workflow=PLAN_WORKFLOW,
                trigger="user",
                config_version="planning-v1",
                config={},
                limits={},
            ),
            status="succeeded",
            termination_reason="recorded",
            steps=[],
            usage=None,
            latency_ms=0.0,
            trace={"replayed": "planned_session"},
            started_at=now,
            now=now,
        )
        proposal = PlanProposal(
            proposal_id=uuid7(now),
            agent_run_id=run.id,
            trigger=PlanTrigger.WEEKLY_WINDOW,
            horizon=(min(now, start), end + timedelta(hours=1)),
            goals_considered=[goal_id],
            sessions=[
                PlanSession(
                    session_id=session_id,
                    goal_id=goal_id,
                    milestone_id=self.milestone_ids.get(str(row.get("milestone"))),
                    start=start,
                    end=end,
                    reason_codes=["USER_PLANNED"],
                    evidence_ids=[record] if record else [],
                )
            ],
            generated_at=now,
            config_version="planning-v1",
        )
        plan, _ = plan_store.store_proposal(
            session,
            user_id=self.uid,
            proposal=proposal,
            mode="interactive",
            expires_at=now + PLAN_EXPIRES,
            busy_basis=[],
            now=now,
        )
        plan_store.decide(
            session,
            plan_id=plan.id,
            session_id=session_id,
            decision=SessionDecision.ACCEPT,
            now=now,
        )
        self.plan_sessions[str(row["id"])] = session_id

    def _brief_viewed(self, row: Row, now: datetime) -> None:
        event_id = self._prepare_brief(str(row["id"]), now)
        if event_id is not None:
            with tenant_transaction(self.engine, self.uid) as session:
                self._mark_viewed(session, event_id, now)

    def _prepare_brief(self, name: str, now: datetime) -> UUID | None:
        """A brief for the event, prepared with the scripted brief model (committed: the
        pipeline runs its own transactions). ``None`` when it can't be."""
        event_id = self._event_row(name)
        if event_id is None:
            self.skipped.add("brief_for_an_occurrence")
            return None
        if self.auth_session is None:  # the user signs in to open the brief
            with tenant_transaction(self.engine, self.uid) as session:
                self.auth_session = open_session(
                    session, self.uid, now=now, ttl=SESSION_TTL
                ).context.session_id
        clock = SimulatedClock(now)
        auth = AuthContext(self.uid, self.auth_session, DataClass.SYNTHETIC)
        try:
            prepare_brief(self.engine, self._brief_gateway(clock), clock, auth, event_id=event_id)
        except Exception:  # noqa: BLE001 - a brief the pipeline refuses is a skipped view
            logger.exception("brief for %s not prepared", name)
            self.skipped.add("brief_refused")
            return None
        return event_id

    def _mark_viewed(self, session: Session, event_id: UUID, now: datetime) -> None:
        for brief in session.scalars(
            select(MeetingBriefRow).where(
                MeetingBriefRow.calendar_event_id == event_id,
                MeetingBriefRow.status != "outdated",
            )
        ):
            mark_viewed(brief, now)

    def _event_row(self, name: str) -> UUID | None:
        with tenant_transaction(self.engine, self.uid) as session:
            return session.scalar(
                select(CalendarEvent.id).where(CalendarEvent.provider_event_id == name)
            )

    def _source(self, session: Session, step: Step) -> None:
        super()._source(session, step)
        self.versions[(self.items[step.key], step.version)] = step.source

    # --- commitments ---------------------------------------------------------------------------

    def _commitment(
        self, session: Session, row: Row, step: Step, chunk_id: UUID, version_id: UUID
    ) -> None:
        super()._commitment(session, row, step, chunk_id, version_id)
        self.world_commitments[str(row["commitment_id"])] = row
        self._link_tasks(session, step.moment)
        if row.get("owner") != self.me or row.get("owner_uncertain"):
            return
        stored = self._stored_commitment(session, str(row["commitment_id"]))
        if stored is not None and stored.owner_confirmed_at is None:
            commitment_actions.confirm(
                session,
                user_id=self.uid,
                commitment=stored,
                now=step.moment,
                owner_is_me=True,
            )

    def _stored_commitment(self, session: Session, name: str) -> Commitment | None:
        for stored_id, world_name in self.commitments.items():
            if world_name == name:
                return session.get(Commitment, stored_id)
        return None

    # --- activity ------------------------------------------------------------------------------

    def _activity(self, session: Session, row: Row, now: datetime) -> None:
        goals = [self.goal_ids[g] for g in row.get("goals", []) if g in self.goal_ids]
        project = self.entities.get(("project", str(row.get("project"))))
        values = {
            **row,
            "goal_id": goals[0] if goals else None,
            "project_entity_id": project,
            "task_id": None,
            "source_id": None,
            "source_item_id": None,
        }
        for key in ("goals", "project", "source"):
            values.pop(key, None)
        event = ActivityEvent.model_validate(values)
        store_activity(
            session,
            [event],
            user_id=self.uid,
            now=now,
            config=behaviour_config(),
        )
        if event.event_type.value == "app.session":
            opened = open_session(session, self.uid, now=event.occurred_at, ttl=SESSION_TTL)
            row_ = session.get(AppSession, opened.context.session_id)
            if row_ is not None:
                row_.last_seen_at = event.occurred_until or event.occurred_at

    # --- the passes ----------------------------------------------------------------------------

    def observe(self, row: Row, moment: datetime) -> dict[str, Any]:
        """The need record of one proactive case, and the observations scheduling used."""
        with tenant_transaction(self.engine, self.uid) as session:
            behaviour.recompute(session, user_id=self.uid, now=moment)
        if row.get("counterfactual_of"):
            # A brief is prepared outside the savepoint (its pipeline commits); only the user's
            # view of it is part of the change. An unopened brief leaves the need open.
            briefed = None
            if (row.get("change") or {}).get("brief_viewed") and row["subject"].get("event"):
                briefed = self._prepare_brief(str(row["subject"]["event"]), moment)
            with self._savepoint() as session:
                if briefed is not None:
                    self._mark_viewed(session, briefed, moment)
                self._apply_counterfactual(session, row, moment)
                detect(session, user_id=self.uid, now=moment)
                found, cited = self._predictions(session)
                used = self._used(session)
                refs = self.refs(session, cited)
        else:
            run_pass(self.engine, user_id=self.uid, now=moment)
            with tenant_transaction(self.engine, self.uid) as session:
                found, cited = self._predictions(session)
                used = self._used(session)
                refs = self.refs(session, cited)
        record = adapters.need_records(found, refs, row["subject"], row["need"]["type"])
        if record["need"] is None:
            # The pass ran every rule and found nothing about this subject: no need.
            record["need"] = {
                "status": "no_need",
                "need_type": row["need"]["type"],
                "subject": dict(row["subject"]),
                "sources": [],
                "by_absence": True,
            }
        return {"record": record, "observations": used}

    @contextmanager
    def _savepoint(self) -> Iterator[Session]:
        with tenant_transaction(self.engine, self.uid) as session:
            point = session.begin_nested()
            try:
                yield session
            finally:
                point.rollback()

    def _predictions(self, session: Session) -> tuple[list[NeedPrediction], list[Row]]:
        """The open v1 needs, and the evidence they cite (``need_predictions.evidence``)."""
        rows = session.scalars(
            select(NeedRow)
            .where(NeedRow.detector == "v1", NeedRow.closed_at.is_(None))
            .order_by(NeedRow.created_at, NeedRow.id)
        ).all()
        out, cited = [], []
        for found in rows:
            try:
                out.append(to_contract(found))
            except ValueError:
                continue
            cited += list(found.evidence)
        return out, cited

    def _source_names(self, session: Session, cited: list[Row]) -> dict[UUID, str]:
        """Each cited reference as the world names its source: ``<document>@<version>``,
        ``gmail:<thread>/<message>``, ``drive:<file>@<version>``, ``calendar:<event>``,
        ``tasks:<task>``; the app's own records (``app_record``, ``app_session``) as
        ``app:<kind>/<id>``.

        A fact version is named by its newest supporting document that the product could use at
        the pass: an active item whose source is eligible for suggestions, as
        ``fact_version_eligible`` requires. A fact version stays usable while any one of its
        supporting documents is, so a newer supporter that is gone (deleted at the provider,
        unlabelled, unshared) is not what the need relies on. Only when no supporter is usable
        is it named by its newest one of any status, so a fact cited without usable support is
        still seen."""
        out: dict[UUID, str] = {}
        by_kind: dict[str, set[UUID]] = {}
        for entry in cited:
            by_kind.setdefault(str(entry["kind"]), set()).add(UUID(str(entry["ref"])))
        for kind in ("app_record", "app_session"):
            for ref in by_kind.get(kind, ()):
                out[ref] = f"app:{kind}/{ref}"
        versions: list[tuple[UUID, UUID, int]] = []
        if by_kind.get("fact_version"):
            versions += [
                (r[0], r[1], r[2])
                for r in session.execute(
                    select(
                        FactVersionEvidence.fact_version_id,
                        DocumentVersion.source_item_id,
                        DocumentVersion.version_no,
                    )
                    .join(Evidence, Evidence.id == FactVersionEvidence.evidence_id)
                    .join(DocumentVersion, DocumentVersion.id == Evidence.document_version_id)
                    .join(SourceItem, SourceItem.id == DocumentVersion.source_item_id)
                    .where(
                        FactVersionEvidence.fact_version_id.in_(by_kind["fact_version"]),
                        FactVersionEvidence.role == "supports",
                    )
                    .order_by(
                        (
                            (SourceItem.status == "active")
                            & func.source_eligible(SourceItem.source_id, PURPOSE)
                        ).desc(),
                        Evidence.evidence_time.desc(),
                        Evidence.id,
                    )
                )
            ]
        if by_kind.get("chunk"):
            versions += [
                (r[0], r[1], r[2])
                for r in session.execute(
                    select(ChunkRow.id, DocumentVersion.source_item_id, DocumentVersion.version_no)
                    .join(DocumentVersion, DocumentVersion.id == ChunkRow.document_version_id)
                    .where(ChunkRow.id.in_(by_kind["chunk"]))
                )
            ]
        for ref, item_id, version in versions:
            name = self.versions.get((item_id, version)) or self._item_name(session, item_id)
            out.setdefault(ref, name)
        for entry in cited:
            ref = UUID(str(entry["ref"]))
            if ref not in out and entry.get("source_item_id"):
                out[ref] = self._item_name(session, UUID(str(entry["source_item_id"])))
        return out

    def _item_name(self, session: Session, item_id: UUID) -> str:
        item = session.get(SourceItem, item_id)
        if item is None:
            return f"unknown:{item_id}"
        provider_id = str(item.provider_item_id)
        if item.source_id in self.calendar_sources.values():
            return f"calendar:{provider_id.partition(':')[2] or provider_id}"
        if item.source_id in self.task_sources.values():
            return self.task_names.get(provider_id, f"tasks:{provider_id}")
        known = sorted((n, name) for (i, n), name in self.versions.items() if i == item_id)
        return known[-1][1] if known else provider_id

    def _used(self, session: Session) -> list[Row]:
        return [
            {
                "observation_id": str(o.observation_id),
                "observation_type": o.observation_type.value,
                "status": o.status.value,
            }
            for o in behaviour.scheduling_observations(session)
        ]

    # --- counterfactual changes -------------------------------------------------------------

    def _apply_counterfactual(self, session: Session, row: Row, now: datetime) -> None:
        """Apply a counterfactual case's ``change`` to its subject, in the caller's savepoint.
        Changes that only decide delivery (mode, mute, an earlier suggestion) change nothing
        the detector reads; a viewed brief is applied by :meth:`observe`."""
        change, subject = dict(row.get("change") or {}), dict(row["subject"])
        if change.get("milestone_done") and change["milestone_done"] in self.milestone_ids:
            milestone_store.set_status(
                session,
                milestone_id=self.milestone_ids[str(change["milestone_done"])],
                status=MilestoneStatus.DONE,
                now=now,
            )
        if change.get("remaining_hours") is not None and subject.get("milestone"):
            milestone_id = self.milestone_ids.get(str(subject["milestone"]))
            if milestone_id is not None:
                milestone_store.edit(
                    session,
                    milestone_id=milestone_id,
                    changes=MilestoneChanges(
                        fields={"estimate_hours": float(change["remaining_hours"])}
                    ),
                    now=now,
                )
        # The goal a change is about: the subject's, or its milestone's.
        goal = subject.get("goal") or self.milestone_goal.get(str(subject.get("milestone")))
        if change.get("goal_status") and goal in self.goal_ids:
            goal_store.change_status(
                session,
                goal_id=self.goal_ids[str(goal)],
                status=GoalStatus(str(change["goal_status"])),
                now=now,
            )
        if change.get("goal_activity") and change["goal_activity"] in self.goal_ids:
            self._activity(session, self._goal_activity(str(change["goal_activity"]), now), now)
        if change.get("commitment_done") and subject.get("commitment"):
            commitment = self._stored_commitment(session, str(subject["commitment"]))
            if commitment is not None:
                commitment_actions.set_status(
                    session,
                    user_id=self.uid,
                    commitment=commitment,
                    status="done",
                    now=now,
                )
        if change.get("cancel_event") and subject.get("event"):
            self._cancel(session, str(subject["event"]), now)
        if change.get("source_lost"):
            # The sources the change made unreadable: each item is gone from the user's
            # sources (the replay keeps every document in one source, so the item, not the
            # source, is what loses access).
            for entry in (row.get("allowed_evidence") or {}).get("not_allowed", []):
                if entry.get("why") == "permission_lost":
                    self._lose(session, str(entry.get("source") or ""), now)

    def _goal_activity(self, goal: str, now: datetime) -> Row:
        key = f"counterfactual:{goal}:{now.isoformat()}"
        return {
            "activity_event_id": str(uuid5(NAMES, key)),
            "attributes": {},
            "config_version": "worldgen-mvp3",
            "dedup_key": uuid5(NAMES, key).hex,
            "duration_kind": "none",
            "duration_s": None,
            "event_type": "app.goal_updated",
            "evidence_id": str(uuid5(NAMES, f"{key}:evidence")),
            "goals": [goal],
            "observed_at": now.isoformat(),
            "occurred_at": now.isoformat(),
            "occurred_until": None,
            "privacy_level": "metadata_only",
            "project": None,
            "source_type": "app",
            "user_tz": self.mvp3.timezone,
        }

    def _cancel(self, session: Session, name: str, now: datetime) -> None:
        calendar_id = self._calendar_of(name)
        if calendar_id is None:
            self.skipped.add("cancel_unknown_event")
            return
        saved = copy.deepcopy(self.calendar_state.events[calendar_id][name])
        try:
            self.calendar_state.apply_change(calendar_id, {"id": name, "status": "cancelled"})
            raw = self.calendar_state.events[calendar_id][name]
            self._sink_event(session, calendar_id, copy.deepcopy(raw), now)
        finally:
            self.calendar_state.events[calendar_id][name] = saved

    def _lose(self, session: Session, source: str, now: datetime) -> None:
        if not source:
            return
        key = source.rpartition("@")[0] if "@" in source else source  # "<item>@<version>"
        item_id = self.items.get(key)
        if item_id is None:
            return
        item = session.get(SourceItem, item_id)
        if item is None:
            return
        item.status = "deleted_at_provider"
        item.row_version += 1
        session.flush()
        reselect_for_item(session, item_id=item_id, now=now, reason="DELETED_AT_PROVIDER")

    # --- names ---------------------------------------------------------------------------------

    def refs(self, session: Session, cited: list[Row] | None = None) -> adapters.MapRefs:
        names: dict[tuple[SubjectKind, UUID], str] = {}
        for name, goal_id in self.goal_ids.items():
            names[(SubjectKind.GOAL, goal_id)] = name
        for name, milestone_id in self.milestone_ids.items():
            names[(SubjectKind.MILESTONE, milestone_id)] = name
        for name, session_id in self.plan_sessions.items():
            names[(SubjectKind.PLAN, session_id)] = name
        for stored_id, name in self.commitments.items():
            names[(SubjectKind.COMMITMENT, stored_id)] = name
        for stored_id, name in self.facts(session).items():
            names[(SubjectKind.FACT, stored_id)] = name
        for (kind, name), entity_id in self.entities.items():
            if kind == "project":
                names[(SubjectKind.PROJECT, entity_id)] = name
        for event_id, provider_id in session.execute(
            select(CalendarEvent.id, CalendarEvent.provider_event_id)
        ):
            names[(SubjectKind.CALENDAR_EVENT, event_id)] = str(provider_id)
        return adapters.MapRefs(names=names, sources=self._source_names(session, cited or []))


def replay_needs(world: Mvp3World, engine: Engine) -> dict[str, Any]:
    """Replay ``world`` into the database behind ``engine`` (one fresh database per world)
    and return the need records by case, the observations used and what was skipped."""
    queue_start = changes(world, Mvp2World.load(world.path))
    moments = [c.moment for c in queue_start] + [at(r["at"]) for r in world.proactive]
    replay = NeedReplay(world, engine)
    replay.start(min(moments))
    cases: dict[str, Row] = {}
    observations: list[Row] = []
    seen: set[tuple[str, str]] = set()
    for row in sorted(world.proactive, key=lambda r: (at(r["at"]), r["case_id"])):
        moment = at(row["at"])
        replay.advance(moment)
        got = replay.observe(row, moment)
        cases[row["case_id"]] = got["record"]
        # Each observation once per status it was used in (first use), not once per case.
        for used in got["observations"]:
            key = (str(used["observation_id"]), str(used["status"]))
            if key not in seen:
                seen.add(key)
                observations.append({"case_id": row["case_id"], **used})
    return {
        "cases": cases,
        "observations": observations,
        "skipped": dict(sorted(replay.skipped.counts.items())),
        "subjects_matched": sum(
            1
            for r in world.proactive
            if not (cases[r["case_id"]]["need"] or {}).get("by_absence")
            and topic_of(cases[r["case_id"]]["need"]["subject"]) == topic_of(r["subject"])
        ),
    }


def readability(world: Mvp3World) -> "Readability":
    """When each source of the world could be read: from the world's own timeline (documents,
    Gmail, Drive and calendar descriptions arriving, and items gone or back), not from the
    product's database. What the replay checks the needs about other subjects against."""
    arrived: dict[str, datetime] = {}
    changes_by_key: dict[str, list[tuple[datetime, bool]]] = {}
    for step in timeline(Mvp2World.load(world.path)):
        if step.kind == "source":
            arrived.setdefault(step.source, step.moment)
        elif step.kind in ("gone", "back"):
            changes_by_key.setdefault(step.key, []).append((step.moment, step.kind == "back"))
    return Readability(arrived, changes_by_key)


@dataclass
class Readability:
    arrived: dict[str, datetime]
    changes: dict[str, list[tuple[datetime, bool]]]

    def __call__(self, source: str, moment: datetime) -> bool | None:
        """True when ``source`` (``<item>@<version>``, ``gmail:...``) could be read at
        ``moment``; False when it had not arrived or was gone; None when the timeline doesn't
        know it (the calendar and Tasks, the app's own records)."""
        if source not in self.arrived:
            return None
        if self.arrived[source] > moment:
            return False
        key = source.rpartition("@")[0] if "@" in source else source
        readable = True
        for when, back in sorted(self.changes.get(key, [])):
            if when <= moment:
                readable = back
        return readable


__all__ = ["NeedReplay", "Readability", "changes", "readability", "replay_needs"]
