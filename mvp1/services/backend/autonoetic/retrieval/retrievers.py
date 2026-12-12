"""Retrievers (C16 basic), revalidation and reciprocal-rank fusion.

* ``keyword``: PostgreSQL full text over chunks (English and simple configurations, so Roman
  Urdu matches too).
* ``semantic``: the user's Chroma chunk collection, top 20.
* ``structured``: fact versions (current, or as of an earlier point for history questions) and
  calendar events, scored by overlap with the question and by the dates it mentions.
* ``recency``: chunks of the most recently added document versions (the B′ baseline).

Every candidate is revalidated with ``retrieval_eligible`` before anything else sees it:
permissions, consent, deletion and document currency are decided by the database, never here.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.vector_store import VectorStore, chunk_collection
from autonoetic.retrieval.query import QueryPlan, terms_of

Kind = Literal["chunk", "fact_version", "calendar_event"]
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


def keyword_chunks(session: Session, plan: QueryPlan, k: int = 20) -> list[Candidate]:
    if not plan.terms:
        return []
    params: dict[str, Any] = {"k": k}
    parts = []
    for i, term in enumerate(plan.terms[:12]):
        params[f"t{i}"] = term
        parts.append(f"plainto_tsquery('english', :t{i}) || plainto_tsquery('simple', :t{i})")
    query = " || ".join(parts)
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


def structured_facts(session: Session, plan: QueryPlan, k: int = 20) -> list[Candidate]:
    statuses = (
        ("current", "superseded", "disputed") if plan.include_history else ("current", "disputed")
    )
    rows = session.execute(
        text(
            "SELECT v.id, f.predicate, coalesce(f.qualifier_key, ''), e.display_name,"
            " v.value_display,"
            " v.claim_status, v.source_authority, v.verification, v.stale_after, v.created_by,"
            " f.group_status FROM fact_versions v JOIN facts f ON f.id = v.fact_id"
            " JOIN entities e ON e.id = entity_canonical_id(f.subject_entity_id)"
            " WHERE v.claim_status = ANY(:s)"
        ),
        {"s": list(statuses)},
    ).all()
    terms = set(plan.terms)
    scored = []
    for row in rows:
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
        ) = row
        about = f"{subject} {qualifier} {predicate.replace('_', ' ')}"
        score = _overlap(terms, about) * 2 + _overlap(terms, value or "")
        if plan.include_history and status == "superseded":
            score += 1  # a history question is about earlier values
        if score <= 0:
            continue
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
        }
        about_text = f"{qualifier + ' ' if qualifier else ''}{predicate.replace('_', ' ')}"
        label = f"{subject} — {about_text}: {value}"
        scored.append(
            (
                score,
                str(version_id),
                Candidate("fact_version", version_id, "structured", 0, text=label, meta=meta),
            )
        )
    scored.sort(key=lambda s: (-s[0], s[2].text))  # ties by content, never by random IDs
    return [
        Candidate(c.kind, c.id, c.retriever, i + 1, text=c.text, meta=c.meta)
        for i, (_, _, c) in enumerate(scored[:k])
    ]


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


def structured_events(session: Session, plan: QueryPlan, k: int = 10) -> list[Candidate]:
    rows = session.execute(
        text(
            "SELECT e.id, e.provider_event_id, s.provider_container_id, s.display_name,"
            " coalesce(e.title, ''), coalesce(e.location, ''), e.status, e.start_at, e.end_at,"
            " e.start_date, e.all_day, e.recurrence, e.recurring_event_id, e.original_start_at,"
            " e.source_item_id FROM calendar_events e JOIN sources s ON s.id = e.source_id"
        )
    ).all()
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
        if score <= 0:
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
        }
        scored.append(
            (
                score,
                str(event_id),
                Candidate(
                    "calendar_event",
                    event_id,
                    "structured",
                    0,
                    text=label,
                    source_item_id=item_id,
                    meta=meta,
                ),
            )
        )
    scored.sort(key=lambda s: (-s[0], s[2].text))  # ties by content, never by random IDs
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
        for i, (_, _, c) in enumerate(scored[:k])
    ]


def revalidate(
    session: Session,
    candidates: Sequence[Candidate],
    plan: QueryPlan,
    *,
    include_history: bool,
    purpose: str = "chat",
) -> list[Candidate]:
    """Keep only what ``retrieval_eligible`` allows now (mandatory for every candidate)."""
    kept = []
    for candidate in candidates:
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
            "provenance": row[8],  # document | email (email is untrusted input, SAFE-07)
            "injection": row[9],  # the detector's rule when it flagged the chunk, else None
        }
        out.append(Candidate(c.kind, c.id, c.retriever, c.rank, c.score, row[1], row[2], meta))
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
    """Reciprocal rank fusion (k = 60): an item found by several retrievers rises."""
    scores: dict[tuple[str, UUID], float] = {}
    first: dict[tuple[str, UUID], Candidate] = {}
    for ranked in ranked_lists:
        for candidate in ranked:
            key: tuple[str, UUID] = (candidate.kind, candidate.id)
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + candidate.rank)
            if key not in first or (not first[key].text and candidate.text):
                first[key] = candidate
    # Ties keep first-seen order (retriever priority, then each list's own order): runs over
    # the same data rank identically, whatever IDs the database generated.
    order = sorted(scores, key=lambda key: -scores[key])
    fused = []
    for position, key in enumerate(order[:limit], start=1):
        c = first[key]
        fused.append(
            Candidate(
                c.kind,
                c.id,
                c.retriever,
                position,
                round(scores[key], 6),
                c.text,
                c.source_item_id,
                c.meta,
            )
        )
    return fused
