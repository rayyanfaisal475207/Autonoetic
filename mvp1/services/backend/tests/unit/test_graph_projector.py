"""The graph projector's decisions without a database or Neo4j (MVP2 3).

A fake repository stands in for Neo4j and a mock session for PostgreSQL; the projector against
real servers is in ``tests/integration/test_graph_projection.py``.
"""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

from autonoetic.projection.graph.model import GraphCount, GraphWrite, NodeLabel, RelType
from autonoetic.projection.graph.projector import _apply, _Run
from autonoetic.projection.graph.repository import GraphConflictError
from autonoetic.projection.graph.source import (
    CanonicalGraph,
    EdgeSpec,
    NodeSpec,
    _Entities,
    derived_edge_id,
)

NOW = datetime(2026, 12, 13, 9, tzinfo=UTC)
P, PR = NodeLabel.PERSON, NodeLabel.PROJECT


class FakeGraph:
    """Neo4j as a dict; ``down_after`` calls, it answers ``unavailable``."""

    enabled = True

    def __init__(self, down_after: int | None = None) -> None:
        self.nodes: dict[tuple[str, UUID], int] = {}
        self.edges: dict[tuple[str, UUID], tuple[UUID, UUID, int]] = {}
        self.calls: list[str] = []
        self.down_after = down_after

    def _down(self, name: str) -> bool:
        self.calls.append(name)
        return self.down_after is not None and len(self.calls) > self.down_after

    def upsert_node(self, user_id: UUID, label: NodeLabel, cid: UUID, **kw: Any) -> GraphWrite:
        if self._down("upsert_node"):
            return GraphWrite(False, "unavailable")
        stored = self.nodes.get((label.value, cid))
        if stored is not None and stored > kw["row_version"]:
            return GraphWrite(False, "ok", "stale")
        self.nodes[(label.value, cid)] = kw["row_version"]
        return GraphWrite(True, "ok")

    def upsert_edge(self, user_id: UUID, rel: RelType, cid: UUID, **kw: Any) -> GraphWrite:
        if self._down("upsert_edge"):
            return GraphWrite(False, "unavailable")
        src, dst = kw["source"], kw["target"]
        if (src[0].value, src[1]) not in self.nodes or (dst[0].value, dst[1]) not in self.nodes:
            return GraphWrite(False, "ok", "missing_endpoint")
        stored = self.edges.get((rel.value, cid))
        if stored is not None and (stored[0], stored[1]) != (src[1], dst[1]):
            raise GraphConflictError("upsert_edge")
        self.edges[(rel.value, cid)] = (src[1], dst[1], kw["row_version"])
        return GraphWrite(True, "ok")

    def delete_nodes(self, user_id: UUID, label: NodeLabel, ids: list[UUID]) -> GraphCount:
        if self._down("delete_nodes"):
            return GraphCount(0, "unavailable")
        removed = 0
        for cid in ids:
            if self.nodes.pop((label.value, cid), None) is not None:
                removed += 1
                for key, (s, d, _) in list(self.edges.items()):
                    if cid in (s, d):
                        del self.edges[key]
        return GraphCount(removed, "ok")

    def delete_edges(self, user_id: UUID, rel: RelType, ids: list[UUID]) -> GraphCount:
        if self._down("delete_edges"):
            return GraphCount(0, "unavailable")
        return GraphCount(sum(self.edges.pop((rel.value, c), None) is not None for c in ids), "ok")


def _row(spec: NodeSpec | EdgeSpec, state: str = "projected") -> MagicMock:
    return MagicMock(row_version=spec.row_version, fingerprint=spec.fingerprint, state=state)


def _world() -> tuple[CanonicalGraph, NodeSpec, NodeSpec, EdgeSpec]:
    ali = NodeSpec(P, uuid4(), 1, properties={"kind": "person"})
    fyp = NodeSpec(PR, uuid4(), 3, properties={"kind": "project"})
    works = EdgeSpec(RelType.WORKS_ON, uuid4(), (P, ali.canonical_id), (PR, fyp.canonical_id))
    graph = CanonicalGraph({ali.key: ali, fyp.key: fyp}, {works.key: works})
    return graph, ali, fyp, works


def _run(fake: FakeGraph, desired: CanonicalGraph, status: dict[Any, Any]) -> _Run:
    return _Run(MagicMock(), fake, uuid4(), desired, status, NOW)  # type: ignore[arg-type]


def test_only_changed_items_are_written_and_vanished_ones_removed() -> None:
    desired, ali, fyp, works = _world()
    fake = FakeGraph()
    first = _apply(_run(fake, desired, {}))
    assert (first.status, first.written, first.unchanged, first.pending) == ("ok", 3, 0, 0)

    gone = NodeSpec(P, uuid4(), 1)
    fake.nodes[(P.value, gone.canonical_id)] = 1
    status = {ali.key: _row(ali), fyp.key: _row(fyp), works.key: _row(works), gone.key: _row(gone)}
    newer = NodeSpec(PR, fyp.canonical_id, 4, properties={"kind": "project"})
    changed = CanonicalGraph({ali.key: ali, newer.key: newer}, desired.edges)
    fake.calls.clear()
    second = _apply(_run(fake, changed, status))
    assert (second.written, second.removed, second.unchanged) == (1, 1, 2)
    assert fake.calls == ["delete_nodes", "upsert_node"]
    assert fake.nodes[(PR.value, fyp.canonical_id)] == 4
    assert (P.value, gone.canonical_id) not in fake.nodes


def test_neo4j_going_away_mid_run_leaves_the_rest_pending() -> None:
    desired, *_ = _world()
    fake = FakeGraph(down_after=1)  # the first node lands, then Neo4j is gone
    result = _apply(_run(fake, desired, {}))
    assert (result.status, result.written, result.pending) == ("unavailable", 1, 2)
    assert not result.complete


def test_a_graph_ahead_of_postgresql_is_recreated_with_its_edges() -> None:
    desired, ali, fyp, works = _world()
    fake = FakeGraph()
    _apply(_run(fake, desired, {}))
    fake.nodes[(PR.value, fyp.canonical_id)] = 99  # a hand edit or a restore of PostgreSQL
    status = {ali.key: _row(ali), works.key: _row(works)}  # fyp's status row lost
    result = _apply(_run(fake, desired, status))
    assert result.complete
    assert fake.nodes[(PR.value, fyp.canonical_id)] == 3
    assert (RelType.WORKS_ON.value, works.canonical_id) in fake.edges  # rewritten after re-create


def test_a_moved_relationship_is_deleted_and_recreated_between_the_new_endpoints() -> None:
    desired, ali, fyp, works = _world()
    fake = FakeGraph()
    _apply(_run(fake, desired, {}))
    bilal = NodeSpec(P, uuid4(), 1)
    moved = EdgeSpec(
        RelType.WORKS_ON, works.canonical_id, (P, bilal.canonical_id), (PR, fyp.canonical_id)
    )
    unmerged = CanonicalGraph({**desired.nodes, bilal.key: bilal}, {moved.key: moved})
    status = {ali.key: _row(ali), fyp.key: _row(fyp), works.key: _row(works)}
    result = _apply(_run(fake, unmerged, status))
    assert result.complete
    src, _, _ = fake.edges[(RelType.WORKS_ON.value, works.canonical_id)]
    assert src == bilal.canonical_id


def test_a_lost_endpoint_is_written_again_before_its_edge() -> None:
    desired, ali, fyp, works = _world()
    fake = FakeGraph()
    _apply(_run(fake, desired, {}))
    del fake.nodes[(P.value, ali.canonical_id)]  # the graph lost a node it had
    status = {ali.key: _row(ali), fyp.key: _row(fyp)}  # the edge's row is missing
    result = _apply(_run(fake, desired, status))
    assert result.complete and (P.value, ali.canonical_id) in fake.nodes


def test_pending_rows_are_written_again() -> None:
    desired, ali, fyp, works = _world()
    fake = FakeGraph()
    status = {ali.key: _row(ali, "pending"), fyp.key: _row(fyp), works.key: _row(works)}
    fake.nodes[(PR.value, fyp.canonical_id)] = 3
    fake.edges[(RelType.WORKS_ON.value, works.canonical_id)] = (
        ali.canonical_id,
        fyp.canonical_id,
        1,
    )
    result = _apply(_run(fake, desired, status))
    assert (result.written, result.unchanged) == (1, 2)


def test_fingerprints_follow_versions_endpoints_and_properties() -> None:
    a, b, c = uuid4(), uuid4(), uuid4()
    edge = EdgeSpec(RelType.SUPERVISES, a, (P, b), (PR, c))
    assert edge.fingerprint == EdgeSpec(RelType.SUPERVISES, a, (P, b), (PR, c)).fingerprint
    assert edge.fingerprint != EdgeSpec(RelType.SUPERVISES, a, (P, c), (PR, b)).fingerprint
    assert edge.fingerprint != EdgeSpec(RelType.SUPERVISES, a, (P, b), (PR, c), 2).fingerprint
    node = NodeSpec(P, a, 1, properties={"kind": "person"})
    assert node.fingerprint != NodeSpec(P, a, 1, properties={"kind": "org"}).fingerprint
    assert derived_edge_id(RelType.MENTIONS, a, b) == derived_edge_id(RelType.MENTIONS, a, b)
    assert derived_edge_id(RelType.MENTIONS, a, b) != derived_edge_id(RelType.MENTIONS, b, a)


def test_redirects_lead_to_the_active_entity() -> None:
    absorbed, middle, survivor, deleted = uuid4(), uuid4(), uuid4(), uuid4()
    entities = _Entities(
        label={survivor: P},
        version={survivor: 2},
        is_self=set(),
        redirect={absorbed: middle, middle: survivor, deleted: uuid4()},
    )
    assert entities.canonical(absorbed) == survivor
    assert entities.canonical(survivor) == survivor
    assert entities.canonical(deleted) is None  # leads nowhere live
    assert entities.canonical(None) is None
    assert entities.members({survivor}) == {absorbed, middle, survivor}
