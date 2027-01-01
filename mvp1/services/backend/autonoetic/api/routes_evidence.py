"""The evidence inspector (MVP1 8): one cited item, fetched when opened.

``GET /evidence/{kind}/{ref}`` returns the document text around the cited span with the exact
span marked (``highlight_start``..``highlight_end``), a fact with the spans that support it, or
a calendar event. An item that was deleted or became ineligible since the answer is a 404
("no longer available"): the old text is never shown. Earlier document versions remain
viewable, marked as not current, because history answers cite them.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.answers.labels import Label, labels
from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction

router = APIRouter(prefix="/api/v1")
MAX_TEXT = 6000  # characters of context around the span


class InspectedSpanOut(BaseModel):
    document_id: UUID
    title: str
    version_no: int
    is_current_version: bool
    added_at: datetime
    page: int | None
    text: str
    highlight_start: int
    highlight_end: int


EvidenceKind = Literal["chunk", "fact_version", "calendar_event", "commitment", "goal"]


class InspectedEvidenceOut(BaseModel):
    kind: EvidenceKind
    ref: UUID
    # observation, asserted_fact, inference, preference or prediction, with uncertainty,
    # conflict and stale markers (REQ-4.10-03; autonoetic.answers.labels)
    info_type: str | None = None
    markers: list[str] = []
    statement: str | None = None  # facts and events
    claim_status: str | None = None
    verification: str | None = None
    source_authority: str | None = None
    spans: list[InspectedSpanOut] = []
    calendar: str | None = None
    starts: str | None = None
    ends: str | None = None
    location: str | None = None
    event_status: str | None = None
    # A commitment's or goal's status and due or target date (R5; REQ-4.9-03).
    status: str | None = None
    due: str | None = None


GONE = "This evidence is no longer available."


def _version_text(session: Session, version_id: UUID) -> str:
    """The version's text rebuilt from its chunks (offsets are canonical text offsets)."""
    parts = session.execute(
        text(
            "SELECT char_start, text FROM chunks WHERE document_version_id = :v ORDER BY char_start"
        ),
        {"v": version_id},
    ).all()
    document = ""
    for start, body in parts:
        if start > len(document):
            document += "\n" * (start - len(document))  # the separator between blocks
        if start + len(body) > len(document):
            document += body[len(document) - start :]
    return document


def _span(
    session: Session, chunk_id: UUID, start: int | None = None, end: int | None = None
) -> InspectedSpanOut:
    row = session.execute(
        text(
            "SELECT c.document_version_id, c.char_start, c.char_end, c.page, i.id, i.title,"
            " v.version_no, v.created_at, document_version_is_current(v.id)"
            " FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
            " JOIN source_items i ON i.id = v.source_item_id WHERE c.id = :c"
        ),
        {"c": chunk_id},
    ).one()
    version_id, chunk_start, chunk_end, page, item_id, title, version_no, added_at, current = row
    low = chunk_start + (start or 0)
    high = chunk_start + end if end is not None else chunk_end
    document = _version_text(session, version_id)
    window_start = max(0, low - MAX_TEXT // 2)
    window = document[window_start : window_start + MAX_TEXT]
    return InspectedSpanOut(
        document_id=item_id,
        title=title,
        version_no=version_no,
        is_current_version=bool(current),
        added_at=added_at,
        page=page,
        text=window,
        highlight_start=low - window_start,
        highlight_end=min(high, window_start + len(window)) - window_start,
    )


def _eligible(session: Session, kind: str, ref: UUID, now: datetime) -> bool:
    return bool(
        session.execute(
            text("SELECT retrieval_eligible(:k, :r, 'chat', true, :t)"),
            {"k": kind, "r": ref, "t": now},
        ).scalar_one()
    )


@router.get("/evidence/{evidence_kind}/{evidence_ref}", response_model=InspectedEvidenceOut)
def get_evidence(
    evidence_kind: EvidenceKind,
    evidence_ref: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
) -> InspectedEvidenceOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        if not _eligible(session, evidence_kind, evidence_ref, clock.now()):
            raise ProblemError(404, ErrorCode.NOT_FOUND, GONE)
        label = labels(session, [(evidence_kind, evidence_ref)], clock.now()).get(
            (evidence_kind, evidence_ref), Label(None)
        )
        kind_of = {"info_type": label.info_type, "markers": list(label.markers)}
        if evidence_kind == "chunk":
            return InspectedEvidenceOut(
                kind="chunk", ref=evidence_ref, spans=[_span(session, evidence_ref)], **kind_of
            )
        if evidence_kind == "fact_version":
            fact = session.execute(
                text(
                    "SELECT e.display_name, coalesce(f.qualifier_key, ''), f.predicate,"
                    " v.value_display,"
                    " v.claim_status, v.verification, v.source_authority FROM fact_versions v"
                    " JOIN facts f ON f.id = v.fact_id JOIN entities e ON e.id ="
                    " entity_canonical_id(f.subject_entity_id)"
                    " WHERE v.id = :v"
                ),
                {"v": evidence_ref},
            ).one()
            subject, qualifier, predicate, value, status, verification, authority = fact
            about = " ".join(p for p in (subject, qualifier, predicate.replace("_", " ")) if p)
            spans = [
                _span(session, r[0], r[1], r[2])
                for r in session.execute(
                    text(
                        "SELECT e.chunk_id, e.span_start, e.span_end FROM fact_version_evidence fe"
                        " JOIN evidence e ON e.id = fe.evidence_id JOIN source_items i ON i.id ="
                        " e.source_item_id"
                        " WHERE fe.fact_version_id = :v AND fe.role = 'supports' AND i.status ="
                        " 'active'"
                    ),
                    {"v": evidence_ref},
                )
            ]
            return InspectedEvidenceOut(
                kind="fact_version",
                ref=evidence_ref,
                statement=f"{about}: {value}",
                claim_status=status,
                verification=verification,
                source_authority=authority,
                spans=spans,
                **kind_of,
            )
        if evidence_kind in ("commitment", "goal"):
            return _plan_item(session, evidence_kind, evidence_ref, kind_of)
        event = session.execute(
            text(
                "SELECT coalesce(e.title, ''), s.display_name, coalesce(e.start_at::text,"
                " e.start_date::text),"
                " coalesce(e.end_at::text, e.end_date::text), e.location, e.status FROM"
                " calendar_events e"
                " JOIN sources s ON s.id = e.source_id WHERE e.id = :e"
            ),
            {"e": evidence_ref},
        ).one()
        title, calendar, starts, ends, location, status = event
        return InspectedEvidenceOut(
            kind="calendar_event",
            ref=evidence_ref,
            statement=title,
            calendar=calendar,
            starts=starts,
            ends=ends,
            location=location,
            event_status=status,
            **kind_of,
        )


# A commitment's or goal's supporting spans: its evidence in active items (migration 0061 has
# already checked it may be used).
_PLAN_SPANS = {
    "commitment": (
        "SELECT e.chunk_id, e.span_start, e.span_end FROM commitment_evidence l"
        " JOIN evidence e ON e.id = l.evidence_id JOIN source_items i ON i.id = e.source_item_id"
        " WHERE l.commitment_id = :r AND l.role = 'supports' AND i.status = 'active'"
        " AND e.chunk_id IS NOT NULL ORDER BY e.id"
    ),
    "goal": (
        "SELECT e.chunk_id, e.span_start, e.span_end FROM goal_evidence l"
        " JOIN evidence e ON e.id = l.evidence_id JOIN source_items i ON i.id = e.source_item_id"
        " WHERE l.goal_id = :r AND i.status = 'active' AND e.chunk_id IS NOT NULL ORDER BY e.id"
    ),
}


def _plan_item(
    session: Session, kind: Literal["commitment", "goal"], ref: UUID, kind_of: dict[str, Any]
) -> InspectedEvidenceOut:
    """A commitment or goal as evidence: what it states, its status and date, and its spans."""
    if kind == "commitment":
        statement, status, due = session.execute(
            text(
                "SELECT description, status, coalesce(due_at::text, due_date::text)"
                " FROM commitments WHERE id = :r"
            ),
            {"r": ref},
        ).one()
    else:
        statement, status, due = session.execute(
            text("SELECT title, status, target_date::text FROM goals WHERE id = :r"), {"r": ref}
        ).one()
    spans = [
        _span(session, r[0], r[1], r[2])
        for r in session.execute(text(_PLAN_SPANS[kind]), {"r": ref})
    ]
    return InspectedEvidenceOut(
        kind=kind,
        ref=ref,
        statement=statement,
        status=status,
        due=due,
        spans=spans,
        **kind_of,
    )
