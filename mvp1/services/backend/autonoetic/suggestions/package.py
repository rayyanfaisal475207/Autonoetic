"""The evidence package of a need (MVP3 M3-11; REQ-4.15-05, -10): what its candidates may
state, read from the user's records under their tenant. Reads only.

* A need MVP 1 has a card for (``meeting_prep_due``, ``deadline_at_risk``, ``commitment_due``)
  brings its slots with it: the card's rule fills them from the rows it cites
  (``detector.Need.slots``).
* A need Need Detector v1 found without a card (``deadline_changed``, ``contradiction_detected``
  and M3-09's goal types) gets its slots here, from the fact versions, events, commitments,
  goals and milestones it is about, and a need record the gates can read (:func:`need_of`).
  Its citations are the need's own current, eligible evidence (an event, a passage, a fact).
* Every slot is marked **uncertain** when an item it rests on is: an unconfirmed fact below the
  labels' confidence, a stale value, or a passage from an older document version
  (``answers.labels``). A template that states such a slot is phrased as a question.

The goal and milestone titles are the app's own records (the user wrote them): their IDs are
the evidence a field lists, and they need no source permission.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from autonoetic_contracts.proactive import NeedStatus, NeedType, SubjectKind, SubjectRef
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.answers.labels import labels
from autonoetic.suggestions.detector import EvidenceRef, Need, until_text, when_text
from autonoetic.suggestions.gates import eligible
from autonoetic.suggestions.generator import EvidencePackage, GeneratorConfig, Slot
from autonoetic.suggestions.ranker import NeedScore

if TYPE_CHECKING:
    from autonoetic.suggestions.needs.engine import Evaluated

UNCERTAIN_MARKERS = frozenset({"uncertain", "stale", "superseded"})
CITABLE = ("chunk", "fact_version", "calendar_event")
DEFAULT_COMPONENTS = ("evidence", "context", "relevance", "usefulness", "actionability", "impact")


@dataclass(frozen=True)
class Packed:
    """One need, ready for the generator and the gates."""

    need: Need
    package: EvidencePackage
    score: NeedScore
    permitted: bool = True  # Need Detector v1's source pre-filter passed
    evaluated: "Evaluated | None" = None


def _uncertain(
    refs: Sequence[UUID], kinds: dict[UUID, str], found: dict[tuple[str, UUID], Any]
) -> bool:
    for ref in refs:
        label = found.get((kinds.get(ref, ""), ref))
        if label is not None and UNCERTAIN_MARKERS & set(label.markers):
            return True
    return False


def package_of(
    session: Session,
    need: Need,
    now: datetime,
    *,
    uncertain_need: bool = False,
    target: SubjectRef | None = None,
) -> EvidencePackage:
    kinds: dict[UUID, str] = {e.ref: e.kind for e in need.evidence}
    current = [(e.kind, e.ref) for e in need.evidence if (e.kind, e.ref) not in need.history_refs]
    found = labels(session, current, now) if current else {}
    slots = {
        name: Slot(value, refs, _uncertain(refs, kinds, found))
        for name, (value, refs) in need.slots.items()
    }
    return EvidencePackage(
        need_type=need.rule, slots=slots, need_uncertain=uncertain_need, target=target
    )


def _target(need: Need, evaluated: "Evaluated | None") -> SubjectRef | None:
    if evaluated is not None and evaluated.finding.subjects:
        return evaluated.finding.subjects[0]
    kind = {
        "meeting_prep_due": SubjectKind.CALENDAR_EVENT,
        "deadline_at_risk": SubjectKind.FACT,
        "commitment_due": SubjectKind.COMMITMENT,
    }.get(need.rule)
    try:
        ref = UUID(need.topic_key.rsplit(":", 1)[1])
    except (IndexError, ValueError):
        return None
    return SubjectRef(kind=kind, id=ref) if kind else None


def pack(
    session: Session,
    need: Need,
    now: datetime,
    *,
    evaluated: "Evaluated | None" = None,
) -> Packed:
    """A need MVP 1 has a card for, with its package (v0 detector or v1)."""
    uncertain = evaluated is not None and evaluated.scored.status is NeedStatus.UNCERTAIN
    permitted = evaluated is None or "SOURCE_NOT_PERMITTED" not in evaluated.reasons
    confidence = evaluated.scored.need_confidence if evaluated is not None else 1.0
    package = package_of(
        session, need, now, uncertain_need=uncertain, target=_target(need, evaluated)
    )
    score = NeedScore(
        components=dict(need.components),
        need_confidence=confidence,
        urgency=float(need.components.get("urgency", 0.0)),
        impact=float(need.components.get("impact", 0.0)),
    )
    return Packed(need, package, score, permitted, evaluated)


# --- needs without an MVP 1 card ---------------------------------------------------------------


def _fact_rows(session: Session, version_ids: Sequence[UUID]) -> dict[UUID, tuple[Any, ...]]:
    rows = session.execute(
        text(
            "SELECT v.id, en.display_name, coalesce(f.qualifier_key, ''), v.value_display,"
            " v.valid_until, v.value ->> 'precision' FROM fact_versions v"
            " JOIN facts f ON f.id = v.fact_id"
            " JOIN entities en ON en.id = entity_canonical_id(f.subject_entity_id)"
            " WHERE v.id = ANY(:ids)"
        ),
        {"ids": list(version_ids)},
    ).all()
    return {r[0]: tuple(r[1:]) for r in rows}


def _titles(session: Session, subjects: Iterable[SubjectRef]) -> dict[UUID, str]:
    queries = {
        SubjectKind.GOAL: "SELECT id, title FROM goals WHERE id = ANY(:ids)",
        SubjectKind.MILESTONE: "SELECT id, title FROM milestones WHERE id = ANY(:ids)",
        SubjectKind.CALENDAR_EVENT: (
            "SELECT id, coalesce(title, '') FROM calendar_events WHERE id = ANY(:ids)"
        ),
        SubjectKind.COMMITMENT: "SELECT id, description FROM commitments WHERE id = ANY(:ids)",
    }
    by_kind: dict[SubjectKind, list[UUID]] = {}
    for s in subjects:
        if s.kind in queries:
            by_kind.setdefault(s.kind, []).append(s.id)
    out: dict[UUID, str] = {}
    for kind, ids in by_kind.items():
        for ref, title in session.execute(text(queries[kind]), {"ids": ids}).all():
            out[ref] = str(title)
    return out


def _what(subject: str, qualifier: str) -> str:
    return f"{subject} {qualifier}".strip() if qualifier else subject


def _fact_slots(
    session: Session, ev: "Evaluated", now: datetime, timezone: str
) -> tuple[dict[str, tuple[str, tuple[UUID, ...]]], datetime, list[EvidenceRef]]:
    finding = ev.finding
    versions = [s.ref for s in finding.signals if s.kind == "fact_version"]
    rows = _fact_rows(session, versions)
    evidence = [
        EvidenceRef(
            "fact_version",
            s.ref,
            s.source_item_id,
            f"{_what(rows[s.ref][0], rows[s.ref][1])}: {rows[s.ref][2]}"[:300],
        )
        for s in finding.signals
        if s.kind == "fact_version" and s.ref in rows
    ]
    due = finding.valid_until
    slots: dict[str, tuple[str, tuple[UUID, ...]]] = {}
    if not evidence:
        return slots, due, evidence
    if finding.need_type is NeedType.DEADLINE_CHANGED:
        current = next(
            (s for s in finding.signals if s.kind == "fact_version" and not s.history), None
        )
        if current is None or current.ref not in rows:
            return {}, due, evidence
        subject, qualifier, value, valid_until, precision = rows[current.ref]
        cited = (current.ref,)
        due = valid_until or due
        has_time = precision == "datetime"
        slots = {
            "subject": (_what(subject, qualifier), cited),
            "value": (str(value), cited),
            "when": (
                when_text(
                    due if has_time else due - timedelta(seconds=1),
                    now,
                    timezone,
                    has_time=has_time,
                ),  # fmt: skip
                cited,
            ),
            "until": (until_text(due, now), cited),
        }
    else:  # contradiction_detected: the values still standing
        refs = tuple(e.ref for e in evidence)
        subject, qualifier = rows[refs[0]][0], rows[refs[0]][1]
        values = list(dict.fromkeys(str(rows[r][2]) for r in refs))
        slots = {
            "subject": (_what(subject, qualifier), refs[:1]),
            "values": (" and ".join(values), refs),
            "until": (until_text(due, now), refs),
        }
    return slots, due, evidence


MAX_EVIDENCE = 5


def _signal_evidence(session: Session, ev: "Evaluated", now: datetime) -> list[EvidenceRef]:
    """The need's own evidence as the card's citations: its citable signals (an event, a
    passage, a fact version), current ones only, each usable for proactive suggestions now
    (``retrieval_eligible``, which refuses a superseded version). The goals and milestones it is
    about are the app's own records and are not cited."""
    signals = [
        s for s in ev.finding.signals
        if s.kind in CITABLE and not s.history and s.source_item_id is not None
    ]  # fmt: skip
    seen: set[tuple[str, UUID]] = set()
    picked = []
    for s in signals:
        key = (s.kind, s.ref)
        if key in seen or not eligible(session, [key], now):
            continue
        seen.add(key)
        picked.append(s)
        if len(picked) == MAX_EVIDENCE:
            break
    names = _evidence_labels(session, picked)
    return [
        EvidenceRef(s.kind, s.ref, s.source_item_id, names.get(s.ref, "Source")[:300])  # type: ignore[arg-type]
        for s in picked
    ]


def _evidence_labels(session: Session, signals: Sequence[Any]) -> dict[UUID, str]:
    """What each cited item is called: an event's title, a passage's document, a fact."""
    by_kind: dict[str, list[UUID]] = {}
    for s in signals:
        by_kind.setdefault(s.kind, []).append(s.ref)
    out: dict[UUID, str] = {}
    if by_kind.get("calendar_event"):
        rows = session.execute(
            text(
                "SELECT id, coalesce(nullif(title, ''), 'Calendar event') FROM calendar_events"
                " WHERE id = ANY(:ids)"
            ),
            {"ids": by_kind["calendar_event"]},
        ).all()
        out.update({r[0]: str(r[1]) for r in rows})
    if by_kind.get("chunk"):
        rows = session.execute(
            text(
                "SELECT c.id, coalesce(i.title, 'Source') FROM chunks c"
                " JOIN document_versions v ON v.id = c.document_version_id"
                " JOIN source_items i ON i.id = v.source_item_id WHERE c.id = ANY(:ids)"
            ),
            {"ids": by_kind["chunk"]},
        ).all()
        out.update({r[0]: str(r[1]) for r in rows})
    if by_kind.get("fact_version"):
        for ref, row in _fact_rows(session, by_kind["fact_version"]).items():
            out[ref] = f"{_what(row[0], row[1])}: {row[2]}"
    return out


def _subject_slots(
    session: Session, ev: "Evaluated", now: datetime, timezone: str
) -> dict[str, tuple[str, tuple[UUID, ...]]]:
    """Goal, milestone, event and commitment subjects by title (M3-09's types)."""
    finding = ev.finding
    titles = _titles(session, finding.subjects)
    named = [(s.id, titles[s.id]) for s in finding.subjects if titles.get(s.id)]
    slots: dict[str, tuple[str, tuple[UUID, ...]]] = {}
    if named:
        slots["subject"] = (named[0][1], (named[0][0],))
    if len(named) > 1:
        slots["other"] = (named[1][1], (named[1][0],))
    if named:
        cited = tuple(i for i, _ in named)
        slots["when"] = (when_text(finding.valid_until, now, timezone), cited)
        slots["until"] = (until_text(finding.valid_until, now), cited)
    return slots


def urgency_of(due_at: datetime, now: datetime, horizon_h: float) -> float:
    left = (due_at - now).total_seconds()
    return round(max(0.0, min(1.0, 1 - left / (horizon_h * 3600))), 4)


def need_of(
    session: Session,
    ev: "Evaluated",
    now: datetime,
    timezone: str,
    config: GeneratorConfig,
) -> Packed | None:
    """A need Need Detector v1 found with no MVP 1 card, as a need the gates and the generator
    read; None for a type the generator does not handle or a need with nothing to cite."""
    finding = ev.finding
    if not config.for_type(finding.need_type.value):
        return None
    type_components = config.components.get(finding.need_type)
    if type_components is None:
        return None
    if finding.need_type in (NeedType.DEADLINE_CHANGED, NeedType.CONTRADICTION_DETECTED):
        slots, due, evidence = _fact_slots(session, ev, now, timezone)
    else:
        slots, due = _subject_slots(session, ev, now, timezone), finding.valid_until
        evidence = _signal_evidence(session, ev, now)
    if not slots:
        return None
    history = frozenset((s.kind, s.ref) for s in finding.signals if s.history and s.kind in CITABLE)
    components = {
        "evidence": round(ev.scored.evidence_confidence, 4),
        "context": round(ev.scored.entity_confidence, 4),
        "relevance": type_components.relevance,
        "usefulness": type_components.usefulness,
        "actionability": type_components.actionability,
        "impact": type_components.impact,
        "urgency": urgency_of(due, now, type_components.urgency_horizon_h),
    }
    contradiction = finding.need_type is NeedType.CONTRADICTION_DETECTED
    need = Need(
        rule=cast(Any, finding.need_type.value),
        topic_key=finding.topic_key,
        state=finding.state,
        title="",
        body="",
        why_now="",
        due_at=due,
        evidence=evidence,
        components=components,
        stale=any(s.stale for s in finding.signals if s.actionable and not s.history),
        conflict=finding.disputed and not contradiction,
        open=finding.target_current,
        slots=slots,
        history_refs=history,
    )
    uncertain = ev.scored.status is NeedStatus.UNCERTAIN
    package = package_of(
        session,
        need,
        now,
        uncertain_need=uncertain,
        target=finding.subjects[0] if finding.subjects else None,
    )
    score = NeedScore(
        components=components,
        need_confidence=ev.scored.need_confidence,
        urgency=components["urgency"],
        impact=components["impact"],
    )
    permitted = "SOURCE_NOT_PERMITTED" not in ev.reasons
    return Packed(need, package, score, permitted, ev)
