"""Commitments (MVP2 7; SRS REQ-4.12-08, REQ-4.19-04, REQ-4.19-05; wireframes §13).

* ``GET /commitments?view=&status=`` — commitments with their owner, due date, state and the
  exact text they came from. ``view``: ``all`` (default), ``mine``, ``awaiting_others``,
  ``owner_unclear`` or ``not_mine``; ``status``: ``open`` (default), ``done``, ``cancelled`` or
  ``all``. Rejected commitments and those with no usable evidence are not listed.
* ``POST /commitments/{commitment_id}/confirm`` ``{owner_entity_id?, owner_is_me?, due?}`` — the
  confirmation point. An uncertain owner must be named (409 ``owner_required``): an owner is
  never assigned silently.
* ``POST /commitments/{commitment_id}/not-mine`` ``{owner_entity_id?}`` — not the user's; with an
  owner, tracked as "awaiting others".
* ``PATCH /commitments/{commitment_id}`` ``{status}`` — done, cancelled or open again.
* ``PUT /commitments/{commitment_id}/links`` ``{goal_id?, project_entity_id?, task_id?}`` — link it
  to a goal, a project and a task (MVP3 M3-18); a completed linked task settles it.
* ``DELETE /commitments/{commitment_id}`` — the user's Delete: no longer listed, briefed or
  reminded of.

Each commitment says what its status rests on (``status_evidence``: ``task_completed``,
``reply_sent`` or ``user_mark``) and is labelled a demonstration workflow (BR-11).

Every write accepts ``Idempotency-Key`` and ``If-Match`` (the commitment's ``row_version``; 412
on a mismatch). Foreign or unknown IDs are 404 (RLS). None of these routes contacts anyone:
"awaiting others" records the user's view only, and no reminder is made for a commitment whose
owner is unconfirmed or someone else (``commitments/views.py``).
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Header, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.routes_memory import (
    EntityOut,
    EvidenceOut,
    _entity_out,
    _etag,
    _evidence_out,
    _expected,
)
from autonoetic.commitments import actions, views
from autonoetic.commitments import evidence as status_evidence
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Commitment, CommitmentEvidence, Entity
from autonoetic.identity.features import canonical_id
from autonoetic.memory.entities import self_entity

router = APIRouter(prefix="/api/v1/commitments")

View = Literal["all", "mine", "awaiting_others", "owner_unclear", "not_mine"]
StatusFilter = Literal["open", "done", "cancelled", "all"]
LIST_LIMIT = 500


class CommitmentView(BaseModel):
    id: UUID
    description: str
    state: views.State
    owner: EntityOut | None
    owner_confidence: float
    owner_confirmed: bool
    uncertain: bool
    counterparty: EntityOut | None
    due_at: datetime | None
    due_date: str | None
    due_precision: str
    due_confirmed: bool
    status: str
    confirmation: str
    reminders: bool  # whether a reminder may ever be made for it (REQ-4.19-05)
    owner_choices: list[EntityOut]  # the people offered in "Who owns this?" (the user first)
    evidence: list[EvidenceOut]
    goal_id: UUID | None = None
    project_entity_id: UUID | None = None
    task_id: UUID | None = None
    status_set_by: str = "extraction"  # extraction | user | evidence
    status_evidence: str | None = None  # task_completed | reply_sent | user_mark
    demonstration: bool = True  # a demonstration workflow (BR-11)
    row_version: int


class CommitmentLinksIn(BaseModel):
    goal_id: UUID | None = None
    project_entity_id: UUID | None = None
    task_id: UUID | None = None


class CommitmentConfirmIn(BaseModel):
    owner_entity_id: UUID | None = None
    owner_is_me: bool = False
    due: Annotated[str, Field(min_length=1, max_length=100)] | None = None


class CommitmentNotMineIn(BaseModel):
    owner_entity_id: UUID | None = None


class CommitmentStatusIn(BaseModel):
    # Optional so that an unknown or foreign commitment is a 404 before the body is checked.
    status: Literal["open", "done", "cancelled"] | None = None


def _entity(session: Session, entity_id: UUID | None) -> Entity | None:
    return session.get(Entity, canonical_id(session, entity_id)) if entity_id else None


def _view(session: Session, commitment: Commitment, me: Entity | None) -> CommitmentView | None:
    evidence_rows = session.execute(
        select(CommitmentEvidence.evidence_id, CommitmentEvidence.role).where(
            CommitmentEvidence.commitment_id == commitment.id
        )
    ).all()
    evidence = [e for e in (_evidence_out(session, eid, role) for eid, role in evidence_rows) if e]
    if not evidence:
        return None
    owner = _entity(session, commitment.owner_entity_id)
    counterparty = _entity(session, commitment.counterparty_entity_id)
    owner_is_self = owner is not None and owner.is_self
    choices: list[Entity] = [me] if me is not None else []
    for candidate in (owner, counterparty):
        if (
            candidate is not None
            and candidate.entity_type == "person"
            and candidate.id not in {c.id for c in choices}
        ):
            choices.append(candidate)
    return CommitmentView(
        id=commitment.id,
        description=commitment.description,
        state=views.state(commitment, owner_is_self),
        owner=_entity_out(owner),
        owner_confidence=commitment.owner_confidence,
        owner_confirmed=commitment.owner_confirmed_at is not None,
        uncertain=commitment.uncertain,
        counterparty=_entity_out(counterparty),
        due_at=commitment.due_at,
        due_date=commitment.due_date.isoformat() if commitment.due_date else None,
        due_precision=commitment.due_precision,
        due_confirmed=commitment.due_confirmed_at is not None,
        status=commitment.status,
        confirmation=commitment.confirmation,
        reminders=views.reminder_allowed(commitment, owner_is_self),
        owner_choices=[e for e in (_entity_out(c) for c in choices) if e is not None],
        evidence=evidence,
        goal_id=commitment.goal_id,
        project_entity_id=commitment.project_entity_id,
        task_id=commitment.task_id,
        status_set_by=commitment.status_set_by,
        status_evidence=commitment.status_evidence,
        row_version=commitment.row_version,
    )


@router.get("", response_model=list[CommitmentView])
def list_commitments(
    ctx: ConsentedDep,
    engine: EngineDep,
    view: Annotated[View, Query()] = "all",
    status: Annotated[StatusFilter, Query()] = "open",
) -> list[CommitmentView]:
    out: list[CommitmentView] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        me = session.scalar(select(Entity).where(Entity.is_self))
        query = select(Commitment).where(Commitment.confirmation != "rejected")
        if status != "all":
            query = query.where(Commitment.status == status)
        for commitment in session.scalars(
            query.order_by(Commitment.created_at, Commitment.id).limit(LIST_LIMIT)
        ):
            shown = _view(session, commitment, me)
            if shown is not None and view in ("all", shown.state):
                out.append(shown)
    return out


def _run(
    engine: EngineDep,
    ctx: ConsentedDep,
    clock: ClockDep,
    commitment_id: UUID,
    response: Response,
    if_match: str | None,
    act: "actions.Action",
) -> CommitmentView:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        try:
            commitment = actions.locked(session, commitment_id)
            act(session, commitment, now, _expected(if_match))
        except actions.CommitmentNotFoundError as exc:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This commitment doesn't exist or was deleted. Reload the page.",
            ) from exc
        except actions.StaleCommitmentError as exc:
            raise ProblemError(
                412, ErrorCode.PRECONDITION_FAILED, "the commitment changed; reload it"
            ) from exc
        except actions.OwnerRequiredError as exc:
            raise ProblemError(
                409,
                ErrorCode.CONFLICT,
                "owner_required: Say who owns this commitment, then save again.",
            ) from exc
        except actions.UnknownOwnerError as exc:
            raise ProblemError(
                422,
                ErrorCode.VALIDATION_FAILED,
                "That person isn't in your People. Choose someone from the list.",
            ) from exc
        except status_evidence.UnknownLinkError as exc:
            raise ProblemError(
                422, ErrorCode.VALIDATION_FAILED, f"That {exc} isn't one of yours. Choose another."
            ) from exc
        except actions.UnreadableDueError as exc:
            raise ProblemError(
                422,
                ErrorCode.VALIDATION_FAILED,
                "Autonoetic couldn't read that due date. Enter a date, for example 8 Jan 2027.",
            ) from exc
        shown = _view(session, commitment, self_entity(session, ctx.user_id, now))
    if shown is None:
        raise ProblemError(
            404,
            ErrorCode.NOT_FOUND,
            "This commitment doesn't exist or was deleted. Reload the page.",
        )
    response.headers["ETag"] = _etag(shown.row_version)
    return shown


@router.post(
    "/{commitment_id}/confirm", response_model=CommitmentView, dependencies=[IdempotentDep]
)
def confirm_commitment(
    commitment_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    body: CommitmentConfirmIn | None = None,
    if_match: Annotated[str | None, Header()] = None,
) -> CommitmentView:
    """Confirm the owner (and the due date). 409 when the owner is uncertain and none is named;
    422 for someone who isn't one of the user's people or a due date that can't be read."""
    data = body or CommitmentConfirmIn()

    def act(session: Session, c: Commitment, now: datetime, expected: int | None) -> None:
        actions.confirm(
            session,
            user_id=ctx.user_id,
            commitment=c,
            now=now,
            owner_entity_id=data.owner_entity_id,
            owner_is_me=data.owner_is_me,
            due=data.due,
            expected_row_version=expected,
        )

    return _run(engine, ctx, clock, commitment_id, response, if_match, act)


@router.post(
    "/{commitment_id}/not-mine", response_model=CommitmentView, dependencies=[IdempotentDep]
)
def not_mine(
    commitment_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    body: CommitmentNotMineIn | None = None,
    if_match: Annotated[str | None, Header()] = None,
) -> CommitmentView:
    """Not the user's commitment. With ``owner_entity_id`` that person owns it ("awaiting
    others"); nobody is contacted."""
    data = body or CommitmentNotMineIn()

    def act(session: Session, c: Commitment, now: datetime, expected: int | None) -> None:
        actions.not_mine(
            session,
            user_id=ctx.user_id,
            commitment=c,
            now=now,
            owner_entity_id=data.owner_entity_id,
            expected_row_version=expected,
        )

    return _run(engine, ctx, clock, commitment_id, response, if_match, act)


@router.patch("/{commitment_id}", response_model=CommitmentView, dependencies=[IdempotentDep])
def set_status(
    commitment_id: UUID,
    body: CommitmentStatusIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
) -> CommitmentView:
    """Mark done, cancelled or open again; later evidence never changes it back."""

    def act(session: Session, c: Commitment, now: datetime, expected: int | None) -> None:
        if body.status is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose a status.")
        actions.set_status(
            session,
            user_id=ctx.user_id,
            commitment=c,
            status=body.status,
            now=now,
            expected_row_version=expected,
        )

    return _run(engine, ctx, clock, commitment_id, response, if_match, act)


@router.put("/{commitment_id}/links", response_model=CommitmentView, dependencies=[IdempotentDep])
def link_commitment(
    commitment_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    body: CommitmentLinksIn | None = None,
    if_match: Annotated[str | None, Header()] = None,
) -> CommitmentView:
    """Link it to a goal, a project (an entity of type project) and a task; ``null`` clears a
    link. A task resting on a goal links that goal too unless one is given. 422 for a goal,
    project or task that isn't the user's."""
    data = body or CommitmentLinksIn()

    def act(session: Session, c: Commitment, now: datetime, expected: int | None) -> None:
        if expected is not None and expected != c.row_version:
            raise actions.StaleCommitmentError(str(c.id))
        status_evidence.link(
            session,
            commitment=c,
            now=now,
            goal_id=data.goal_id,
            project_entity_id=data.project_entity_id,
            task_id=data.task_id,
        )

    return _run(engine, ctx, clock, commitment_id, response, if_match, act)


@router.delete("/{commitment_id}", status_code=204, dependencies=[IdempotentDep])
def delete_commitment(
    commitment_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    if_match: Annotated[str | None, Header()] = None,
) -> Response:
    """Delete it: no longer listed, briefed or reminded of. Nobody is told."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        try:
            commitment = actions.locked(session, commitment_id)
            actions.delete(
                session,
                user_id=ctx.user_id,
                commitment=commitment,
                now=now,
                expected_row_version=_expected(if_match),
            )
        except actions.CommitmentNotFoundError as exc:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This commitment doesn't exist or was deleted. Reload the page.",
            ) from exc
        except actions.StaleCommitmentError as exc:
            raise ProblemError(
                412, ErrorCode.PRECONDITION_FAILED, "the commitment changed; reload it"
            ) from exc
    return Response(status_code=204)
