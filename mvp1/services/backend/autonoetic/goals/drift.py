"""Drift check-ins and the state drift, conflicts and goal needs read (REQ-4.13-13 to -15).

The rules are ``planning.drift`` (pure). This module reads the user's goals into them, raises the
drift check-in and records the user's answer:

* **Linked activity** (what resets the 10 days): anything the user did on the goal in the app
  (its history: edits, milestone changes, checkpoint answers, check-in answers) and the
  behaviour activity linked to it (``activity_events`` with the goal, or a task of the goal or
  of one of its milestones). Opening the app, and suggestions or notifications the app itself
  showed, are not work on a goal.
* **Check-in** (``goal_drift`` job, hourly): one in-app feed item per goal and drift found, kind
  ``goal_checkin`` and topic ``goal:<goal ID>`` like M3-05's date check-ins, offering archive,
  adjust and re-commit. In-app only: a stalled goal is not urgent enough to interrupt (decision
  of 2026-12-27). It respects notifications off and a snoozed topic, and is withdrawn when the
  drift is gone. A passed date alone on the goal itself is M3-05's check-in, not raised twice.
* **Answer** (:func:`answer_checkin`): archive closes the goal as abandoned; adjust applies new
  dates or estimates; re-commit keeps the goal as it is (a changed goal is confirmed again). Each
  answer is a ``checkin_answered`` history record, which is activity and acknowledges the drift
  found so far. Nothing here writes a status but the user's own answer (BR-02).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid5

from autonoetic_contracts.goals import GoalStatus, MilestoneStatus
from autonoetic_contracts.planning import PlanSessionStatus
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    GoalEvent,
    GoalRow,
    MilestoneRow,
    Notification,
    PlanSessionRow,
    UserProfile,
)
from autonoetic.feedback.plan_counts import plan_deferrals
from autonoetic.goals import milestones as milestone_store
from autonoetic.goals import store
from autonoetic.goals.errors import GoalStateError, GoalValueError
from autonoetic.notifications.service import mark_read, snoozed
from autonoetic.planning import drift as rules
from autonoetic.planning.drift import CheckInOption, DriftConfig, GoalState, MilestoneState
from autonoetic.planning.model import BusyBlock, PlanningRequest
from autonoetic.scheduling.registry import JobContext

NAMESPACE = UUID("5d2e8b14-7a3c-5f60-9b21-4c8e1d7f3a95")
ANSWERED = "checkin_answered"
DRIFT_TITLE = "Still on track?"  # every drift check-in's title starts with it
DRIFT_STATUSES = (GoalStatus.ACTIVE.value, GoalStatus.CHANGED.value)
NOT_ACTIVITY = ("app.session", "app.suggestion_", "app.notification_")
# A milestone change an adjust may make: its due date or its estimate.
ADJUSTABLE = frozenset({"due", "estimate_hours"})


@dataclass(frozen=True)
class GoalRecord:
    """What a goal need cites: the goal's own history, never text from a source."""

    goal_id: UUID
    title: str
    record_id: UUID  # the history record of its confirmation (or latest status change)
    activity_id: UUID | None  # the latest linked activity, when there is one


@dataclass
class DriftView:
    """The user's goals as drift reads them, read once per pass."""

    states: list[GoalState]
    records: dict[UUID, GoalRecord]
    config: DriftConfig
    drifts: dict[UUID, rules.Drift] = field(default_factory=dict)


# --- reading ------------------------------------------------------------------------------------


def _since(session: Session, goals: Sequence[GoalRow]) -> dict[UUID, tuple[datetime, UUID]]:
    """When each goal last entered its current status, and that history record."""
    out: dict[UUID, tuple[datetime, UUID]] = {}
    for goal in goals:
        row = session.execute(
            select(GoalEvent.created_at, GoalEvent.id)
            .where(
                GoalEvent.goal_id == goal.id,
                GoalEvent.event == "status_changed",
                GoalEvent.after["status"].astext == goal.status,
            )
            .order_by(GoalEvent.seq.desc())
            .limit(1)
        ).first()
        if row is None:  # no history yet: the goal's own times
            first = session.scalar(
                select(GoalEvent.id).where(GoalEvent.goal_id == goal.id).order_by(GoalEvent.seq)
            )
            out[goal.id] = (goal.updated_at, first or goal.id)
        else:
            out[goal.id] = (row[0], row[1])
    return out


def _activity(
    session: Session, goal_ids: list[UUID], now: datetime
) -> dict[UUID, tuple[datetime, UUID]]:
    """The latest linked activity of each goal up to ``now``, and its record."""
    rows = session.execute(
        text(
            "WITH linked AS ("
            "  SELECT goal_id, created_at AS at, id FROM goal_events"
            "  WHERE goal_id = ANY(:g) AND actor IN ('user', 'provider_verified')"
            "  AND created_at <= :now"
            "  UNION ALL"
            "  SELECT coalesce(a.goal_id, t.goal_id, m.goal_id), a.occurred_at, a.id"
            "  FROM activity_events a"
            "  LEFT JOIN tasks t ON t.id = a.task_id"
            "  LEFT JOIN milestones m ON m.id = t.milestone_id"
            "  WHERE coalesce(a.goal_id, t.goal_id, m.goal_id) = ANY(:g)"
            "  AND a.occurred_at <= :now AND a.event_type <> :session"
            "  AND NOT starts_with(a.event_type, :shown)"
            "  AND NOT starts_with(a.event_type, :delivered))"
            " SELECT DISTINCT ON (goal_id) goal_id, at, id FROM linked"
            " ORDER BY goal_id, at DESC, id DESC"
        ),
        {
            "g": goal_ids,
            "now": now,
            "session": NOT_ACTIVITY[0],
            "shown": NOT_ACTIVITY[1],
            "delivered": NOT_ACTIVITY[2],
        },
    ).all()
    return {goal_id: (at, ref) for goal_id, at, ref in rows}


def _acknowledged(session: Session, goal_ids: list[UUID]) -> dict[UUID, datetime]:
    rows = session.execute(
        select(GoalEvent.goal_id, GoalEvent.created_at)
        .where(GoalEvent.goal_id.in_(goal_ids), GoalEvent.event == ANSWERED)
        .order_by(GoalEvent.seq)
    )
    return {goal_id: at for goal_id, at in rows}


def _deferrals(
    session: Session,
    goal_ids: list[UUID],
    acknowledged: dict[UUID, datetime],
    now: datetime,
    config: DriftConfig,
) -> dict[UUID, int]:
    """Plan suggestions put off per goal in the window, from the day after an answer on (the
    counts are per UTC day)."""
    window = (now - config.deferrals_window).date()
    out: dict[UUID, int] = {}
    for goal_id in goal_ids:
        ack = acknowledged.get(goal_id)
        since = max(window, ack.date() + timedelta(days=1)) if ack else window
        out[goal_id] = plan_deferrals(session, [goal_id], since).get(goal_id, 0)
    return out


def read_view(session: Session, *, now: datetime, config: DriftConfig | None = None) -> DriftView:
    """The user's active and changed goals (under their tenant) as drift reads them."""
    config = config or rules.default_config()
    goals = list(
        session.scalars(
            select(GoalRow).where(GoalRow.status.in_(DRIFT_STATUSES)).order_by(GoalRow.id)
        )
    )
    ids = [g.id for g in goals]
    if not ids:
        return DriftView([], {}, config)
    milestones: dict[UUID, list[MilestoneRow]] = {}
    for m in session.scalars(
        select(MilestoneRow)
        .where(MilestoneRow.goal_id.in_(ids), MilestoneRow.status != "obsolete")
        .order_by(MilestoneRow.order_index, MilestoneRow.id)
    ):
        milestones.setdefault(m.goal_id, []).append(m)
    since, activity = _since(session, goals), _activity(session, ids, now)
    acknowledged = _acknowledged(session, ids)
    deferrals = _deferrals(session, ids, acknowledged, now, config)
    states, records = [], {}
    for goal in goals:
        last = activity.get(goal.id)
        states.append(
            GoalState(
                goal_id=goal.id,
                status=GoalStatus(goal.status),
                since=since[goal.id][0],
                target_date=goal.target_date,
                milestones=tuple(
                    MilestoneState(
                        milestone_id=m.id,
                        status=MilestoneStatus(m.status),
                        due=milestone_store.due_of(m),
                        estimate_hours=m.estimate_hours,
                    )
                    for m in milestones.get(goal.id, [])
                ),
                last_activity=last[0] if last else None,
                acknowledged_at=acknowledged.get(goal.id),
                deferrals=deferrals.get(goal.id, 0),
            )
        )
        records[goal.id] = GoalRecord(
            goal.id, goal.title, since[goal.id][1], last[1] if last else None
        )
    return DriftView(states, records, config)


def drifts(view: DriftView, *, now: datetime, timezone: str) -> dict[UUID, rules.Drift]:
    if not view.drifts:
        for state in view.states:
            found = rules.drift(state, now=now, timezone=timezone, config=view.config)
            if found is not None:
                view.drifts[state.goal_id] = found
    return view.drifts


def planning_request(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    timezone: str,
    horizon_end: datetime,
    statuses: tuple[str, ...] = (*DRIFT_STATUSES, GoalStatus.ABANDONED.value),
) -> PlanningRequest:
    """The planning engine's view of the user's goals and calendar, as conflicts and slack read
    it. Busy time is the calendar's only: a session the user accepted is work on a goal, so it
    is not counted against the time that goal (or another) has."""
    # Imported here: the Planning Agent's package imports goals.
    from autonoetic.behaviour.config import default_config as behaviour_config
    from autonoetic.behaviour.service import scheduling_observations
    from autonoetic.plans.requests import planning_calendar_sources
    from autonoetic.plans.tools import busy_from_calendar, read_goals, read_quiet

    sources = frozenset(planning_calendar_sources(session, user_id))
    profile = session.get(UserProfile, user_id)
    return PlanningRequest(
        now=now,
        horizon_end=max(horizon_end, now + timedelta(minutes=1)),
        timezone=timezone,
        goals=tuple(read_goals(session, sources, statuses=statuses)),
        busy=tuple(busy_from_calendar(session, sources, now, horizon_end)),
        quiet=read_quiet(profile),
        observations=tuple(scheduling_observations(session)),
        stated_work_times=tuple(profile.preferred_work_times if profile else ()),
        parts_of_day=dict(behaviour_config().parts_of_day),
    )


def scheduled_sessions(
    session: Session, now: datetime, until: datetime
) -> list[rules.ScheduledSession]:
    rows = session.scalars(
        select(PlanSessionRow)
        .where(
            PlanSessionRow.status == PlanSessionStatus.SCHEDULED.value,
            PlanSessionRow.end_at > now,
            PlanSessionRow.start_at <= until,
        )
        .order_by(PlanSessionRow.start_at, PlanSessionRow.id)
    )
    return [
        rules.ScheduledSession(r.id, r.goal_id, r.milestone_id, r.start_at, r.end_at) for r in rows
    ]


def calendar_busy(
    session: Session, *, user_id: UUID, start: datetime, end: datetime
) -> list[BusyBlock]:
    from autonoetic.plans.requests import planning_calendar_sources
    from autonoetic.plans.tools import busy_from_calendar

    return busy_from_calendar(session, planning_calendar_sources(session, user_id), start, end)


# --- the check-in --------------------------------------------------------------------------------


def options_for(state: GoalState, config: DriftConfig | None = None) -> tuple[CheckInOption, ...]:
    """The options the goal's check-in offers (``planning.drift.check_in_options``)."""
    return rules.check_in_options(state, config)


def _body(found: rules.Drift, options: Sequence[CheckInOption]) -> str:
    said = []
    if rules.AWAITING_DECISION in found.reasons:
        said.append("its changed completion condition is waiting for your confirmation")
    if rules.INACTIVE in found.reasons:
        said.append(f"nothing has happened on it for {int(found.idle_days)} days")
    if rules.DATE_PASSED in found.reasons:
        many = len(found.passed)
        said.append(f"{many} milestone date{'s' if many != 1 else ''} passed without completion")
    if rules.REFUSED in found.reasons:
        said.append(f"{found.deferrals} plan suggestions were put off")
    words = {"archive": "archive it", "adjust": "adjust its dates", "recommit": "re-commit"}
    choice = ", ".join(words[o.value] for o in options)
    return f"{'; '.join(said).capitalize()}. You can {choice}."


def _drift_items(session: Session, topic: str, *, unread_only: bool = False) -> list[Notification]:
    query = select(Notification).where(
        Notification.kind == store.CHECKIN_KIND,
        Notification.topic_key == topic,
        Notification.title.startswith(DRIFT_TITLE),
        Notification.status != "withdrawn",
    )
    if unread_only:
        query = query.where(Notification.status == "unread")
    return list(session.scalars(query))


def raise_checkins(
    session: Session, *, user_id: UUID, now: datetime, config: DriftConfig | None = None
) -> tuple[int, int]:
    """Raise a drift check-in for each drifting goal and withdraw the unread ones whose drift is
    gone (an answered one stays as it was). Safe to repeat: one item per goal and drift found.
    Returns (raised, withdrawn)."""
    timezone = store.time_zone_of(session, user_id)
    view = read_view(session, now=now, config=config)
    found = drifts(view, now=now, timezone=timezone)
    profile = session.get(UserProfile, user_id)
    off = profile is not None and profile.notification_mode == "off"
    raised = withdrawn = 0
    for state in view.states:
        topic = store.checkin_topic(state.goal_id)
        current = found.get(state.goal_id)
        wanted = None
        if current is not None and (current.signals or rules.AWAITING_DECISION in current.reasons):
            key = f"{state.goal_id}:{current.basis.isoformat()}:{','.join(current.signals)}"
            wanted = uuid5(NAMESPACE, f"{key}:{','.join(map(str, current.passed))}")
        for item in _drift_items(session, topic, unread_only=True):
            if item.id != wanted:
                item.status, item.withdrawn_at = "withdrawn", now
                item.title, item.body = store.WITHDRAWN_TITLE, store.WITHDRAWN_BODY
                withdrawn += 1
        if wanted is None or current is None or off:
            continue
        if snoozed(session, topic_key=topic, need_type=store.CHECKIN_KIND, item_ids=[], now=now):
            continue
        title = view.records[state.goal_id].title
        written = session.execute(
            insert(Notification)
            .values(
                id=wanted,
                user_id=user_id,
                kind=store.CHECKIN_KIND,
                suggestion_id=None,
                need_type=store.CHECKIN_KIND,
                topic_key=topic,
                title=f"{DRIFT_TITLE} {title}"[:200],
                body=_body(current, options_for(state)),
                channel="in_app",
                status="unread",
                created_at=now,
            )
            .on_conflict_do_nothing()
            .returning(Notification.id)
        ).first()
        raised += int(written is not None)
    session.flush()
    return raised, withdrawn


def goal_drift(ctx: JobContext) -> str:
    """The ``goal_drift`` job (every hour, per user)."""
    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        raised, withdrawn = raise_checkins(session, user_id=ctx.user_id, now=ctx.clock.now())
    return f"raised:{raised},withdrawn:{withdrawn}"


@dataclass(frozen=True)
class MilestoneAdjustment:
    milestone_id: UUID
    fields: dict[str, Any]  # "due" and/or "estimate_hours"


UNSET: Any = object()  # ``target_date`` not sent (``None`` clears it)


def answer_checkin(
    session: Session,
    *,
    goal_id: UUID,
    option: CheckInOption,
    now: datetime,
    target_date: date | None = UNSET,
    adjustments: Sequence[MilestoneAdjustment] = (),
    expected: int | None = None,
) -> GoalRow:
    """The user's answer to a drift check-in (REQ-4.13-14). Refused for a goal that is neither
    active nor changed. ``adjust`` needs a new target date or at least one milestone change."""
    goal = store.locked_goal(session, goal_id, expected)
    status = GoalStatus(goal.status)
    if goal.status not in DRIFT_STATUSES:
        raise GoalStateError("NOT_ASKED", f"a goal that is {goal.status} has no check-in")
    timezone = store.time_zone_of(session, goal.user_id)
    view = read_view(session, now=now)
    state = next(s for s in view.states if s.goal_id == goal_id)
    if option not in options_for(state):
        raise GoalStateError("OPTION_NOT_OFFERED", f"{option.value} is not offered for this goal")
    found = rules.drift(state, now=now, timezone=timezone, config=view.config)
    if option is CheckInOption.ARCHIVE:
        store.change_status(session, goal_id=goal_id, status=GoalStatus.ABANDONED, now=now)
    elif option is CheckInOption.ADJUST:
        if target_date is UNSET and not adjustments:
            raise GoalValueError("NOTHING_TO_ADJUST", "say which date or estimate changes")
        for change in adjustments:
            unknown = set(change.fields) - ADJUSTABLE
            if unknown or not change.fields:
                raise GoalValueError("NOT_ADJUSTABLE", "only a milestone's due date and estimate")
            owner = session.get(MilestoneRow, change.milestone_id)
            if owner is None or owner.goal_id != goal_id:
                raise GoalValueError("UNKNOWN_MILESTONE", "not a milestone of this goal")
            milestone_store.edit(
                session,
                milestone_id=change.milestone_id,
                changes=milestone_store.MilestoneChanges(fields=dict(change.fields)),
                now=now,
            )
        if target_date is not UNSET:
            store.edit_goal(
                session,
                goal_id=goal_id,
                changes=store.GoalChanges(fields={"target_date": target_date}),
                now=now,
            )
    elif status is GoalStatus.CHANGED:  # re-commit to the changed goal: confirm it again
        store.confirm_goal(session, goal_id=goal_id, confirm_completion_condition=True, now=now)
    goal = store.locked_goal(session, goal_id)
    store.record(
        session,
        goal,
        ANSWERED,
        now,
        after={
            "option": option.value,
            "signals": list(found.signals) if found else [],
            "config_version": view.config.version,
        },
    )
    for item in _drift_items(session, store.checkin_topic(goal_id), unread_only=True):
        mark_read(session, item, now)
    return goal
