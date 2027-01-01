"""Plan proposals and their sessions (REQ-4.13-11, -17; BR-02; WORK_PLAN D-03).

* :func:`store_proposal` stores a checked ``PlanProposal`` v1 as ``proposed`` with its
  sessions, each ``proposed``; the user's older proposed plan is ``superseded``. Only the
  Planning Agent's workflow calls it, after the engine's hard-constraint check passed.
* :func:`decide` records the user's decision on one session: accept or edit makes it
  ``scheduled`` (an edit with the user's own times), reject makes it ``rejected``. Nothing
  else ever schedules a session. When no session is left undecided the plan becomes
  ``accepted``, ``partially_accepted`` or ``rejected``.
* :func:`expire` ends a plan whose confirmation lifetime passed (SDS 6.6).
* :func:`calendar_draft` is the separate calendar-add step. In MVP 3 it only records a draft:
  nothing is written to any provider (D-03); MVP 4's confirmed-action executor (4.18) does that.

Every change emits its ``plan.*`` event through the outbox. Status and decisions come only
from the user (BR-02): no function here takes an actor, because the only caller of
:func:`decide` is the user's request.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from autonoetic_contracts.events import (
    EventType,
    PlanProposedPayload,
    PlanSessionDecidedPayload,
    PlanStatusChangedPayload,
)
from autonoetic_contracts.planning import (
    PlanProposal,
    PlanSession,
    PlanSessionStatus,
    PlanStatus,
    SessionDecision,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import PlanProposalRow, PlanSessionRow
from autonoetic.goals.store import emit

OPEN_PLAN = PlanStatus.PROPOSED.value
LONGEST_EDIT = timedelta(hours=12)


class PlanError(Exception):
    """A request the plan's state refuses. ``status`` is the HTTP status the API returns."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class PlanNotFoundError(PlanError):
    def __init__(self, what: str = "plan") -> None:
        super().__init__(
            404, "NOT_FOUND", f"This {what} doesn't exist or was deleted. Reload the page."
        )


@dataclass(frozen=True)
class Decided:
    plan: PlanProposalRow
    session: PlanSessionRow
    finished: bool  # the plan has no undecided session left
    changed: bool  # false when the same decision was already recorded


def locked_plan(session: Session, plan_id: UUID) -> PlanProposalRow:
    row = session.scalar(
        select(PlanProposalRow)
        .where(PlanProposalRow.id == plan_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise PlanNotFoundError()
    return row


def plan_sessions(session: Session, plan_id: UUID) -> list[PlanSessionRow]:
    return list(
        session.scalars(
            select(PlanSessionRow)
            .where(PlanSessionRow.plan_id == plan_id)
            .order_by(PlanSessionRow.proposed_start, PlanSessionRow.id)
        )
    )


def _bump(row: PlanProposalRow | PlanSessionRow, now: datetime) -> None:
    row.updated_at = now
    row.row_version += 1


def _status_event(session: Session, row: PlanProposalRow, before: str, now: datetime) -> None:
    session.flush()
    emit(
        session,
        EventType.PLAN_STATUS_CHANGED,
        user_id=row.user_id,
        aggregate_type="plan",
        aggregate_id=row.id,
        version=row.row_version,
        payload=PlanStatusChangedPayload(
            plan_id=row.id,
            from_status=PlanStatus(before),
            to_status=PlanStatus(row.status),
            superseded_by=row.superseded_by,
        ),
        now=now,
    )


def _set_status(
    session: Session,
    row: PlanProposalRow,
    to: PlanStatus,
    now: datetime,
    superseded_by: UUID | None = None,
) -> None:
    before = row.status
    row.status = to.value
    row.superseded_by = superseded_by
    if to is not PlanStatus.SUPERSEDED and to is not PlanStatus.EXPIRED:
        row.decided_at = now
    _bump(row, now)
    _status_event(session, row, before, now)


def open_plans(session: Session) -> list[PlanProposalRow]:
    return list(
        session.scalars(
            select(PlanProposalRow).where(PlanProposalRow.status == OPEN_PLAN).with_for_update()
        )
    )


def store_proposal(
    session: Session,
    *,
    user_id: UUID,
    proposal: PlanProposal,
    mode: str,
    expires_at: datetime,
    busy_basis: Sequence[tuple[datetime, datetime]],
    now: datetime,
) -> tuple[PlanProposalRow, list[PlanProposalRow]]:
    """The new plan (stored once per proposal ID: a repeated call returns the stored one) and
    the plans it superseded."""
    existing = session.get(PlanProposalRow, proposal.proposal_id)
    if existing is not None:
        return existing, []
    superseded = [p for p in open_plans(session) if p.id != proposal.proposal_id]
    for old in superseded:
        _set_status(session, old, PlanStatus.SUPERSEDED, now, superseded_by=proposal.proposal_id)
    session.flush()
    row = PlanProposalRow(
        id=proposal.proposal_id,
        user_id=user_id,
        agent_run_id=proposal.agent_run_id,
        trigger=proposal.trigger.value,
        status=OPEN_PLAN,
        mode=mode,
        horizon_start=proposal.horizon[0],
        horizon_end=proposal.horizon[1],
        goal_ids=list(proposal.goals_considered),
        proposal=proposal.model_dump(mode="json"),
        evidence_ids=sorted(proposal.evidence_ids(), key=str),
        busy_basis=[[s.isoformat(), e.isoformat()] for s, e in busy_basis],
        config_version=proposal.config_version,
        expires_at=expires_at,
        created_at=now,
        updated_at=now,
        row_version=1,
    )
    session.add(row)
    session.flush()
    for s in proposal.sessions:
        session.add(
            PlanSessionRow(
                plan_id=row.id,
                id=s.session_id,
                user_id=user_id,
                goal_id=s.goal_id,
                milestone_id=s.milestone_id,
                proposed_start=s.start,
                proposed_end=s.end,
                start_at=s.start,
                end_at=s.end,
                reason_codes=list(s.reason_codes),
                evidence_ids=list(s.evidence_ids),
                observation_ids=list(s.observation_ids),
                status=PlanSessionStatus.PROPOSED.value,
                created_at=now,
                updated_at=now,
                row_version=1,
            )
        )
    session.flush()
    emit(
        session,
        EventType.PLAN_PROPOSED,
        user_id=user_id,
        aggregate_type="plan",
        aggregate_id=row.id,
        version=row.row_version,
        payload=PlanProposedPayload(
            plan_id=row.id,
            trigger=proposal.trigger,
            goal_ids=list(proposal.goals_considered),
            session_count=len(proposal.sessions),
            conflict_count=len(proposal.conflicts),
            infeasible_count=len(proposal.infeasible),
            has_runner_up=proposal.runner_up is not None,
        ),
        now=now,
    )
    return row, superseded


def _final_status(rows: Sequence[PlanSessionRow]) -> PlanStatus | None:
    """The plan's status once no session is undecided; None while one is."""
    if not rows or any(r.decision is None for r in rows):
        return None
    taken = [r for r in rows if r.decision != SessionDecision.REJECT.value]
    if not taken:
        return PlanStatus.REJECTED
    return PlanStatus.ACCEPTED if len(taken) == len(rows) else PlanStatus.PARTIALLY_ACCEPTED


def expired(plan: PlanProposalRow, now: datetime) -> bool:
    return plan.status == OPEN_PLAN and now >= plan.expires_at


def expire(session: Session, plan: PlanProposalRow, now: datetime) -> bool:
    """Mark an open plan whose lifetime passed ``expired``. True when it changed."""
    if not expired(plan, now):
        return False
    _set_status(session, plan, PlanStatus.EXPIRED, now)
    return True


def _check_edit(
    plan: PlanProposalRow,
    target: PlanSessionRow,
    others: Sequence[PlanSessionRow],
    start: datetime | None,
    end: datetime | None,
    now: datetime,
) -> tuple[datetime, datetime]:
    if start is None or end is None:
        raise PlanError(422, "EDIT_NEEDS_TIMES", "an edit gives the session's new start and end")
    if start.tzinfo is None or end.tzinfo is None:
        raise PlanError(422, "NAIVE_TIME", "times need a time zone offset")
    if end <= start or end - start > LONGEST_EDIT:
        raise PlanError(
            422, "BAD_SESSION_LENGTH", "a session ends after it starts, within 12 hours"
        )
    if start < now:
        raise PlanError(422, "SESSION_IN_PAST", "a session cannot start in the past")
    if start < plan.horizon_start or end > plan.horizon_end:
        raise PlanError(
            422, "OUTSIDE_PLAN_WINDOW", "an edited session stays inside the plan's dates"
        )
    for other in others:
        if other.id == target.id or other.status == PlanSessionStatus.REJECTED.value:
            continue
        if start < other.end_at and other.start_at < end:
            raise PlanError(409, "SESSION_OVERLAP", "the new times overlap another session")
    return start, end


def decide(
    session: Session,
    *,
    plan_id: UUID,
    session_id: UUID,
    decision: SessionDecision,
    now: datetime,
    start: datetime | None = None,
    end: datetime | None = None,
) -> Decided:
    """The user's decision on one session (REQ-4.13-11). Repeating the same accept or reject
    changes nothing; a different decision on a decided session is refused (409)."""
    plan = locked_plan(session, plan_id)
    rows = plan_sessions(session, plan_id)
    target = next((r for r in rows if r.id == session_id), None)
    if target is None:
        raise PlanNotFoundError("session")
    if target.decision is not None:
        same = target.decision == decision.value and decision is not SessionDecision.EDIT
        if same:
            return Decided(plan, target, _final_status(rows) is not None, False)
        raise PlanError(409, "ALREADY_DECIDED", f"this session was already {target.decision}ed")
    if expire(session, plan, now):
        raise PlanError(409, "PLAN_EXPIRED", "this plan expired; ask for a new plan")
    if plan.status == PlanStatus.EXPIRED.value:
        raise PlanError(409, "PLAN_EXPIRED", "this plan expired; ask for a new plan")
    if plan.status != OPEN_PLAN:
        raise PlanError(409, "PLAN_CLOSED", f"this plan is {plan.status}")
    if decision is SessionDecision.EDIT:
        target.start_at, target.end_at = _check_edit(plan, target, rows, start, end, now)
    target.decision = decision.value
    target.decided_at = now
    target.status = (
        PlanSessionStatus.REJECTED.value
        if decision is SessionDecision.REJECT
        else PlanSessionStatus.SCHEDULED.value
    )
    _bump(target, now)
    session.flush()
    emit(
        session,
        EventType.PLAN_SESSION_DECIDED,
        user_id=plan.user_id,
        aggregate_type="plan_session",
        aggregate_id=target.id,
        version=target.row_version,
        payload=PlanSessionDecidedPayload(
            plan_id=plan.id,
            session_id=target.id,
            goal_id=target.goal_id,
            decision=decision,
            session_status=PlanSessionStatus(target.status),
        ),
        now=now,
    )
    final = _final_status(rows)
    if final is not None:
        _set_status(session, plan, final, now)
    return Decided(plan, target, final is not None, True)


def calendar_draft(
    session: Session, *, plan_id: UUID, session_id: UUID, now: datetime
) -> PlanSessionRow:
    """Record the calendar-add request for a scheduled session, as a draft only (D-03)."""
    locked_plan(session, plan_id)
    row = session.scalar(
        select(PlanSessionRow)
        .where(PlanSessionRow.plan_id == plan_id, PlanSessionRow.id == session_id)
        .with_for_update()
    )
    if row is None:
        raise PlanNotFoundError("session")
    if row.status not in (PlanSessionStatus.SCHEDULED.value, PlanSessionStatus.DONE.value):
        raise PlanError(
            409, "SESSION_NOT_ACCEPTED", "only an accepted session can be added to a calendar"
        )
    if row.calendar_draft_at is None:
        row.calendar_draft_at = now
        _bump(row, now)
    return row


def as_session(row: PlanSessionRow) -> PlanSession:
    return PlanSession(
        session_id=row.id,
        goal_id=row.goal_id,
        milestone_id=row.milestone_id,
        start=row.start_at,
        end=row.end_at,
        reason_codes=list(row.reason_codes),
        evidence_ids=list(row.evidence_ids),
        observation_ids=list(row.observation_ids),
        status=PlanSessionStatus(row.status),
        decision=SessionDecision(row.decision) if row.decision else None,
        decided_at=row.decided_at,
    )


def as_proposal(session: Session, row: PlanProposalRow) -> PlanProposal:
    """The plan as it stands: the stored proposal with its sessions' current state."""
    data: dict[str, Any] = dict(row.proposal)
    data["status"] = row.status
    data["sessions"] = [
        as_session(s).model_dump(mode="json") for s in plan_sessions(session, row.id)
    ]
    return PlanProposal.model_validate(data)
