"""Goals, milestones and checkpoints (MVP3 M3-05; REQ-4.13-01 to -03, -12, -13; SDS Table 14).

* ``GET/POST /goals``; ``GET/PUT/DELETE /goals/{goal_id}`` — a new goal is a draft; ``PUT``
  changes the fields sent; ``DELETE`` removes a draft (any other goal is closed by its status).
* ``POST /goals/{goal_id}/confirm`` — the only way a goal becomes active from a draft: the user
  confirms it and its completion condition (409 while either is missing).
* ``POST /goals/{goal_id}/status`` — pause, resume, complete, mark changed or abandon.
* ``POST /goals/{goal_id}/check-in`` — the answer to a drift check-in (M3-09, REQ-4.13-14):
  archive, adjust (a new target date or milestone dates and estimates) or re-commit.
* ``GET /goals/proposals``, ``POST /goals/proposals/{proposal_id}/accept`` and ``/reject`` —
  goals found in the user's sources, with the text they came from.
* ``GET/POST /goals/{goal_id}/milestones``; ``PUT/DELETE /milestones/{milestone_id}`` and
  ``POST …/confirm``, ``…/status`` — invalid milestones come back with the reason.
* ``GET /checkpoints``, ``POST /checkpoints/{checkpoint_id}`` — progress questions and answers.

``overdue`` is computed when read. It never changes a status (REQ-4.13-13). Every write accepts
``Idempotency-Key``; goal and milestone writes accept ``If-Match`` (the ``row_version``; 412 on
a mismatch). Unknown or foreign IDs are 404 before the body is checked.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.goals import (
    Checkpoint,
    CheckpointReport,
    Goal,
    GoalMilestone,
    GoalPriority,
    GoalStatus,
    GoalType,
    MilestoneStatus,
)
from fastapi import APIRouter, Header, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.routes_memory import EvidenceOut, _etag, _evidence_out, _expected
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import CheckpointRow, GoalEvent, GoalRow, MilestoneRow
from autonoetic.goals import checkpoints, drift, milestones, offers, store
from autonoetic.goals.errors import (
    GoalNotFoundError,
    GoalStateError,
    GoalValueError,
    StaleGoalError,
)
from autonoetic.goals.rules import OPEN, REASONS, Draft, Rejection, is_past
from autonoetic.planning.drift import CheckInOption

router = APIRouter(prefix="/api/v1")

LIST_LIMIT = 500
HISTORY_LIMIT = 200

TitleIn = Annotated[str, Field(min_length=1, max_length=200)]
TextIn = Annotated[str, Field(min_length=1, max_length=1000)]
IfMatch = Annotated[str | None, Header()]


# --- What is returned ---------------------------------------------------------------------------


class GoalHistoryOut(BaseModel):
    """One entry of the append-only history. ``before`` and ``after`` hold what changed; they
    are empty where the text came from a source the user has since deleted."""

    id: UUID
    event: str
    milestone_id: UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    actor: Literal["user", "agent", "provider_verified", "system"]
    at: datetime


class MilestoneOut(BaseModel):
    milestone: GoalMilestone
    overdue: bool


class GoalSummaryOut(BaseModel):
    goal: Goal
    overdue: bool  # active, and its target date has passed
    milestones_total: int  # without proposed and removed ones
    milestones_done: int
    milestones_overdue: int


class GoalDetailOut(GoalSummaryOut):
    milestones: list[MilestoneOut]
    evidence: list[EvidenceOut]
    history: list[GoalHistoryOut]  # newest first


class GoalProposalOut(BaseModel):
    proposal_id: UUID
    title: str
    description: str | None
    target_date: date | None
    confidence: float | None
    created_at: datetime
    evidence: EvidenceOut


class RejectionReasonOut(BaseModel):
    code: Rejection
    message: str


class RejectedMilestoneOut(BaseModel):
    ref: str
    title: str
    reasons: list[RejectionReasonOut]


class MilestonesAddedOut(BaseModel):
    created: list[MilestoneOut]
    rejected: list[RejectedMilestoneOut]


class CheckpointOut(BaseModel):
    checkpoint: Checkpoint
    goal_title: str
    milestone_title: str | None


# --- What is sent (fields are optional so an unknown ID is a 404 before the body is checked) -----


class GoalCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: TitleIn
    description: TextIn | None = None
    goal_type: GoalType = GoalType.ONE_OFF
    target_date: date | None = None
    completion_condition: TextIn | None = None
    project_entity_id: UUID | None = None
    priority: GoalPriority = GoalPriority.NORMAL


class GoalUpdateIn(BaseModel):
    """Only the fields sent change. A new completion condition for an active goal takes effect
    at once with ``confirm_completion_condition``; without it the goal becomes ``changed``."""

    model_config = ConfigDict(extra="forbid")

    title: TitleIn | None = None
    description: TextIn | None = None
    goal_type: GoalType | None = None
    target_date: date | None = None
    completion_condition: TextIn | None = None
    project_entity_id: UUID | None = None
    priority: GoalPriority | None = None
    confirm_completion_condition: bool = False


class GoalConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_completion_condition: bool = False


class GoalStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: GoalStatus | None = None


class MilestoneAdjustIn(BaseModel):
    """A milestone's new date or estimate, for ``adjust``. Only the fields sent change."""

    model_config = ConfigDict(extra="forbid")

    milestone_id: UUID
    due: AwareDatetime | date | None = None
    estimate_hours: float | None = None


class CheckInAnswerIn(BaseModel):
    """The answer to a drift check-in. ``archive`` abandons the goal; ``adjust`` changes the
    target date (when sent) and the milestones listed; ``recommit`` keeps the plan (a changed
    goal is confirmed again)."""

    model_config = ConfigDict(extra="forbid")

    option: CheckInOption | None = None
    target_date: date | None = None
    milestones: Annotated[list[MilestoneAdjustIn], Field(max_length=100)] = Field(
        default_factory=list
    )


class ProposalAcceptIn(BaseModel):
    """The user's edits, if any."""

    model_config = ConfigDict(extra="forbid")

    title: TitleIn | None = None
    target_date: date | None = None
    completion_condition: TextIn | None = None


class MilestoneIn(BaseModel):
    # Loose on purpose: an empty title or a zero estimate comes back as a rejection with its
    # reason (REQ-4.13-03), not as a schema error that loses the other milestones.
    model_config = ConfigDict(extra="forbid")

    ref: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    title: Annotated[str, Field(max_length=1000)] = ""
    due: AwareDatetime | date | None = None
    estimate_hours: float | None = None
    completion_condition: TextIn | None = None
    # Milestone IDs of this goal, or refs of others in the same request.
    depends_on: Annotated[list[str], Field(max_length=50)] = Field(default_factory=list)


class MilestonesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    milestones: Annotated[list[MilestoneIn], Field(max_length=100)] = Field(default_factory=list)


class MilestoneUpdateIn(BaseModel):
    """Only the fields sent change."""

    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(max_length=1000)] | None = None
    due: AwareDatetime | date | None = None
    estimate_hours: float | None = None
    completion_condition: TextIn | None = None
    depends_on: Annotated[list[UUID], Field(max_length=50)] | None = None


class MilestoneStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["planned", "in_progress", "done", "skipped"] | None = None


class CheckpointReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report: CheckpointReport | None = None
    # At the end of a session, "done" means the session's work; this also finishes the milestone.
    milestone_done: bool = False


# --- Shared -------------------------------------------------------------------------------------


@contextmanager
def _problems(what: str) -> Iterator[None]:
    try:
        yield
    except GoalNotFoundError as exc:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, f"This {what} doesn't exist or was deleted. Reload the page."
        ) from exc
    except StaleGoalError as exc:
        raise ProblemError(
            412, ErrorCode.PRECONDITION_FAILED, f"the {what} changed; reload it"
        ) from exc
    except GoalStateError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, f"{exc.code}: {exc.message}") from exc
    except GoalValueError as exc:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, f"{exc.code}: {exc.message}") from exc


# What to ask for when a field that may not be empty is sent empty.
_REQUIRED = {
    "title": "Enter a title.",
    "goal_type": "Choose what kind of goal this is.",
    "priority": "Choose a priority.",
    "depends_on": "Choose what this milestone depends on.",
}


def _required(value: Any, name: str) -> None:
    if value is None:
        raise ProblemError(
            422,
            ErrorCode.VALIDATION_FAILED,
            _REQUIRED.get(name, "Fill in every field, then save again."),
        )


def _milestone_out(row: MilestoneRow, goal: GoalRow, now: datetime, zone: str) -> MilestoneOut:
    overdue = (
        goal.status == GoalStatus.ACTIVE.value
        and MilestoneStatus(row.status) in OPEN
        and is_past(milestones.due_of(row), now, zone)
    )
    return MilestoneOut(milestone=milestones.as_milestone(row), overdue=overdue)


def _summary(
    session: Session, goal: GoalRow, now: datetime, zone: str
) -> tuple[GoalSummaryOut, list[MilestoneOut]]:
    shown = [
        _milestone_out(m, goal, now, zone)
        for m in store.goal_milestones(session, goal.id)
        if m.status != MilestoneStatus.OBSOLETE.value
    ]
    agreed = [m for m in shown if m.milestone.status is not MilestoneStatus.PROPOSED]
    summary = GoalSummaryOut(
        goal=store.as_goal(session, goal),
        overdue=goal.status == GoalStatus.ACTIVE.value and is_past(goal.target_date, now, zone),
        milestones_total=len(agreed),
        milestones_done=sum(m.milestone.status is MilestoneStatus.DONE for m in agreed),
        milestones_overdue=sum(m.overdue for m in agreed),
    )
    return summary, shown


def _detail(session: Session, goal: GoalRow, now: datetime) -> GoalDetailOut:
    zone = store.time_zone_of(session, goal.user_id)
    summary, shown = _summary(session, goal, now, zone)
    history = session.scalars(
        select(GoalEvent)
        .where(GoalEvent.goal_id == goal.id)
        .order_by(GoalEvent.seq.desc())
        .limit(HISTORY_LIMIT)
    )
    evidence = [_evidence_out(session, e, "supports") for e in store.evidence_ids(session, goal.id)]
    return GoalDetailOut(
        **dict(summary),
        milestones=shown,
        evidence=[e for e in evidence if e is not None],
        history=[
            GoalHistoryOut(
                id=h.id,
                event=h.event,
                milestone_id=h.milestone_id,
                before=h.before,
                after=h.after,
                actor=h.actor,
                at=h.created_at,
            )
            for h in history
        ],
    )


def _owned(session: Session, goal_id: UUID) -> GoalRow:
    goal = session.get(GoalRow, goal_id)  # RLS: another user's goal is not found
    if goal is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This goal doesn't exist or was deleted. Reload the page."
        )
    return goal


def _exists(session: Session, model: type[MilestoneRow | CheckpointRow], row_id: UUID) -> None:
    if session.get(model, row_id) is None:
        raise GoalNotFoundError(str(row_id))


# --- Goals --------------------------------------------------------------------------------------


@router.get("/goals", response_model=list[GoalSummaryOut])
def list_goals(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    status: Annotated[GoalStatus | Literal["open", "all"], Query()] = "open",
) -> list[GoalSummaryOut]:
    """The user's goals: ``open`` (all but completed and abandoned, the default), ``all``, or
    one status. Active first, then by due date."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        query = select(GoalRow)
        if status == "open":
            query = query.where(GoalRow.status.not_in(["completed", "abandoned"]))
        elif status != "all":
            query = query.where(GoalRow.status == status)
        query = query.order_by(
            case((GoalRow.status == "active", 0), else_=1),
            GoalRow.target_date.asc().nulls_last(),
            GoalRow.created_at,
            GoalRow.id,
        ).limit(LIST_LIMIT)
        zone = store.time_zone_of(session, ctx.user_id)
        return [_summary(session, g, now, zone)[0] for g in session.scalars(query)]


@router.post("/goals", status_code=201, response_model=GoalDetailOut, dependencies=[IdempotentDep])
def create_goal(
    body: GoalCreateIn, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, response: Response
) -> GoalDetailOut:
    """A new goal, as a draft: nothing is planned for it until the user confirms it."""
    now = clock.now()
    with _problems("goal"), tenant_transaction(engine, ctx.user_id) as session:
        goal = store.create_goal(session, user_id=ctx.user_id, now=now, **body.model_dump())
        out = _detail(session, goal, now)
    response.headers["ETag"] = _etag(out.goal.row_version)
    return out


@router.get("/goals/proposals", response_model=list[GoalProposalOut])
def list_goal_proposals(ctx: ConsentedDep, engine: EngineDep) -> list[GoalProposalOut]:
    """Goals found in the user's sources and not decided yet, with the text they came from."""
    out: list[GoalProposalOut] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        for offer in offers.offers(session):
            row = offer.proposal
            evidence = (
                _evidence_out(session, row.evidence_id, "supports") if row.evidence_id else None
            )
            if evidence is None:
                continue
            out.append(
                GoalProposalOut(
                    proposal_id=row.id,
                    title=offer.title,
                    description=offer.description,
                    target_date=offer.target_date,
                    confidence=row.confidence,
                    created_at=row.created_at,
                    evidence=evidence,
                )
            )
    return out


@router.post(
    "/goals/proposals/{proposal_id}/accept",
    response_model=GoalDetailOut,
    dependencies=[IdempotentDep],
)
def accept_goal_proposal(
    proposal_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    body: ProposalAcceptIn | None = None,
) -> GoalDetailOut:
    """Make the proposal a draft goal, with the user's edits. A goal the user already has under
    the same title gains the evidence instead. 409 when already decided."""
    now = clock.now()
    edits = body or ProposalAcceptIn()
    with _problems("goal proposal"), tenant_transaction(engine, ctx.user_id) as session:
        goal = offers.accept(session, proposal_id=proposal_id, now=now, **edits.model_dump())
        out = _detail(session, goal, now)
    response.headers["ETag"] = _etag(out.goal.row_version)
    return out


@router.post("/goals/proposals/{proposal_id}/reject", status_code=204, dependencies=[IdempotentDep])
def reject_goal_proposal(
    proposal_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> Response:
    """Not a goal of the user's; it is not offered again."""
    with _problems("goal proposal"), tenant_transaction(engine, ctx.user_id) as session:
        offers.reject(session, proposal_id=proposal_id, now=clock.now())
    return Response(status_code=204)


@router.get("/goals/{goal_id}", response_model=GoalDetailOut)
def get_goal(
    goal_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, response: Response
) -> GoalDetailOut:
    """The goal, its milestones, its evidence and its history (the latest 200 changes)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        out = _detail(session, _owned(session, goal_id), clock.now())
    response.headers["ETag"] = _etag(out.goal.row_version)
    return out


@router.put("/goals/{goal_id}", response_model=GoalDetailOut, dependencies=[IdempotentDep])
def update_goal(
    goal_id: UUID,
    body: GoalUpdateIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: IfMatch = None,
) -> GoalDetailOut:
    now = clock.now()
    fields = body.model_dump(exclude_unset=True)
    confirm = fields.pop("confirm_completion_condition", False)
    with _problems("goal"), tenant_transaction(engine, ctx.user_id) as session:
        _owned(session, goal_id)
        for name in ("title", "goal_type", "priority"):
            if name in fields:
                _required(fields[name], name)
        if not fields:
            raise ProblemError(
                422, ErrorCode.VALIDATION_FAILED, "Nothing changed, so there is nothing to save."
            )
        goal = store.edit_goal(
            session,
            goal_id=goal_id,
            changes=store.GoalChanges(fields, confirm_completion_condition=confirm),
            now=now,
            expected=_expected(if_match),
        )
        out = _detail(session, goal, now)
    response.headers["ETag"] = _etag(out.goal.row_version)
    return out


@router.delete("/goals/{goal_id}", status_code=204, dependencies=[IdempotentDep])
def delete_goal(
    goal_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    if_match: IfMatch = None,
) -> Response:
    """Remove a draft. 409 for any other goal: abandon it instead, and its history is kept."""
    with _problems("goal"), tenant_transaction(engine, ctx.user_id) as session:
        store.delete_draft(session, goal_id=goal_id, now=clock.now(), expected=_expected(if_match))
    return Response(status_code=204)


@router.post("/goals/{goal_id}/confirm", response_model=GoalDetailOut, dependencies=[IdempotentDep])
def confirm_goal(
    goal_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    body: GoalConfirmIn | None = None,
    if_match: IfMatch = None,
) -> GoalDetailOut:
    """The user confirms a draft or changed goal and its completion condition; it becomes
    active (REQ-4.13-02). 409 without a completion condition, or without
    ``confirm_completion_condition``."""
    now = clock.now()
    with _problems("goal"), tenant_transaction(engine, ctx.user_id) as session:
        goal = store.confirm_goal(
            session,
            goal_id=goal_id,
            confirm_completion_condition=bool(body and body.confirm_completion_condition),
            now=now,
            expected=_expected(if_match),
        )
        out = _detail(session, goal, now)
    response.headers["ETag"] = _etag(out.goal.row_version)
    return out


@router.post("/goals/{goal_id}/status", response_model=GoalDetailOut, dependencies=[IdempotentDep])
def change_goal_status(
    goal_id: UUID,
    body: GoalStatusIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: IfMatch = None,
) -> GoalDetailOut:
    """Pause, resume, complete, mark changed or abandon (409 for a move the lifecycle does not
    allow)."""
    now = clock.now()
    with _problems("goal"), tenant_transaction(engine, ctx.user_id) as session:
        _owned(session, goal_id)
        if body.status is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose a status.")
        goal = store.change_status(
            session,
            goal_id=goal_id,
            status=body.status,
            now=now,
            expected=_expected(if_match),
        )
        out = _detail(session, goal, now)
    response.headers["ETag"] = _etag(out.goal.row_version)
    return out


@router.post(
    "/goals/{goal_id}/check-in", response_model=GoalDetailOut, dependencies=[IdempotentDep]
)
def answer_goal_checkin(
    goal_id: UUID,
    body: CheckInAnswerIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: IfMatch = None,
) -> GoalDetailOut:
    """Answer a drift check-in (REQ-4.13-14): archive, adjust or re-commit. 409 for a goal that
    is neither active nor changed, or an option not offered for it (a changed goal cannot be
    archived from its check-in; abandon it by its status); 422 for an adjustment with nothing
    to change."""
    now = clock.now()
    fields = body.model_dump(exclude_unset=True)
    with _problems("goal"), tenant_transaction(engine, ctx.user_id) as session:
        _owned(session, goal_id)
        if body.option is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose an option.")
        adjustments = [
            drift.MilestoneAdjustment(
                milestone_id=item.milestone_id,
                fields=item.model_dump(exclude_unset=True, exclude={"milestone_id"}),
            )
            for item in body.milestones
        ]
        goal = drift.answer_checkin(
            session,
            goal_id=goal_id,
            option=body.option,
            now=now,
            target_date=fields.get("target_date", drift.UNSET),
            adjustments=adjustments,
            expected=_expected(if_match),
        )
        out = _detail(session, goal, now)
    response.headers["ETag"] = _etag(out.goal.row_version)
    return out


# --- Milestones ---------------------------------------------------------------------------------


@router.get("/goals/{goal_id}/milestones", response_model=list[MilestoneOut])
def list_milestones(
    goal_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> list[MilestoneOut]:
    """In order, without removed ones."""
    with tenant_transaction(engine, ctx.user_id) as session:
        goal = _owned(session, goal_id)
        zone = store.time_zone_of(session, ctx.user_id)
        return _summary(session, goal, clock.now(), zone)[1]


@router.post(
    "/goals/{goal_id}/milestones", response_model=MilestonesAddedOut, dependencies=[IdempotentDep]
)
def add_milestones(
    goal_id: UUID, body: MilestonesIn, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> MilestonesAddedOut:
    """Add milestones. The valid ones are created; each invalid one comes back in ``rejected``
    with its reasons: a dependency cycle, an unknown dependency, a date outside the goal's
    dates, an estimate that is not positive, a duplicate title (REQ-4.13-03)."""
    now = clock.now()
    drafts = [
        Draft(
            key=_key(m.ref) or f"#{i}",
            title=m.title,
            due=m.due,
            estimate_hours=m.estimate_hours,
            completion_condition=m.completion_condition,
            depends_on=tuple(_key(d) or "" for d in m.depends_on),
        )
        for i, m in enumerate(body.milestones, start=1)
    ]
    with _problems("goal"), tenant_transaction(engine, ctx.user_id) as session:
        added = milestones.add(session, goal_id=goal_id, drafts=drafts, now=now)
        goal = _owned(session, goal_id)
        zone = store.time_zone_of(session, ctx.user_id)
        return MilestonesAddedOut(
            created=[_milestone_out(m, goal, now, zone) for m in added.created],
            rejected=[
                RejectedMilestoneOut(
                    ref=r.draft.key,
                    title=r.draft.title,
                    reasons=[RejectionReasonOut(code=c, message=REASONS[c]) for c in r.reasons],
                )
                for r in added.rejected
            ],
        )


def _key(ref: str | None) -> str | None:
    """A milestone ID in its canonical form, so any spelling of it matches; else the ref."""
    if ref is None:
        return None
    try:
        return str(UUID(ref))
    except ValueError:
        return ref


def _changed_milestone(
    session: Session, row: MilestoneRow, user_id: UUID, now: datetime, response: Response
) -> MilestoneOut:
    zone = store.time_zone_of(session, user_id)
    response.headers["ETag"] = _etag(row.row_version)
    return _milestone_out(row, _owned(session, row.goal_id), now, zone)


@router.put("/milestones/{milestone_id}", response_model=MilestoneOut, dependencies=[IdempotentDep])
def update_milestone(
    milestone_id: UUID,
    body: MilestoneUpdateIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: IfMatch = None,
) -> MilestoneOut:
    """Change a milestone; checked like a new one (422 with the reason)."""
    now = clock.now()
    fields = body.model_dump(exclude_unset=True)
    with _problems("milestone"), tenant_transaction(engine, ctx.user_id) as session:
        _exists(session, MilestoneRow, milestone_id)
        if "depends_on" in fields:
            _required(fields["depends_on"], "depends_on")
        if not fields:
            raise ProblemError(
                422, ErrorCode.VALIDATION_FAILED, "Nothing changed, so there is nothing to save."
            )
        row = milestones.edit(
            session,
            milestone_id=milestone_id,
            changes=milestones.MilestoneChanges(fields),
            now=now,
            expected=_expected(if_match),
        )
        return _changed_milestone(session, row, ctx.user_id, now, response)


@router.post(
    "/milestones/{milestone_id}/confirm",
    response_model=MilestoneOut,
    dependencies=[IdempotentDep],
)
def confirm_milestone(
    milestone_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: IfMatch = None,
) -> MilestoneOut:
    """The user confirms a milestone the Planning Agent proposed (REQ-4.13-03)."""
    now = clock.now()
    with _problems("milestone"), tenant_transaction(engine, ctx.user_id) as session:
        row = milestones.confirm(
            session, milestone_id=milestone_id, now=now, expected=_expected(if_match)
        )
        return _changed_milestone(session, row, ctx.user_id, now, response)


@router.post(
    "/milestones/{milestone_id}/status", response_model=MilestoneOut, dependencies=[IdempotentDep]
)
def change_milestone_status(
    milestone_id: UUID,
    body: MilestoneStatusIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: IfMatch = None,
) -> MilestoneOut:
    """Start, finish, skip or reopen a milestone."""
    now = clock.now()
    with _problems("milestone"), tenant_transaction(engine, ctx.user_id) as session:
        _exists(session, MilestoneRow, milestone_id)
        if body.status is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose a status.")
        row = milestones.set_status(
            session,
            milestone_id=milestone_id,
            status=MilestoneStatus(body.status),
            now=now,
            expected=_expected(if_match),
        )
        return _changed_milestone(session, row, ctx.user_id, now, response)


@router.delete("/milestones/{milestone_id}", status_code=204, dependencies=[IdempotentDep])
def delete_milestone(
    milestone_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    if_match: IfMatch = None,
) -> Response:
    """Remove a milestone from its goal. Milestones that depended on it no longer do."""
    with _problems("milestone"), tenant_transaction(engine, ctx.user_id) as session:
        milestones.remove(
            session, milestone_id=milestone_id, now=clock.now(), expected=_expected(if_match)
        )
    return Response(status_code=204)


# --- Checkpoints --------------------------------------------------------------------------------


def _checkpoint_out(session: Session, row: CheckpointRow) -> CheckpointOut:
    milestone = session.get(MilestoneRow, row.milestone_id) if row.milestone_id else None
    return CheckpointOut(
        checkpoint=checkpoints.as_checkpoint(row),
        goal_title=_owned(session, row.goal_id).title,
        milestone_title=milestone.title if milestone else None,
    )


@router.get("/checkpoints", response_model=list[CheckpointOut])
def list_checkpoints(
    ctx: ConsentedDep,
    engine: EngineDep,
    status: Annotated[Literal["pending", "all"], Query()] = "pending",
    goal_id: Annotated[UUID | None, Query()] = None,
) -> list[CheckpointOut]:
    """Questions waiting for an answer, oldest first, or ``all``, newest first (up to 200)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        if goal_id is not None:
            _owned(session, goal_id)
        rows = checkpoints.listed(session, goal_id=goal_id, pending_only=status == "pending")
        return [_checkpoint_out(session, r) for r in rows]


@router.post(
    "/checkpoints/{checkpoint_id}", response_model=CheckpointOut, dependencies=[IdempotentDep]
)
def report_checkpoint(
    checkpoint_id: UUID,
    body: CheckpointReportIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
) -> CheckpointOut:
    """Answer done, partly, not done or skip (REQ-4.13-12). "Done" at a milestone's due date
    finishes the milestone. 409 when already answered."""
    now = clock.now()
    with _problems("checkpoint"), tenant_transaction(engine, ctx.user_id) as session:
        _exists(session, CheckpointRow, checkpoint_id)
        if body.report is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Say how it went.")
        row = checkpoints.report(
            session,
            checkpoint_id=checkpoint_id,
            answer=body.report,
            milestone_done=body.milestone_done,
            now=now,
        )
        return _checkpoint_out(session, row)
