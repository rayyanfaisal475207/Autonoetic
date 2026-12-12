"""Revalidate graph IDs in PostgreSQL (mvp2/README.md A25, §11 "PostgreSQL is the only truth").

The graph is derived and has no row-level security, so nothing read from it is trusted: every
:class:`~autonoetic.projection.graph.model.GraphRef` is looked up again in its canonical table,
in a tenant transaction where RLS hides other users' rows. A ref survives only if the row
exists, belongs to the caller (RLS) and is still live. Callers (graph retriever, briefs,
agents) use what this returns, never the raw refs.

Canonical table per label (the contract the projector writes to):

* Person, Organization, Project, Course, Topic → ``entities`` (``status = 'active'``)
* Event → ``calendar_events``
* Document → ``source_items`` (``status = 'active'``: deleted or excluded items are gone)
* Commitment → ``commitments``
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import CalendarEvent, Commitment, Entity, SourceItem
from autonoetic.metrics import GRAPH_REVALIDATION_DROPS
from autonoetic.projection.graph.model import GraphRef, NodeLabel

ENTITY_LABELS = frozenset(
    {
        NodeLabel.PERSON,
        NodeLabel.ORGANIZATION,
        NodeLabel.PROJECT,
        NodeLabel.COURSE,
        NodeLabel.TOPIC,
    }
)


@dataclass(frozen=True)
class Revalidated:
    refs: tuple[GraphRef, ...]  # confirmed by PostgreSQL, in the graph's order
    dropped: int  # refs PostgreSQL did not confirm (stale projection, deleted, other tenant)


def _live_ids(session: Session, label: NodeLabel, ids: list[UUID]) -> set[UUID]:
    if label in ENTITY_LABELS:
        query = select(Entity.id).where(Entity.id.in_(ids), Entity.status == "active")
    elif label is NodeLabel.EVENT:
        query = select(CalendarEvent.id).where(CalendarEvent.id.in_(ids))
    elif label is NodeLabel.DOCUMENT:
        query = select(SourceItem.id).where(SourceItem.id.in_(ids), SourceItem.status == "active")
    elif label is NodeLabel.COMMITMENT:
        query = select(Commitment.id).where(Commitment.id.in_(ids))
    else:  # a label added to the vocabulary without a canonical table: trust nothing
        return set()
    return set(session.scalars(query))


def revalidate_refs(session: Session, refs: Sequence[GraphRef]) -> Revalidated:
    """Keep the refs PostgreSQL confirms. ``session`` must be a tenant transaction
    (``tenant_transaction(engine, user_id)``) for the user the graph was queried for."""
    by_label: dict[NodeLabel, list[UUID]] = {}
    for ref in refs:
        by_label.setdefault(ref.label, []).append(ref.canonical_id)
    live: set[tuple[NodeLabel, UUID]] = set()
    for label, ids in by_label.items():
        live.update((label, i) for i in _live_ids(session, label, ids))
    kept = tuple(ref for ref in refs if (ref.label, ref.canonical_id) in live)
    dropped = len(refs) - len(kept)
    if dropped:
        GRAPH_REVALIDATION_DROPS.inc(dropped)
    return Revalidated(kept, dropped)
