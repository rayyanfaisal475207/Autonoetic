"""Plan proposals from the Planning Agent (MVP3 M3-08; REQ-4.13-08 to -11, -17; SDS 4.1.11).

* ``POST /plans`` — "Plan my week": runs the Planning Agent for the user now (interactive) and
  returns the run's outcome and, when one was made, the proposed plan.
* ``GET /plans`` and ``GET /plans/{plan_id}`` — plans with their sessions as they stand.
* ``POST /plans/{plan_id}/sessions/{plan_session_id}/accept`` — accept a session; with ``start``
  and ``end`` it is accepted at the user's own times (an edit). ``…/reject`` rejects it. Only
  an accepted session is ever scheduled; nothing is scheduled without one of these requests.
* ``POST /plans/{plan_id}/sessions/{plan_session_id}/calendar`` — the separate calendar-add step
  for an accepted session. In MVP 3 it records a draft only: nothing is written to any
  calendar provider (WORK_PLAN D-03), and the answer says so.
* ``GET /plans/{plan_id}/why-not`` — why the runner-up plan was not chosen, from the engine's
  recorded differences only (fixed sentences per factor; no model writes this text).

Every write accepts ``Idempotency-Key``. Unknown or foreign IDs are 404.
"""

from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import datetime
from typing import Annotated
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.planning import PlanProposal, PlanStatus, PlanTrigger, SessionDecision
from fastapi import APIRouter, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from autonoetic.agents.errors import RunNotResumableError
from autonoetic.api.deps import ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import GoalRow, MilestoneRow, PlanProposalRow
from autonoetic.planning.config import default_config as planning_config
from autonoetic.plans import store
from autonoetic.plans.whynot import why_not
from autonoetic.plans.workflow import PlanningAgent

router = APIRouter(prefix="/api/v1")

LIST_LIMIT = 50


# --- What is returned ---------------------------------------------------------------------------


class PlanSessionDetailOut(BaseModel):
    session_id: UUID
    goal_title: str
    milestone_title: str | None
    explanation: list[str]  # one fixed sentence per reason code (planning-v1.yaml)
    calendar_draft_at: datetime | None  # set once the user asked to add it to a calendar


class PlanOut(BaseModel):
    plan: PlanProposal
    expires_at: datetime  # an undecided plan expires then (SDS 6.6); ask for a new one
    details: list[PlanSessionDetailOut]


class PlanRunOut(BaseModel):
    """The outcome of one "Plan my week" run. ``abstained`` with ``NO_ACTIVE_GOAL`` means
    there was nothing to plan; ``paused`` means the plan waits for the user's decisions."""

    run_id: UUID
    status: str
    termination_reason: str | None
    plan: PlanOut | None
    milestone_ids: list[UUID]  # milestones the agent proposed for confirmation (M3-05)


class CalendarDraftOut(BaseModel):
    session_id: UUID
    calendar_draft_at: datetime
    provider_write: bool  # always false in MVP 3: nothing is written to a calendar provider


class FactorDifferenceOut(BaseModel):
    factor: str
    difference: float  # runner-up minus chosen, as the engine recorded it
    unit: str
    worse: bool
    sentence: str | None


class SessionSlotOut(BaseModel):
    session_id: UUID
    goal_id: UUID
    milestone_id: UUID | None
    start: datetime
    end: datetime


class PlanWhyNotOut(BaseModel):
    plan_id: UUID
    runner_up_summary: str
    differences: list[FactorDifferenceOut]
    only_in_runner_up: list[SessionSlotOut]
    only_in_chosen: list[SessionSlotOut]


# --- What is sent -------------------------------------------------------------------------------


class AcceptIn(BaseModel):
    """Both times, to accept the session at other times than proposed; neither, to accept it
    as proposed."""

    model_config = ConfigDict(extra="forbid")

    start: AwareDatetime | None = None
    end: AwareDatetime | None = None


# --- Helpers ------------------------------------------------------------------------------------


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except store.PlanError as exc:
        code = {404: ErrorCode.NOT_FOUND, 409: ErrorCode.CONFLICT}.get(
            exc.status, ErrorCode.VALIDATION_FAILED
        )
        detail = exc.message if exc.status == 404 else f"{exc.code}: {exc.message}"
        raise ProblemError(exc.status, code, detail) from exc


def _agent(request: Request, engine: Engine) -> PlanningAgent:
    return PlanningAgent(engine, request.app.state.clock, model=request.app.state.planning_model())


def _owned(session: Session, plan_id: UUID) -> PlanProposalRow:
    row = session.get(PlanProposalRow, plan_id)
    if row is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This plan doesn't exist or was deleted. Reload the page."
        )
    return row


def _plan_out(session: Session, row: PlanProposalRow) -> PlanOut:
    rows = store.plan_sessions(session, row.id)
    goals = {
        g.id: g.title
        for g in session.scalars(select(GoalRow).where(GoalRow.id.in_({s.goal_id for s in rows})))
    }
    milestone_ids = {s.milestone_id for s in rows if s.milestone_id is not None}
    milestones = (
        {
            m.id: m.title
            for m in session.scalars(select(MilestoneRow).where(MilestoneRow.id.in_(milestone_ids)))
        }
        if milestone_ids
        else {}
    )
    reasons = planning_config().reasons
    return PlanOut(
        plan=store.as_proposal(session, row),
        expires_at=row.expires_at,
        details=[
            PlanSessionDetailOut(
                session_id=s.id,
                goal_title=goals.get(s.goal_id, ""),
                milestone_title=milestones.get(s.milestone_id) if s.milestone_id else None,
                explanation=[reasons[c] for c in s.reason_codes if c in reasons],
                calendar_draft_at=s.calendar_draft_at,
            )
            for s in rows
        ],
    )


def _resume(agent: PlanningAgent, user_id: UUID, plan: PlanProposalRow, session_id: UUID) -> None:
    """Let the paused run see the decision. The decision is already stored; a run that cannot
    be resumed now is reconciled by the upkeep job."""
    with suppress(RunNotResumableError):
        agent.resume(user_id, plan.agent_run_id, decided=session_id)


def _decide(
    request: Request,
    ctx: ConsentedDep,
    engine: EngineDep,
    plan_id: UUID,
    session_id: UUID,
    decision: SessionDecision,
    body: AcceptIn | None = None,
) -> PlanOut:
    now = request.app.state.clock.now()
    start, end = (body.start, body.end) if body is not None else (None, None)
    with _problems(), tenant_transaction(engine, ctx.user_id) as session:
        _owned(session, plan_id)
        decided = store.decide(
            session,
            plan_id=plan_id,
            session_id=session_id,
            decision=decision,
            now=now,
            start=start,
            end=end,
        )
        plan = decided.plan
    if decided.changed:
        _resume(_agent(request, engine), ctx.user_id, plan, session_id)
    with tenant_transaction(engine, ctx.user_id) as session:
        return _plan_out(session, _owned(session, plan_id))


# --- Routes -------------------------------------------------------------------------------------


@router.post("/plans", response_model=PlanRunOut, dependencies=[IdempotentDep])
def plan_my_week(request: Request, ctx: ConsentedDep, engine: EngineDep) -> PlanRunOut:
    """Run the Planning Agent now ("Plan my week"). A plan the user had not decided yet is
    superseded by the new one."""
    run = _agent(request, engine).start(ctx.user_id, trigger=PlanTrigger.USER_REQUEST)
    plan = None
    if run.plan_id is not None:
        with tenant_transaction(engine, ctx.user_id) as session:
            row = session.get(PlanProposalRow, run.plan_id)
            plan = _plan_out(session, row) if row is not None else None
    return PlanRunOut(
        run_id=run.run_id,
        status=run.status,
        termination_reason=run.termination_reason,
        plan=plan,
        milestone_ids=list(run.milestone_ids),
    )


@router.get("/plans", response_model=list[PlanOut])
def list_plans(
    ctx: ConsentedDep,
    engine: EngineDep,
    status: Annotated[PlanStatus | None, Query()] = None,
) -> list[PlanOut]:
    """The user's plans, newest first."""
    with tenant_transaction(engine, ctx.user_id) as session:
        query = select(PlanProposalRow).order_by(
            PlanProposalRow.created_at.desc(), PlanProposalRow.id
        )
        if status is not None:
            query = query.where(PlanProposalRow.status == status.value)
        return [_plan_out(session, row) for row in session.scalars(query.limit(LIST_LIMIT))]


@router.get("/plans/{plan_id}", response_model=PlanOut)
def get_plan(plan_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> PlanOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        return _plan_out(session, _owned(session, plan_id))


@router.post(
    "/plans/{plan_id}/sessions/{plan_session_id}/accept",
    response_model=PlanOut,
    dependencies=[IdempotentDep],
)
def accept_session(
    plan_id: UUID,
    plan_session_id: UUID,
    request: Request,
    ctx: ConsentedDep,
    engine: EngineDep,
    body: AcceptIn | None = None,
) -> PlanOut:
    """Accept one session as proposed, or at the user's own ``start`` and ``end`` (an edit:
    inside the plan's week, in the future, at most 12 hours, not overlapping another session)."""
    edit = body is not None and (body.start is not None or body.end is not None)
    decision = SessionDecision.EDIT if edit else SessionDecision.ACCEPT
    return _decide(request, ctx, engine, plan_id, plan_session_id, decision, body if edit else None)


@router.post(
    "/plans/{plan_id}/sessions/{plan_session_id}/reject",
    response_model=PlanOut,
    dependencies=[IdempotentDep],
)
def reject_session(
    plan_id: UUID, plan_session_id: UUID, request: Request, ctx: ConsentedDep, engine: EngineDep
) -> PlanOut:
    return _decide(request, ctx, engine, plan_id, plan_session_id, SessionDecision.REJECT)


@router.post(
    "/plans/{plan_id}/sessions/{plan_session_id}/calendar",
    response_model=CalendarDraftOut,
    dependencies=[IdempotentDep],
)
def add_session_to_calendar(
    plan_id: UUID, plan_session_id: UUID, request: Request, ctx: ConsentedDep, engine: EngineDep
) -> CalendarDraftOut:
    """The separate calendar-add step. MVP 3 records a draft and writes nothing to a provider."""
    now = request.app.state.clock.now()
    with _problems(), tenant_transaction(engine, ctx.user_id) as session:
        _owned(session, plan_id)
        row = store.calendar_draft(session, plan_id=plan_id, session_id=plan_session_id, now=now)
        drafted = row.calendar_draft_at or now
    return CalendarDraftOut(
        session_id=plan_session_id, calendar_draft_at=drafted, provider_write=False
    )


@router.get("/plans/{plan_id}/why-not", response_model=PlanWhyNotOut)
def plan_why_not(plan_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> PlanWhyNotOut:
    """Why the runner-up was not chosen (404 when the plan has none)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        row = _owned(session, plan_id)
        proposed = PlanProposal.model_validate(row.proposal)
    answer = why_not(proposed, list(proposed.sessions))
    if answer is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "There is no other plan to compare with this one."
        )
    return PlanWhyNotOut(
        plan_id=answer.plan_id,
        runner_up_summary=answer.runner_up_summary,
        differences=[FactorDifferenceOut(**vars(d)) for d in answer.differences],
        only_in_runner_up=[SessionSlotOut(**vars(s)) for s in answer.only_in_runner_up],
        only_in_chosen=[SessionSlotOut(**vars(s)) for s in answer.only_in_chosen],
    )
