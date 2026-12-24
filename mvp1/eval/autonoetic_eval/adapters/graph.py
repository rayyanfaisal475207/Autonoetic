"""E05 adapter: the graph → ``scorers.graph`` outputs (R10).

The relations the world model holds at the end of a replay are read from the graph, the way
graph features read it (:func:`autonoetic.retrieval.graph.neighbours`): from Neo4j when a
``GraphRepository`` is given and up, otherwise from the PostgreSQL fallback traversal over the
same canonical graph (``graph_unavailable``). The tests use the fallback (no Neo4j container).

1. **Edges.** The canonical graph (:func:`autonoetic.projection.graph.source.load_graph`, the
   reader the projector, reconciliation and the fallback share) gives every relation edge
   (``WORKS_ON``, ``MEMBER_OF``, ``SUPERVISES``: the latest version of each relationship, not
   its superseded history) and every ``OWES`` edge from a commitment's owner.
2. **Traversal.** An edge counts only when its far end is reached from its subject in one hop
   through ``neighbours`` (former and possible edges included), so with Neo4j up the output is
   what Neo4j returns and an edge the store lost is missing, never filled in from PostgreSQL.
3. **Rows.** Each kept relation edge is its ``relationships`` version (predicate as the subject
   states it, qualifier, ``rel_status``, ``valid_from``/``valid_until``, owner); each commitment
   is its ``commitments`` row: subject and owner are the owner once established, the object its
   description, status ``possible`` while the owner is uncertain or unknown. An owner the
   system keeps as uncertain ("Someone should…", "We'll…") is no owner, as in R7's policy and
   the commitment score (``kept_uncertain``), so such a commitment has no subject. Status is
   ``former`` when every source item it was found in is gone, else ``current``. The owner counts only when the
   traversal reaches it from the commitment (``OWES``).
4. **World names.** Entities become world IDs through ``names`` (the replay's map, followed
   through redirects); an entity it can't name stays ``entity:<id>`` and matches nothing.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic.db.models import Commitment, CommitmentEvidence, Evidence, Relationship, SourceItem
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.projection.graph.source import SUPERSEDED, load_graph
from autonoetic.retrieval.graph import neighbours
from sqlalchemy import select, text
from sqlalchemy.orm import Session

RELATIONS = (RelType.WORKS_ON, RelType.MEMBER_OF, RelType.SUPERVISES)
TRAVERSED = (*RELATIONS, RelType.OWES)


@dataclass
class GraphRead:
    relations: list[dict[str, Any]] = field(default_factory=list)
    via: set[str] = field(default_factory=set)  # neo4j | postgres
    unreached: int = 0  # canonical edges the traversal did not return
    unnamed: int = 0  # relations with an entity the replay can't name

    def outputs(self) -> dict[str, Any]:
        return {"relations": list(self.relations)}

    def diagnostics(self) -> dict[str, Any]:
        return {
            "relations": len(self.relations),
            "via": sorted(self.via),
            "unreached": self.unreached,
            "unnamed": self.unnamed,
        }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class _Names:
    def __init__(self, session: Session, names: Mapping[UUID, str]) -> None:
        self.session, self.names = session, names

    def __call__(self, entity_id: UUID | None) -> str | None:
        if entity_id is None:
            return None
        if entity_id in self.names:
            return self.names[entity_id]
        canonical = self.session.execute(
            text("SELECT entity_canonical_id(:e)"), {"e": entity_id}
        ).scalar()
        found = UUID(str(canonical)) if canonical is not None else entity_id
        return self.names.get(found, f"entity:{entity_id}")


def read_relations(
    session: Session,
    user_id: UUID,
    names: Mapping[UUID, str],
    *,
    graph: GraphRepository | None = None,
) -> GraphRead:
    """E05 outputs, read in ``user_id``'s tenant transaction (see the module docstring)."""
    read = GraphRead()
    name = _Names(session, names)
    canonical = load_graph(session)
    edges = [
        e
        for e in canonical.edges.values()
        if e.rel_type in RELATIONS and e.claim_status != SUPERSEDED
    ]
    reached: dict[tuple[NodeLabel, UUID], set[UUID]] = {}

    def reach(label: NodeLabel, node_id: UUID) -> set[UUID]:
        if (label, node_id) not in reached:
            found = neighbours(
                session,
                graph,
                user_id,
                label,
                node_id,
                hops=1,
                rel_types=TRAVERSED,
                include_superseded=True,
            )
            read.via.add(found.source)
            reached[(label, node_id)] = {r.canonical_id for r in found.refs}
        return reached[(label, node_id)]

    for edge in sorted(edges, key=lambda e: (e.rel_type.value, str(e.canonical_id))):
        row = session.get(Relationship, edge.canonical_id)
        if row is None:
            continue
        subject_node = edge.target if row.predicate == "supervised_by" else edge.source
        far = edge.source if subject_node == edge.target else edge.target
        if far[1] not in reach(subject_node[0], subject_node[1]):
            read.unreached += 1
            continue
        subject = name(subject_node[1])
        obj = name(far[1])
        owner = name(row.owner_entity_id)
        if any(str(v).startswith("entity:") for v in (subject, obj, owner)):
            read.unnamed += 1
        read.relations.append(
            {
                "subject": subject,
                "predicate": row.predicate,
                "object": obj,
                "qualifier": row.qualifier_key,
                "status": row.rel_status,
                "valid_from": _iso(row.valid_from),
                "valid_to": _iso(row.valid_until),
                "owner": owner,
            }
        )
    read.relations += _commitments(session, name, reach, read)
    return read


def _commitments(
    session: Session, name: _Names, reach: Callable[[NodeLabel, UUID], set[UUID]], read: GraphRead
) -> list[dict[str, Any]]:
    out = []
    rows = session.scalars(
        select(Commitment).where(Commitment.confirmation != "rejected").order_by(Commitment.id)
    ).all()
    for row in rows:
        found = reach(NodeLabel.COMMITMENT, row.id)
        owner_id = (
            session.execute(
                text("SELECT entity_canonical_id(:e)"), {"e": row.owner_entity_id}
            ).scalar()
            if row.owner_entity_id is not None
            else None
        )
        owner = None
        if owner_id is not None:
            if UUID(str(owner_id)) in found:
                owner = name(UUID(str(owner_id)))
            else:
                read.unreached += 1
        statuses = set(
            session.scalars(
                select(SourceItem.status)
                .join(Evidence, Evidence.source_item_id == SourceItem.id)
                .join(CommitmentEvidence, CommitmentEvidence.evidence_id == Evidence.id)
                .where(CommitmentEvidence.commitment_id == row.id)
            )
        )
        status = (
            "possible"
            if owner is None or row.uncertain
            else ("former" if statuses and "active" not in statuses else "current")
        )
        if row.uncertain:
            owner = None  # R7: an uncertain owner is not stated as the owner
        if owner is not None and owner.startswith("entity:"):
            read.unnamed += 1
        out.append(
            {
                "subject": owner,
                "predicate": "commitment",
                "object": row.description,
                "qualifier": None,
                "status": status,
                "valid_from": _iso(row.created_at),
                "valid_to": None,
                "owner": owner,
            }
        )
    return out
