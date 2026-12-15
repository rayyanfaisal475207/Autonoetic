"""Conflict cards (REQ-4.11-07): what the user reviews for a fact whose values disagreed.

One card per fact, built from its latest conflict group (the open one if there is one):

* every version of the group, plus the fact's current version, with its value, sources (copies
  of one origin, such as forwarded emails, are counted as one source), authority, time and the
  exact evidence text; versions that are deleted, or whose sources the user can no longer use,
  are not shown (the same eligibility as everywhere else, history included);
* the current selection and its reason code (``selection_reason_code``), or none while the fact
  is disputed (then the group's reason says why: equal authority, stable claim);
* what the user can do: keep the current value, choose one of the other values, or mark them
  all wrong (always);
* the earlier episodes of the same fact, the user's earlier answers, and the correction that
  can still be undone (ten minutes, REQ-4.7-17).

Cards are read-only views; nothing here writes.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from autonoetic.db.models import ConflictGroup, ConflictResolution, Entity, Fact, FactVersion
from autonoetic.identity.features import canonical_id
from autonoetic.world_state import corrections

CardStatus = Literal["open", "resolved"]
LIST_LIMIT = 200


class CardEvidence(BaseModel):
    evidence_id: UUID
    document_id: UUID
    document_title: str
    version_no: int
    quote: str
    role: str


class CardSource(BaseModel):
    document_id: UUID
    document_title: str
    copies: int  # source items sharing one origin (a forwarded or quoted copy is not independent)
    evidence: list[CardEvidence]


class CardVersion(BaseModel):
    id: UUID
    value_display: str
    claim_status: str
    verification: str
    source_authority: str
    evidence_time: datetime
    created_by: str
    selection_reason_code: str
    selection_reason_detail: str | None
    is_current: bool
    sources: list[CardSource]


class CardSubject(BaseModel):
    id: UUID
    name: str
    entity_type: str
    is_self: bool


class CardEpisode(BaseModel):
    id: UUID
    kind: str
    status: str
    opened_reason: str
    resolution: str | None
    resolved_reason: str | None
    opened_at: datetime
    resolved_at: datetime | None


class CardResolution(BaseModel):
    id: UUID
    group_id: UUID
    choice: str
    chosen_version_id: UUID | None
    correction_version_id: UUID
    note: str | None
    created_at: datetime


class ConflictCard(BaseModel):
    id: UUID  # the conflict group the card is built from
    fact_id: UUID
    subject: CardSubject | None
    predicate: str
    qualifier: str | None
    kind: str
    status: CardStatus
    needs_review: bool
    opened_reason: str
    opened_at: datetime
    resolution: str | None
    resolved_reason: str | None
    resolved_at: datetime | None
    group_status: str
    current_version_id: UUID | None
    current_reason_code: str | None
    versions: list[CardVersion]
    can_keep: bool
    choosable_version_ids: list[UUID]
    history: list[CardEpisode]
    resolutions: list[CardResolution]
    undo_correction_id: UUID | None
    undo_until: datetime | None
    row_version: int  # the fact's; send it as If-Match when resolving


def latest_group_ids(session: Session) -> list[UUID]:
    """The card of each fact: its open group, else its latest one."""
    rows = session.execute(
        text(
            "SELECT DISTINCT ON (fact_id) id FROM conflict_groups"
            " ORDER BY fact_id, (status = 'open') DESC, opened_at DESC, id DESC"
        )
    ).scalars()
    return [UUID(str(r)) for r in rows]


def latest_group_id(session: Session, fact_id: UUID) -> UUID | None:
    found = session.execute(
        text(
            "SELECT id FROM conflict_groups WHERE fact_id = :f"
            " ORDER BY (status = 'open') DESC, opened_at DESC, id DESC LIMIT 1"
        ),
        {"f": fact_id},
    ).scalar()
    return UUID(str(found)) if found is not None else None


def _sources(session: Session, version_id: UUID) -> list[CardSource]:
    rows = session.execute(
        text(
            "SELECT fe.evidence_id, fe.role, e.source_item_id, i.title, dv.version_no,"
            " e.origin_fingerprint, substr(c.text, e.span_start + 1, e.span_end - e.span_start)"
            " FROM fact_version_evidence fe"
            " JOIN evidence e ON e.id = fe.evidence_id"
            " JOIN source_items i ON i.id = e.source_item_id"
            " JOIN document_versions dv ON dv.id = e.document_version_id"
            " JOIN chunks c ON c.id = e.chunk_id"
            " WHERE fe.fact_version_id = :v AND i.status = 'active'"
            " ORDER BY e.evidence_time, i.title, fe.evidence_id"
        ),
        {"v": version_id},
    ).all()
    by_origin: dict[str, tuple[list[CardEvidence], set[UUID]]] = {}
    for evidence_id, role, item_id, title, version_no, origin, quote in rows:
        key = str(origin or item_id)
        found, items = by_origin.setdefault(key, ([], set()))
        items.add(item_id)
        found.append(
            CardEvidence(
                evidence_id=evidence_id,
                document_id=item_id,
                document_title=title,
                version_no=version_no,
                quote=quote or "",
                role=role,
            )
        )
    return [
        CardSource(
            document_id=found[0].document_id,
            document_title=found[0].document_title,
            copies=len(items),
            evidence=found,
        )
        for found, items in by_origin.values()
    ]


def _eligible(session: Session, version_id: UUID, now: datetime) -> bool:
    return bool(
        session.execute(
            text("SELECT retrieval_eligible('fact_version', :v, 'chat', true, :t)"),
            {"v": version_id, "t": now},
        ).scalar_one()
    )


def _still_stated(session: Session, version_id: UUID) -> bool:
    """A current version of an active source supports it (not only a replaced document)."""
    return bool(
        session.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM fact_version_evidence fe"
                " JOIN evidence e ON e.id = fe.evidence_id"
                " JOIN source_items i ON i.id = e.source_item_id"
                " WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
                " AND i.status = 'active' AND document_version_is_current(e.document_version_id))"
            ),
            {"v": version_id},
        ).scalar_one()
    )


def build(session: Session, group: ConflictGroup, now: datetime) -> ConflictCard | None:
    """The card for a group, or None when the fact has nothing left to show."""
    fact = session.get(Fact, group.fact_id)
    if fact is None:
        return None
    disputed = fact.group_status == "disputed"
    current_id = None if disputed else fact.current_version_id
    # Every value the fact's disagreements involved, not only this episode's: a value an earlier
    # episode lost is still a competing value while a source the user can open states it (a
    # three-way conflict found in two steps shows all three).
    earlier = session.scalars(
        select(ConflictGroup.version_ids).where(
            ConflictGroup.fact_id == fact.id, ConflictGroup.id != group.id
        )
    ).all()
    own = {*group.version_ids, *([current_id] if current_id else [])}
    wanted = list(
        dict.fromkeys(
            [
                *group.version_ids,
                *([current_id] if current_id else []),
                *(v for ids in earlier for v in ids),
            ]
        )
    )
    versions: list[CardVersion] = []
    for version in session.scalars(
        select(FactVersion)
        .where(FactVersion.id.in_(wanted))
        .order_by(FactVersion.evidence_time, FactVersion.created_at, FactVersion.id)
    ):
        if version.value_display is None or not _eligible(session, version.id, now):
            continue
        if version.id not in own and not _still_stated(session, version.id):
            continue  # an earlier episode's value that no current source states any more
        sources = _sources(session, version.id)
        if not sources and version.created_by != "user":
            continue  # nothing the user can still open states it
        versions.append(
            CardVersion(
                id=version.id,
                value_display=version.value_display,
                claim_status=version.claim_status,
                verification=version.verification,
                source_authority=version.source_authority,
                evidence_time=version.evidence_time,
                created_by=version.created_by,
                selection_reason_code=version.selection_reason_code,
                selection_reason_detail=version.selection_reason_detail,
                is_current=version.id == current_id,
                sources=sources,
            )
        )
    if not versions:
        return None
    current = next((v for v in versions if v.is_current), None)
    subject = session.get(Entity, canonical_id(session, fact.subject_entity_id))
    undo = corrections.undoable(session, fact, now)
    episodes = [
        CardEpisode(
            id=g.id,
            kind=g.kind,
            status=g.status,
            opened_reason=g.opened_reason,
            resolution=g.resolution,
            resolved_reason=g.resolved_reason,
            opened_at=g.opened_at,
            resolved_at=g.resolved_at,
        )
        for g in session.scalars(
            select(ConflictGroup)
            .where(ConflictGroup.fact_id == fact.id, ConflictGroup.id != group.id)
            .order_by(ConflictGroup.opened_at, ConflictGroup.id)
        )
    ]
    answers = [
        CardResolution(
            id=r.id,
            group_id=r.group_id,
            choice=r.choice,
            chosen_version_id=r.chosen_version_id,
            correction_version_id=r.correction_version_id,
            note=r.note,
            created_at=r.created_at,
        )
        for r in session.scalars(
            select(ConflictResolution)
            .where(ConflictResolution.fact_id == fact.id)
            .order_by(ConflictResolution.created_at, ConflictResolution.id)
        )
    ]
    return ConflictCard(
        id=group.id,
        fact_id=fact.id,
        subject=CardSubject(
            id=subject.id,
            name=subject.display_name,
            entity_type=subject.entity_type,
            is_self=subject.is_self,
        )
        if subject is not None
        else None,
        predicate=fact.predicate,
        qualifier=fact.qualifier_key,
        kind=group.kind,
        status="open" if group.status == "open" else "resolved",
        needs_review=group.needs_review,
        opened_reason=group.opened_reason,
        opened_at=group.opened_at,
        resolution=group.resolution,
        resolved_reason=group.resolved_reason,
        resolved_at=group.resolved_at,
        group_status=fact.group_status,
        current_version_id=current.id if current else None,
        current_reason_code=current.selection_reason_code if current else None,
        versions=versions,
        can_keep=current is not None,
        choosable_version_ids=_choosable(versions, current),
        history=episodes,
        resolutions=answers,
        undo_correction_id=undo.id if undo else None,
        undo_until=undo.undo_until if undo else None,
        row_version=fact.row_version,
    )


def _choosable(versions: list[CardVersion], current: CardVersion | None) -> list[UUID]:
    """One offer per value other than the current one: its earliest version."""
    offered: dict[str, UUID] = {}
    for v in versions:
        if v.is_current or (current is not None and v.value_display == current.value_display):
            continue
        offered.setdefault(v.value_display, v.id)
    return list(offered.values())


def card(session: Session, group_id: UUID, now: datetime) -> ConflictCard | None:
    group = session.get(ConflictGroup, group_id)
    return build(session, group, now) if group is not None else None


def cards(session: Session, now: datetime, status: CardStatus | None = None) -> list[ConflictCard]:
    """Open cards first (newest first), then resolved ones (newest first)."""
    ids = latest_group_ids(session)
    groups = list(session.scalars(select(ConflictGroup).where(ConflictGroup.id.in_(ids))))
    groups.sort(
        key=lambda g: (g.status != "open", -(g.resolved_at or g.opened_at).timestamp(), str(g.id))
    )
    out: list[ConflictCard] = []
    for group in groups:
        if status is not None and (group.status == "open") != (status == "open"):
            continue
        built = build(session, group, now)
        if built is not None:
            out.append(built)
        if len(out) >= LIST_LIMIT:
            break
    return out
