"""What kind of information a cited item is, and what to be careful about (REQ-4.10-03, MC4).

Every citation carries an **information type** (observation, asserted fact, inference,
preference or prediction) and **markers** for material uncertainty, conflict and stale
evidence, read from the evidence's current state:

* a fact version: its stored ``info_type``; ``conflict`` if it or its fact is disputed,
  ``superseded`` if a newer value replaced it, ``stale`` once its check-again date passed,
  ``uncertain`` below ``UNCERTAIN_BELOW`` confidence unless the user confirmed it;
* a document passage: an ``asserted_fact`` (what the document states); ``superseded`` if it is
  from an older version of the document;
* a calendar event: an ``observation`` (a record of what is scheduled); ``cancelled`` if the
  event was cancelled;
* a commitment or goal (R5): an ``asserted_fact`` once the user confirmed or stated it, else an
  ``inference`` (extraction proposed it) marked ``uncertain``; ``cancelled`` if it was
  cancelled or abandoned.

Evidence that is gone (deleted, or another user's) has no label: the query is tenant-scoped
and finds nothing.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

UNCERTAIN_BELOW = 0.7  # provisional: under this confidence a fact is shown as uncertain

MARKERS = ("uncertain", "conflict", "stale", "superseded", "cancelled")


@dataclass(frozen=True)
class Label:
    info_type: str | None
    markers: tuple[str, ...] = ()


def _fact_markers(
    status: str,
    group_status: str,
    verification: str,
    confidence: float,
    stale_after: datetime | None,
    now: datetime,
) -> tuple[str, ...]:
    markers = []
    if verification != "user_confirmed" and confidence < UNCERTAIN_BELOW:
        markers.append("uncertain")
    if status == "disputed" or group_status == "disputed":
        markers.append("conflict")
    if stale_after is not None and stale_after <= now:
        markers.append("stale")
    if status == "superseded":
        markers.append("superseded")
    return tuple(markers)


def labels(
    session: Session, items: Iterable[tuple[str, UUID]], now: datetime
) -> dict[tuple[str, UUID], Label]:
    """``(kind, ref)`` → its label, for the items that still exist."""
    by_kind: dict[str, list[UUID]] = {}
    for kind, ref in items:
        by_kind.setdefault(kind, []).append(ref)
    out: dict[tuple[str, UUID], Label] = {}
    if by_kind.get("fact_version"):
        rows = session.execute(
            text(
                "SELECT v.id, v.info_type, v.claim_status, f.group_status, v.verification,"
                " v.confidence, v.stale_after FROM fact_versions v JOIN facts f ON f.id = v.fact_id"
                " WHERE v.id = ANY(:ids) AND v.claim_status <> 'deleted'"
            ),
            {"ids": by_kind["fact_version"]},
        ).all()
        for ref, info_type, status, group, verification, confidence, stale_after in rows:
            markers = _fact_markers(status, group, verification, confidence, stale_after, now)
            out[("fact_version", ref)] = Label(info_type, markers)
    if by_kind.get("chunk"):
        rows = session.execute(
            text(
                "SELECT c.id, document_version_is_current(c.document_version_id) FROM chunks c"
                " WHERE c.id = ANY(:ids)"
            ),
            {"ids": by_kind["chunk"]},
        ).all()
        for ref, current in rows:
            out[("chunk", ref)] = Label("asserted_fact", () if current else ("superseded",))
    if by_kind.get("calendar_event"):
        rows = session.execute(
            text("SELECT e.id, e.status FROM calendar_events e WHERE e.id = ANY(:ids)"),
            {"ids": by_kind["calendar_event"]},
        ).all()
        for ref, status in rows:
            out[("calendar_event", ref)] = Label(
                "observation", ("cancelled",) if status == "cancelled" else ()
            )
    if by_kind.get("commitment"):
        rows = session.execute(
            text("SELECT id, status, confirmation FROM commitments WHERE id = ANY(:ids)"),
            {"ids": by_kind["commitment"]},
        ).all()
        for ref, status, confirmation in rows:
            confirmed = confirmation == "confirmed"
            markers = () if confirmed else ("uncertain",)
            if status == "cancelled":
                markers = (*markers, "cancelled")
            out[("commitment", ref)] = Label("asserted_fact" if confirmed else "inference", markers)
    if by_kind.get("goal"):
        rows = session.execute(
            text("SELECT id, status, user_stated FROM goals WHERE id = ANY(:ids)"),
            {"ids": by_kind["goal"]},
        ).all()
        for ref, status, stated in rows:
            markers = ("cancelled",) if status == "abandoned" else ()
            out[("goal", ref)] = Label("asserted_fact" if stated else "inference", markers)
    return out
