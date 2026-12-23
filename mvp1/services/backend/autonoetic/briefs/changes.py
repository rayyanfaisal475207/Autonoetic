"""Steps 5–7: changes since the last meeting, commitments and the questions conflicts raise
(REQ-4.12-07, REQ-4.12-08, REQ-4.12-09).

* **Changes** (step 5): each fact about the project, or that one of the meeting's documents
  states, whose value changed in the window, as one before → after pair: the value before its
  first change in the window and the value after its last, citing both versions (a fact
  changed twice shows its net change, never a value it has since left; one changed back
  shows none); and every new version of a linked document. Both
  sides are read as history (the before side is superseded by definition) but must still come
  from a source usable for planning.
* **Commitments** (step 6): open commitments from the table that involve a participant (owner
  or counterparty), are stated in one of the meeting's documents or in an email thread with a
  participant, or name the project. Each keeps its owner, due date and precision, counterparty,
  status and evidence; an owner the world state is unsure of stays ``uncertain`` and is never
  assigned (REQ-4.12-08). Evidence is the chunks the commitment was read from; a commitment
  with no chunk from a usable source is left out.
* **Questions** (step 7): an open conflict group on a fact about the project or a participant,
  or on a fact the brief cites, becomes "Which … is current: A or B?" citing every disputed
  version still usable; an uncertain owner becomes "Who owns …?"; no project becomes "Which
  project is this meeting about?" (the one question that may cite nothing).
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from autonoetic_contracts.briefs import (
    BriefChange,
    BriefCommitment,
    BriefQuestion,
    ChangeKind,
    CitedText,
    QuestionReason,
)
from autonoetic_contracts.enums import CommitmentStatus
from autonoetic_contracts.extraction import TemporalPrecision
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.briefs.context import BriefContext, EvidenceIndex, EvidenceRef
from autonoetic.briefs.resolve import Meeting, distinctive_terms
from autonoetic.briefs.slots import (
    LinkedDocument,
    best_chunk,
    fact_ref,
    label,
)
from autonoetic.briefs.window import Window

UNKNOWN_PROJECT = "Which project is this meeting about?"
MAX_TALKING_POINTS = 6


def _quote(value: str) -> str:
    return f"“{value}”"


def fact_changes(
    session: Session,
    ctx: BriefContext,
    meeting: Meeting,
    window: Window,
    docs: Sequence[LinkedDocument],
    index: EvidenceIndex,
) -> list[BriefChange]:
    project = meeting.project.entity_id if meeting.project else None
    items = sorted({d.item_id for d in docs})
    if project is None and not items:
        return []
    rows = session.execute(
        text(
            "SELECT DISTINCT ON (v.id) f.id, b.id, v.id, f.predicate, f.qualifier_key,"
            " coalesce(b.value_display, ''), coalesce(v.value_display, ''), v.created_at"
            " FROM facts f JOIN fact_versions v ON v.fact_id = f.id"
            " JOIN fact_versions b ON b.fact_id = f.id AND b.id <> v.id"
            "  AND (b.superseded_by_version_id = v.id OR v.supersedes_version_id = b.id)"
            " WHERE v.created_at >= :start AND v.created_at <= :end"
            " AND b.value_hash <> v.value_hash AND v.claim_status <> 'deleted'"
            " AND (entity_canonical_id(f.subject_entity_id) = :project"
            "      OR EXISTS (SELECT 1 FROM fact_version_evidence fe JOIN evidence ev"
            "                 ON ev.id = fe.evidence_id WHERE fe.fact_version_id = v.id"
            "                 AND ev.source_item_id = ANY(:items)))"
            " AND retrieval_eligible('fact_version', v.id, :purpose, true, :now)"
            " AND retrieval_eligible('fact_version', b.id, :purpose, true, :now)"
            " ORDER BY v.id, b.created_at DESC"
        ),
        {
            "start": window.start,
            "end": window.end,
            "project": project,
            "items": items,
            "purpose": ctx.purpose.value,
            "now": ctx.now,
        },
    ).all()
    by_fact: dict[UUID, list[Any]] = {}
    for row in sorted(rows, key=lambda r: (r[7], str(r[2]))):  # by when the change was made
        by_fact.setdefault(row[0], []).append(row)
    out = []
    for steps in by_fact.values():
        _, before, _, predicate, qualifier, old, _, _ = steps[0]
        _, _, after, _, _, _, new, at = steps[-1]
        if old == new:
            continue  # changed and changed back within the window: no change to report
        what = label(predicate, qualifier)
        evidence = [
            index.add(fact_ref(session, before, history=True)),
            index.add(fact_ref(session, after, history=True)),
        ]
        out.append(
            BriefChange(
                change_kind=ChangeKind.FACT_VERSION,
                description=f"{what[:1].upper()}{what[1:]} changed: {old} → {new}"[:1000],
                before_version_id=before,
                after_version_id=after,
                changed_at=at,
                evidence_ids=evidence,
            )
        )
    return sorted(out, key=lambda c: (c.changed_at, str(c.after_version_id)))


def document_changes(
    session: Session,
    ctx: BriefContext,
    meeting: Meeting,
    window: Window,
    docs: Sequence[LinkedDocument],
    index: EvidenceIndex,
) -> list[BriefChange]:
    words: set[str] = set()
    if meeting.project is not None:
        words |= distinctive_terms(meeting.project.display_name)
    if meeting.event is not None:
        words |= distinctive_terms(meeting.event.title)
    out = []
    for doc in docs:
        if doc.version_no <= 1 or not (window.start <= doc.version_created_at <= window.end):
            continue
        before = session.execute(
            text(
                "SELECT id FROM document_versions WHERE source_item_id = :i AND version_no < :n"
                " ORDER BY version_no DESC LIMIT 1"
            ),
            {"i": doc.item_id, "n": doc.version_no},
        ).scalar()
        chunk = best_chunk(session, ctx, doc.version_id, words)
        if chunk is None:
            continue
        ref = index.add(EvidenceRef("chunk", chunk, doc.item_id, doc.source_id))
        out.append(
            BriefChange(
                change_kind=ChangeKind.DOCUMENT_VERSION,
                description=f"New version of {_quote(doc.title)} (version {doc.version_no})"[:1000],
                before_version_id=before if isinstance(before, UUID) else None,
                after_version_id=doc.version_id,
                changed_at=doc.version_created_at,
                evidence_ids=[ref],
            )
        )
    return out


def commitments(
    session: Session,
    ctx: BriefContext,
    meeting: Meeting,
    docs: Sequence[LinkedDocument],
    index: EvidenceIndex,
) -> list[BriefCommitment]:
    people = {p.entity_id for p in meeting.participants}
    doc_items = {d.item_id for d in docs}
    project_words = distinctive_terms(meeting.project.display_name) if meeting.project else set()
    rows = session.execute(
        text(
            "SELECT c.id, c.description,"
            " CASE WHEN c.owner_entity_id IS NULL THEN NULL"
            "      ELSE entity_canonical_id(c.owner_entity_id) END,"
            " CASE WHEN c.counterparty_entity_id IS NULL THEN NULL"
            "      ELSE entity_canonical_id(c.counterparty_entity_id) END,"
            " c.due_at, c.due_date, c.due_precision, c.status, c.uncertain"
            " FROM commitments c WHERE c.confirmation <> 'rejected' AND c.status = 'open'"
            " ORDER BY c.created_at, c.id LIMIT 500"
        )
    ).all()
    out = []
    for (
        cid,
        description,
        owner,
        counterparty,
        due_at,
        due_date,
        precision,
        status,
        uncertain,
    ) in rows:
        evidence = session.execute(
            text(
                "SELECT ev.chunk_id, ev.source_item_id, i.source_id, i.item_kind"
                " FROM commitment_evidence ce JOIN evidence ev ON ev.id = ce.evidence_id"
                " JOIN source_items i ON i.id = ev.source_item_id"
                " WHERE ce.commitment_id = :c AND ce.role = 'supports'"
                " AND i.source_id = ANY(:sources)"
                " AND chunk_eligible(ev.chunk_id, :purpose, true)"
                " ORDER BY ev.evidence_time DESC, ev.id"
            ),
            {"c": cid, "sources": sorted(ctx.allowed_source_ids), "purpose": ctx.purpose.value},
        ).all()
        if not evidence:
            continue
        items = {row[1] for row in evidence}
        involved = bool({owner, counterparty} & people) if people else False
        in_docs = bool(items & doc_items)
        in_thread = bool(people) and _thread_with(session, items, people)
        names_project = bool(project_words and project_words & distinctive_terms(description))
        if not (involved or in_docs or in_thread or names_project):
            continue
        refs = [
            index.add(EvidenceRef("chunk", chunk, item, source, history=True))
            for chunk, item, source, _kind in evidence
        ]
        due = due_at if precision == TemporalPrecision.DATETIME.value else due_date
        if precision == TemporalPrecision.NONE.value:
            due = None
        out.append(
            BriefCommitment(
                commitment_id=cid,
                owner_entity_id=owner,
                action=description[:1000],
                due=due,
                due_precision=TemporalPrecision(precision),
                counterparty_entity_id=counterparty,
                status=CommitmentStatus(status),
                uncertain=bool(uncertain) or owner is None,
                evidence_ids=list(dict.fromkeys(refs))[:50],
            )
        )
    return out


def _thread_with(session: Session, items: set[UUID], people: set[UUID]) -> bool:
    """An email the commitment was read from has a participant as sender or recipient."""
    found = session.execute(
        text(
            "SELECT 1 FROM entity_aliases a JOIN source_items i ON i.id = a.source_item_id"
            " WHERE a.source_item_id = ANY(:items) AND i.item_kind = 'email_message'"
            " AND entity_canonical_id(a.entity_id) = ANY(:people) LIMIT 1"
        ),
        {"items": sorted(items), "people": sorted(people)},
    ).first()
    return found is not None


def conflict_questions(
    session: Session, ctx: BriefContext, meeting: Meeting, index: EvidenceIndex
) -> list[BriefQuestion]:
    subjects = sorted(
        {p.entity_id for p in meeting.participants}
        | ({meeting.project.entity_id} if meeting.project else set())
    )
    cited = sorted({r.ref for r in index.refs.values() if r.kind == "fact_version"})
    if not subjects and not cited:
        return []
    groups = session.execute(
        text(
            "SELECT g.id, f.predicate, f.qualifier_key, g.version_ids FROM conflict_groups g"
            " JOIN facts f ON f.id = g.fact_id WHERE g.status = 'open'"
            " AND (entity_canonical_id(f.subject_entity_id) = ANY(:subjects)"
            "      OR EXISTS (SELECT 1 FROM fact_versions v WHERE v.fact_id = f.id"
            "                 AND v.id = ANY(:cited)))"
            " ORDER BY g.opened_at, g.id"
        ),
        {"subjects": subjects, "cited": cited},
    ).all()
    out = []
    for _group, predicate, qualifier, version_ids in groups:
        versions = session.execute(
            text(
                "SELECT v.id, coalesce(v.value_display, '')"
                " FROM fact_versions v WHERE v.id = ANY(:ids) AND v.claim_status <> 'deleted'"
                " AND retrieval_eligible('fact_version', v.id, :purpose, true, :now)"
                " ORDER BY v.evidence_time, v.id"
            ),
            {"ids": list(version_ids), "purpose": ctx.purpose.value, "now": ctx.now},
        ).all()
        values = list(dict.fromkeys(v[1] for v in versions if v[1]))
        if len(values) < 2:
            continue
        refs = [index.add(fact_ref(session, v[0], history=True)) for v in versions]
        what = label(predicate, qualifier)
        options = " or ".join(_quote(v) for v in values[:4])
        out.append(
            BriefQuestion(
                text=f"Which {what} is current: {options}?"[:1000],
                reason=QuestionReason.CONFLICT,
                evidence_ids=refs[:50],
            )
        )
    return out


def owner_questions(items: Sequence[BriefCommitment]) -> list[BriefQuestion]:
    return [
        BriefQuestion(
            text=f"Who owns {_quote(c.action)}?"[:1000],
            reason=QuestionReason.UNCERTAIN_OWNER,
            evidence_ids=list(c.evidence_ids),
        )
        for c in items
        if c.uncertain
    ]


def project_question(meeting: Meeting) -> list[BriefQuestion]:
    if meeting.event is not None and meeting.project is None:
        return [BriefQuestion(text=UNKNOWN_PROJECT, reason=QuestionReason.MISSING_EVIDENCE)]
    return []


def talking_points(
    changes: Sequence[BriefChange],
    questions: Sequence[BriefQuestion],
    items: Sequence[BriefCommitment],
) -> list[CitedText]:
    """Template talking points, each built from a structured item and citing its evidence."""
    points: list[CitedText] = []
    for change in changes:
        points.append(
            CitedText(
                text=f"Go over the change: {change.description}"[:1000],
                evidence_ids=list(change.evidence_ids),
            )  # fmt: skip
        )
    for question in questions:
        if question.reason is QuestionReason.CONFLICT:
            points.append(
                CitedText(
                    text=f"Settle: {question.text}"[:1000], evidence_ids=list(question.evidence_ids)
                )  # fmt: skip
            )
    for commitment in items:
        if not commitment.uncertain:
            points.append(
                CitedText(
                    text=f"Check on: {commitment.action}"[:1000],
                    evidence_ids=list(commitment.evidence_ids),
                )  # fmt: skip
            )
    return points[:MAX_TALKING_POINTS]
