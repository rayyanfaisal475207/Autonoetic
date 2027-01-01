"""Step 4: slot retrieval (REQ-4.12-06, REQ-4.12-13, REQ-4.12-14).

The structured slots ``meeting``, ``participants``, ``project_state``, ``deadlines`` and
``documents`` (the change, commitment and question slots are in ``changes.py``). Every query
reads only what is usable for planning now: fact versions through ``retrieval_eligible``,
chunks through ``chunk_eligible``, events through ``calendar_event_eligible``, from the run's
allowed sources. Each item is built as its ``MeetingBrief`` v1 type with its evidence IDs, and
every ID goes into the run's :class:`~autonoetic.briefs.context.EvidenceIndex`.

**Participants** are described only through evidence tied to the meeting or the project
(REQ-4.12-14): the invitation, and a current relationship between them and the project or
another participant ("works on StudySync", "supervised by Dr Noor"). There is no free-form
person summary anywhere: ``role_context`` is built from those relationships, never written by a
model.

**Missing access** lists every source type that was not used and why: not connected,
disconnected, excluded (Stop and Exclude), not allowed for planning, unavailable
(reauthorization needed) and, for Gmail, each label the user did not select, with the effect on
the brief. It is never left out (REQ-4.12-13).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.briefs import (
    BriefDeadline,
    BriefParticipant,
    CitedText,
    DocumentToReview,
    Milestone,
    MissingAccess,
    MissingReason,
    MissingSource,
    ProjectState,
)
from autonoetic_contracts.extraction import TemporalPrecision
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.briefs.context import BriefContext, EvidenceIndex, EvidenceRef
from autonoetic.briefs.resolve import Meeting, distinctive_terms
from autonoetic.briefs.window import Window

MAX_DOCUMENTS = 5
MAX_LABELS = 5
DATED = ("event_time", "has_deadline", "due_date")
DEADLINES = ("has_deadline", "due_date", "event_time")
PREDICATE_LABEL = {
    "event_time": "time",
    "event_location": "location",
    "has_deadline": "deadline",
    "due_date": "due date",
    "assessment_weight": "weight",
    "project_status": "status",
    "milestone_status": "milestone status",
    "project_title": "title",
    "course_code": "course code",
    "topic_of": "topic",
    "url_of": "web address",
    "duration_of": "duration",
    "supervised_by": "supervisor",
    "works_on": "works on",
    "member_of": "member",
}
# A role claim's qualifier is the role ("instructor", "external examiner").
ROLE_PREDICATES = frozenset({"supervised_by", "works_on", "member_of"})
RELATION_TEXT = {
    "works_on": "works on {}",
    "member_of": "member of {}",
    "supervised_by": "supervised by {}",
}
INVERSE_TEXT = {"supervised_by": "supervises {}", "member_of": "has member {}"}
SOURCE_KINDS: dict[str, MissingSource] = {
    "gcal_calendar": MissingSource.CALENDAR,
    "upload": MissingSource.UPLOAD,
    "gdrive_file": MissingSource.GOOGLE_DRIVE,
    "gmail_mailbox": MissingSource.GMAIL,
    "gmail_label": MissingSource.GMAIL,
}
EFFECT: dict[MissingSource, str] = {
    MissingSource.CALENDAR: "meetings and attendees from this calendar not considered",
    MissingSource.UPLOAD: "uploaded documents not considered",
    MissingSource.GOOGLE_DRIVE: "Drive documents not considered",
    MissingSource.GMAIL: "email commitments and threads not considered",
}
LABEL_EFFECT = "emails with this label not considered"
DOCUMENT_SOURCES = frozenset({"upload", "gdrive_file", "gmail_mailbox", "gmail_label"})


def label(predicate: str, qualifier: str | None) -> str:
    """'midterm time', 'go-live deadline', 'status', 'instructor' (a role names itself)."""
    if predicate in ROLE_PREDICATES and qualifier:
        return qualifier
    name = PREDICATE_LABEL.get(predicate, predicate.replace("_", " "))
    return f"{qualifier} {name}" if qualifier else name


def due_of(value: dict[str, Any] | None, timezone: str) -> tuple[datetime | date | None, str]:
    """A temporal fact value as a due value and its precision (``none`` when not a date)."""
    if not value or value.get("type") != "temporal" or not value.get("value"):
        return None, TemporalPrecision.NONE.value
    raw = str(value["value"])
    if value.get("precision") == TemporalPrecision.DATETIME.value:
        moment = datetime.fromisoformat(raw)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=ZoneInfo(timezone))
        return moment, TemporalPrecision.DATETIME.value
    return date.fromisoformat(raw[:10]), TemporalPrecision.DATE.value


# --- fact versions -------------------------------------------------------------------------------


@dataclass(frozen=True)
class FactRow:
    fact_id: UUID
    version_id: UUID
    predicate: str
    qualifier: str | None
    value_display: str
    value: dict[str, Any] | None
    valid_until: datetime | None
    confidence: float
    stale_after: datetime | None
    created_at: datetime


def fact_ref(session: Session, version_id: UUID, history: bool = False) -> EvidenceRef:
    """A fact version as evidence, with the source item and source of its newest supporting
    evidence (what deletion and the permission check follow)."""
    found = session.execute(
        text(
            "SELECT ev.source_item_id, i.source_id FROM fact_version_evidence fe"
            " JOIN evidence ev ON ev.id = fe.evidence_id"
            " JOIN source_items i ON i.id = ev.source_item_id"
            " WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
            " ORDER BY ev.evidence_time DESC, ev.id LIMIT 1"
        ),
        {"v": version_id},
    ).first()
    item, source = (found[0], found[1]) if found else (None, None)
    return EvidenceRef("fact_version", version_id, item, source, history=history)


def current_facts(
    session: Session, ctx: BriefContext, subject_id: UUID, predicates: Sequence[str] | None = None
) -> list[FactRow]:
    """The subject's current, planning-eligible fact versions."""
    rows = session.execute(
        text(
            "SELECT f.id, v.id, f.predicate, f.qualifier_key, coalesce(v.value_display, ''),"
            " v.value, v.valid_until, v.confidence, v.stale_after, v.created_at"
            " FROM facts f JOIN fact_versions v ON v.id = f.current_version_id"
            " WHERE entity_canonical_id(f.subject_entity_id) = :s"
            " AND (CAST(:preds AS text[]) IS NULL OR f.predicate = ANY(CAST(:preds AS text[])))"
            " AND retrieval_eligible('fact_version', v.id, :purpose, false, :now)"
            " ORDER BY f.predicate, f.qualifier_key NULLS FIRST, v.created_at, v.id"
        ),
        {
            "s": subject_id,
            "preds": list(predicates) if predicates is not None else None,
            "purpose": ctx.purpose.value,
            "now": ctx.now,
        },
    ).all()
    return [FactRow(*row) for row in rows]


def event_facts(
    session: Session, ctx: BriefContext, project_id: UUID, predicates: Sequence[str]
) -> list[FactRow]:
    """Dated facts the extraction model stored on an event or task ("Final report submission"
    ``event_time``) in a source item that also states a current fact about the project (G5).
    The qualifier, when the fact has none, is the event's name, so the label says which."""
    rows = session.execute(
        text(
            # The project's source items first, then only their facts, each set computed once:
            # filtering every fact through the sub-query took 19-70 s on DEV (G5).
            "WITH items AS MATERIALIZED ("
            "   SELECT DISTINCT e2.source_item_id FROM facts f2"
            "   JOIN fact_version_evidence fe2 ON fe2.fact_version_id = f2.current_version_id"
            "   JOIN evidence e2 ON e2.id = fe2.evidence_id"
            "   WHERE entity_canonical_id(f2.subject_entity_id) = :p AND fe2.role = 'supports'),"
            " versions AS MATERIALIZED ("
            "   SELECT DISTINCT fe.fact_version_id FROM fact_version_evidence fe"
            "   JOIN evidence e ON e.id = fe.evidence_id"
            "   WHERE fe.role = 'supports'"
            "   AND e.source_item_id IN (SELECT source_item_id FROM items))"
            " SELECT f.id, v.id, f.predicate, coalesce(f.qualifier_key, lower(s.display_name)),"
            " coalesce(v.value_display, ''), v.value, v.valid_until, v.confidence,"
            " v.stale_after, v.created_at"
            " FROM versions c JOIN fact_versions v ON v.id = c.fact_version_id"
            " JOIN facts f ON f.current_version_id = v.id"
            " JOIN entities s ON s.id = entity_canonical_id(f.subject_entity_id)"
            " WHERE s.entity_type IN ('event', 'task') AND s.status = 'active'"
            " AND f.predicate = ANY(CAST(:preds AS text[]))"
            " AND retrieval_eligible('fact_version', v.id, :purpose, false, :now)"
            " ORDER BY f.predicate, 4, v.created_at, v.id"
        ),
        {
            "p": project_id,
            "preds": list(predicates),
            "purpose": ctx.purpose.value,
            "now": ctx.now,
        },
    ).all()
    return [FactRow(*row) for row in rows]


def project_facts(
    session: Session, ctx: BriefContext, project_id: UUID, predicates: Sequence[str]
) -> list[FactRow]:
    """The project's own current facts, then the dated facts of its documents' events."""
    own = current_facts(session, ctx, project_id, predicates)
    dated = [p for p in predicates if p in DATED]
    if not dated:
        return own
    seen = {f.fact_id for f in own}
    return own + [f for f in event_facts(session, ctx, project_id, dated) if f.fact_id not in seen]


# --- meeting and participants --------------------------------------------------------------------


def meeting_purpose(session: Session, meeting: Meeting, index: EvidenceIndex) -> CitedText | None:
    """The event as the calendar states it, and the project it was linked to."""
    event = meeting.event
    if event is None:
        return None
    ref = index.add(EvidenceRef("calendar_event", event.id, event.source_item_id, event.source_id))
    title = event.title.strip() or "Untitled event"
    about = f" (about {meeting.project.display_name})" if meeting.project else ""
    return CitedText(text=f"{title}{about}"[:1000], evidence_ids=[ref], confidence=1.0)


def participants(
    session: Session, ctx: BriefContext, meeting: Meeting, index: EvidenceIndex
) -> list[BriefParticipant]:
    event = meeting.event
    if event is None or not meeting.participants:
        return []
    invitation = index.add(
        EvidenceRef("calendar_event", event.id, event.source_item_id, event.source_id)
    )
    people = {p.entity_id for p in meeting.participants}
    linked = set(people)
    if meeting.project is not None:
        linked.add(meeting.project.entity_id)
    rows = session.execute(
        text(
            "SELECT entity_canonical_id(r.subject_entity_id), r.predicate,"
            " entity_canonical_id(r.object_entity_id), r.fact_version_id, s.display_name,"
            " o.display_name FROM relationships r"
            " JOIN entities s ON s.id = entity_canonical_id(r.subject_entity_id)"
            " JOIN entities o ON o.id = entity_canonical_id(r.object_entity_id)"
            " WHERE r.rel_status = 'current' AND r.is_latest AND r.fact_version_id IS NOT NULL"
            " AND (entity_canonical_id(r.subject_entity_id) = ANY(:people)"
            "      OR entity_canonical_id(r.object_entity_id) = ANY(:people))"
            " AND retrieval_eligible('fact_version', r.fact_version_id, :purpose, false, :now)"
            " ORDER BY r.predicate, o.display_name, r.id"
        ),
        {"people": sorted(people), "purpose": ctx.purpose.value, "now": ctx.now},
    ).all()
    roles: dict[UUID, list[tuple[str, UUID]]] = {p: [] for p in people}
    for subject, predicate, obj, version, subject_name, object_name in rows:
        if subject in people and obj in linked and predicate in RELATION_TEXT:
            roles[subject].append((RELATION_TEXT[predicate].format(object_name), version))
        if obj in people and subject in linked and predicate in INVERSE_TEXT:
            roles[obj].append((INVERSE_TEXT[predicate].format(subject_name), version))
    out = []
    for person in meeting.participants:
        found = roles.get(person.entity_id, [])
        evidence = [invitation]
        context_parts: list[str] = []
        for phrase, version in found:
            if phrase not in context_parts:
                context_parts.append(phrase)
                evidence.append(index.add(fact_ref(session, version)))
        role_context = "; ".join(context_parts)[:200] or None
        out.append(
            BriefParticipant(
                entity_id=person.entity_id,
                display_name=person.display_name[:300],
                role_context=role_context,
                identity_confidence=person.identity_confidence,
                evidence_ids=list(dict.fromkeys(evidence)),
            )
        )
    return out


# --- project state and deadlines -----------------------------------------------------------------


def project_state(
    session: Session, ctx: BriefContext, meeting: Meeting, index: EvidenceIndex
) -> ProjectState | None:
    project = meeting.project
    if project is None:
        return None
    facts = project_facts(
        session, ctx, project.entity_id, ("project_status", "milestone_status", *DATED)
    )
    milestones: list[Milestone] = []
    statuses = {f.qualifier: f for f in facts if f.predicate == "milestone_status"}
    for fact in facts:
        if fact.predicate not in DATED:
            continue
        due, _precision = due_of(fact.value, ctx.timezone)
        status = statuses.get(fact.qualifier)
        evidence = [index.add(fact_ref(session, fact.version_id))]
        if status is not None:
            evidence.append(index.add(fact_ref(session, status.version_id)))
        milestones.append(
            Milestone(
                title=label(fact.predicate, fact.qualifier)[:300],
                due=due,
                status=status.value_display[:50] if status else None,
                evidence_ids=evidence,
            )
        )
    details = project_details(session, ctx, project.entity_id)
    detail_text = "".join(
        f"; {label(f.predicate, f.qualifier)}: {f.value_display}" for f in details
    )
    detail_refs = [index.add(fact_ref(session, f.version_id)) for f in details]
    overall = [f for f in facts if f.predicate == "project_status"]
    if overall:
        main = overall[-1]
        cited = [index.add(fact_ref(session, main.version_id)), *detail_refs]
        return ProjectState(
            project_entity_id=project.entity_id,
            summary=f"{project.display_name}: {main.value_display}{detail_text}"[:1000],
            status=main.value_display[:50],
            milestones=milestones,
            evidence_ids=list(dict.fromkeys(cited))[:50],
        )
    if milestones or details:
        cited = [*(e for m in milestones for e in m.evidence_ids), *detail_refs]
        noun = "milestone" if len(milestones) == 1 else "milestones"
        dated = f"{len(milestones)} dated {noun} on record" if milestones else ""
        summary = f"{project.display_name}: {dated}{detail_text}".replace(": ; ", ": ", 1)
        return ProjectState(
            project_entity_id=project.entity_id,
            summary=summary[:1000],
            milestones=milestones,
            evidence_ids=list(dict.fromkeys(cited))[:50],
        )
    return None


# What project state already shows another way, or isn't about the project's own state.
_NOT_DETAILS = frozenset({"project_status", "milestone_status", "email_of", *DATED})
DETAIL_LIMIT = 12


def project_details(session: Session, ctx: BriefContext, project_id: UUID) -> list[FactRow]:
    """The project's other current facts (its instructor, a weight, a room), the ones in an open
    dispute left out: a disputed value is a question (REQ-4.12-09), not a statement."""
    disputed = {
        row[0]
        for row in session.execute(
            text(
                "SELECT f.id FROM facts f JOIN fact_versions v ON v.id = f.current_version_id"
                " WHERE entity_canonical_id(f.subject_entity_id) = :s"
                " AND (f.group_status = 'disputed' OR v.claim_status = 'disputed')"
            ),
            {"s": project_id},
        )
    }
    facts = current_facts(session, ctx, project_id)
    return [f for f in facts if f.predicate not in _NOT_DETAILS and f.fact_id not in disputed][
        :DETAIL_LIMIT
    ]


def deadlines(
    session: Session, ctx: BriefContext, meeting: Meeting, index: EvidenceIndex
) -> list[BriefDeadline]:
    project = meeting.project
    if project is None:
        return []
    out = []
    for fact in project_facts(session, ctx, project.entity_id, DEADLINES):
        due, precision = due_of(fact.value, ctx.timezone)
        if due is None or (fact.valid_until is not None and fact.valid_until <= ctx.now):
            continue
        out.append(
            BriefDeadline(
                subject=label(fact.predicate, fact.qualifier)[:300],
                due=due,
                precision=TemporalPrecision(precision),
                evidence_ids=[index.add(fact_ref(session, fact.version_id))],
            )
        )
    return sorted(out, key=lambda d: (str(d.due), d.subject))


# --- documents -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class LinkedDocument:
    item_id: UUID
    source_id: UUID
    title: str
    version_id: UUID
    version_no: int
    version_created_at: datetime
    reason: str  # cites_project | topic


def linked_documents(session: Session, ctx: BriefContext, meeting: Meeting) -> list[LinkedDocument]:
    """Documents (uploads and Drive files, not emails) that state facts about the project, or
    whose title shares a distinctive word with the project or the event."""
    rows = session.execute(
        text(
            "SELECT i.id, i.source_id, i.title, v.id, v.version_no, v.created_at"
            " FROM source_items i JOIN document_versions v ON v.source_item_id = i.id"
            " WHERE i.status = 'active' AND i.item_kind IN ('upload', 'file')"
            " AND i.source_id = ANY(:sources) AND v.searchable"
            " AND document_version_is_current(v.id)"
            " ORDER BY i.title, i.id"
        ),
        {"sources": sorted(ctx.allowed_source_ids)},
    ).all()
    citing: set[UUID] = set()
    if meeting.project is not None:
        citing = set(
            session.scalars(
                text(
                    "SELECT DISTINCT ev.source_item_id FROM facts f"
                    " JOIN fact_versions v ON v.fact_id = f.id"
                    " JOIN fact_version_evidence fe ON fe.fact_version_id = v.id"
                    " JOIN evidence ev ON ev.id = fe.evidence_id"
                    " WHERE entity_canonical_id(f.subject_entity_id) = :p"
                    " AND v.claim_status IN ('current', 'disputed', 'superseded')"
                ),
                {"p": meeting.project.entity_id},
            )
        )
    words: set[str] = set()
    if meeting.project is not None:
        words |= distinctive_terms(meeting.project.display_name)
    if meeting.event is not None:
        words |= distinctive_terms(meeting.event.title)
    found = []
    for item_id, source_id, title, version_id, version_no, created in rows:
        if item_id in citing:
            reason = "cites_project"
        elif words & distinctive_terms(title.rsplit(".", 1)[0]):
            reason = "topic"
        else:
            continue
        found.append(
            LinkedDocument(item_id, source_id, title, version_id, version_no, created, reason)
        )
    found.sort(
        key=lambda d: (d.reason != "cites_project", -d.version_created_at.timestamp(), d.title)
    )
    return found[:MAX_DOCUMENTS]


def best_chunk(
    session: Session, ctx: BriefContext, version_id: UUID, words: set[str]
) -> UUID | None:
    """The eligible chunk of a version that shares most words with ``words`` (first on ties)."""
    rows = session.execute(
        text(
            "SELECT c.id, c.text FROM chunks c WHERE c.document_version_id = :v"
            " AND chunk_eligible(c.id, :purpose, false) ORDER BY c.ordinal, c.id LIMIT 200"
        ),
        {"v": version_id, "purpose": ctx.purpose.value},
    ).all()
    best: tuple[int, UUID] | None = None
    for chunk_id, body in rows:
        score = len(words & distinctive_terms(body))
        if best is None or score > best[0]:
            best = (score, chunk_id)
    return best[1] if best else None


def documents_to_review(
    session: Session,
    ctx: BriefContext,
    meeting: Meeting,
    window: Window,
    docs: Sequence[LinkedDocument],
    index: EvidenceIndex,
) -> list[DocumentToReview]:
    words: set[str] = set()
    if meeting.project is not None:
        words |= distinctive_terms(meeting.project.display_name)
    if meeting.event is not None:
        words |= distinctive_terms(meeting.event.title)
    out = []
    for doc in docs:
        chunk = best_chunk(session, ctx, doc.version_id, words)
        if chunk is None:
            continue
        ref = index.add(EvidenceRef("chunk", chunk, doc.item_id, doc.source_id))
        if doc.version_no > 1 and doc.version_created_at >= window.start:
            why = f"Version {doc.version_no} arrived since the last meeting"
        elif doc.reason == "cites_project" and meeting.project is not None:
            why = f"States facts about {meeting.project.display_name}"
        else:
            why = "Shares the meeting's topic"
        out.append(
            DocumentToReview(
                document_version_id=doc.version_id,
                why=f"{doc.title}: {why}"[:1000],
                evidence_ids=[ref],
            )
        )
    return out


# --- missing access ------------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceState:
    source_type: str
    display_name: str
    connection_status: str
    retained_data_policy: str
    retrieval_blocked_reason: str
    eligible: bool


def why_unused(state: SourceState) -> MissingReason | None:
    """Why a source was not used, or ``None`` when it was (or is being deleted on request)."""
    if state.eligible:
        return None
    if state.retained_data_policy in ("delete_requested", "deleted") or (
        state.retrieval_blocked_reason == "deleting"
    ):
        return None
    if state.retrieval_blocked_reason == "excluded" or state.retained_data_policy == "excluded":
        return MissingReason.EXCLUDED
    if state.connection_status == "disconnected":
        return MissingReason.DISCONNECTED
    if state.connection_status in ("reauth_required", "paused") or (
        state.retrieval_blocked_reason == "permission_lost"
    ):
        return MissingReason.UNAVAILABLE
    return MissingReason.NOT_ALLOWED


def missing_access(
    states: Iterable[SourceState], unselected_labels: Sequence[str]
) -> list[MissingAccess]:
    """One entry per source type and reason (with the sources' names), one per unselected
    Gmail label, and ``not_connected`` for a connector with no source at all."""
    by_kind: dict[MissingSource, list[SourceState]] = {}
    for state in states:
        kind = SOURCE_KINDS.get(state.source_type)
        if kind is not None:
            by_kind.setdefault(kind, []).append(state)
    out: list[MissingAccess] = []
    for kind in MissingSource:
        rows = by_kind.get(kind, [])
        if not rows:
            if kind is not MissingSource.UPLOAD:
                out.append(
                    MissingAccess(
                        source_type=kind, reason=MissingReason.NOT_CONNECTED, effect=EFFECT[kind]
                    )
                )
            continue
        grouped: dict[MissingReason, list[str]] = {}
        for state in rows:
            reason = why_unused(state)
            if reason is not None:
                grouped.setdefault(reason, []).append(state.display_name)
        for reason, names in grouped.items():
            shown = sorted(set(names))
            detail = ", ".join(shown) if len(shown) <= 3 else f"{len(shown)} sources"
            out.append(
                MissingAccess(
                    source_type=kind, reason=reason, detail=detail[:300], effect=EFFECT[kind]
                )
            )
        if kind is MissingSource.GMAIL and any(why_unused(s) is None for s in rows):
            labels = sorted(set(unselected_labels))
            for name in labels[:MAX_LABELS]:
                out.append(
                    MissingAccess(
                        source_type=kind,
                        reason=MissingReason.NOT_SELECTED,
                        detail=f'Gmail label "{name}"'[:300],
                        effect=LABEL_EFFECT,
                    )
                )
            if len(labels) > MAX_LABELS:
                out.append(
                    MissingAccess(
                        source_type=kind,
                        reason=MissingReason.NOT_SELECTED,
                        detail=f"{len(labels) - MAX_LABELS} more Gmail labels",
                        effect=LABEL_EFFECT,
                    )
                )
    return out


def source_states(session: Session, ctx: BriefContext) -> list[SourceState]:
    rows = session.execute(
        text(
            "SELECT source_type, display_name, connection_status, retained_data_policy,"
            " retrieval_blocked_reason, source_eligible(id, :purpose) FROM sources"
            " ORDER BY source_type, display_name, id"
        ),
        {"purpose": ctx.purpose.value},
    ).all()
    return [SourceState(r[0], r[1], r[2], r[3], r[4], bool(r[5])) for r in rows]


def unselected_labels(session: Session) -> list[str]:
    return list(
        session.scalars(
            text(
                "SELECT name FROM gmail_labels WHERE NOT selected AND NOT gone"
                " AND label_type = 'user' ORDER BY name"
            )
        )
    )


def allowed_source_types(session: Session, ctx: BriefContext) -> set[str]:
    return set(
        session.scalars(
            text("SELECT DISTINCT source_type FROM sources WHERE id = ANY(:ids)"),
            {"ids": sorted(ctx.allowed_source_ids)},
        )
    )
