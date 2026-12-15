"""Stored briefs: write, read, outdate, feedback and deletion (REQ-4.12-02, -16, -17).

* :func:`save` writes a brief, its items and every evidence ID with its kind, after retiring
  the live brief for the same event (or project) as ``outdated`` and pointing it at the new one.
  A transaction-scoped advisory lock per event keeps two "Prepare me" presses from racing.
* :func:`load` serves a stored brief as ``MeetingBrief`` v1. Every evidence ID is checked again
  for the planning purpose: an item citing something that may no longer be used is not shown,
  and the brief is marked ``outdated`` (``evidence_unavailable``), so it is regenerated rather
  than trusted.
* :func:`mark_outdated` is how the world state's dependents hook, the change trigger and
  deletion retire a brief; :func:`briefs_citing` finds them.
* :func:`add_feedback` records section usefulness, citation relevance, convincing and
  something missing (append-only); :func:`feedback_summary` gives the latest of each.
* Deletion (:func:`redact_item`): every item citing a deleted source item is deleted with its
  evidence rows and the brief is marked outdated; :func:`brief_residue` counts what still cites
  the item (E12).
"""

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from autonoetic_contracts.briefs import (
    BriefChange,
    BriefCommitment,
    BriefConfidence,
    BriefDeadline,
    BriefParticipant,
    BriefQuestion,
    BriefSlot,
    BriefStatus,
    CitedText,
    DocumentToReview,
    GenerationMode,
    MeetingBrief,
    MeetingBriefDraft,
    MissingAccess,
    ProjectState,
    SlotStatus,
)
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from autonoetic.briefs.context import EvidenceIndex, EvidenceRef
from autonoetic.briefs.grounding import LIST_SECTIONS, SINGLE_SECTIONS, item_evidence, revalidate
from autonoetic.db.models import BriefFeedback, BriefItem, BriefItemEvidence, MeetingBriefRow

SECTION_TYPES: dict[str, type[Any]] = {
    "meeting_purpose": CitedText,
    "participants": BriefParticipant,
    "project_state": ProjectState,
    "changes_since_last": BriefChange,
    "commitments": BriefCommitment,
    "deadlines": BriefDeadline,
    "documents_to_review": DocumentToReview,
    "talking_points": CitedText,
    "questions": BriefQuestion,
    "narrative": CitedText,
}
SECTIONS = tuple(SECTION_TYPES)
FEEDBACK_KINDS = ("section_usefulness", "citation_relevance", "convincing", "missing")


class BriefNotFoundError(Exception):
    pass


class FeedbackError(ValueError):
    """The feedback doesn't fit its kind (or names a citation the brief doesn't have)."""


@dataclass(frozen=True)
class NewBrief:
    brief_id: UUID
    user_id: UUID
    calendar_event_id: UUID | None
    project_entity_id: UUID | None
    generation_mode: GenerationMode
    trigger: str
    event_start_at: datetime | None
    window_start: datetime
    generated_at: datetime
    deliver_at: datetime | None
    agent_run_id: UUID | None
    config_version: str
    slot_status: dict[BriefSlot, SlotStatus]
    missing_access: list[MissingAccess]
    confidence: BriefConfidence
    draft: MeetingBriefDraft
    index: EvidenceIndex


def _lock_key(user_id: UUID, calendar_event_id: UUID | None, project_id: UUID | None) -> int:
    raw = f"brief:{user_id}:{calendar_event_id}:{project_id}".encode()
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big", signed=True)


def live_brief(
    session: Session, calendar_event_id: UUID | None, project_id: UUID | None
) -> MeetingBriefRow | None:
    query = select(MeetingBriefRow).where(MeetingBriefRow.status != "outdated")
    if calendar_event_id is not None:
        query = query.where(MeetingBriefRow.calendar_event_id == calendar_event_id)
    else:
        query = query.where(
            MeetingBriefRow.calendar_event_id.is_(None),
            MeetingBriefRow.project_entity_id == project_id,
        )
    return session.scalars(query.with_for_update()).first()


def lock(
    session: Session, user_id: UUID, calendar_event_id: UUID | None, project_id: UUID | None
) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(:k)"),
        {"k": _lock_key(user_id, calendar_event_id, project_id)},
    )


def mark_outdated(session: Session, row: MeetingBriefRow, reason: str, now: datetime) -> bool:
    """Retire a brief (``generated`` or ``viewed``); False if it already was."""
    if row.status == "outdated":
        return False
    row.status = "outdated"
    row.outdated_at = max(now, row.generated_at)
    row.outdated_reason = reason
    row.row_version += 1
    session.flush()
    return True


def _rows_for(
    brief: NewBrief,
) -> tuple[list[BriefItem], list[BriefItemEvidence]]:
    items: list[BriefItem] = []
    evidence: list[BriefItemEvidence] = []
    for section in SECTIONS:
        value = getattr(brief.draft, section)
        values = value if isinstance(value, list) else ([value] if value is not None else [])
        for ordinal, item in enumerate(values):
            item_id = uuid7(brief.generated_at)
            items.append(
                BriefItem(
                    id=item_id,
                    user_id=brief.user_id,
                    brief_id=brief.brief_id,
                    section=section,
                    ordinal=ordinal,
                    payload=item.model_dump(mode="json"),
                    entity_id=item.entity_id if isinstance(item, BriefParticipant) else None,
                    commitment_id=(
                        item.commitment_id if isinstance(item, BriefCommitment) else None
                    ),
                )
            )
            for ref_id in sorted(item_evidence(item), key=str):
                ref = brief.index.get(ref_id)
                if ref is None:
                    raise ValueError("a brief item cites evidence the slots did not find")
                evidence.append(
                    BriefItemEvidence(
                        brief_item_id=item_id,
                        evidence_kind=ref.kind,
                        evidence_ref=ref.ref,
                        user_id=brief.user_id,
                        brief_id=brief.brief_id,
                        source_item_id=ref.source_item_id,
                        history=ref.history,
                    )
                )
    return items, evidence


def save(session: Session, brief: NewBrief, *, replace_reason: str) -> MeetingBriefRow:
    """Store ``brief``; the live brief for the same event or project becomes outdated."""
    lock(session, brief.user_id, brief.calendar_event_id, brief.project_entity_id)
    previous = live_brief(session, brief.calendar_event_id, brief.project_entity_id)
    if previous is not None:
        mark_outdated(session, previous, replace_reason, brief.generated_at)
    row = MeetingBriefRow(
        id=brief.brief_id,
        user_id=brief.user_id,
        calendar_event_id=brief.calendar_event_id,
        project_entity_id=brief.project_entity_id,
        status=BriefStatus.GENERATED.value,
        generation_mode=brief.generation_mode.value,
        trigger=brief.trigger,
        event_start_at=brief.event_start_at,
        window_start=brief.window_start,
        generated_at=brief.generated_at,
        deliver_at=brief.deliver_at,
        agent_run_id=brief.agent_run_id,
        config_version=brief.config_version,
        slot_status={k.value: v.value for k, v in brief.slot_status.items()},
        missing_access=[m.model_dump(mode="json") for m in brief.missing_access],
        confidence=brief.confidence.model_dump(mode="json"),
        row_version=1,
    )
    session.add(row)
    session.flush()
    items, evidence = _rows_for(brief)
    session.add_all(items)
    session.flush()
    session.add_all(evidence)
    session.flush()
    if previous is not None:
        previous.replaced_by = row.id
        session.flush()
    return row


# --- reading -------------------------------------------------------------------------------------


def _index_of(session: Session, brief_id: UUID) -> tuple[EvidenceIndex, dict[UUID, set[UUID]]]:
    index = EvidenceIndex()
    by_item: dict[UUID, set[UUID]] = {}
    rows = session.scalars(
        select(BriefItemEvidence).where(BriefItemEvidence.brief_id == brief_id)
    ).all()
    for row in rows:
        index.add(
            EvidenceRef(row.evidence_kind, row.evidence_ref, row.source_item_id, None, row.history)  # type: ignore[arg-type]
        )
        by_item.setdefault(row.brief_item_id, set()).add(row.evidence_ref)
    return index, by_item


def draft_of(session: Session, brief_id: UUID) -> tuple[MeetingBriefDraft, EvidenceIndex]:
    items = session.scalars(
        select(BriefItem)
        .where(BriefItem.brief_id == brief_id)
        .order_by(BriefItem.section, BriefItem.ordinal)
    ).all()
    index, _ = _index_of(session, brief_id)
    sections: dict[str, Any] = {name: [] for name in LIST_SECTIONS}
    for item in items:
        value = SECTION_TYPES[item.section].model_validate(item.payload)
        if item.section in SINGLE_SECTIONS:
            sections[item.section] = value
        else:
            sections[item.section].append(value)
    return MeetingBriefDraft(**sections), index


def load(session: Session, brief_id: UUID, now: datetime) -> MeetingBrief:
    """The brief as ``MeetingBrief`` v1; items whose evidence may no longer be used are not
    served, and their brief is marked outdated."""
    row = session.get(MeetingBriefRow, brief_id)
    if row is None:
        raise BriefNotFoundError(str(brief_id))
    draft, index = draft_of(session, brief_id)
    shown, dropped = revalidate(session, draft, index, now)
    if dropped:
        mark_outdated(session, row, "evidence_unavailable", now)
    return served(row, shown)


def served(row: MeetingBriefRow, draft: MeetingBriefDraft) -> MeetingBrief:
    return MeetingBrief(
        **{name: getattr(draft, name) for name in SECTIONS},
        brief_id=row.id,
        calendar_event_id=row.calendar_event_id,
        project_entity_id=row.project_entity_id,
        status=BriefStatus(row.status),
        generation_mode=GenerationMode(row.generation_mode),
        generated_at=row.generated_at,
        outdated_at=row.outdated_at,
        agent_run_id=row.agent_run_id,
        config_version=row.config_version,
        slot_status={BriefSlot(k): SlotStatus(v) for k, v in row.slot_status.items()},
        missing_access=[MissingAccess.model_validate(m) for m in row.missing_access],
        confidence=BriefConfidence.model_validate(row.confidence),
    )


def mark_viewed(row: MeetingBriefRow, now: datetime) -> None:
    if row.viewed_at is None:
        row.viewed_at = max(now, row.generated_at)
    if row.status == BriefStatus.GENERATED.value:
        row.status = BriefStatus.VIEWED.value
        row.row_version += 1


def briefs_citing(
    session: Session, kind: str, refs: Sequence[UUID], *, live_only: bool = True
) -> list[MeetingBriefRow]:
    if not refs:
        return []
    query = (
        select(MeetingBriefRow)
        .join(BriefItemEvidence, BriefItemEvidence.brief_id == MeetingBriefRow.id)
        .where(BriefItemEvidence.evidence_kind == kind, BriefItemEvidence.evidence_ref.in_(refs))
        .distinct()
    )
    if live_only:
        query = query.where(MeetingBriefRow.status != "outdated")
    return sorted(session.scalars(query).all(), key=lambda r: str(r.id))


# --- feedback ------------------------------------------------------------------------------------


def add_feedback(
    session: Session,
    row: MeetingBriefRow,
    *,
    kind: str | None,
    section: str | None,
    rating: int | None,
    evidence_id: UUID | None,
    relevant: bool | None,
    convincing: bool | None,
    note: str | None,
    now: datetime,
) -> BriefFeedback:
    if kind not in FEEDBACK_KINDS:
        raise FeedbackError(
            "kind must be section_usefulness, citation_relevance, convincing or missing"
        )
    values: dict[str, Any] = {}
    if kind == "section_usefulness":
        if section not in SECTIONS or rating is None or not 1 <= rating <= 5:
            raise FeedbackError("rate a section of the brief from 1 to 5")
        values = {"section": section, "rating": rating}
    elif kind == "citation_relevance":
        cited = evidence_id is not None and session.scalar(
            select(func.count())
            .select_from(BriefItemEvidence)
            .where(
                BriefItemEvidence.brief_id == row.id,
                BriefItemEvidence.evidence_ref == evidence_id,
            )
        )
        if not cited or relevant is None:
            raise FeedbackError("mark one of this brief's citations relevant or not")
        values = {"evidence_ref": evidence_id, "relevant": relevant}
    elif kind == "convincing":
        if convincing is None:
            raise FeedbackError("say whether the brief was convincing")
        values = {"convincing": convincing}
    else:
        cleaned = (note or "").strip()
        if not cleaned or len(cleaned) > 1000:
            raise FeedbackError("say what is missing (up to 1000 characters)")
        values = {"note": cleaned}
    # Answers are ordered by time; two in the same instant keep the order they arrived in.
    latest = session.scalar(
        select(func.max(BriefFeedback.created_at)).where(BriefFeedback.brief_id == row.id)
    )
    at = now if latest is None or latest < now else latest + timedelta(microseconds=1)
    feedback = BriefFeedback(
        id=uuid7(at), user_id=row.user_id, brief_id=row.id, kind=kind, created_at=at, **values
    )
    session.add(feedback)
    session.flush()
    return feedback


@dataclass(frozen=True)
class FeedbackSummary:
    section_ratings: dict[str, int]
    citations: dict[UUID, bool]
    convincing: bool | None
    missing_reports: int


def feedback_summary(session: Session, brief_id: UUID) -> FeedbackSummary:
    rows = session.scalars(
        select(BriefFeedback)
        .where(BriefFeedback.brief_id == brief_id)
        .order_by(BriefFeedback.created_at, BriefFeedback.id)
    ).all()
    ratings: dict[str, int] = {}
    citations: dict[UUID, bool] = {}
    convincing: bool | None = None
    missing = 0
    for row in rows:  # oldest first: the latest answer wins
        if row.kind == "section_usefulness" and row.section and row.rating is not None:
            ratings[row.section] = row.rating
        elif row.kind == "citation_relevance" and row.evidence_ref and row.relevant is not None:
            citations[row.evidence_ref] = row.relevant
        elif row.kind == "convincing":
            convincing = row.convincing
        elif row.kind == "missing":
            missing += 1
    return FeedbackSummary(ratings, citations, convincing, missing)


# --- deletion ------------------------------------------------------------------------------------


def redact_item(session: Session, item_id: UUID, now: datetime) -> int:
    """A source item is deleted: every brief item citing it goes, with its evidence rows, and
    the brief is marked outdated. Returns the number of brief items removed."""
    cited = session.execute(
        select(BriefItemEvidence.brief_item_id, BriefItemEvidence.brief_id).where(
            BriefItemEvidence.source_item_id == item_id
        )
    ).all()
    if not cited:
        return 0
    item_ids = sorted({r[0] for r in cited}, key=str)
    for brief_id in sorted({r[1] for r in cited}, key=str):
        row = session.get(MeetingBriefRow, brief_id)
        if row is not None:
            mark_outdated(session, row, "evidence_deleted", now)
    session.execute(delete(BriefItemEvidence).where(BriefItemEvidence.brief_item_id.in_(item_ids)))
    session.execute(delete(BriefItem).where(BriefItem.id.in_(item_ids)))
    session.flush()
    return len(item_ids)


def brief_residue(session: Session, item_id: UUID) -> int:
    """Brief evidence rows that still cite a deleted item (E12)."""
    return int(
        session.scalar(
            select(func.count())
            .select_from(BriefItemEvidence)
            .where(BriefItemEvidence.source_item_id == item_id)
        )
        or 0
    )


def evidence_ids(rows: Iterable[BriefItemEvidence]) -> list[UUID]:
    return sorted({r.evidence_ref for r in rows}, key=str)
