"""Independence grouping (MVP2 6; main plan "Retrieval plan" step 5; mvp2/README.md §8 MVP2 6).

Fused candidates are grouped by ``origin_fingerprint``: two items with the same origin (a
forwarded copy of an email, a document uploaded twice, a fact stated in both) are one source,
however many copies there are, so they never count as corroboration. Each candidate gets:

* ``independence_group``: ``og_1``, ``og_2``... in fusion order, shared by every item with
  the same origin (a fact takes the group of its earliest supporting origin);
* ``origins``: how many independent origins stand behind it (a fact can have several);
* ``source_type`` (upload, calendar, drive, gmail, user), ``authority``, ``reliability`` and
  ``evidence_time``, for the evidence package v2.

Read in the answer's tenant transaction: RLS shows only the user's rows.
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.retrieval.retrievers import Candidate

SOURCE_TYPES = {
    "upload": "upload",
    "gcal_calendar": "calendar",
    "gdrive_file": "drive",
    "gmail_label": "gmail",
    "gmail_mailbox": "gmail",
}


def _source_type(raw: str | None) -> str:
    return SOURCE_TYPES.get(raw or "", raw or "unknown")


def annotate(session: Session, candidates: Sequence[Candidate]) -> list[Candidate]:
    """Attach source type, authority, reliability, evidence time and independence group."""
    by_kind: dict[str, list[UUID]] = {}
    for c in candidates:
        by_kind.setdefault(c.kind, []).append(c.id)
    info: dict[tuple[str, UUID], dict[str, Any]] = {}
    origins: dict[tuple[str, UUID], list[str]] = {}
    if by_kind.get("chunk"):
        for row in session.execute(
            text(
                "SELECT c.id, i.origin_fingerprint, s.source_type,"
                " coalesce(CASE WHEN i.authority_tag = 'authoritative'"
                " THEN 'authoritative_issuer' END, s.default_authority), s.default_reliability,"
                " v.created_at FROM chunks c"
                " JOIN document_versions v ON v.id = c.document_version_id"
                " JOIN source_items i ON i.id = v.source_item_id"
                " JOIN sources s ON s.id = i.source_id WHERE c.id = ANY(:ids)"
            ),
            {"ids": by_kind["chunk"]},
        ):
            key = ("chunk", row[0])
            origins[key] = [row[1]]
            info[key] = {
                "source_type": _source_type(row[2]),
                "authority": row[3],
                "reliability": row[4],
                "evidence_time": row[5].isoformat(),
            }
    if by_kind.get("fact_version"):
        ids = by_kind["fact_version"]
        for row in session.execute(
            text(
                "SELECT v.id, v.source_authority, v.source_reliability, v.evidence_time,"
                " v.created_by FROM fact_versions v WHERE v.id = ANY(:ids)"
            ),
            {"ids": ids},
        ):
            key = ("fact_version", row[0])
            info[key] = {
                "source_type": "user" if row[4] == "user" else None,
                "authority": row[1],
                "reliability": row[2],
                "evidence_time": row[3].isoformat(),
            }
            if row[4] == "user":
                origins[key] = [f"user:{row[0]}"]
        for row in session.execute(
            text(
                "SELECT fe.fact_version_id, e.origin_fingerprint, s.source_type"
                " FROM fact_version_evidence fe JOIN evidence e ON e.id = fe.evidence_id"
                " JOIN source_items i ON i.id = e.source_item_id"
                " JOIN sources s ON s.id = i.source_id"
                " WHERE fe.fact_version_id = ANY(:ids) AND fe.role = 'supports'"
                " ORDER BY e.evidence_time, e.origin_fingerprint"
            ),
            {"ids": ids},
        ):
            key = ("fact_version", row[0])
            found = origins.setdefault(key, [])
            if row[1] not in found:
                found.append(row[1])
            if key in info and info[key]["source_type"] is None:
                info[key]["source_type"] = _source_type(row[2])
    if by_kind.get("calendar_event"):
        for row in session.execute(
            text(
                "SELECT e.id, i.origin_fingerprint, s.default_authority, s.default_reliability,"
                " e.updated_at FROM calendar_events e"
                " JOIN source_items i ON i.id = e.source_item_id"
                " JOIN sources s ON s.id = e.source_id WHERE e.id = ANY(:ids)"
            ),
            {"ids": by_kind["calendar_event"]},
        ):
            key = ("calendar_event", row[0])
            origins[key] = [row[1]]
            info[key] = {
                "source_type": "calendar",
                "authority": row[2],
                "reliability": row[3],
                "evidence_time": row[4].isoformat(),
            }
    groups: dict[str, str] = {}
    out = []
    for c in candidates:
        key = (c.kind, c.id)
        found = origins.get(key, [])
        for fingerprint in found:
            groups.setdefault(fingerprint, f"og_{len(groups) + 1}")
        extra = dict(info.get(key, {}))
        if extra.get("source_type") is None:
            extra["source_type"] = "unknown"
        extra["independence_group"] = groups[found[0]] if found else None
        extra["origins"] = len(found)  # independent origins behind this item
        out.append(
            Candidate(
                c.kind,
                c.id,
                c.retriever,
                c.rank,
                c.score,
                c.text,
                c.source_item_id,
                {**c.meta, **extra},
            )
        )
    return out
