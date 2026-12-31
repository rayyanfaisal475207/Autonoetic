"""Need Detector v0, and :class:`Detection`, which selects it or v1 (``needs/``, MVP3 M3-10).

v0 is three deterministic rules over the user's current state (spec §8.1, need
detection). Each rule answers "is there a meaningful unresolved need?" and returns a typed
``Need`` with the evidence it rests on, the state it was derived from and the inputs of the
intervention score. Whether to show it is decided later, by the gates (``gates.py``).

* ``meeting_prep_due``: a timed Calendar event soon whose title links to documents (a shared
  distinctive term with a document title, or a named entity those documents state facts about).
  When a brief was made ahead for the event (MVP2 8), the card is that brief, delivered at its
  fixed lead time (T−2 h, A19) and opening it; before then the event gets no card, except when
  the user asks ("Suggest now").
* ``deadline_at_risk``: a current (or disputed) ``has_deadline`` / ``due_date`` fact due
  soon. v0's slack rule has no effort estimate: a deadline is at risk inside its lead window.
* ``commitment_due``: a commitment the user confirmed, due soon: only the user's own, with an
  owner that is not uncertain (MVP2 7, REQ-4.19-05; ``commitments/views.py``).

Rules never read a model and never write; the caller's tenant transaction scopes every query.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.calendar.occurrences import next_of_each, occurrences
from autonoetic.commitments.views import REMINDER_SQL
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.retrieval.query import terms_of

DetectorVersion = Literal["v0", "v1"]
Rule = Literal["meeting_prep_due", "deadline_at_risk", "commitment_due"]
EvidenceKind = Literal["chunk", "fact_version", "calendar_event"]

# How far ahead each rule looks. Normal delivery uses the lead window; "Suggest now" bypasses
# timing and looks as far as the horizon (the gates still apply).
LEAD: dict[str, timedelta] = {
    "meeting_prep_due": timedelta(hours=24),
    "deadline_at_risk": timedelta(hours=72),
    "commitment_due": timedelta(hours=48),
}
HORIZON: dict[str, timedelta] = {
    "meeting_prep_due": timedelta(days=7),
    "deadline_at_risk": timedelta(days=14),
    "commitment_due": timedelta(days=14),
}
# Words in an event title that say what kind of event it is, not what it is about.
GENERIC = {
    "meeting", "call", "sync", "weekly", "daily", "monthly", "review", "session", "discussion",
    "catch", "chat", "check", "with", "and", "the", "for", "about", "update", "standup",
    "follow", "online", "zoom", "teams", "meet", "class", "lecture", "slot", "appointment",
}  # fmt: skip
AUTHORITY_RELIABILITY = {
    "authoritative_issuer": 1.0,
    "user_correction": 1.0,
    "user_confirmed": 1.0,
    "official": 0.9,
    "participant": 0.75,
    "secondary": 0.6,
}


@dataclass(frozen=True)
class Detection:
    """Which Need Detector runs (``AUTONOETIC_NEED_DETECTOR``), and the graph v1 reads (off or
    down: ``retrieval.graph`` answers from PostgreSQL). v0 stays selectable until the full
    proactive pipeline replaces it (REQ-4.15-13)."""

    version: DetectorVersion = "v0"
    graph: GraphRepository | None = None

    @property
    def v1(self) -> bool:
        return self.version == "v1"


V0 = Detection()


@dataclass(frozen=True)
class EvidenceRef:
    kind: EvidenceKind
    ref: UUID
    source_item_id: UUID | None
    label: str


@dataclass
class Need:
    rule: Rule
    topic_key: str  # what the need is about; the duplicate gate works per topic
    state: dict[str, Any]  # what the need was derived from; a material change alters the hash
    title: str
    body: str
    why_now: str
    due_at: datetime
    evidence: list[EvidenceRef]
    # Intervention score inputs (spec §8.3), each in [0, 1]; urgency is set from the due time.
    components: dict[str, float]
    action_label: str | None = None
    action_href: str | None = None
    # Gate inputs.
    stale: bool = False  # evidence past its stale_after
    entity_resolved: bool = True  # the subject or owner is known
    conflict: bool = False  # sources disagree (a disputed fact)
    open: bool = True  # not done, cancelled or otherwise resolved
    notes: list[str] = field(default_factory=list)
    # The evidence package's slots (generator v1, MVP3 M3-11): name → (text, evidence refs).
    # Each text is taken only from the cited items whose refs it lists.
    slots: dict[str, tuple[str, tuple[UUID, ...]]] = field(default_factory=dict)
    # Cited items that are earlier or disputed values: their source must be usable, not they.
    history_refs: frozenset[tuple[str, UUID]] = frozenset()

    @property
    def state_hash(self) -> str:
        raw = json.dumps(self.state, sort_keys=True, separators=(",", ":"), default=str)
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def when_text(moment: datetime, now: datetime, timezone: str, *, has_time: bool = True) -> str:
    """'today, 12 March 14:00', 'tomorrow, 13 March 14:00', or 'Friday 13 March 14:00' in the
    user's time zone. A near day keeps its date too, so the text can be checked against the
    evidence (team decision 2026-12-27)."""
    zone = ZoneInfo(timezone)
    local, today = moment.astimezone(zone), now.astimezone(zone).date()
    clock = f" {local:%H:%M}" if has_time else ""
    date = f"{local.day} {local:%B}"
    if local.date() == today:
        return f"today, {date}{clock}"
    if local.date() == today + timedelta(days=1):
        return f"tomorrow, {date}{clock}"
    return f"{local:%A} {date}{clock}"


def until_text(moment: datetime, now: datetime) -> str:
    hours = (moment - now).total_seconds() / 3600
    if hours < 1:
        return "in under an hour"
    if hours < 48:
        return f"in {round(hours)} h"
    return f"in {round(hours / 24)} days"


def urgency(due_at: datetime, now: datetime, rule: str) -> float:
    """1.0 when due now, falling linearly to 0 at the end of the rule's horizon."""
    left = (due_at - now).total_seconds()
    span = HORIZON[rule].total_seconds()
    return round(max(0.0, min(1.0, 1 - left / span)), 4)


def _end_of_day(day: date, timezone: str) -> datetime:
    return datetime.combine(day + timedelta(days=1), time(0), ZoneInfo(timezone))


def _distinctive(value: str) -> set[str]:
    return {t for t in terms_of(value) if t not in GENERIC}


def _documents(session: Session) -> list[tuple[UUID, str]]:
    rows = session.execute(
        text(
            "SELECT i.id, i.title FROM source_items i JOIN sources s ON s.id = i.source_id"
            " WHERE i.status = 'active' AND i.item_kind <> 'calendar_event'"
            " ORDER BY i.title, i.id"
        )
    ).all()
    return [(r[0], r[1]) for r in rows]


def _entity_documents(session: Session) -> dict[str, set[UUID]]:
    """Entity name → documents that state a current fact about it."""
    rows = session.execute(
        text(
            "SELECT DISTINCT en.display_name, ev.source_item_id FROM entities en"
            " JOIN facts f ON entity_canonical_id(f.subject_entity_id) = en.id"
            " JOIN fact_versions v ON v.fact_id = f.id AND v.claim_status = 'current'"
            " JOIN fact_version_evidence fe ON fe.fact_version_id = v.id"
            " JOIN evidence ev ON ev.id = fe.evidence_id WHERE NOT en.is_self"
        )
    ).all()
    out: dict[str, set[UUID]] = {}
    for name, item_id in rows:
        out.setdefault(name, set()).add(item_id)
    return out


def _best_chunk(session: Session, item_id: UUID, terms: set[str]) -> UUID | None:
    """The chunk of the document's newest version that shares the most terms (ties: first)."""
    rows = session.execute(
        text(
            "SELECT c.id, c.text FROM chunks c JOIN document_versions v"
            " ON v.id = c.document_version_id WHERE v.source_item_id = :i"
            " AND v.version_no = (SELECT max(version_no) FROM document_versions"
            " WHERE source_item_id = :i) ORDER BY c.ordinal"
        ),
        {"i": item_id},
    ).all()
    best: tuple[int, UUID] | None = None
    for chunk_id, body in rows:
        overlap = len(terms & set(terms_of(body)))
        if best is None or overlap > best[0]:
            best = (overlap, chunk_id)
    return best[1] if best else None


@dataclass(frozen=True)
class ReadyBrief:
    brief_id: UUID
    deliver_at: datetime
    evidence: list[EvidenceRef]
    event_start_at: datetime | None = None  # the start it was made for


def _ready_briefs(session: Session) -> dict[UUID, ReadyBrief]:
    """Live briefs made ahead (background or change), by event, with up to two of the document
    citations they rest on. ``deliver_at`` is the event's start minus the fixed lead time
    (``briefs.pipeline.DELIVERY_LEAD``, T−2 h)."""
    rows = session.execute(
        text(
            "SELECT b.id, b.calendar_event_id, b.deliver_at, b.event_start_at FROM meeting_briefs b"
            " WHERE b.status <> 'outdated' AND b.deliver_at IS NOT NULL"
            " AND b.calendar_event_id IS NOT NULL ORDER BY b.generated_at, b.id"
        )
    ).all()
    out: dict[UUID, ReadyBrief] = {}
    for brief_id, event_id, deliver_at, event_start in rows:
        cited = session.execute(
            text(
                "SELECT DISTINCT e.evidence_kind, e.evidence_ref, e.source_item_id,"
                " coalesce(i.title, 'Source') FROM brief_item_evidence e"
                " JOIN source_items i ON i.id = e.source_item_id"
                " WHERE e.brief_id = :b AND e.evidence_kind IN ('chunk', 'fact_version')"
                " AND NOT e.history ORDER BY 4, 2 LIMIT 2"
            ),
            {"b": brief_id},
        ).all()
        evidence = [EvidenceRef(kind, ref, item, label) for kind, ref, item, label in cited]
        if evidence:
            out[event_id] = ReadyBrief(brief_id, deliver_at, evidence, event_start)
    return out


def _brief_need(event: tuple[Any, ...], brief: ReadyBrief, now: datetime, timezone: str) -> Need:
    event_id, event_item, title, start_at, status, _version = event
    when = when_text(start_at, now, timezone)
    ev = (event_id,)
    return Need(
        rule="meeting_prep_due",
        topic_key=f"meeting_prep_due:{event_id}",
        state={"start": start_at.isoformat(), "status": status, "brief": str(brief.brief_id)},
        slots={
            "subject": (title, ev),
            "when": (when, ev),
            "until": (until_text(start_at, now), ev),
            "brief": ("The brief", tuple(e.ref for e in brief.evidence)),
        },
        title=f"Your brief for “{title}” is ready ({when})",
        body="What changed, open commitments and questions to raise, each with its sources.",
        why_now=f"Why now: it starts {until_text(start_at, now)}.",
        due_at=start_at,
        evidence=[
            EvidenceRef("calendar_event", event_id, event_item, title or "Calendar event"),
            *brief.evidence,
        ],
        components={
            "evidence": 0.9,
            "context": 0.9,
            "relevance": 0.8,
            "usefulness": 0.8,
            "actionability": 0.9,
            "impact": 0.6,
        },
        action_label="Open brief",
        action_href=f"/briefs/{brief.brief_id}",
        open=status != "cancelled",
    )


def meeting_prep_due(session: Session, now: datetime, until: datetime, timezone: str) -> list[Need]:
    # Suggest now looks past the lead window: a brief made ahead is shown before its time then.
    requested = until - now > LEAD["meeting_prep_due"]
    # A recurring meeting by its next occurrence (calendar/occurrences.py).
    found = occurrences(
        session, now, until + timedelta(microseconds=1), include_all_day=False,
        include_cancelled=True,
    )  # fmt: skip
    nexts = next_of_each(o for o in found if o.start_at is not None and now < o.start_at <= until)
    nexts.sort(key=lambda o: (o.start_at, o.title or "", o.provider_event_id))
    events = [
        (o.event_id, o.source_item_id, o.title or "", o.start_at, o.status, o.row_version)
        for o in nexts
        if o.start_at is not None
    ]
    recurring = {o.event_id for o in nexts if o.recurring}
    if not events:
        return []
    documents = _documents(session)
    by_entity = _entity_documents(session)
    briefs = _ready_briefs(session)
    needs = []
    for event in events:
        event_id, event_item, title, start_at, status, _version = event
        brief = briefs.get(event_id)
        if brief is not None and event_id in recurring and brief.event_start_at != start_at:
            brief = None  # a series' brief is for one occurrence only
        if brief is not None:
            if requested or now >= brief.deliver_at:
                needs.append(_brief_need(tuple(event), brief, now, timezone))
            continue  # the brief is delivered at its lead time, not before
        terms = _distinctive(title)
        if not terms:
            continue
        linked: dict[UUID, str] = {}
        for item_id, doc_title in documents:
            if terms & _distinctive(doc_title.rsplit(".", 1)[0]):
                linked[item_id] = doc_title
        titles = dict(documents)
        for name, items in by_entity.items():
            name_terms = _distinctive(name)
            if name_terms and name_terms <= terms:
                for item_id in items:
                    if item_id in titles:
                        linked.setdefault(item_id, titles[item_id])
        if not linked:
            continue
        chosen = sorted(linked.items(), key=lambda kv: (kv[1], str(kv[0])))[:2]
        evidence = [EvidenceRef("calendar_event", event_id, event_item, title or "Calendar event")]
        for item_id, doc_title in chosen:
            chunk = _best_chunk(session, item_id, terms)
            if chunk is not None:
                evidence.append(EvidenceRef("chunk", chunk, item_id, doc_title))
        if len(evidence) < 2:
            continue
        names = " and ".join(f"“{t}”" for _, t in chosen)
        when = when_text(start_at, now, timezone)
        overlap = max(len(terms & _distinctive(t)) for _, t in chosen)
        ev = (event_id,)
        needs.append(
            Need(
                rule="meeting_prep_due",
                topic_key=f"meeting_prep_due:{event_id}",
                slots={
                    "subject": (title, ev),
                    "when": (when, ev),
                    "until": (until_text(start_at, now), ev),
                    "documents": (names, tuple(e.ref for e in evidence[1:])),
                },
                state={
                    "start": start_at.isoformat(),
                    "status": status,
                    "docs": sorted(str(i) for i in linked),
                },  # fmt: skip
                title=f"Prepare for “{title}” ({when})",
                body=f"{names} {'look' if len(chosen) > 1 else 'looks'} related to this event.",
                why_now=f"Why now: it starts {until_text(start_at, now)}.",
                due_at=start_at,
                evidence=evidence,
                components={
                    "evidence": 0.9,
                    "context": min(1.0, 0.6 + 0.2 * overlap),
                    "relevance": 0.7,
                    "usefulness": 0.7,
                    "actionability": 0.8,
                    "impact": 0.6,
                },
                action_label="Open the document",
                action_href=f"/documents?item={chosen[0][0]}",
                open=status != "cancelled",
            )
        )
    return needs


def deadline_at_risk(session: Session, now: datetime, until: datetime, timezone: str) -> list[Need]:
    rows = session.execute(
        text(
            "SELECT DISTINCT ON (f.id) f.id, v.id, f.predicate, coalesce(f.qualifier_key, ''),"
            " en.display_name, v.value_display, v.valid_until, v.stale_after,"
            " v.source_authority, v.verification, f.group_status, v.claim_status,"
            " v.value ->> 'precision',"
            " (SELECT ev.source_item_id FROM fact_version_evidence fe"
            "  JOIN evidence ev ON ev.id = fe.evidence_id WHERE fe.fact_version_id = v.id"
            "  ORDER BY ev.evidence_time DESC, ev.id LIMIT 1)"
            " FROM facts f JOIN fact_versions v ON v.fact_id = f.id"
            " JOIN entities en ON en.id = entity_canonical_id(f.subject_entity_id)"
            " WHERE f.predicate IN ('has_deadline', 'due_date')"
            " AND v.claim_status IN ('current', 'disputed')"
            " AND v.valid_until > :now AND v.valid_until <= :until"
            " ORDER BY f.id, v.valid_until, v.value_display"
        ),
        {"now": now, "until": until},
    ).all()
    needs = []
    for row in rows:
        (
            fact_id,
            version_id,
            predicate,
            qualifier,
            subject,
            value,
            due_at,
            stale_after,
            authority,
            verification,
            group,
            claim_status,
            precision,
            item_id,
        ) = row
        what = f"{subject} {qualifier}".strip() if qualifier else subject
        label = f"{what}: {value}"
        has_time = precision == "datetime"
        when = when_text(due_at if has_time else due_at - timedelta(seconds=1), now, timezone,
                         has_time=has_time)  # fmt: skip
        reliability = max(
            AUTHORITY_RELIABILITY.get(authority, 0.6),
            1.0 if verification == "user_confirmed" else 0.0,
        )
        cited = (version_id,)
        needs.append(
            Need(
                rule="deadline_at_risk",
                topic_key=f"deadline_at_risk:{fact_id}",
                slots={
                    "subject": (what, cited),
                    "when": (when, cited),
                    "until": (until_text(due_at, now), cited),
                    "value": (value, cited),
                },
                state={"version": str(version_id), "due": due_at.isoformat(), "group": group},
                title=f"{what} is due {when}",
                body=f"Your sources state the deadline as {value}.",
                why_now=f"Why now: it is due {until_text(due_at, now)}.",
                due_at=due_at,
                evidence=[EvidenceRef("fact_version", version_id, item_id, label[:300])],
                components={
                    "evidence": reliability,
                    "context": 0.9,
                    "relevance": 0.8,
                    "usefulness": 0.7,
                    "actionability": 0.6,
                    "impact": 0.8 if reliability >= 0.9 else 0.6,
                },
                action_label="See what I know",
                action_href=f"/memory/{fact_id}",
                stale=stale_after is not None and stale_after <= now,
                conflict=group == "disputed" or claim_status == "disputed",
                open=group != "unresolved",
            )
        )
    return needs


def commitment_due(session: Session, now: datetime, until: datetime, timezone: str) -> list[Need]:
    rows = session.execute(
        text(
            "SELECT c.id, c.description, c.due_at, c.due_date, c.status, c.owner_confidence,"  # noqa: S608 - a constant fragment
            " c.confidence, c.row_version, o.display_name, coalesce(o.is_self, false)"
            " FROM commitments c"
            " LEFT JOIN entities o ON o.id = entity_canonical_id(c.owner_entity_id)"
            f" WHERE {REMINDER_SQL} AND c.due_precision <> 'none'"
            " ORDER BY c.description_key, c.id"
        )
    ).all()
    needs = []
    for cid, description, due_at, due_date, status, owner_conf, _conf, version, owner, me in rows:
        due = due_at or (_end_of_day(due_date, timezone) if due_date else None)
        if due is None or not (now < due <= until):
            continue
        evidence_rows = session.execute(
            text(
                "SELECT ev.chunk_id, ev.source_item_id, i.title FROM commitment_evidence ce"
                " JOIN evidence ev ON ev.id = ce.evidence_id"
                " JOIN source_items i ON i.id = ev.source_item_id"
                " WHERE ce.commitment_id = :c ORDER BY i.title, ev.chunk_id"
            ),
            {"c": cid},
        ).all()
        evidence = [EvidenceRef("chunk", r[0], r[1], r[2]) for r in evidence_rows[:2]]
        if not evidence:
            continue
        when = when_text(due if due_at else due - timedelta(seconds=1), now, timezone,
                         has_time=due_at is not None)  # fmt: skip
        who = "You" if me else (owner or "Someone")
        cited = tuple(e.ref for e in evidence)
        needs.append(
            Need(
                rule="commitment_due",
                topic_key=f"commitment_due:{cid}",
                slots={
                    "subject": (description, cited),
                    "when": (when, cited),
                    "until": (until_text(due, now), cited),
                    "owner": (who, cited),
                },
                state={"due": due.isoformat(), "status": status, "version": version},
                title=f"{description} — due {when}",
                body=f"{who} agreed to this. You confirmed it as a commitment.",
                why_now=f"Why now: it is due {until_text(due, now)}.",
                due_at=due,
                evidence=evidence,
                components={
                    "evidence": 1.0,
                    "context": float(owner_conf),
                    "relevance": 1.0,
                    "usefulness": 0.8,
                    "actionability": 0.8,
                    "impact": 0.7,
                },
                action_label="See commitments",
                action_href="/memory#commitments",
                entity_resolved=owner is not None,
                open=status in ("open", "uncertain"),
            )
        )
    return needs


RULES = {
    "meeting_prep_due": meeting_prep_due,
    "deadline_at_risk": deadline_at_risk,
    "commitment_due": commitment_due,
}


def detect(
    session: Session, now: datetime, timezone: str, *, requested: bool = False
) -> list[Need]:
    """Every need inside its rule's window: the lead window, or the horizon for Suggest now."""
    windows = HORIZON if requested else LEAD
    needs: list[Need] = []
    for name, rule in RULES.items():
        for need in rule(session, now, now + windows[name], timezone):
            need.components["urgency"] = urgency(need.due_at, now, name)
            needs.append(need)
    return needs
