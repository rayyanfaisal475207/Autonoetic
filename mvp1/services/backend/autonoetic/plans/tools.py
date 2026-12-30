"""The planning role's tools (``agents/roles.py``: ``read_commitments``, ``read_calendar_window``,
``draft_plan``), each run through the agent policy gate (REQ-4.22-09).

Every tool is read-only: it gets a ``READ ONLY`` tenant transaction (or none, for the pure
``draft_plan``), the frozen run context and the sources the call may read, and returns plain
values in ``ToolResult.data`` for the workflow. None of them writes, calls a connector or
sends anything; storing the plan is the workflow's step, after the hard-constraint check.

* ``read_commitments``: the user's goals and milestones as the engine's ``GoalInput`` values,
  current state only (REQ-4.13-06 is applied again by the engine). A goal cites the evidence it
  rests on from the sources the run may read; a goal the user stated also cites the history
  record of its confirmation (M3-06's rule). Hours already reported at session checkpoints count
  as done.
* ``read_calendar_window``: busy blocks from the run's calendar sources (timed, not cancelled,
  not marked free), the sessions the user already accepted (as busy, so a new plan never
  double-books them), quiet hours, the observations scheduling may use, and stated work times.
* ``draft_plan``: M3-06's engine on the request, then its hard-constraint checker on the best
  plan and the runner-up, then the ``PlanProposal`` v1 conversion, with the goals that compete
  for the same free time as its ``conflicts`` (M3-09). Pure: no session at all.
"""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from autonoetic_contracts.goals import (
    GoalPriority,
    GoalStatus,
    MilestoneStatus,
)
from autonoetic_contracts.planning import PlanSessionStatus, PlanTrigger
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.agents.tools import ToolCall, ToolResult, ToolSpec
from autonoetic.behaviour.config import default_config as behaviour_config
from autonoetic.behaviour.service import scheduling_observations
from autonoetic.db.models import (
    CalendarEvent,
    CheckpointRow,
    Evidence,
    GoalEvent,
    GoalEvidence,
    GoalRow,
    MilestoneRow,
    PlanSessionRow,
    SourceItem,
    User,
    UserProfile,
)
from autonoetic.planning.check import violations
from autonoetic.planning.config import PlanningConfig
from autonoetic.planning.config import default_config as planning_config
from autonoetic.planning.drift import plan_conflicts
from autonoetic.planning.model import (
    BusyBlock,
    Deadline,
    GoalInput,
    MilestoneInput,
    PlanningRequest,
    QuietWindow,
)
from autonoetic.planning.proposal import to_proposal
from autonoetic.planning.scheduler import plan

READ_COMMITMENTS = "read_commitments"
READ_CALENDAR = "read_calendar_window"
DRAFT_PLAN = "draft_plan"

# Goals planning reads: active ones are planned; the rest are read so the engine can say why
# they were left out (and so a dependency on another goal's milestone is never guessed).
READ_GOAL_STATUSES = ("active", "paused", "changed", "draft")
# Hours a session-end checkpoint report counts as done: PROPOSED (a partly done session counts
# half its length).
DONE_SHARE = {"done": 1.0, "partly": 0.5}
MAX_GOALS = 50


def _session(call: ToolCall) -> Session:
    if call.session is None:
        raise RuntimeError("this tool needs the database")
    return call.session


def _allowed_evidence(
    session: Session, goal_ids: list[UUID], sources: frozenset[UUID]
) -> dict[UUID, list[UUID]]:
    """Each goal's evidence that comes from a source the run may read."""
    out: dict[UUID, list[UUID]] = defaultdict(list)
    if not goal_ids or not sources:
        return out
    rows = session.execute(
        select(GoalEvidence.goal_id, GoalEvidence.evidence_id)
        .join(Evidence, Evidence.id == GoalEvidence.evidence_id)
        .join(SourceItem, SourceItem.id == Evidence.source_item_id)
        .where(GoalEvidence.goal_id.in_(goal_ids), SourceItem.source_id.in_(sources))
        .order_by(GoalEvidence.goal_id, GoalEvidence.evidence_id)
    )
    for goal_id, evidence_id in rows:
        out[goal_id].append(evidence_id)
    return out


def _confirmations(session: Session, goal_ids: list[UUID]) -> dict[UUID, UUID]:
    """The latest confirmation record of each goal (what a goal the user stated cites)."""
    out: dict[UUID, UUID] = {}
    if not goal_ids:
        return out
    rows = session.execute(
        select(GoalEvent.goal_id, GoalEvent.id)
        .where(
            GoalEvent.goal_id.in_(goal_ids),
            GoalEvent.event == "condition_confirmed",
            GoalEvent.actor == "user",
        )
        .order_by(GoalEvent.seq)
    )
    for goal_id, event_id in rows:
        out[goal_id] = event_id
    return out


def _done_hours(session: Session, milestone_ids: list[UUID]) -> dict[UUID, float]:
    out: dict[UUID, float] = defaultdict(float)
    if not milestone_ids:
        return out
    rows = session.execute(
        select(
            CheckpointRow.milestone_id,
            CheckpointRow.report,
            PlanSessionRow.start_at,
            PlanSessionRow.end_at,
        )
        .join(PlanSessionRow, PlanSessionRow.id == CheckpointRow.session_id)
        .where(
            CheckpointRow.milestone_id.in_(milestone_ids),
            CheckpointRow.trigger == "session_end",
            CheckpointRow.reported_at.is_not(None),
        )
    )
    seen: set[tuple[UUID, datetime]] = set()
    for milestone_id, report, start, end in rows:
        share = DONE_SHARE.get(report or "", 0.0)
        if milestone_id is None or not share or (milestone_id, start) in seen:
            continue
        seen.add((milestone_id, start))
        out[milestone_id] += share * (end - start).total_seconds() / 3600
    return out


def _due(row: MilestoneRow | GoalRow) -> datetime | date | None:
    if isinstance(row, GoalRow):
        return row.target_date
    return row.due_at if row.due_at is not None else row.due_date


def _deadline(due: datetime | date | None, recorded_at: datetime) -> tuple[Deadline, ...]:
    return () if due is None else (Deadline(due=due, recorded_at=recorded_at),)


def read_goals(
    session: Session, sources: frozenset[UUID], *, statuses: Iterable[str] = READ_GOAL_STATUSES
) -> list[GoalInput]:
    """The goals of these statuses as the engine's input (M3-09 also reads abandoned goals, to
    record that they get no deadline-risk nudge)."""
    goals = list(
        session.scalars(
            select(GoalRow)
            .where(GoalRow.status.in_(tuple(statuses)))
            .order_by(GoalRow.id)
            .limit(MAX_GOALS)
        )
    )
    ids = [g.id for g in goals]
    milestones: dict[UUID, list[MilestoneRow]] = defaultdict(list)
    if ids:
        for m in session.scalars(
            select(MilestoneRow).where(MilestoneRow.goal_id.in_(ids)).order_by(MilestoneRow.id)
        ):
            milestones[m.goal_id].append(m)
    evidence = _allowed_evidence(session, ids, sources)
    confirmed = _confirmations(session, ids)
    done = _done_hours(session, [m.id for ms in milestones.values() for m in ms])
    out = []
    for goal in goals:
        cited = list(evidence.get(goal.id, []))
        if goal.user_stated and goal.id in confirmed:
            cited.append(confirmed[goal.id])
        out.append(
            GoalInput(
                goal_id=goal.id,
                title=goal.title,
                status=GoalStatus(goal.status),
                priority=GoalPriority(goal.priority),
                project_entity_id=goal.project_entity_id,
                deadlines=_deadline(goal.target_date, goal.updated_at),
                evidence_ids=tuple(cited),
                milestones=tuple(
                    MilestoneInput(
                        milestone_id=m.id,
                        title=m.title,
                        status=MilestoneStatus(m.status),
                        order_index=m.order_index,
                        estimate_hours=m.estimate_hours,
                        done_hours=round(done.get(m.id, 0.0), 4),
                        depends_on=tuple(m.depends_on),
                        deadlines=_deadline(_due(m), m.updated_at),
                    )
                    for m in milestones.get(goal.id, [])
                ),
            )
        )
    return out


def _read_commitments(call: ToolCall) -> ToolResult:
    goals = read_goals(_session(call), call.source_ids)
    return ToolResult(data={"goals": tuple(goals)})


def _time(raw: Any) -> time | None:
    if not isinstance(raw, str):
        return None
    try:
        hour, minute = raw.split(":")
        return time(int(hour), int(minute))
    except ValueError:
        return None


def read_quiet(profile: UserProfile | None) -> QuietWindow | None:
    raw = profile.quiet_hours if profile is not None else None
    if not raw:
        return None
    start, end = _time(raw.get("start")), _time(raw.get("end"))
    if start is None or end is None or start == end:
        return None
    return QuietWindow(start, end)


def busy_from_calendar(
    session: Session, sources: Iterable[UUID], start: datetime, end: datetime
) -> list[BusyBlock]:
    """Timed events of the given calendar sources that make the user busy in [start, end)."""
    allowed = list(sources)
    if not allowed:
        return []
    rows = session.execute(
        select(
            CalendarEvent.id,
            CalendarEvent.start_at,
            CalendarEvent.end_at,
            CalendarEvent.transparency,
        )
        .where(
            CalendarEvent.source_id.in_(allowed),
            CalendarEvent.status != "cancelled",
            CalendarEvent.all_day.is_(False),
            CalendarEvent.start_at.is_not(None),
            CalendarEvent.end_at.is_not(None),
            CalendarEvent.start_at < end,
            CalendarEvent.end_at > start,
        )
        .order_by(CalendarEvent.start_at, CalendarEvent.id)
    )
    return [
        BusyBlock(s, e, event_id)
        for event_id, s, e, transparency in rows
        if s is not None and e is not None and transparency != "transparent" and e > s
    ]


def accepted_sessions(session: Session, start: datetime, end: datetime) -> list[BusyBlock]:
    """Sessions the user accepted (scheduled), as busy time for the next plan."""
    rows = session.execute(
        select(PlanSessionRow.start_at, PlanSessionRow.end_at).where(
            PlanSessionRow.status == PlanSessionStatus.SCHEDULED.value,
            PlanSessionRow.start_at < end,
            PlanSessionRow.end_at > start,
        )
    )
    return [BusyBlock(s, e) for s, e in rows]


def _read_calendar(call: ToolCall) -> ToolResult:
    session = _session(call)
    start, end = call.args["start"], call.args["end"]
    user = session.get(User, call.ctx.user_id)
    profile = session.get(UserProfile, call.ctx.user_id)
    busy = busy_from_calendar(session, call.source_ids, start, end)
    sessions = accepted_sessions(session, start, end)
    return ToolResult(
        data={
            "timezone": user.timezone if user is not None else "UTC",
            "busy": tuple(busy),
            "accepted": tuple(sessions),
            "quiet": read_quiet(profile),
            "observations": tuple(scheduling_observations(session)),
            "stated_work_times": tuple(profile.preferred_work_times if profile else ()),
        }
    )


def _draft_plan(call: ToolCall) -> ToolResult:
    request: PlanningRequest = call.args["request"]
    config: PlanningConfig = call.args.get("config") or planning_config()
    result = plan(request, config)
    best = violations(request, result.best.sessions, config)
    runner = violations(request, result.runner_up.sessions, config) if result.runner_up else []
    if not result.slack:
        return ToolResult(
            data={
                "result": result,
                "proposal": None,
                "violations": tuple(best),
                "runner_up_violations": (),
            }
        )
    proposal = to_proposal(
        result,
        proposal_id=call.args["proposal_id"],
        trigger=PlanTrigger(call.args["trigger"]),
        generated_at=request.now,
        agent_run_id=call.ctx.run_id,
        conflicts=plan_conflicts(request, config),
    )
    return ToolResult(
        data={
            "result": result,
            "proposal": proposal,
            "violations": tuple(best),
            "runner_up_violations": tuple(runner),
        }
    )


def planning_tools() -> list[ToolSpec]:
    """The planning role's tools, as its workflow registers them."""
    return [
        ToolSpec(READ_COMMITMENTS, _read_commitments),
        ToolSpec(READ_CALENDAR, _read_calendar),
        ToolSpec(DRAFT_PLAN, _draft_plan),
    ]


def build_request(
    *,
    now: datetime,
    horizon_end: datetime,
    goals: Iterable[GoalInput],
    calendar: dict[str, Any],
) -> PlanningRequest:
    return PlanningRequest(
        now=now,
        horizon_end=horizon_end,
        timezone=calendar["timezone"],
        goals=tuple(goals),
        busy=(*calendar["busy"], *calendar["accepted"]),
        quiet=calendar["quiet"],
        observations=calendar["observations"],
        stated_work_times=calendar["stated_work_times"],
        parts_of_day=dict(behaviour_config().parts_of_day),
    )
