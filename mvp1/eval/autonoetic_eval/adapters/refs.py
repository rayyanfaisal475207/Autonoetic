"""Product IDs → world references, read from the tables after a replay (R10).

Every MVP 2 scorer compares against world references: a document version ``<doc>@<v>``, a
calendar event ``calendar:<event>``, a Gmail message ``gmail:<thread>/<m>``, a picked Drive
version ``drive:<file>@<v>``, a world fact ID, a world person ID, a world commitment ID. The
product cites its own IDs (chunks, fact versions, calendar events, entities, commitments). This
module is the lookup between the two, read under the replay user's RLS, never from the gold:

* a **source item** is placed by its provider item ID, which the world-model replay
  (:mod:`autonoetic_eval.mvp2.world_model`) sets to the world's item key (``<doc>``,
  ``calendar:<event>``, ``gmail:<thread>/<m>``, ``drive:<file>``); documents and Drive files
  add the stored version number. An item a harness replay uploaded is placed through its
  ``doc_id`` → item map instead (``documents``);
* a **chunk** is placed by its document version's item; a **fact version** by the item of its
  newest supporting evidence; a **calendar event** by its item;
* a **fact**, an **entity** or a **commitment** is placed by the maps the replay kept when it
  created them (``facts``, ``people``, ``commitments``); an entity is followed through
  ``entity_redirects`` first, so a merge keeps its world person.

:class:`DbRefs` is the :class:`autonoetic_eval.adapters.brief.WorldRefs` the brief adapter
needs, and :meth:`DbRefs.chunk` is what the Why-not adapter places sources with.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

VERSIONED = ("drive:",)  # world keys with a version besides documents
UNVERSIONED = ("gmail:", "calendar:")


def world_source(key: str, version_no: int | None) -> str:
    """The world reference of a stored item key and version (``cs401-syllabus``, 2 →
    ``cs401-syllabus@2``; Gmail and calendar items have no version)."""
    if key.startswith(UNVERSIONED) or version_no is None:
        return key
    return f"{key}@{version_no}"


def _uuid(value: str) -> UUID | None:
    try:
        return UUID(str(value))
    except ValueError:
        return None


@dataclass
class DbRefs:
    """World references for product IDs, read in ``session`` (the replay user's tenant
    transaction). Unplaced IDs give None; the adapters say so (``unresolved:<id>``)."""

    session: Session
    facts: Mapping[UUID, str] = field(default_factory=dict)  # stored fact → world fact
    people: Mapping[UUID, str] = field(default_factory=dict)  # entity → world person
    commitments: Mapping[UUID, str] = field(default_factory=dict)  # commitment → world
    documents: Mapping[UUID, str] = field(default_factory=dict)  # harness item → doc_id

    def _item(self, item_id: UUID, version_no: int | None) -> str | None:
        if item_id in self.documents:
            return world_source(self.documents[item_id], version_no)
        key = self.session.execute(
            text("SELECT provider_item_id FROM source_items WHERE id = :i"), {"i": item_id}
        ).scalar()
        return world_source(str(key), version_no) if key else None

    def chunk(self, chunk_id: UUID) -> str | None:
        row = self.session.execute(
            text(
                "SELECT v.source_item_id, v.version_no FROM chunks c"
                " JOIN document_versions v ON v.id = c.document_version_id WHERE c.id = :c"
            ),
            {"c": chunk_id},
        ).first()
        return self._item(row[0], int(row[1])) if row is not None else None

    def fact_version_source(self, version_id: UUID) -> str | None:
        row = self.session.execute(
            text(
                "SELECT e.source_item_id, v.version_no FROM fact_version_evidence fe"
                " JOIN evidence e ON e.id = fe.evidence_id"
                " LEFT JOIN document_versions v ON v.id = e.document_version_id"
                " WHERE fe.fact_version_id = :f AND fe.role = 'supports'"
                " ORDER BY e.evidence_time DESC, e.id LIMIT 1"
            ),
            {"f": version_id},
        ).first()
        if row is None:
            return None
        return self._item(row[0], int(row[1]) if row[1] is not None else None)

    def event(self, event_id: UUID) -> str | None:
        item = self.session.execute(
            text("SELECT source_item_id FROM calendar_events WHERE id = :e"), {"e": event_id}
        ).scalar()
        return self._item(UUID(str(item)), None) if item is not None else None

    # --- WorldRefs ---------------------------------------------------------------------------

    def source(self, evidence_id: str) -> str | None:
        found = _uuid(evidence_id)
        if found is None:
            return None
        return self.chunk(found) or self.fact_version_source(found) or self.event(found)

    def fact(self, version_id: str) -> tuple[str, str] | None:
        found = _uuid(version_id)
        if found is None:
            return None
        row = self.session.execute(
            text("SELECT fact_id, value_display FROM fact_versions WHERE id = :v"), {"v": found}
        ).first()
        if row is None or row[0] not in self.facts:
            return None
        return self.facts[row[0]], str(row[1] or "")

    def person(self, entity_id: str) -> str | None:
        found = _uuid(entity_id)
        if found is None:
            return None
        if found in self.people:
            return self.people[found]
        canonical = self.session.execute(
            text("SELECT entity_canonical_id(:e)"), {"e": found}
        ).scalar()
        return self.people.get(UUID(str(canonical))) if canonical is not None else None

    def commitment(self, commitment_id: str) -> str | None:
        found = _uuid(commitment_id)
        return self.commitments.get(found) if found is not None else None
