"""Meeting briefs (MVP2 8; SRS REQ-4.12-01 to REQ-4.12-17; wireframes §14).

* ``GET /briefs`` — the user's briefs, newest first: live ones and the outdated ones they
  replaced (for "Outdated — regenerate").
* ``POST /briefs`` ``{event_id?, project_id?}`` — "Prepare me": runs the brief pipeline now
  (interactive limits) and returns the stored brief (201). A live brief for the same event is
  marked outdated and points at the new one. 404 for an unknown, cancelled or unusable event or
  project; 409 ``no_allowed_sources`` when no source may be used for meeting preparation.
* ``GET /briefs/{brief_id}`` — one brief as ``MeetingBrief`` v1 with its citations. Every
  evidence ID is checked again: items citing something no longer usable are not shown and the
  brief becomes ``outdated``. Opening a brief marks it viewed.
* ``POST /briefs/{brief_id}/feedback`` ``{kind, section?, rating?, evidence_id?, relevant?,
  convincing?, note?}`` — section usefulness (1–5), citation relevance, convincing or not, and
  "something is missing" (step 12). Append-only.

Rate limits (SEC-08): ``POST /briefs`` is the ``brief`` class (a pipeline run, with model
calls), feedback is ``feedback``, reads are ``default``. Writes need ``Idempotency-Key``.
Foreign or unknown IDs are 404 (RLS) before the body is checked.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from autonoetic_contracts.briefs import MeetingBrief
from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from autonoetic.agents.limits import RunMode
from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.briefs import store
from autonoetic.briefs.pipeline import BriefRefusedError, prepare_brief
from autonoetic.briefs.resolve import EventNotFoundError, ProjectNotFoundError
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import BriefItemEvidence, MeetingBriefRow
from autonoetic.llm_gateway import LlmGateway

router = APIRouter(prefix="/api/v1/briefs")
LIST_LIMIT = 100


class BriefSummary(BaseModel):
    id: UUID
    title: str
    calendar_event_id: UUID | None
    project_entity_id: UUID | None
    event_start_at: datetime | None
    status: str
    generation_mode: str
    trigger: str
    generated_at: datetime
    deliver_at: datetime | None
    outdated_reason: str | None
    replaced_by: UUID | None


class BriefCitationOut(BaseModel):
    evidence_id: UUID
    kind: Literal["chunk", "fact_version", "calendar_event"]
    label: str  # the source item's title (or the event's)
    history: bool


class FeedbackSummaryOut(BaseModel):
    section_ratings: dict[str, int]
    citations: dict[UUID, bool]
    convincing: bool | None
    missing_reports: int


class BriefOut(BaseModel):
    brief: MeetingBrief
    title: str
    event_start_at: datetime | None
    deliver_at: datetime | None
    outdated_reason: str | None
    replaced_by: UUID | None
    window_start: datetime
    citations: list[BriefCitationOut]
    feedback: FeedbackSummaryOut


class BriefCreateIn(BaseModel):
    event_id: UUID | None = None
    project_id: UUID | None = None


class BriefFeedbackIn(BaseModel):
    # Optional so that an unknown or foreign brief is a 404 before the body is checked.
    kind: Literal["section_usefulness", "citation_relevance", "convincing", "missing"] | None = None
    section: str | None = None
    rating: int | None = None
    evidence_id: UUID | None = None
    relevant: bool | None = None
    convincing: bool | None = None
    note: Annotated[str, Field(max_length=1000)] | None = None


class BriefFeedbackOut(BaseModel):
    id: UUID
    kind: str
    created_at: datetime


def _title(session: Session, row: MeetingBriefRow) -> str:
    if row.calendar_event_id is not None:
        found = session.execute(
            text("SELECT title FROM calendar_events WHERE id = :e"), {"e": row.calendar_event_id}
        ).scalar()
        if found:
            return str(found)
    if row.project_entity_id is not None:
        found = session.execute(
            text("SELECT display_name FROM entities WHERE id = :p"), {"p": row.project_entity_id}
        ).scalar()
        if found:
            return str(found)
    return "Meeting brief"


def _summary(session: Session, row: MeetingBriefRow) -> BriefSummary:
    return BriefSummary(
        id=row.id,
        title=_title(session, row),
        calendar_event_id=row.calendar_event_id,
        project_entity_id=row.project_entity_id,
        event_start_at=row.event_start_at,
        status=row.status,
        generation_mode=row.generation_mode,
        trigger=row.trigger,
        generated_at=row.generated_at,
        deliver_at=row.deliver_at,
        outdated_reason=row.outdated_reason,
        replaced_by=row.replaced_by,
    )


def _gateway(request: Request) -> LlmGateway:
    gateway: LlmGateway = request.app.state.brief_gateway()
    return gateway


@router.get("", response_model=list[BriefSummary])
def list_briefs(ctx: ConsentedDep, engine: EngineDep) -> list[BriefSummary]:
    with tenant_transaction(engine, ctx.user_id) as session:
        rows = session.scalars(
            select(MeetingBriefRow)
            .order_by(MeetingBriefRow.generated_at.desc(), MeetingBriefRow.id.desc())
            .limit(LIST_LIMIT)
        ).all()
        return [_summary(session, row) for row in rows]


def _out(engine: EngineDep, user_id: UUID, brief_id: UUID, now: datetime, view: bool) -> BriefOut:
    with tenant_transaction(engine, user_id) as session:
        row = session.get(MeetingBriefRow, brief_id, with_for_update=True)
        if row is None:  # RLS: another user's brief is simply not found
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This brief doesn't exist or was deleted. Reload the page.",
            )
        if view:
            store.mark_viewed(row, now)
            session.flush()
        brief = store.load(session, brief_id, now)
        shown = brief.evidence_ids()
        evidence = session.scalars(
            select(BriefItemEvidence).where(BriefItemEvidence.brief_id == brief_id)
        ).all()
        titles: dict[UUID, str] = {}
        items = sorted({e.source_item_id for e in evidence if e.source_item_id}, key=str)
        if items:
            titles = {
                r[0]: r[1] or "Untitled"
                for r in session.execute(
                    text("SELECT id, title FROM source_items WHERE id = ANY(:ids)"), {"ids": items}
                )
            }
        citations: dict[UUID, BriefCitationOut] = {}
        for e in evidence:
            if e.evidence_ref in shown and e.evidence_ref not in citations:
                citations[e.evidence_ref] = BriefCitationOut(
                    evidence_id=e.evidence_ref,
                    kind=e.evidence_kind,
                    label=titles.get(e.source_item_id, "Source") if e.source_item_id else "Source",
                    history=e.history,
                )
        summary = store.feedback_summary(session, brief_id)
        return BriefOut(
            brief=brief,
            title=_title(session, row),
            event_start_at=row.event_start_at,
            deliver_at=row.deliver_at,
            outdated_reason=row.outdated_reason,
            replaced_by=row.replaced_by,
            window_start=row.window_start,
            citations=sorted(citations.values(), key=lambda c: str(c.evidence_id)),
            feedback=FeedbackSummaryOut(
                section_ratings=summary.section_ratings,
                citations=summary.citations,
                convincing=summary.convincing,
                missing_reports=summary.missing_reports,
            ),
        )


@router.post("", response_model=BriefOut, status_code=201, dependencies=[IdempotentDep])
def create_brief(
    body: BriefCreateIn,
    request: Request,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
) -> BriefOut:
    """Prepare me: make a brief for a calendar event, a project or both, now."""
    if body.event_id is None and body.project_id is None:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "name an event or a project")
    try:
        outcome = prepare_brief(
            engine,
            _gateway(request),
            clock,
            ctx,
            event_id=body.event_id,
            project_id=body.project_id,
            mode=RunMode.INTERACTIVE,
            trigger="user",
            prompt_version=request.app.state.settings.brief_prompt_version,
        )
    except EventNotFoundError as exc:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This event doesn't exist or was deleted. Reload the page."
        ) from exc
    except ProjectNotFoundError as exc:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This project doesn't exist or was deleted. Reload the page."
        ) from exc
    except BriefRefusedError as exc:
        raise ProblemError(
            409,
            ErrorCode.CONFLICT,
            "no_allowed_sources: no source may be used for meeting preparation; allow one in "
            "Sources",
        ) from exc
    return _out(engine, ctx.user_id, outcome.brief_id, clock.now(), view=False)


@router.get("/{brief_id}", response_model=BriefOut)
def get_brief(
    brief_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, response: Response
) -> BriefOut:
    out = _out(engine, ctx.user_id, brief_id, clock.now(), view=True)
    response.headers["Cache-Control"] = "no-store"
    return out


@router.post(
    "/{brief_id}/feedback",
    response_model=BriefFeedbackOut,
    status_code=201,
    dependencies=[IdempotentDep],
)
def brief_feedback(
    brief_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: BriefFeedbackIn | None = None,
) -> BriefFeedbackOut:
    """Step 12: feedback on a brief, a section or a citation."""
    data = body or BriefFeedbackIn()
    with tenant_transaction(engine, ctx.user_id) as session:
        row = session.get(MeetingBriefRow, brief_id)
        if row is None:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This brief doesn't exist or was deleted. Reload the page.",
            )
        try:
            saved = store.add_feedback(
                session,
                row,
                kind=data.kind,
                section=data.section,
                rating=data.rating,
                evidence_id=data.evidence_id,
                relevant=data.relevant,
                convincing=data.convincing,
                note=data.note,
                now=clock.now(),
            )
        except store.FeedbackError as exc:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, str(exc)) from exc
        return BriefFeedbackOut(id=saved.id, kind=saved.kind, created_at=saved.created_at)
