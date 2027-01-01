"""Milestones: adding, editing, confirming, finishing (REQ-4.13-02, REQ-4.13-03, REQ-4.13-12).

A milestone the user types is planned at once: typing it is the confirmation. One the Planning
Agent proposes (:func:`propose`, M3-08) stays ``proposed`` until the user confirms it. Both go
through the same validation, and every refused one comes back with its reasons.

A milestone is done when the user says so (:func:`set_status`, or a due-date checkpoint
answered "done") or when the linked Google Task is completed at the provider
(``checkpoints.complete_from_provider``, for M3-02's task sync).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from autonoetic_contracts.events import EventType, MilestoneChange, MilestoneChangedPayload
from autonoetic_contracts.extraction import TemporalPrecision
from autonoetic_contracts.goals import (
    GoalMilestone,
    GoalStatus,
    MilestoneStatus,
    StatusActor,
)
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from autonoetic.db.models import CheckpointRow, GoalRow, MilestoneRow
from autonoetic.goals.errors import (
    GoalNotFoundError,
    GoalStateError,
    GoalValueError,
    StaleGoalError,
)
from autonoetic.goals.rules import (
    CLOSED_GOALS,
    MILESTONE_TRANSITIONS,
    OPEN,
    REASONS,
    Draft,
    Rejected,
    local_day,
    validate,
)
from autonoetic.goals.store import (
    HistoryActor,
    drop_pending,
    emit,
    goal_milestones,
    locked_goal,
    record,
    time_zone_of,
    withdraw_checkins,
)
from autonoetic.policy.audit import Actor, write_audit

Proposer = Literal["user", "agent"]


@dataclass(frozen=True)
class Added:
    created: list[MilestoneRow]
    rejected: list[Rejected]


@dataclass(frozen=True)
class MilestoneChanges:
    """Only the fields named in ``fields`` change."""

    fields: dict[str, Any] = field(default_factory=dict)


def due_of(row: MilestoneRow) -> datetime | date | None:
    return row.due_at if row.due_at is not None else row.due_date


def as_milestone(row: MilestoneRow) -> GoalMilestone:
    return GoalMilestone(
        milestone_id=row.id,
        goal_id=row.goal_id,
        order_index=row.order_index,
        title=row.title,
        due=due_of(row),
        due_precision=TemporalPrecision(row.due_precision),
        estimate_hours=row.estimate_hours,
        completion_condition=row.completion_condition,
        depends_on=list(row.depends_on),
        status=MilestoneStatus(row.status),
        status_actor=StatusActor(row.status_actor) if row.status_actor else None,
        row_version=row.row_version,
    )


def _set_due(row: MilestoneRow, due: datetime | date | None) -> None:
    """Keep the precision given: a date never gains a time (REQ-4.6-02)."""
    row.due_at = due if isinstance(due, datetime) else None
    row.due_date = due if due is not None and not isinstance(due, datetime) else None
    row.due_precision = (
        "none" if due is None else ("datetime" if isinstance(due, datetime) else "date")
    )


def _as_draft(row: MilestoneRow) -> Draft:
    return Draft(
        key=str(row.id),
        title=row.title,
        due=due_of(row),
        estimate_hours=row.estimate_hours,
        completion_condition=row.completion_condition,
        depends_on=tuple(str(d) for d in row.depends_on),
    )


def _live(session: Session, goal_id: UUID) -> list[MilestoneRow]:
    return [
        m for m in goal_milestones(session, goal_id) if m.status != MilestoneStatus.OBSOLETE.value
    ]


def _window(goal: GoalRow, time_zone: str) -> tuple[date, date | None]:
    """From the day the goal was made to its due date, if it has one."""
    return local_day(goal.created_at, time_zone), goal.target_date


def _refuse_closed(goal: GoalRow) -> None:
    if GoalStatus(goal.status) in CLOSED_GOALS:
        raise GoalStateError("GOAL_CLOSED", f"this goal is {goal.status}")


def _iso(due: datetime | date | None) -> str | None:
    return due.isoformat() if due is not None else None


def _changed(
    session: Session,
    row: MilestoneRow,
    change: MilestoneChange,
    now: datetime,
    actor: StatusActor | None = StatusActor.USER,
) -> None:
    """One outbox event per kind of change, each at its own row version (the outbox key is
    the event type, the milestone and its version)."""
    session.flush()
    emit(
        session,
        EventType.MILESTONE_CHANGED,
        user_id=row.user_id,
        aggregate_type="milestone",
        aggregate_id=row.id,
        version=row.row_version,
        payload=MilestoneChangedPayload(
            milestone_id=row.id,
            goal_id=row.goal_id,
            change=change,
            status=MilestoneStatus(row.status),
            actor=actor,
        ),
        now=now,
    )


def _bump(row: MilestoneRow, now: datetime) -> None:
    row.updated_at = now
    row.row_version += 1


def add(
    session: Session,
    *,
    goal_id: UUID,
    drafts: Sequence[Draft],
    now: datetime,
    by: Proposer = "user",
) -> Added:
    """Validate the drafts together with the goal's live milestones and store those that pass,
    in the order given. ``depends_on`` names other drafts by their key, or milestones by ID."""
    goal = locked_goal(session, goal_id)
    _refuse_closed(goal)
    if not drafts:
        raise GoalValueError("NO_MILESTONES", "name at least one milestone")
    if len({d.key for d in drafts}) != len(drafts):
        raise GoalValueError("DUPLICATE_REF", "each milestone in the request needs its own ref")
    live = _live(session, goal_id)
    time_zone = time_zone_of(session, goal.user_id)
    start, end = _window(goal, time_zone)
    checked = validate(
        drafts,
        existing=[_as_draft(m) for m in live],
        time_zone=time_zone,
        window_start=start,
        window_end=end,
    )
    ids = {str(m.id): m.id for m in live}
    ids |= {d.key: uuid7(now) for d in checked.accepted}
    status = MilestoneStatus.PLANNED if by == "user" else MilestoneStatus.PROPOSED
    order = max((m.order_index for m in goal_milestones(session, goal_id)), default=-1) + 1
    created: list[MilestoneRow] = []
    for draft in checked.accepted:
        row = MilestoneRow(
            id=ids[draft.key],
            user_id=goal.user_id,
            goal_id=goal.id,
            order_index=order + len(created),
            title=draft.title.strip(),
            estimate_hours=draft.estimate_hours,
            completion_condition=(draft.completion_condition or "").strip() or None,
            depends_on=[ids[d] for d in dict.fromkeys(draft.depends_on)],
            status=status.value,
            status_changed_at=now,
            created_at=now,
            updated_at=now,
            row_version=1,
        )
        _set_due(row, draft.due)
        session.add(row)
        created.append(row)
    session.flush()
    for row in created:
        record(
            session,
            goal,
            "milestone_added",
            now,
            after={"title": row.title, "status": row.status, "due": _iso(due_of(row))},
            actor=by,
            milestone_id=row.id,
        )
        change = MilestoneChange.CONFIRMED if by == "user" else MilestoneChange.PROPOSED
        _changed(session, row, change, now, StatusActor.USER if by == "user" else None)
    return Added(created, list(checked.rejected))


def propose(session: Session, *, goal_id: UUID, drafts: Sequence[Draft], now: datetime) -> Added:
    """The Planning Agent's milestones: validated the same way and kept ``proposed`` until the
    user confirms each one (REQ-4.13-03)."""
    return add(session, goal_id=goal_id, drafts=drafts, now=now, by="agent")


def locked_milestone(
    session: Session, milestone_id: UUID, expected: int | None = None
) -> tuple[GoalRow, MilestoneRow]:
    goal_id = session.scalar(select(MilestoneRow.goal_id).where(MilestoneRow.id == milestone_id))
    if goal_id is None:
        raise GoalNotFoundError(str(milestone_id))
    goal = locked_goal(session, goal_id)  # the goal first, always: one lock order
    row = session.scalar(
        select(MilestoneRow)
        .where(MilestoneRow.id == milestone_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise GoalNotFoundError(str(milestone_id))
    if expected is not None and expected != row.row_version:
        raise StaleGoalError(str(milestone_id))
    return goal, row


def edit(
    session: Session,
    *,
    milestone_id: UUID,
    changes: MilestoneChanges,
    now: datetime,
    expected: int | None = None,
) -> MilestoneRow:
    """The user's edit, validated against the goal's other milestones. Its status stays."""
    goal, row = locked_milestone(session, milestone_id, expected)
    _refuse_closed(goal)
    if row.status == MilestoneStatus.OBSOLETE.value:
        raise GoalStateError("MILESTONE_REMOVED", "this milestone was removed from its goal")
    fields = changes.fields
    before = _as_draft(row)
    after = Draft(
        key=before.key,
        title=fields.get("title", before.title) or "",
        due=fields.get("due", before.due),
        estimate_hours=fields.get("estimate_hours", before.estimate_hours),
        completion_condition=(
            fields.get("completion_condition", before.completion_condition) or ""
        ).strip()
        or None,  # fmt: skip
        depends_on=tuple(str(d) for d in dict.fromkeys(fields.get("depends_on", row.depends_on))),
    )
    time_zone = time_zone_of(session, goal.user_id)
    start, end = _window(goal, time_zone)
    checked = validate(
        [after],
        existing=[_as_draft(m) for m in _live(session, goal.id) if m.id != row.id],
        time_zone=time_zone,
        window_start=start,
        window_end=end,
    )
    if checked.rejected:
        reasons = checked.rejected[0].reasons
        raise GoalValueError(reasons[0].value, " ".join(REASONS[r] for r in reasons))

    if after.title.strip() != row.title or after.completion_condition != row.completion_condition:
        old = {"title": row.title, "completion_condition": row.completion_condition}
        row.title = after.title.strip()
        row.completion_condition = after.completion_condition
        _bump(row, now)
        session.flush()
        new = {"title": row.title, "completion_condition": row.completion_condition}
        _log(session, goal, row, old, new, now)
    if after.due != before.due:
        _set_due(row, after.due)
        _bump(row, now)
        _changed(session, row, MilestoneChange.DUE_CHANGED, now)
        _log(session, goal, row, {"due": _iso(before.due)}, {"due": _iso(after.due)}, now)
        _forget_old_due(session, row, now)
    if after.estimate_hours != before.estimate_hours:
        row.estimate_hours = after.estimate_hours
        _bump(row, now)
        _changed(session, row, MilestoneChange.ESTIMATE_CHANGED, now)
        _log(
            session,
            goal,
            row,
            {"estimate_hours": before.estimate_hours},
            {"estimate_hours": after.estimate_hours},
            now,
        )
    if set(after.depends_on) != set(before.depends_on):
        _set_dependencies(session, goal, row, [UUID(d) for d in after.depends_on], now)
    return row


def _log(
    session: Session,
    goal: GoalRow,
    row: MilestoneRow,
    before: dict[str, Any],
    after: dict[str, Any],
    now: datetime,
    *,
    actor: HistoryActor = "user",
    evidence_id: UUID | None = None,
) -> None:
    changed = {k for k in after if before.get(k) != after[k]}
    record(
        session,
        goal,
        "milestone_changed",
        now,
        before={k: before.get(k) for k in sorted(changed)},
        after={k: after[k] for k in sorted(changed)},
        actor=actor,
        milestone_id=row.id,
        evidence_id=evidence_id,
    )


def _set_dependencies(
    session: Session, goal: GoalRow, row: MilestoneRow, needs: list[UUID], now: datetime
) -> None:
    before = [str(d) for d in row.depends_on]
    row.depends_on = needs
    _bump(row, now)
    _changed(session, row, MilestoneChange.DEPENDENCIES_CHANGED, now)
    _log(session, goal, row, {"depends_on": before}, {"depends_on": [str(d) for d in needs]}, now)


def _forget_old_due(session: Session, row: MilestoneRow, now: datetime) -> None:
    """The question and the check-in of a date that no longer holds."""
    drop_pending(
        session,
        (CheckpointRow.milestone_id == row.id) & (CheckpointRow.trigger == "milestone_due"),
    )
    withdraw_checkins(session, [row.id], now)


def write_status(
    session: Session,
    goal: GoalRow,
    row: MilestoneRow,
    to: MilestoneStatus,
    now: datetime,
    *,
    actor: StatusActor,
    evidence_id: UUID | None = None,
) -> None:
    """The one place a milestone's status is written, by the user or verified provider state."""
    before = MilestoneStatus(row.status)
    row.status = to.value
    row.status_actor = (
        actor.value if to in (MilestoneStatus.DONE, MilestoneStatus.SKIPPED) else None
    )
    row.status_changed_at = now
    _bump(row, now)
    confirmed = before is MilestoneStatus.PROPOSED and to is MilestoneStatus.PLANNED
    _changed(
        session,
        row,
        MilestoneChange.CONFIRMED if confirmed else MilestoneChange.STATUS_CHANGED,
        now,
        actor,
    )
    _log(
        session,
        goal,
        row,
        {"status": before.value},
        {"status": to.value},
        now,
        actor="user" if actor is StatusActor.USER else "provider_verified",
        evidence_id=evidence_id,
    )
    write_audit(
        session,
        at=now,
        actor=Actor.USER if actor is StatusActor.USER else Actor.SYSTEM,
        action="milestone.status_changed",
        user_id=row.user_id,
        target_type="milestone",
        target_id=str(row.id),
        details={"from": before.value, "to": to.value, "by": actor.value},
    )
    if to not in OPEN:
        _forget_old_due(session, row, now)


def confirm(
    session: Session, *, milestone_id: UUID, now: datetime, expected: int | None = None
) -> MilestoneRow:
    """The user confirms a proposed milestone. Nothing changes if it is planned already."""
    _, row = locked_milestone(session, milestone_id, expected)
    if MilestoneStatus(row.status) not in (MilestoneStatus.PROPOSED, MilestoneStatus.PLANNED):
        raise GoalStateError("NOT_PROPOSED", "this milestone is not waiting for confirmation")
    return set_status(session, milestone_id=milestone_id, status=MilestoneStatus.PLANNED, now=now)


def set_status(
    session: Session,
    *,
    milestone_id: UUID,
    status: MilestoneStatus,
    now: datetime,
    expected: int | None = None,
) -> MilestoneRow:
    """The user confirms, starts, finishes, skips or reopens a milestone."""
    goal, row = locked_milestone(session, milestone_id, expected)
    _refuse_closed(goal)
    current = MilestoneStatus(row.status)
    if current is status:
        return row
    if status not in MILESTONE_TRANSITIONS[current]:
        raise GoalStateError(
            "TRANSITION_NOT_ALLOWED",
            f"A {current.value} milestone can't be marked {status.value}. "
            "Reload the goal to see its current state.",
        )
    write_status(session, goal, row, status, now, actor=StatusActor.USER)
    return row


def finish(session: Session, goal: GoalRow, milestone_id: UUID, now: datetime) -> None:
    """The user answered a checkpoint with "the milestone is finished". The goal is locked."""
    _, row = locked_milestone(session, milestone_id)
    if MilestoneStatus(row.status) in OPEN:
        write_status(session, goal, row, MilestoneStatus.DONE, now, actor=StatusActor.USER)


def remove(
    session: Session, *, milestone_id: UUID, now: datetime, expected: int | None = None
) -> None:
    """The user removes a milestone: a proposed one is deleted, any other becomes obsolete.
    Milestones that waited for it no longer do."""
    goal, row = locked_milestone(session, milestone_id, expected)
    _refuse_closed(goal)
    if row.status == MilestoneStatus.OBSOLETE.value:
        return
    for other in _live(session, goal.id):
        if row.id in other.depends_on:
            _set_dependencies(
                session, goal, other, [d for d in other.depends_on if d != row.id], now
            )
    record(
        session,
        goal,
        "milestone_removed",
        now,
        before={"title": row.title, "status": row.status},
        milestone_id=row.id,
    )
    if row.status == MilestoneStatus.PROPOSED.value:
        session.execute(delete(MilestoneRow).where(MilestoneRow.id == row.id))
        session.expunge(row)
        return
    row.depends_on = []
    write_status(session, goal, row, MilestoneStatus.OBSOLETE, now, actor=StatusActor.USER)
