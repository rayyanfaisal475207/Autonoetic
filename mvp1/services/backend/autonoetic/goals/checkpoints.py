"""Progress questions, their answers, and the check-in for a passed date (REQ-4.13-12, -13).

* A **checkpoint** is opened when a scheduled session ends (:func:`open_session_checkpoint`,
  called by M3-08, once per session) and when a milestone's due day or time comes
  (:func:`check_due`, once per milestone and due date). The user answers done, partly, not
  done or skip.
* When a date passes and the item is still open, :func:`check_due` raises one **check-in** in
  the insight feed. That is all a passed date does: neither function writes a status, so the
  goal and its milestones stay as the user left them.
* A linked Google Task completed at the provider records a verified checkpoint without asking
  (:func:`complete_from_provider`).

Only active goals are asked about. A check-in respects the user's choices: none is raised while
notifications are off or its topic is snoozed (REQ-4.16-05), and since the job runs again, one
held back is raised later if the item is still overdue.
"""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID, uuid5

from autonoetic_contracts.events import CheckpointReportedPayload, EventType
from autonoetic_contracts.goals import (
    CHECKPOINT_STATUS_FOR_REPORT,
    Checkpoint,
    CheckpointReport,
    CheckpointSource,
    CheckpointStatus,
    CheckpointTrigger,
    GoalStatus,
    MilestoneStatus,
    StatusActor,
    Task,
    TaskStatus,
)
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.planning import PlanSession, PlanSessionStatus
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    CheckpointRow,
    Evidence,
    GoalRow,
    MilestoneRow,
    Notification,
    UserProfile,
)
from autonoetic.goals.errors import GoalNotFoundError, GoalStateError
from autonoetic.goals.milestones import due_of, finish, locked_milestone, write_status
from autonoetic.goals.rules import CLOSED_GOALS, OPEN, day_start, is_due, is_past, local_day
from autonoetic.goals.store import (
    CHECKIN_KIND,
    checkin_topic,
    emit,
    goal_milestones,
    locked_goal,
    record,
    time_zone_of,
)
from autonoetic.notifications.service import mark_read, snoozed
from autonoetic.scheduling.registry import JobContext

NAMESPACE = UUID("2b0f7f0e-6d0c-4d58-9b39-6f0f5a1c7e21")
LIST_LIMIT = 200


@dataclass(frozen=True)
class DueCheck:
    asked: int  # new milestone-due checkpoints
    raised: int  # new check-ins for items past their date


def as_checkpoint(row: CheckpointRow) -> Checkpoint:
    return Checkpoint(
        checkpoint_id=row.id,
        goal_id=row.goal_id,
        milestone_id=row.milestone_id,
        session_id=row.session_id,
        trigger=CheckpointTrigger(row.trigger),
        planned_for=row.planned_for,
        status=CheckpointStatus(row.status),
        report=CheckpointReport(row.report) if row.report else None,
        report_source=CheckpointSource(row.report_source) if row.report_source else None,
        reported_at=row.reported_at,
        evidence_id=row.evidence_id,
    )


def listed(
    session: Session, *, goal_id: UUID | None = None, pending_only: bool = True
) -> list[CheckpointRow]:
    """Open questions oldest first, or every checkpoint newest first."""
    query = select(CheckpointRow)
    if goal_id is not None:
        query = query.where(CheckpointRow.goal_id == goal_id)
    if pending_only:
        query = query.where(CheckpointRow.status == "pending").order_by(
            CheckpointRow.planned_for, CheckpointRow.id
        )
    else:
        query = query.order_by(CheckpointRow.planned_for.desc(), CheckpointRow.id)
    return list(session.scalars(query.limit(LIST_LIMIT)))


# --- Opening ------------------------------------------------------------------------------------


def open_session_checkpoint(
    session: Session, *, plan_session: PlanSession, now: datetime
) -> CheckpointRow | None:
    """Ask about a scheduled session that has ended. One per session, however often this is
    called; ``None`` for a session that was not accepted, has not ended, or whose goal is no
    longer active."""
    if plan_session.status is not PlanSessionStatus.SCHEDULED or now < plan_session.end:
        return None
    goal = locked_goal(session, plan_session.goal_id)
    if goal.status != GoalStatus.ACTIVE.value:
        return None
    if plan_session.milestone_id is not None:
        milestone = session.get(MilestoneRow, plan_session.milestone_id)
        if milestone is None or milestone.goal_id != goal.id:
            raise GoalNotFoundError(str(plan_session.milestone_id))
    session.execute(
        insert(CheckpointRow)
        .values(
            id=uuid7(now),
            user_id=goal.user_id,
            goal_id=goal.id,
            milestone_id=plan_session.milestone_id,
            session_id=plan_session.session_id,
            trigger=CheckpointTrigger.SESSION_END.value,
            planned_for=plan_session.end,
            status=CheckpointStatus.PENDING.value,
            created_at=now,
            row_version=1,
        )
        .on_conflict_do_nothing()
    )
    return session.scalar(
        select(CheckpointRow).where(
            CheckpointRow.session_id == plan_session.session_id,
            CheckpointRow.trigger == CheckpointTrigger.SESSION_END.value,
        )
    )


def check_due(session: Session, *, user_id: UUID, now: datetime) -> DueCheck:
    """Ask about milestones whose date has come, and raise a check-in for each open milestone
    and goal whose date has passed. Safe to repeat. Writes no goal or milestone status."""
    time_zone = time_zone_of(session, user_id)
    profile = session.get(UserProfile, user_id)
    quiet = profile is not None and profile.notification_mode == "off"
    asked = raised = 0
    active = select(GoalRow.id).where(GoalRow.status == GoalStatus.ACTIVE.value)
    for goal_id in list(session.scalars(active.order_by(GoalRow.id))):
        goal = locked_goal(session, goal_id)
        if goal.status != GoalStatus.ACTIVE.value:
            continue  # the user changed it while this waited for the lock
        for m in goal_milestones(session, goal.id):
            due = due_of(m)
            if due is None or MilestoneStatus(m.status) not in OPEN:
                continue
            if not is_due(due, now, time_zone):
                continue
            asked += _open_due_checkpoint(session, m, due, now, time_zone)
            if is_past(due, now, time_zone) and not quiet:
                raised += _raise_checkin(session, user_id, m.id, m.title, due, now, time_zone)
        target = goal.target_date
        if target is not None and is_past(target, now, time_zone) and not quiet:
            raised += _raise_checkin(session, user_id, goal.id, goal.title, target, now, time_zone)
    return DueCheck(asked, raised)


def _open_due_checkpoint(
    session: Session, m: MilestoneRow, due: datetime | date, now: datetime, time_zone: str
) -> int:
    created = session.execute(
        insert(CheckpointRow)
        .values(
            id=uuid7(now),
            user_id=m.user_id,
            goal_id=m.goal_id,
            milestone_id=m.id,
            trigger=CheckpointTrigger.MILESTONE_DUE.value,
            due_key=due.isoformat(),
            planned_for=due if isinstance(due, datetime) else day_start(due, time_zone),
            status=CheckpointStatus.PENDING.value,
            created_at=now,
            row_version=1,
        )
        .on_conflict_do_nothing()
        .returning(CheckpointRow.id)
    ).first()
    return int(created is not None)


def _raise_checkin(
    session: Session,
    user_id: UUID,
    subject_id: UUID,
    title: str,
    due: datetime | date,
    now: datetime,
    time_zone: str,
) -> int:
    """One feed item per item and date. One withdrawn earlier (the goal was paused, the
    milestone finished and reopened) comes back, because the item is overdue again."""
    topic = checkin_topic(subject_id)
    if snoozed(session, topic_key=topic, need_type=CHECKIN_KIND, item_ids=[], now=now):
        return 0
    day = local_day(due, time_zone)
    values = {
        "title": f"Past its date: {title}",
        "body": (
            f"It was due on {day.day} {day:%B %Y} and is still open. "
            "Is it done, or does it need a new date?"
        ),
        "status": "unread",
        "created_at": now,
    }
    written = session.execute(
        insert(Notification)
        .values(
            id=uuid5(NAMESPACE, f"{subject_id}:{due.isoformat()}"),
            user_id=user_id,
            kind=CHECKIN_KIND,
            suggestion_id=None,
            need_type=CHECKIN_KIND,
            topic_key=topic,
            channel="in_app",
            **values,
        )
        .on_conflict_do_update(
            index_elements=["id"],
            set_=values | {"withdrawn_at": None, "read_at": None},
            where=Notification.status == "withdrawn",
        )
        .returning(Notification.id)
    ).first()
    return int(written is not None)


def goal_checkins(ctx: JobContext) -> str:
    """The ``goal_checkins`` job (every hour, per user)."""
    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        done = check_due(session, user_id=ctx.user_id, now=ctx.clock.now())
    return f"asked:{done.asked},raised:{done.raised}"


# --- Answering ----------------------------------------------------------------------------------


def _locked(session: Session, checkpoint_id: UUID) -> tuple[GoalRow, CheckpointRow]:
    goal_id = session.scalar(select(CheckpointRow.goal_id).where(CheckpointRow.id == checkpoint_id))
    if goal_id is None:
        raise GoalNotFoundError(str(checkpoint_id))
    goal = locked_goal(session, goal_id)
    row = session.scalar(
        select(CheckpointRow)
        .where(CheckpointRow.id == checkpoint_id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise GoalNotFoundError(str(checkpoint_id))
    return goal, row


def report(
    session: Session,
    *,
    checkpoint_id: UUID,
    answer: CheckpointReport,
    now: datetime,
    milestone_done: bool = False,
) -> CheckpointRow:
    """The user's answer. "Done" at a milestone's due date finishes the milestone: that is what
    was asked. At a session's end it means the session's work was done, so the milestone is
    finished only when the user says that too (``milestone_done``)."""
    goal, row = _locked(session, checkpoint_id)
    if row.status != CheckpointStatus.PENDING.value:
        raise GoalStateError("ALREADY_REPORTED", "this checkpoint has already been answered")
    if milestone_done and (answer is not CheckpointReport.DONE or row.milestone_id is None):
        raise GoalStateError(
            "MILESTONE_NOT_DONE", "a milestone is finished only by a 'done' answer about it"
        )
    _answer(session, goal, row, answer, CheckpointSource.USER, now)
    due = row.trigger == CheckpointTrigger.MILESTONE_DUE.value
    if row.milestone_id is not None:
        if answer is CheckpointReport.DONE and (due or milestone_done):
            finish(session, goal, row.milestone_id, now)
        elif due:
            _read_checkins(session, row.milestone_id, now)
    return row


def _read_checkins(session: Session, subject_id: UUID, now: datetime) -> None:
    """The user has answered: the feed item that asked the same thing is read."""
    for n in session.scalars(
        select(Notification).where(
            Notification.kind == CHECKIN_KIND,
            Notification.topic_key == checkin_topic(subject_id),
            Notification.status == "unread",
        )
    ):
        mark_read(session, n, now)


def _answer(
    session: Session,
    goal: GoalRow,
    row: CheckpointRow,
    answer: CheckpointReport,
    source: CheckpointSource,
    now: datetime,
) -> None:
    status = CHECKPOINT_STATUS_FOR_REPORT[answer]
    row.report, row.report_source = answer.value, source.value
    row.status, row.reported_at = status.value, now
    row.row_version += 1
    session.flush()
    record(
        session,
        goal,
        "checkpoint_reported",
        now,
        after={"report": answer.value, "status": status.value, "trigger": row.trigger},
        actor="user" if source is CheckpointSource.USER else "provider_verified",
        milestone_id=row.milestone_id,
        evidence_id=row.evidence_id,
    )
    emit(
        session,
        EventType.CHECKPOINT_REPORTED,
        user_id=row.user_id,
        aggregate_type="checkpoint",
        aggregate_id=row.id,
        version=row.row_version,
        payload=CheckpointReportedPayload(
            checkpoint_id=row.id,
            goal_id=row.goal_id,
            milestone_id=row.milestone_id,
            session_id=row.session_id,
            report=answer,
            status=status,
            report_source=source,
        ),
        now=now,
    )


def complete_from_provider(
    session: Session, *, task: Task, evidence_id: UUID, now: datetime
) -> MilestoneRow | None:
    """A linked Google Task was completed at the provider: its milestone is done, verified,
    without asking the user (REQ-4.13-02, REQ-4.13-12). M3-02 calls this after it has read the
    task back from Google; ``task`` is the canonical task and ``evidence_id`` the evidence of
    the provider's state. ``None`` when there is nothing to complete (no linked milestone, or
    one already done or removed).

    Only a completed, provider-linked task counts: an open one past its due date is refused
    (REQ-4.13-13). The goal itself is left to the user: a task cannot check its completion
    condition."""
    if task.milestone_id is None:
        return None
    if task.status is not TaskStatus.DONE or task.source_item_id is None:
        raise GoalStateError(
            "NOT_VERIFIED", "only a task completed at the provider completes a milestone"
        )
    evidence = session.get(Evidence, evidence_id)
    if evidence is None or evidence.source_item_id != task.source_item_id:
        raise GoalStateError("NOT_VERIFIED", "the evidence is not about this task")
    goal, milestone = locked_milestone(session, task.milestone_id)
    if MilestoneStatus(milestone.status) not in OPEN or GoalStatus(goal.status) in CLOSED_GOALS:
        return None
    row = session.scalar(
        select(CheckpointRow).where(
            CheckpointRow.milestone_id == milestone.id,
            CheckpointRow.trigger == CheckpointTrigger.MILESTONE_DUE.value,
            CheckpointRow.status == CheckpointStatus.PENDING.value,
        )
    )
    if row is None:
        row = CheckpointRow(
            id=uuid7(now),
            user_id=goal.user_id,
            goal_id=goal.id,
            milestone_id=milestone.id,
            trigger=CheckpointTrigger.MILESTONE_DUE.value,
            due_key=f"verified:{evidence_id}",
            planned_for=now,
            status=CheckpointStatus.PENDING.value,
            created_at=now,
            row_version=1,
        )
        session.add(row)
        session.flush()
    row.evidence_id, row.source_item_id = evidence_id, task.source_item_id
    _answer(session, goal, row, CheckpointReport.DONE, CheckpointSource.PROVIDER_VERIFIED, now)
    write_status(
        session,
        goal,
        milestone,
        MilestoneStatus.DONE,
        now,
        actor=StatusActor.PROVIDER_VERIFIED,
        evidence_id=evidence_id,
    )
    return milestone
