"""Conflicts: contradiction review (MVP2 7; SRS REQ-4.11-07, REQ-4.19-03; wireframes §12).

* ``GET /conflicts?status=`` — one card per fact whose values disagreed, built from its latest
  conflict group: ``{cards, open_count, resolved_count}``. ``status``: ``open``, ``resolved``
  or omitted for both (open first).
* ``GET /conflicts/{conflict_id}`` — one card (the ID is the conflict group's).
* ``POST /conflicts/{conflict_id}/resolve`` ``{choice: keep | choose | both_wrong, version_id?,
  value?, note?}`` — the answer becomes a user correction (a user-confirmed version; every other
  version is kept as superseded). Returns the fact's card as it is now, with
  ``undo_correction_id``: ``POST /memory/corrections/{id}/undo`` undoes it within ten minutes.
  409 when a newer episode replaced the card, or the choice isn't possible (keep with no
  current value, a version that isn't on the card); 422 a missing choice or value; 412 an
  ``If-Match`` that isn't the card's ``row_version``.

Foreign or unknown IDs are 404 (RLS), like every other route.
"""

from typing import Annotated, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Header, Query, Response
from pydantic import BaseModel, Field

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.routes_memory import _etag, _expected
from autonoetic.conflicts import cards, resolve
from autonoetic.conflicts.cards import ConflictCard
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ConflictGroup

router = APIRouter(prefix="/api/v1/conflicts")


class ConflictListOut(BaseModel):
    cards: list[ConflictCard]
    open_count: int
    resolved_count: int


class ConflictResolveIn(BaseModel):
    # Optional so that an unknown or foreign card is a 404 before the body is checked.
    choice: Literal["keep", "choose", "both_wrong"] | None = None
    version_id: UUID | None = None  # for choose
    value: Annotated[str, Field(min_length=1, max_length=500)] | None = None  # for both_wrong
    note: Annotated[str, Field(max_length=300)] | None = None


@router.get("", response_model=ConflictListOut)
def list_conflicts(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    status: Annotated[Literal["open", "resolved"] | None, Query()] = None,
) -> ConflictListOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        every = cards.cards(session, clock.now())
    shown = [c for c in every if status is None or c.status == status]
    return ConflictListOut(
        cards=shown,
        open_count=sum(1 for c in every if c.status == "open"),
        resolved_count=sum(1 for c in every if c.status == "resolved"),
    )


@router.get("/{conflict_id}", response_model=ConflictCard)
def get_conflict(
    conflict_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, response: Response
) -> ConflictCard:
    with tenant_transaction(engine, ctx.user_id) as session:
        found = cards.card(session, conflict_id, clock.now())
    if found is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This conflict doesn't exist or was deleted. Reload the page."
        )
    response.headers["ETag"] = _etag(found.row_version)
    return found


@router.post("/{conflict_id}/resolve", response_model=ConflictCard, dependencies=[IdempotentDep])
def resolve_conflict(
    conflict_id: UUID,
    body: ConflictResolveIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
) -> ConflictCard:
    """Keep, choose other or mark both wrong: the choice becomes a user correction."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        group = session.get(ConflictGroup, conflict_id)
        if group is None:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This conflict doesn't exist or was deleted. Reload the page.",
            )
        if body.choice is None:
            raise ProblemError(
                422, ErrorCode.VALIDATION_FAILED, "Choose how to settle this conflict."
            )
        if body.choice == "both_wrong" and body.value is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Enter the value that is right.")
        if body.choice == "choose" and body.version_id is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose the value that is right.")
        try:
            row = resolve.resolve(
                session,
                user_id=ctx.user_id,
                group_id=conflict_id,
                choice=body.choice,
                now=now,
                version_id=body.version_id,
                value=body.value,
                note=body.note,
                expected_row_version=_expected(if_match),
            )
        except resolve.CardNotFoundError as exc:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This conflict doesn't exist or was deleted. Reload the page.",
            ) from exc
        except resolve.StaleCardError as exc:
            raise ProblemError(
                412, ErrorCode.PRECONDITION_FAILED, "the fact changed; reload the card"
            ) from exc
        except resolve.CardSupersededError as exc:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "a newer conflict replaced this card; reload it"
            ) from exc
        except resolve.InvalidChoiceError as exc:
            raise ProblemError(409, ErrorCode.CONFLICT, str(exc)) from exc
        latest = cards.latest_group_id(session, row.fact_id)
        found = cards.card(session, latest, now) if latest is not None else None
    if found is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This conflict doesn't exist or was deleted. Reload the page."
        )
    response.headers["ETag"] = _etag(found.row_version)
    return found
