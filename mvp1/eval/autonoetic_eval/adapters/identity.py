"""E04 adapter: the identity tables → ``scorers.identity`` outputs (R10's identity part).

After a replay (``mvp2.identity_replay``), every DS5a gold mention is looked up in what the
product stored, never in the gold's answer:

1. **The source item** the mention was seen in, from the world reference in its evidence: an
   uploaded document (the replay's ``doc_id`` → item map), a Gmail message
   (``gmail_messages.message_id``), a calendar event (the calendar's source and
   ``calendar_events.provider_event_id``) or a picked Drive file (its ``gdrive_file`` source).
2. **The alias** identity resolution recorded for it on that item: a connector record (email
   header, attendee, Drive owner) by its exact address, ``origin = 'observation'``; a name in
   text (document, email body, Drive file, a first name) by its name key,
   ``origin = 'extraction'``.
3. **The cluster**: the alias's entity followed through ``entity_redirects``
   (``entity_canonical_id``), so a merge puts two mentions in one cluster and an unmerge takes
   them apart again.

``bands`` gives the policy's outcome for each gold pair: ``merge`` when both mentions lead to
one entity, ``ask_user`` when an open review pair (``needs_review``) joins their two clusters,
``distinct`` otherwise. A mention with no item or no alias gets no cluster: the scorer counts
it as wrong (``scorers`` decision 1), and :class:`IdentityRead` lists why.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from autonoetic.identity.normalize import alias_hash, name_block_key, normalize_email
from sqlalchemy import text
from sqlalchemy.orm import Session

OBSERVED = ("email_header", "calendar_attendee", "drive_owner")  # connector records
EXTRACTED = ("document", "email_body", "drive", "first_name")  # names found in text


@dataclass
class IdentityRead:
    """The scorer's outputs and how each gold mention was found (or why not)."""

    clusters: dict[str, str] = field(default_factory=dict)
    bands: dict[str, str] = field(default_factory=dict)
    entity_of: dict[str, str] = field(default_factory=dict)  # mention → entity (no redirect)
    missing: dict[str, str] = field(default_factory=dict)  # mention → no_item | no_alias
    tables: dict[str, Any] = field(default_factory=dict)

    def outputs(self) -> dict[str, Any]:
        return {"clusters": dict(self.clusters), "bands": dict(self.bands)}

    def diagnostics(self) -> dict[str, Any]:
        return {
            "mentions_found": len(self.clusters),
            "mentions_missing": len(self.missing),
            "missing_by_reason": dict(Counter(self.missing.values())),
            "missing": dict(sorted(self.missing.items())),
            "tables": self.tables,
        }


def _mentions(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        for side in ("a", "b"):
            out.setdefault(str(row[side]["mention_id"]), row[side])
    return out


def source_item(
    session: Session, mention: dict[str, Any], documents: Mapping[str, UUID]
) -> UUID | None:
    """The stored item the mention's evidence points at (None: the product never stored it)."""
    evidence = mention["evidence"]
    kind = evidence["kind"]
    found: Any = None
    if kind == "document":
        return documents.get(str(evidence["doc_id"]))
    if kind in ("email", "email_header"):
        found = session.execute(
            text("SELECT source_item_id FROM gmail_messages WHERE message_id = :m"),
            {"m": str(evidence["message_id"])},
        ).scalar()
    elif kind == "calendar_attendee":
        found = session.execute(
            text(
                "SELECT e.source_item_id FROM calendar_events e"
                " JOIN sources s ON s.id = e.source_id"
                " WHERE s.provider_container_id = :c AND e.provider_event_id = :e"
                " ORDER BY e.source_item_id LIMIT 1"
            ),
            {"c": str(evidence["calendar_id"]), "e": str(evidence["event_id"])},
        ).scalar()
    elif kind in ("drive", "drive_owner"):
        found = session.execute(
            text(
                "SELECT i.id FROM source_items i JOIN sources s ON s.id = i.source_id"
                " WHERE s.source_type = 'gdrive_file' AND s.provider_container_id = :f"
                " ORDER BY i.first_seen_at LIMIT 1"
            ),
            {"f": str(evidence["file_id"])},
        ).scalar()
    return UUID(str(found)) if found is not None else None


def alias_entity(session: Session, mention: dict[str, Any], item_id: UUID) -> UUID | None:
    """The entity identity resolution gave this mention on that item (before redirects)."""
    if mention["kind"] in OBSERVED:
        address = normalize_email(mention.get("email"))
        if not address:
            return None
        alias_type, digest, origin = "email", alias_hash("email", address), "observation"
    else:
        key = name_block_key(str(mention["name"]))
        if not key:
            return None
        alias_type, digest, origin = "name", alias_hash("name", key), "extraction"
    found = session.execute(
        text(
            "SELECT entity_id FROM entity_aliases WHERE source_item_id = :i"
            " AND alias_type = :t AND value_hash = :h AND origin = :o"
            " ORDER BY created_at, id LIMIT 1"
        ),
        {"i": item_id, "t": alias_type, "h": digest, "o": origin},
    ).scalar()
    return UUID(str(found)) if found is not None else None


def _canonical(session: Session, entity_id: UUID) -> UUID:
    return UUID(
        str(session.execute(text("SELECT entity_canonical_id(:e)"), {"e": entity_id}).scalar())
    )


def _open_pairs(session: Session) -> set[frozenset[str]]:
    """Cluster pairs an open review question joins (followed through redirects)."""
    rows = session.execute(
        text(
            "SELECT entity_canonical_id(entity_id), entity_canonical_id(candidate_entity_id)"
            " FROM identity_candidates WHERE status = 'needs_review'"
        )
    ).all()
    return {frozenset((str(a), str(b))) for a, b in rows if a != b}


def _tables(session: Session) -> dict[str, Any]:
    def counts(sql: str) -> dict[str, int]:
        return {str(k): int(v) for k, v in session.execute(text(sql)).all()}

    return {
        "entities_by_status": counts(
            "SELECT status, count(*) FROM entities WHERE entity_type = 'person' GROUP BY status"
        ),
        "aliases_by_origin": counts("SELECT origin, count(*) FROM entity_aliases GROUP BY origin"),
        "candidates_by_status": counts(
            "SELECT status, count(*) FROM identity_candidates GROUP BY status"
        ),
        "decisions_by_reason": counts(
            "SELECT decision || ':' || reason_code, count(*) FROM identity_decisions GROUP BY 1"
        ),
        "redirects": int(
            session.execute(text("SELECT count(*) FROM entity_redirects")).scalar_one()
        ),
        # The questions put to the user: one insight-feed item each (one per cluster of open
        # pairs since M3-22b, one per pair before), by status.
        "review_items_by_status": counts(
            "SELECT status, count(*) FROM notifications WHERE kind = 'identity_review'"
            " GROUP BY status"
        ),
        # When each question reached the feed, in replay time (UTC), whatever its status now:
        # the per-day load against the insight budget (REQ-4.8-05, M3-26).
        "review_item_times": [
            str(t)
            for (t,) in session.execute(
                text(
                    "SELECT to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS')"
                    " FROM notifications WHERE kind = 'identity_review' ORDER BY created_at, id"
                )
            )
        ],
    }


def read_identity(
    session: Session, gold_rows: list[dict[str, Any]], documents: Mapping[str, UUID]
) -> IdentityRead:
    """The E04 outputs for ``gold_rows``, read in the replay user's tenant transaction."""
    read = IdentityRead()
    for mention_id, mention in sorted(_mentions(gold_rows).items()):
        item_id = source_item(session, mention, documents)
        if item_id is None:
            read.missing[mention_id] = "no_item"
            continue
        entity_id = alias_entity(session, mention, item_id)
        if entity_id is None:
            read.missing[mention_id] = "no_alias"
            continue
        read.entity_of[mention_id] = str(entity_id)
        read.clusters[mention_id] = str(_canonical(session, entity_id))
    asked = _open_pairs(session)
    for row in gold_rows:
        a, b = str(row["a"]["mention_id"]), str(row["b"]["mention_id"])
        if a not in read.clusters or b not in read.clusters:
            continue  # no band: the scorer counts it against band accuracy
        ca, cb = read.clusters[a], read.clusters[b]
        if ca == cb:
            band = "merge"
        elif frozenset((ca, cb)) in asked:
            band = "ask_user"
        else:
            band = "distinct"
        read.bands[str(row["pair_id"])] = band
    read.tables = _tables(session)
    return read
