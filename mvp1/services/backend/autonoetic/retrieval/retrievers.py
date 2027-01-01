"""Retrievers (C16 basic), revalidation and reciprocal-rank fusion.

* ``keyword``: PostgreSQL full text over chunks (English and simple configurations, so Roman
  Urdu matches too).
* ``semantic``: the user's Chroma chunk collection, top 20.
* ``structured``: fact versions (current, or as of an earlier point for history questions),
  calendar events, commitments and goals (R5, REQ-4.9-03), scored by overlap with the question
  and by the dates it mentions.
* ``recency``: chunks of the most recently added document versions (the B′ baseline).

Every candidate is revalidated with ``retrieval_eligible`` before anything else sees it:
permissions, consent, deletion and document currency are decided by the database, never here.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.vector_store import VectorStore, chunk_collection
from autonoetic.retrieval.query import QueryPlan, terms_of

Kind = Literal["chunk", "fact_version", "calendar_event", "commitment", "goal"]
RRF_K = 60
SEMANTIC_FETCH_FACTOR = 8  # fetch at most 8 × k hits to complete a tie group at the k-th place


@dataclass(frozen=True)
class Candidate:
    kind: Kind
    id: UUID
    retriever: str
    rank: int  # 1-based, within its retriever
    score: float = 0.0  # set by fusion
    text: str = ""
    source_item_id: UUID | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def _overlap(terms: set[str], value: str) -> int:
    return len(terms & set(terms_of(value)))


def keyword_chunks(
    session: Session, plan: QueryPlan, k: int = 20, *, rank: str = "cover"
) -> list[Candidate]:
    """Chunks holding any of the question's terms, best first.

    ``rank`` "cover" orders them by ``ts_rank_cd`` over all the terms, which counts every term
    alike. "idf" (R8) weights each term by how rare it is among the user's chunks (BM25's
    inverse document frequency) and orders by the sum over the terms a chunk holds, then by
    ``ts_rank_cd``: a long name the question repeats from many chunks ("MSc dissertation:
    forecasting late deliveries") no longer outranks the one chunk that holds the rarer words
    asked about ("driver survey contact")."""
    if not plan.terms:
        return []
    params: dict[str, Any] = {"k": k}
    parts = []
    for i, term in enumerate(plan.terms[:12]):
        params[f"t{i}"] = term
        parts.append(f"plainto_tsquery('english', :t{i}) || plainto_tsquery('simple', :t{i})")
    query = " || ".join(parts)
    if rank == "idf":
        terms = ", ".join(f"({i}, {part})" for i, part in enumerate(parts))
        sql = (
            f"WITH t(i, query) AS (VALUES {terms}),"  # noqa: S608 - placeholders only
            " n AS (SELECT count(*)::float AS total FROM chunks),"
            " df AS (SELECT t.i, t.query, count(c.id)::float AS hits FROM t"
            " LEFT JOIN chunks c ON c.tsv @@ t.query GROUP BY t.i, t.query),"
            " w AS (SELECT df.query, ln(1 + (n.total - df.hits + 0.5) / (df.hits + 0.5)) AS idf"
            " FROM df, n)"
            " SELECT c.id, sum(w.idf) AS weight,"
            f" ts_rank_cd(c.tsv, {query}) AS rank"
            " FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
            " JOIN w ON c.tsv @@ w.query"
            " GROUP BY c.id, v.created_at"
            f" ORDER BY weight DESC, rank DESC, {_TIE_ORDER} LIMIT :k"
        )
        rows = session.execute(text(sql), params).all()
        return [Candidate("chunk", r[0], "keyword", i + 1) for i, r in enumerate(rows)]
    rows = session.execute(
        text(
            f"SELECT c.id, ts_rank_cd(c.tsv, q.query) AS rank FROM chunks c"  # noqa: S608 - placeholders only
            " JOIN document_versions v ON v.id = c.document_version_id,"
            f" (SELECT {query} AS query) q WHERE c.tsv @@ q.query"
            f" ORDER BY rank DESC, {_TIE_ORDER} LIMIT :k"
        ),
        params,
    ).all()
    return [Candidate("chunk", r[0], "keyword", i + 1) for i, r in enumerate(rows)]


# Chunks with the same text (the same row in two versions of a document) tie on every score.
# The database or the vector index may return them in any order, so they are ordered by content,
# then the newest version, then position: runs over the same data rank identically, whatever
# IDs were generated.
_TIE_ORDER = "c.text_hash, v.created_at DESC, c.ordinal"


def _stable_ties(session: Session | None, hits: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """Order semantic hits by distance, and hits at the same distance by ``_TIE_ORDER``."""
    if session is None or len(hits) < 2:
        return hits
    query = (
        "SELECT c.id::text FROM chunks c"  # noqa: S608 - _TIE_ORDER is a constant
        " JOIN document_versions v ON v.id = c.document_version_id"
        f" WHERE c.id = ANY(:ids) ORDER BY {_TIE_ORDER}"
    )
    rows = session.execute(text(query), {"ids": [UUID(h[0]) for h in hits]}).all()
    tie_rank = {row[0]: i for i, row in enumerate(rows)}
    return sorted(hits, key=lambda h: (round(h[1], 6), tie_rank.get(h[0], len(rows))))


def semantic_chunks(
    vectors: VectorStore,
    embedder: Embedder,
    user_id: UUID,
    plan: QueryPlan,
    k: int = 20,
    session: Session | None = None,
) -> list[Candidate]:
    """Nearest chunks by embedding; with a session, ties are ordered by content (``_TIE_ORDER``).

    Identical chunks (the same row in several versions) are at the same distance. When such a
    group straddles the k-th place, the vector index returns an arbitrary part of it, which
    depends on the IDs that were generated. So, with a session, more hits are fetched until
    the group at the k-th place is complete, the group is ordered by content, and only then is
    the list cut to k: the same data gives the same hits whatever its IDs.
    """
    collection = chunk_collection(user_id, embedder.model_version)
    embedding = embedder.embed([plan.question])[0]
    fetch = k if session is None else 2 * k
    while True:
        try:
            hits = vectors.query(collection, embedding, fetch)
        except Exception:  # noqa: BLE001 - no collection yet (nothing projected) means no hits
            return []
        if session is None or len(hits) < fetch or fetch >= k * SEMANTIC_FETCH_FACTOR:
            break
        distances = sorted(round(d, 6) for _, d in hits)
        if distances[-1] > distances[k - 1]:
            break  # something beyond the k-th distance came back: its tie group is complete
        fetch *= 2
    hits = _stable_ties(session, hits)[:k]
    return [
        Candidate("chunk", UUID(chunk_id), "semantic", i + 1)
        for i, (chunk_id, _) in enumerate(hits)
    ]


def recency_chunks(session: Session, k: int = 20) -> list[Candidate]:
    rows = session.execute(
        text(
            "SELECT c.id FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
            " ORDER BY v.created_at DESC, c.ordinal LIMIT :k"
        ),
        {"k": k},
    ).all()
    return [Candidate("chunk", r[0], "recency", i + 1) for i, r in enumerate(rows)]


_FACT_SELECT = (
    "SELECT v.id, f.predicate, coalesce(f.qualifier_key, ''), e.display_name,"
    " v.value_display,"
    " v.claim_status, v.source_authority, v.verification, v.stale_after, v.created_by,"
    " f.group_status, f.id, f.claim_key,"
    " ARRAY(SELECT o.value_display FROM fact_versions o WHERE o.fact_id = f.id"
    " AND o.claim_status = 'superseded' AND o.value_display IS NOT NULL ORDER BY o.created_at)"
    " FROM fact_versions v JOIN facts f ON f.id = v.fact_id"
    " JOIN entities e ON e.id = entity_canonical_id(f.subject_entity_id)"
    " WHERE v.claim_status = ANY(:s)"
)


def _fact_statuses(plan: QueryPlan) -> tuple[str, ...]:
    if plan.include_history:
        return ("current", "superseded", "disputed")
    return ("current", "disputed")


def _fact_candidate(row: Any, plan: QueryPlan, retriever: str) -> tuple[int, Candidate]:
    """A fact version row as a candidate, with its overlap score against the question."""
    (
        version_id,
        predicate,
        qualifier,
        subject,
        value,
        status,
        authority,
        verification,
        stale,
        by,
        group,
        fact_id,
        claim_key,
        former,
    ) = row
    terms = set(plan.terms)
    about = f"{subject} {qualifier} {predicate.replace('_', ' ')}"
    score = _overlap(terms, about) * 2 + _overlap(terms, value or "")
    if plan.include_history and status == "superseded":
        score += 1  # a history question is about earlier values
    stale_now = stale is not None and stale <= plan.time_point
    meta = {
        "subject": subject,
        "predicate": predicate,
        "qualifier": qualifier,
        "value": value,
        "claim_status": status,
        "authority": authority,
        "verification": verification,
        "stale": stale_now,
        "created_by": by,
        "group_status": group,
        "fact_id": str(fact_id),
        "claim_key": claim_key,
        # the values this fact held before (a document's value the user corrected, an
        # earlier deadline): an answer about the present must not state them as current
        "former_values": [str(f) for f in former or [] if f != value],
    }
    about_text = f"{qualifier + ' ' if qualifier else ''}{predicate.replace('_', ' ')}"
    label = f"{subject} — {about_text}: {value}"
    return score, Candidate("fact_version", version_id, retriever, 0, text=label, meta=meta)


def structured_facts(session: Session, plan: QueryPlan, k: int = 20) -> list[Candidate]:
    rows = session.execute(text(_FACT_SELECT), {"s": list(_fact_statuses(plan))}).all()
    scored = []
    for row in rows:
        score, candidate = _fact_candidate(row, plan, "structured")
        if score > 0:
            scored.append((score, candidate))
    scored.sort(key=lambda s: (-s[0], s[1].text))  # ties by content, never by random IDs
    return [
        Candidate(c.kind, c.id, c.retriever, i + 1, text=c.text, meta=c.meta)
        for i, (_, c) in enumerate(scored[:k])
    ]


def entity_facts(
    session: Session, plan: QueryPlan, entity_ids: Sequence[UUID], retriever: str = "graph"
) -> dict[UUID, list[tuple[int, Candidate]]]:
    """The facts about each entity (by its canonical ID, merged entities included), with
    their overlap scores: what the graph retriever offers for an entity it reached."""
    if not entity_ids:
        return {}
    rows = session.execute(
        text(
            _FACT_SELECT.replace("SELECT v.id,", "SELECT e.id, v.id,", 1)
            + " AND entity_canonical_id(f.subject_entity_id) = ANY(:ids)"
        ),
        {"s": list(_fact_statuses(plan)), "ids": list(entity_ids)},
    ).all()
    out: dict[UUID, list[tuple[int, Candidate]]] = {}
    for row in rows:
        out.setdefault(row[0], []).append(_fact_candidate(row[1:], plan, retriever))
    for found in out.values():
        found.sort(key=lambda s: (-s[0], s[1].text))
    return out


def document_chunks(
    session: Session, plan: QueryPlan, item_ids: Sequence[UUID]
) -> dict[UUID, tuple[int, UUID]]:
    """For each document, the chunk of its current version that shares most terms with the
    question (ties: the earliest), as (overlap, chunk ID): a document the graph reached."""
    if not item_ids:
        return {}
    rows = session.execute(
        text(
            "SELECT v.source_item_id, c.id, c.text FROM chunks c"
            " JOIN document_versions v ON v.id = c.document_version_id"
            " WHERE v.source_item_id = ANY(:ids) AND document_version_is_current(v.id)"
            " ORDER BY v.source_item_id, c.ordinal"
        ),
        {"ids": list(item_ids)},
    ).all()
    terms = set(plan.terms)
    best: dict[UUID, tuple[int, UUID]] = {}
    for item_id, chunk_id, body in rows:
        score = _overlap(terms, body or "")
        if item_id not in best or score > best[item_id][0]:
            best[item_id] = (score, chunk_id)
    return best


_DAYS = {
    "MO": "Mondays",
    "TU": "Tuesdays",
    "WE": "Wednesdays",
    "TH": "Thursdays",
    "FR": "Fridays",
    "SA": "Saturdays",
    "SU": "Sundays",
}
_FREQ = {"DAILY": "daily", "WEEKLY": "weekly", "MONTHLY": "monthly", "YEARLY": "yearly"}
_UNITS = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}


def _day_text(value: date) -> str:
    return f"{value:%A} {value.day} {value:%B %Y}"


def describe_when(
    start: datetime | None,
    end: datetime | None,
    start_date: date | None,
    zone: ZoneInfo,
) -> str:
    """An event's time in the user's zone, written as documents write it:
    "Monday 30 March 2026, 10:30-10:45 (Europe/London)"."""
    if start is None:
        return f"{_day_text(start_date)} (all day)" if start_date else ""
    local = start.astimezone(zone)
    text = f"{_day_text(local.date())}, {local:%H:%M}"
    if end is not None:
        local_end = end.astimezone(zone)
        same_day = local_end.date() == local.date()
        text += (
            f"-{local_end:%H:%M}"
            if same_day
            else f" to {_day_text(local_end.date())}, {local_end:%H:%M}"
        )
    return f"{text} ({zone.key})"


def describe_recurrence(rules: Sequence[str]) -> str:
    """RRULEs in words ("repeats weekly on Mondays, 16 times"); anything else is kept as written."""
    parts = []
    for rule in rules:
        if not rule.startswith("RRULE:"):
            parts.append(rule)
            continue
        fields = dict(p.split("=", 1) for p in rule[6:].split(";") if "=" in p)
        freq = _FREQ.get(fields.get("FREQ", ""))
        if freq is None:
            parts.append(rule)
            continue
        text = f"repeats {freq}"
        if fields.get("INTERVAL", "1") != "1":
            unit = _UNITS[fields["FREQ"]]
            text = f"repeats every {fields['INTERVAL']} {unit}s"
        days = [
            _DAYS.get(re.sub(r"^[-+]?\d+", "", d), d)
            for d in fields.get("BYDAY", "").split(",")
            if d
        ]
        if days:
            text += " on " + ", ".join(days)
        if "COUNT" in fields:
            text += f", {fields['COUNT']} times"
        if "UNTIL" in fields:
            raw = fields["UNTIL"][:8]
            try:
                until = date.fromisoformat(f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}")
                text += f", until {_day_text(until)}"
            except ValueError:
                text += f", until {fields['UNTIL']}"
        parts.append(text)
    return "; ".join(parts)


_EVENT_SELECT = (
    "SELECT e.id, e.provider_event_id, s.provider_container_id, s.display_name,"
    " coalesce(e.title, ''), coalesce(e.location, ''), e.status, e.start_at, e.end_at,"
    " e.start_date, e.all_day, e.recurrence, e.recurring_event_id, e.original_start_at,"
    " e.source_item_id FROM calendar_events e JOIN sources s ON s.id = e.source_id"
)


def structured_events(session: Session, plan: QueryPlan, k: int = 10) -> list[Candidate]:
    rows = session.execute(text(_EVENT_SELECT)).all()
    scored = _event_candidates(rows, plan, "structured", keep_unmatched=False)
    return [
        Candidate(
            c.kind,
            c.id,
            c.retriever,
            i + 1,
            text=c.text,
            source_item_id=c.source_item_id,
            meta=c.meta,
        )
        for i, (_, c) in enumerate(scored[:k])
    ]


# --- commitments and goals (R5; REQ-4.9-03) ----------------------------------------------------
#
# A commitment or goal is a chat candidate like a fact or an event: found by the question's words
# (and the dates it names), revalidated by ``retrieval_eligible`` (its kind's rule in migration
# 0061), and cited by its own ID. Its text states what the row holds and nothing else: who owes
# what to whom, by when, and its status; a goal's title, status, target date, completion
# condition and milestones. The source it came from is its first supporting evidence span's item.

_COMMITMENT_SELECT = (
    "SELECT c.id, c.description, c.status, c.confirmation, c.due_at, c.due_date,"
    " c.due_precision, o.display_name, p.display_name,"
    " (SELECT e.source_item_id FROM commitment_evidence ce JOIN evidence e"
    "  ON e.id = ce.evidence_id WHERE ce.commitment_id = c.id AND ce.role = 'supports'"
    "  ORDER BY e.doc_start NULLS LAST, e.id LIMIT 1), o.is_self"
    " FROM commitments c"
    " LEFT JOIN entities o ON o.id = entity_canonical_id(c.owner_entity_id)"
    " LEFT JOIN entities p ON p.id = entity_canonical_id(c.counterparty_entity_id)"
    " WHERE c.confirmation <> 'rejected'"
)


def _due_text(due_at: datetime | None, due_date: date | None, zone: ZoneInfo) -> str:
    if due_at is not None:
        return describe_when(due_at, None, None, zone)
    return _day_text(due_date) if due_date is not None else ""


def structured_commitments(session: Session, plan: QueryPlan, k: int = 10) -> list[Candidate]:
    """The user's commitments the question names, best first (ties by content)."""
    terms = set(plan.terms)
    zone = ZoneInfo(plan.timezone)
    scored = []
    for row in session.execute(text(_COMMITMENT_SELECT)).all():
        (cid, description, status, confirmation, due_at, due_date, _precision, owner, party) = row[
            :9
        ]
        item_id, owner_is_self = row[9], row[10]
        day = due_at.astimezone(zone).date() if due_at else due_date
        score = _overlap(terms, f"{description} {owner or ''} {party or ''}") * 2
        score += 3 if day and day in plan.dates else 0
        if score <= 0:
            continue
        who = "You" if owner_is_self else (owner or "Someone (owner not clear)")
        due = _due_text(due_at, due_date, zone)
        label = (
            f"Commitment: {who} to {description}"
            f"{' for ' + party if party else ''}{', due ' + due if due else ''}, status {status}"
            f"{'' if confirmation == 'confirmed' else ' (not confirmed by you yet)'}"
        )
        meta = {
            "description": description,
            "status": status,
            "confirmation": confirmation,
            "owner": who,
            "counterparty": party,
            "due": due or None,
        }
        scored.append(
            (
                score,
                Candidate("commitment", cid, "structured", 0, float(score), label, item_id, meta),
            )
        )
    scored.sort(key=lambda s: (-s[0], s[1].text))
    return [replace(c, rank=i + 1) for i, (_, c) in enumerate(scored[:k])]


_GOAL_SELECT = (
    "SELECT g.id, g.title, coalesce(g.description, ''), g.status, g.target_date,"
    " g.completion_condition, g.priority,"
    " ARRAY(SELECT m.title || CASE WHEN coalesce(m.due_date, m.due_at::date) IS NOT NULL"
    "  THEN ' (due ' || to_char(coalesce(m.due_date, m.due_at::date), 'FMDay FMDD FMMonth YYYY')"
    "  || ')' ELSE '' END"
    "  || ', ' || m.status FROM milestones m WHERE m.goal_id = g.id"
    "  ORDER BY m.order_index, m.id),"
    " (SELECT e.source_item_id FROM goal_evidence ge JOIN evidence e ON e.id = ge.evidence_id"
    "  WHERE ge.goal_id = g.id ORDER BY e.doc_start NULLS LAST, e.id LIMIT 1),"
    " ARRAY(SELECT coalesce(m.due_date, m.due_at::date) FROM milestones m"
    "  WHERE m.goal_id = g.id AND coalesce(m.due_date, m.due_at::date) IS NOT NULL)"
    " FROM goals g WHERE g.status <> 'draft'"
)


def structured_goals(session: Session, plan: QueryPlan, k: int = 5) -> list[Candidate]:
    """The user's goals the question names (by title, description or a milestone), best first."""
    terms = set(plan.terms)
    scored = []
    for row in session.execute(text(_GOAL_SELECT)).all():
        gid, title, description, status, target, condition, priority, steps, item_id, dues = row
        steps = list(steps or [])
        days = {d for d in [target, *(dues or [])] if d is not None}
        score = _overlap(terms, f"{title} {description}") * 2 + _overlap(terms, " ".join(steps))
        score += 3 if days & set(plan.dates) else 0
        if score <= 0:
            continue
        label = (
            f"Goal '{title}', status {status}, priority {priority}"
            f"{', target date ' + _day_text(target) if target else ''}"
            f"{'; done when: ' + condition if condition else ''}"
            f"{'; milestones: ' + '; '.join(steps) if steps else ''}"
        )
        meta = {"title": title, "status": status, "target_date": str(target) if target else None}
        scored.append(
            (score, Candidate("goal", gid, "structured", 0, float(score), label, item_id, meta))
        )
    scored.sort(key=lambda s: (-s[0], s[1].text))
    return [replace(c, rank=i + 1) for i, (_, c) in enumerate(scored[:k])]


def events_by_id(
    session: Session, plan: QueryPlan, event_ids: Sequence[UUID], retriever: str = "graph"
) -> dict[UUID, tuple[int, Candidate]]:
    """Calendar events by ID with their overlap scores: events the graph retriever reached."""
    if not event_ids:
        return {}
    every = session.execute(text(_EVENT_SELECT)).all()  # series titles come from the others
    wanted = set(event_ids)
    return {
        c.id: (score, c)
        for score, c in _event_candidates(every, plan, retriever, keep_unmatched=True)
        if c.id in wanted
    }


def _event_candidates(
    rows: Sequence[Any], plan: QueryPlan, retriever: str, *, keep_unmatched: bool
) -> list[tuple[int, Candidate]]:
    terms = set(plan.terms)
    zone = ZoneInfo(plan.timezone)
    # A cancelled or moved occurrence often carries no title of its own: it takes its series'.
    series_titles = {row[1]: row[4] for row in rows if row[4]}
    scored = []
    for row in rows:
        (
            event_id,
            provider_id,
            calendar_id,
            calendar_name,
            title,
            location,
            status,
            start,
            end,
            start_date,
            all_day,
            recurrence,
            recurring_id,
            original_start,
            item_id,
        ) = row
        if not title and recurring_id:
            title = series_titles.get(recurring_id, "")
        # The user's local day; a cancelled occurrence is found by the day it would have been.
        moment = start or original_start
        day = moment.astimezone(zone).date() if moment else start_date
        score = _overlap(terms, f"{title} {location}") * 2 + (3 if day and day in plan.dates else 0)
        if score <= 0 and not keep_unmatched:
            continue
        when = describe_when(start or original_start, end, start_date, zone)
        if recurring_id and status == "cancelled":
            when += " (this one occurrence of a repeating event)"
        moved = (
            f" (moved from {describe_when(original_start, None, None, zone)})"
            if original_start and start != original_start
            else ""
        )
        repeat = f" ({describe_recurrence(recurrence)})" if recurrence else ""
        label = (
            f"Calendar event '{title}' on {when}"
            f"{' at ' + location if location else ''}, status {status}{moved}{repeat}"
            f" [calendar: {calendar_name}]"
        )
        meta = {
            "calendar_id": calendar_id,
            "provider_event_id": provider_id,
            "status": status,
            "recurring_event_id": recurring_id,
            "location": location or None,
        }
        scored.append(
            (
                score,
                Candidate(
                    "calendar_event",
                    event_id,
                    retriever,
                    0,
                    text=label,
                    source_item_id=item_id,
                    meta=meta,
                ),
            )
        )
    scored.sort(key=lambda s: (-s[0], s[1].text))  # ties by content, never by random IDs
    return scored


def revalidate(
    session: Session,
    candidates: Sequence[Candidate],
    plan: QueryPlan,
    *,
    include_history: bool,
    purpose: str | None = None,
    dropped: set[tuple[str, UUID]] | None = None,
) -> list[Candidate]:
    """Keep only what ``retrieval_eligible`` allows now, for the plan's purpose (mandatory for
    every candidate), and, when the plan names sources, only what comes from one of them
    (REQ-4.9-02). ``dropped`` collects what eligibility refused, for the evidence package's
    blocked counts; what the user's own source filter leaves out is not blocked access."""
    purpose = purpose or plan.purpose
    kept = []
    wanted = {str(s) for s in plan.sources}
    for candidate in candidates:
        if wanted:
            found = session.execute(
                text("SELECT retrieval_sources(:k, :i)"), {"k": candidate.kind, "i": candidate.id}
            ).scalar_one()
            if not wanted & {str(s) for s in found or ()}:
                continue
        allowed = session.execute(
            text("SELECT retrieval_eligible(:k, :i, :p, :h, :t)"),
            {
                "k": candidate.kind,
                "i": candidate.id,
                "p": purpose,
                "h": include_history,
                "t": plan.time_point,
            },
        ).scalar_one()
        if allowed:
            kept.append(candidate)
        elif dropped is not None:
            dropped.add((candidate.kind, candidate.id))
    return kept


def hydrate_chunks(session: Session, candidates: Sequence[Candidate]) -> list[Candidate]:
    """Attach text and provenance to chunk candidates (title, version, offsets)."""
    ids = [c.id for c in candidates if c.kind == "chunk"]
    rows = (
        {
            r[0]: r
            for r in session.execute(
                text(
                    "SELECT c.id, c.text, i.id, i.title, v.version_no, c.char_start, c.char_end,"
                    " v.created_at, c.provenance, c.injection_rule FROM chunks c"
                    " JOIN document_versions v ON v.id = c.document_version_id"
                    " JOIN source_items i ON i.id = v.source_item_id WHERE c.id = ANY(:ids)"
                ),
                {"ids": ids},
            )
        }
        if ids
        else {}
    )
    out = []
    for c in candidates:
        if c.kind != "chunk":
            out.append(c)
            continue
        row = rows.get(c.id)
        if row is None:
            continue
        meta = {
            "title": row[3],
            "version_no": row[4],
            "doc_start": row[5],
            "doc_end": row[6],
            "added_at": row[7].isoformat(),
            "provenance": row[8],  # document | email | repository (both untrusted, SAFE-07)
            "injection": row[9],  # the detector's rule when it flagged the chunk, else None
        }
        merged = {**c.meta, **meta}  # fusion's retrievers and graph paths stay
        out.append(Candidate(c.kind, c.id, c.retriever, c.rank, c.score, row[1], row[2], merged))
    return out


def fact_sources(session: Session, candidates: Sequence[Candidate]) -> list[Candidate]:
    """Attach the supporting spans (item, version, offsets) of fact candidates."""
    out = []
    for c in candidates:
        if c.kind != "fact_version":
            out.append(c)
            continue
        spans = [
            {
                "item_id": str(r[0]),
                "title": r[1],
                "version_no": r[2],
                "doc_start": r[3],
                "doc_end": r[4],
            }
            for r in session.execute(
                text(
                    "SELECT e.source_item_id, i.title, dv.version_no, e.doc_start, e.doc_end"
                    " FROM fact_version_evidence fe JOIN evidence e ON e.id = fe.evidence_id"
                    " JOIN source_items i ON i.id = e.source_item_id"
                    " JOIN document_versions dv ON dv.id = e.document_version_id"
                    " WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
                ),
                {"v": c.id},
            )
        ]
        item = UUID(spans[0]["item_id"]) if spans else None
        out.append(
            Candidate(
                c.kind, c.id, c.retriever, c.rank, c.score, c.text, item, {**c.meta, "spans": spans}
            )
        )
    return out


def fuse(ranked_lists: Sequence[Sequence[Candidate]], limit: int = 12) -> list[Candidate]:
    """Reciprocal rank fusion (k = 60): an item found by several retrievers rises.

    Each fused candidate records every retriever that found it (``meta["retrievers"]``, in
    list order) and its rank in each (``meta["ranks"]``): the recorded scores the Why and the
    bounded Why-not are rendered from. Graph paths found for an item are kept with it."""
    scores: dict[tuple[str, UUID], float] = {}
    first: dict[tuple[str, UUID], Candidate] = {}
    found_by: dict[tuple[str, UUID], dict[str, int]] = {}
    paths: dict[tuple[str, UUID], list[Any]] = {}
    for ranked in ranked_lists:
        for candidate in ranked:
            key: tuple[str, UUID] = (candidate.kind, candidate.id)
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + candidate.rank)
            found_by.setdefault(key, {}).setdefault(candidate.retriever, candidate.rank)
            for path in candidate.meta.get("graph_paths", ()):
                if path not in paths.setdefault(key, []):
                    paths[key].append(path)
            if key not in first or (not first[key].text and candidate.text):
                first[key] = candidate
    # Ties keep first-seen order (retriever priority, then each list's own order): runs over
    # the same data rank identically, whatever IDs the database generated.
    order = sorted(scores, key=lambda key: -scores[key])
    fused = []
    for position, key in enumerate(order[:limit], start=1):
        c = first[key]
        meta = {**c.meta, "retrievers": list(found_by[key]), "ranks": dict(found_by[key])}
        if paths.get(key):
            meta["graph_paths"] = paths[key]
        fused.append(
            Candidate(
                c.kind,
                c.id,
                c.retriever,
                position,
                round(scores[key], 6),
                c.text,
                c.source_item_id,
                meta,
            )
        )
    return fused


CORRECTIONS_KEPT = 2  # at most this many package places go to the user's own corrections
CORRECTION_TERMS = 2  # question words the corrected fact's subject and attribute must share


def is_matching_correction(candidate: Candidate, plan: QueryPlan) -> bool:
    """A current value the user set by a correction, about what the question names."""
    meta = candidate.meta
    if candidate.kind != "fact_version" or meta.get("created_by") != "user":
        return False
    if meta.get("claim_status") != "current":
        return False
    about = (
        f"{meta.get('subject') or ''} {meta.get('qualifier') or ''} {meta.get('predicate') or ''}"
    )
    return _overlap(set(plan.terms), about.replace("_", " ")) >= CORRECTION_TERMS


def keep_corrections(fused: Sequence[Candidate], plan: QueryPlan, limit: int) -> list[Candidate]:
    """The first ``limit`` fused candidates, with the user's matching corrections kept.

    A chunk that keyword and semantic retrieval both find outscores, under RRF, a fact that
    only the structured retriever finds, so ten such chunks can push out the user's own
    correction while the document it overrides stays in. A correction has the highest
    authority (REQ-4.7-09), so a matching one takes the place of the lowest-ranked other
    candidate. Nothing else is added or reordered."""
    top = list(fused[:limit])
    kept = sum(1 for c in top if is_matching_correction(c, plan))
    extra = [c for c in fused[limit:] if is_matching_correction(c, plan)]
    extra = extra[: max(0, CORRECTIONS_KEPT - kept)]
    for correction in extra:
        for index in range(len(top) - 1, -1, -1):
            if not is_matching_correction(top[index], plan):
                del top[index]
                break
        else:
            break
        top.append(correction)
    return [replace(c, rank=i) for i, c in enumerate(top, start=1)]
