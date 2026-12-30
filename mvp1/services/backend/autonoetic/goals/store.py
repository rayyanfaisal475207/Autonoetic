"""Goals: the state machine and its history (REQ-4.13-01, REQ-4.13-02, BR-02).

A goal starts as a draft. It becomes active only through :func:`confirm_goal`, where the user
confirms it **and** its completion condition. Every other status change is the user's own
(:func:`change_status`), along the contract's ``GOAL_TRANSITIONS``. No date ever changes a
status, and no agent can call for one: there is no actor to pass.

Editing an active goal's completion condition changes what "done" means, so unless the user
confirms the new text in the same step the goal becomes ``changed``, and is not planned, until
they confirm it again. A new due date is the user's decision as it stands: the goal keeps its
status and the old date stays in the history.

Every change is written to ``goal_events`` in the same transaction, with an outbox event for
the changes other services follow, and status changes are audited (IDs and codes only).
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from autonoetic_contracts.events import (
    EventEnvelope,
    EventType,
    GoalCreatedPayload,
    GoalStatusChangedPayload,
)
from autonoetic_contracts.goals import (
    Goal,
    GoalOrigin,
    GoalPriority,
    GoalStatus,
    GoalType,
    MilestoneStatus,
    StatusActor,
    goal_transition_allowed,
)
from autonoetic_contracts.ids import uuid7
from pydantic import BaseModel
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    CheckpointRow,
    Entity,
    ExtractionProposalRow,
    GoalEvent,
    GoalEvidence,
    GoalRow,
    MilestoneRow,
    Notification,
    User,
)
from autonoetic.db.outbox import add_event
from autonoetic.goals.errors import (
    GoalNotFoundError,
    GoalStateError,
    GoalValueError,
    StaleGoalError,
)
from autonoetic.goals.rules import CLOSED_GOALS, OPEN, local_day, title_key
from autonoetic.policy.audit import Actor, write_audit

HistoryActor = Literal["user", "agent", "provider_verified", "system"]
CHECKIN_KIND = "goal_checkin"
WITHDRAWN_TITLE = "Withdrawn check-in"
WITHDRAWN_BODY = "What it was about has changed or is no longer open."


@dataclass(frozen=True)
class GoalChanges:
    """An edit: only the fields named in ``fields`` change (``None`` clears an optional one)."""

    fields: dict[str, Any] = field(default_factory=dict)
    confirm_completion_condition: bool = False


def time_zone_of(session: Session, user_id: UUID) -> str:
    user = session.get(User, user_id)
    return user.timezone if user else "UTC"


def locked_goal(session: Session, goal_id: UUID, expected: int | None = None) -> GoalRow:
    """The goal, locked: milestones and checkpoints are only written with their goal locked."""
    goal = session.scalar(
        select(GoalRow)
        .where(GoalRow.id == goal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if goal is None:  # RLS: another user's goal is not found either
        raise GoalNotFoundError(str(goal_id))
    if expected is not None and expected != goal.row_version:
        raise StaleGoalError(str(goal_id))
    return goal


def evidence_ids(session: Session, goal_id: UUID) -> list[UUID]:
    return list(
        session.scalars(
            select(GoalEvidence.evidence_id)
            .where(GoalEvidence.goal_id == goal_id)
            .order_by(GoalEvidence.evidence_id)
        )
    )


def as_goal(session: Session, row: GoalRow) -> Goal:
    """The row as the shared contract, whose rules are checked again here."""
    return Goal(
        goal_id=row.id,
        title=row.title,
        description=row.description,
        goal_type=GoalType(row.goal_type),
        status=GoalStatus(row.status),
        target_date=row.target_date,
        completion_condition=row.completion_condition,
        completion_condition_confirmed=row.completion_condition_confirmed,
        project_entity_id=row.project_entity_id,
        priority=GoalPriority(row.priority),
        origin=GoalOrigin(row.origin),
        evidence_ids=evidence_ids(session, row.id),
        created_at=row.created_at,
        updated_at=row.updated_at,
        row_version=row.row_version,
    )


def goal_milestones(session: Session, goal_id: UUID) -> list[MilestoneRow]:
    return list(
        session.scalars(
            select(MilestoneRow)
            .where(MilestoneRow.goal_id == goal_id)
            .order_by(MilestoneRow.order_index, MilestoneRow.created_at, MilestoneRow.id)
        )
    )


def open_goal_titled(session: Session, key: str) -> GoalRow | None:
    """The user's oldest goal not closed with this title (``rules.title_key``)."""
    closed = [s.value for s in CLOSED_GOALS]
    for goal in session.scalars(
        select(GoalRow)
        .where(GoalRow.status.not_in(closed))
        .order_by(GoalRow.created_at, GoalRow.id)
    ):
        if title_key(goal.title) == key:
            return goal
    return None


def record(
    session: Session,
    goal: GoalRow,
    event: str,
    now: datetime,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    actor: HistoryActor = "user",
    milestone_id: UUID | None = None,
    evidence_id: UUID | None = None,
) -> None:
    """Append to the goal's history."""
    session.add(
        GoalEvent(
            id=uuid7(now),
            user_id=goal.user_id,
            goal_id=goal.id,
            milestone_id=milestone_id,
            event=event,
            before=before,
            after=after,
            actor=actor,
            evidence_id=evidence_id,
            created_at=now,
        )
    )
    session.flush()  # ``seq`` follows the order of the changes


def emit(
    session: Session,
    event_type: EventType,
    *,
    user_id: UUID,
    aggregate_type: str,
    aggregate_id: UUID,
    version: int,
    payload: BaseModel,
    now: datetime,
) -> None:
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=event_type,
            user_id=user_id,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            aggregate_version=version,
            occurred_at=now,
            payload=payload.model_dump(mode="json"),
        ),
        created_at=now,
    )


def _touch(goal: GoalRow, now: datetime) -> None:
    goal.updated_at = now
    goal.row_version += 1


def _clean(value: str | None) -> str | None:
    text = value.strip() if value else ""
    return text or None


def _check_target(target: date | None, now: datetime, time_zone: str) -> None:
    if target is not None and target < local_day(now, time_zone):
        raise GoalValueError("TARGET_DATE_PASSED", "the due date has already passed")


def _check_project(session: Session, project_entity_id: UUID | None) -> None:
    if project_entity_id is None:
        return
    entity = session.get(Entity, project_entity_id)
    if entity is None or entity.entity_type != "project" or entity.status != "active":
        raise GoalValueError("UNKNOWN_PROJECT", "not one of your projects")


def create_goal(
    session: Session,
    *,
    user_id: UUID,
    title: str,
    now: datetime,
    description: str | None = None,
    goal_type: GoalType = GoalType.ONE_OFF,
    target_date: date | None = None,
    completion_condition: str | None = None,
    project_entity_id: UUID | None = None,
    priority: GoalPriority = GoalPriority.NORMAL,
    origin: GoalOrigin = GoalOrigin.USER,
    user_stated: bool = True,
    proposal_id: UUID | None = None,
    evidence: Iterable[UUID] = (),
) -> GoalRow:
    """A new goal, always a draft (REQ-4.13-02)."""
    name = _clean(title)
    if name is None:
        raise GoalValueError("TITLE_MISSING", "a goal needs a title")
    if origin is not GoalOrigin.EXTRACTION_CONFIRMED:
        # A source's date may be past by now; the user changes it before confirming
        # (``confirm_goal`` checks it).
        _check_target(target_date, now, time_zone_of(session, user_id))
    _check_project(session, project_entity_id)
    goal = GoalRow(
        id=uuid7(now),
        user_id=user_id,
        title=name,
        description=_clean(description),
        goal_type=goal_type.value,
        status=GoalStatus.DRAFT.value,
        target_date=target_date,
        completion_condition=_clean(completion_condition),
        completion_condition_confirmed=False,
        project_entity_id=project_entity_id,
        priority=priority.value,
        origin=origin.value,
        user_stated=user_stated,
        proposal_id=proposal_id,
        created_at=now,
        updated_at=now,
        row_version=1,
    )
    session.add(goal)
    session.flush()
    linked = list(evidence)
    for evidence_id in linked:
        session.add(GoalEvidence(goal_id=goal.id, evidence_id=evidence_id, user_id=user_id))
    record(
        session,
        goal,
        "created",
        now,
        after={
            "title": goal.title,
            "status": goal.status,
            "origin": goal.origin,
            "target_date": _iso(goal.target_date),
            "completion_condition": goal.completion_condition,
        },
        evidence_id=linked[0] if linked else None,
    )
    emit(
        session,
        EventType.GOAL_CREATED,
        user_id=user_id,
        aggregate_type="goal",
        aggregate_id=goal.id,
        version=goal.row_version,
        payload=GoalCreatedPayload(goal_id=goal.id, status=GoalStatus.DRAFT, origin=origin),
        now=now,
    )
    return goal


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _set_status(session: Session, goal: GoalRow, to: GoalStatus, now: datetime) -> None:
    """The one place a goal's status is written. The actor is always the user."""
    before = GoalStatus(goal.status)
    if not goal_transition_allowed(before, to):
        raise GoalStateError(
            "TRANSITION_NOT_ALLOWED", f"a goal that is {before.value} cannot become {to.value}"
        )
    goal.status = to.value
    _touch(goal, now)
    session.flush()
    record(
        session,
        goal,
        "status_changed",
        now,
        before={"status": before.value},
        after={"status": to.value},
    )
    emit(
        session,
        EventType.GOAL_STATUS_CHANGED,
        user_id=goal.user_id,
        aggregate_type="goal",
        aggregate_id=goal.id,
        version=goal.row_version,
        payload=GoalStatusChangedPayload(
            goal_id=goal.id, from_status=before, to_status=to, actor=StatusActor.USER
        ),
        now=now,
    )
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="goal.status_changed",
        user_id=goal.user_id,
        target_type="goal",
        target_id=str(goal.id),
        details={"from": before.value, "to": to.value},
    )
    if to is not GoalStatus.ACTIVE:
        # Nothing is asked about a goal the user is not working on (REQ-4.15-11).
        drop_pending(session, CheckpointRow.goal_id == goal.id)
        subjects = [goal.id, *(m.id for m in goal_milestones(session, goal.id))]
        withdraw_checkins(session, subjects, now)


def confirm_goal(
    session: Session,
    *,
    goal_id: UUID,
    confirm_completion_condition: bool,
    now: datetime,
    expected: int | None = None,
) -> GoalRow:
    """The user confirms the goal and its completion condition: a draft, or a goal they
    changed, becomes active. Refused while either is missing (REQ-4.13-02)."""
    goal = locked_goal(session, goal_id, expected)
    if GoalStatus(goal.status) not in (GoalStatus.DRAFT, GoalStatus.CHANGED):
        raise GoalStateError("NOT_WAITING", "this goal is not waiting for your confirmation")
    if goal.completion_condition is None:
        raise GoalStateError(
            "COMPLETION_CONDITION_MISSING", "say how you will know the goal is done first"
        )
    if not confirm_completion_condition:
        raise GoalStateError(
            "COMPLETION_CONDITION_UNCONFIRMED",
            "confirm the goal and its completion condition to start it",
        )
    _check_target(goal.target_date, now, time_zone_of(session, goal.user_id))
    goal.completion_condition_confirmed = True
    session.flush()
    record(
        session,
        goal,
        "condition_confirmed",
        now,
        after={"completion_condition": goal.completion_condition},
    )
    _set_status(session, goal, GoalStatus.ACTIVE, now)
    return goal


def change_status(
    session: Session,
    *,
    goal_id: UUID,
    status: GoalStatus,
    now: datetime,
    expected: int | None = None,
) -> GoalRow:
    """The user pauses, resumes, completes, marks changed or abandons a goal. Starting one
    is :func:`confirm_goal`."""
    goal = locked_goal(session, goal_id, expected)
    current = GoalStatus(goal.status)
    if current is status:
        return goal
    if status is GoalStatus.ACTIVE and current is not GoalStatus.PAUSED:
        raise GoalStateError(
            "CONFIRMATION_REQUIRED", "confirm the goal and its completion condition to start it"
        )
    _set_status(session, goal, status, now)
    return goal


_DETAILS = ("title", "description", "goal_type", "priority", "project_entity_id")


def edit_goal(
    session: Session,
    *,
    goal_id: UUID,
    changes: GoalChanges,
    now: datetime,
    expected: int | None = None,
) -> GoalRow:
    """The user's edit. A closed goal's due date and completion condition stay as they were
    when it closed."""
    goal = locked_goal(session, goal_id, expected)
    time_zone = time_zone_of(session, goal.user_id)
    fields = dict(changes.fields)
    for text_field in ("title", "description", "completion_condition"):
        if text_field in fields:
            fields[text_field] = _clean(fields[text_field])
    if "title" in fields and fields["title"] is None:
        raise GoalValueError("TITLE_MISSING", "a goal needs a title")
    changed = {k: v for k, v in fields.items() if getattr(goal, k) != v}
    closed = GoalStatus(goal.status) in CLOSED_GOALS
    if closed and {"target_date", "completion_condition"} & set(changed):
        raise GoalStateError("GOAL_CLOSED", f"this goal is {goal.status}")

    details = [k for k in _DETAILS if k in changed]
    if "project_entity_id" in changed:
        _check_project(session, changed["project_entity_id"])
    if details:
        before = {k: _plain(getattr(goal, k)) for k in details}
        for k in details:
            setattr(goal, k, changed[k])
        if "title" in details:
            goal.user_stated = True  # in the user's own words now
        _touch(goal, now)
        session.flush()
        record(
            session,
            goal,
            "details_changed",
            now,
            before=before,
            after={k: _plain(changed[k]) for k in details},
        )
    if "target_date" in changed:
        _change_target(session, goal, changed["target_date"], now, time_zone)
    if "completion_condition" in changed:
        _change_condition(session, goal, changed["completion_condition"], changes, now)
    return goal


def _plain(value: Any) -> Any:
    return value if value is None or isinstance(value, str | int | float | bool) else str(value)


def _change_target(
    session: Session, goal: GoalRow, target: date | None, now: datetime, time_zone: str
) -> None:
    _check_target(target, now, time_zone)
    if target is not None:
        outside = [
            m.title
            for m in goal_milestones(session, goal.id)
            if m.status in {s.value for s in OPEN} | {MilestoneStatus.PROPOSED.value}
            and (due := m.due_at or m.due_date) is not None
            and local_day(due, time_zone) > target
        ]
        if outside:
            raise GoalValueError(
                "MILESTONES_AFTER_TARGET",
                f"move these milestones first, they are due later: {', '.join(outside[:5])}",
            )
    before = goal.target_date
    goal.target_date = target
    _touch(goal, now)
    session.flush()
    record(
        session,
        goal,
        "target_changed",
        now,
        before={"target_date": _iso(before)},
        after={"target_date": _iso(target)},
    )
    withdraw_checkins(session, [goal.id], now)  # the old date no longer holds
    if GoalStatus(goal.status) is GoalStatus.ACTIVE:
        # A deadline change triggers planning (REQ-4.13-05; M3-08).
        from autonoetic.plans.requests import deadline_changed

        deadline_changed(
            session,
            user_id=goal.user_id,
            subject_id=goal.id,
            version=str(goal.row_version),
            now=now,
        )


def _change_condition(
    session: Session, goal: GoalRow, text: str | None, changes: GoalChanges, now: datetime
) -> None:
    status = GoalStatus(goal.status)
    running = status in (GoalStatus.ACTIVE, GoalStatus.PAUSED)
    if running and text is None:
        raise GoalValueError(
            "COMPLETION_CONDITION_MISSING", "a goal you started keeps a completion condition"
        )
    confirmed = running and changes.confirm_completion_condition
    if status is GoalStatus.PAUSED and not confirmed:
        raise GoalStateError(
            "COMPLETION_CONDITION_UNCONFIRMED", "confirm the new completion condition"
        )
    if status is GoalStatus.ACTIVE and not confirmed:
        _set_status(session, goal, GoalStatus.CHANGED, now)
    before = goal.completion_condition
    goal.completion_condition = text
    goal.completion_condition_confirmed = confirmed
    _touch(goal, now)
    session.flush()
    record(
        session,
        goal,
        "condition_changed",
        now,
        before={"completion_condition": before},
        after={"completion_condition": text},
    )
    if confirmed:
        record(session, goal, "condition_confirmed", now, after={"completion_condition": text})


def delete_draft(
    session: Session, *, goal_id: UUID, now: datetime, expected: int | None = None
) -> None:
    """A draft the user does not want goes, with its history. Any other goal is closed by a
    status, and its history is kept (REQ-4.13-01)."""
    goal = locked_goal(session, goal_id, expected)
    if goal.status != GoalStatus.DRAFT.value:
        raise GoalStateError("NOT_A_DRAFT", "only a draft can be removed; abandon the goal instead")
    # "Not a goal of mine": the proposals it came from are not offered again.
    session.execute(
        update(ExtractionProposalRow)
        .where(
            ExtractionProposalRow.kind == "goal",
            or_(
                ExtractionProposalRow.id == goal.proposal_id,
                ExtractionProposalRow.evidence_id.in_(evidence_ids(session, goal.id)),
            ),
        )
        .values(status="rejected", reject_reason="user_rejected", decided_by="user", decided_at=now)
    )
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="goal.draft_removed",
        user_id=goal.user_id,
        target_type="goal",
        target_id=str(goal.id),
        details={"origin": goal.origin},
    )
    session.execute(delete(GoalRow).where(GoalRow.id == goal.id))
    session.expunge(goal)


# --- Questions and check-ins that no longer hold ------------------------------------------------


def drop_pending(session: Session, condition: Any) -> None:
    """Questions not answered yet that no longer make sense. Answers are never removed."""
    session.execute(delete(CheckpointRow).where(CheckpointRow.status == "pending", condition))


def checkin_topic(subject_id: UUID) -> str:
    """A check-in is about a goal or a milestone."""
    return f"goal:{subject_id}"


def withdraw_checkins(session: Session, subject_ids: Iterable[UUID], now: datetime) -> int:
    """Redact the check-ins about these goals and milestones: their text names them."""
    topics = [checkin_topic(s) for s in subject_ids]
    if not topics:
        return 0
    result = session.execute(
        update(Notification)
        .where(
            Notification.kind == CHECKIN_KIND,
            Notification.topic_key.in_(topics),
            Notification.status != "withdrawn",
        )
        .values(status="withdrawn", withdrawn_at=now, title=WITHDRAWN_TITLE, body=WITHDRAWN_BODY)
    )
    return int(getattr(result, "rowcount", 0) or 0)
