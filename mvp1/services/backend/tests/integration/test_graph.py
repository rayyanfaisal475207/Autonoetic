"""GraphRepository against a real Neo4j 5 Community (MVP2 3; mvp2/README.md §7.4, A25).

Constraints and indexes, version-checked writes, bounded traversal, deletion residue,
PostgreSQL revalidation of returned IDs, and degraded results when Neo4j is unreachable or
stops. Tenant isolation is in ``test_isolation.py``.
"""

import time
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.ids import uuid7

from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Entity
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.repository import (
    GraphConflictError,
    GraphRepository,
    graph_repository_from,
)
from autonoetic.projection.graph.revalidate import revalidate_refs
from tests.integration.helpers import START, Database, make_tenant
from tests.integration.neo4j_helpers import Neo4jServer, connect, start_neo4j

pytestmark = pytest.mark.integration

P, PR, T = NodeLabel.PERSON, NodeLabel.PROJECT, NodeLabel.TOPIC


def _person(graph: GraphRepository, user: UUID, node: UUID, version: int = 1) -> None:
    assert graph.upsert_node(user, P, node, row_version=version, properties={"kind": "p"}).applied


def test_constraints_and_user_indexes_exist_for_every_label_and_type(
    graph: GraphRepository,
) -> None:
    assert graph.ensure_schema() == "ok"  # idempotent: the fixture already ran it
    names = set(graph.schema_names().items)
    for label in NodeLabel:
        assert f"{label.value.lower()}_canonical_id" in names
        assert f"{label.value.lower()}_user_id" in names
    for rel in RelType:
        assert f"{rel.value.lower()}_canonical_id" in names
        assert f"{rel.value.lower()}_user_id" in names


def test_canonical_id_is_unique_per_label(graph: GraphRepository) -> None:
    user, node = uuid4(), uuid4()
    _person(graph, user, node)
    _person(graph, user, node, version=2)  # same user, same node: an update, not a duplicate
    assert [v.row_version for v in graph.node_versions(user, P).items] == [2]
    # Another label may reuse the ID space: uniqueness is per label.
    assert graph.upsert_node(user, PR, node, row_version=1).applied
    with pytest.raises(GraphConflictError):
        graph.upsert_node(uuid4(), P, node, row_version=9)  # another tenant, same canonical ID
    assert [v.row_version for v in graph.node_versions(user, P).items] == [2]


def test_writes_are_version_checked_and_reserved_properties_refused(
    graph: GraphRepository,
) -> None:
    user, node = uuid4(), uuid4()
    _person(graph, user, node, version=3)
    stale = graph.upsert_node(user, P, node, row_version=2, properties={"kind": "old"})
    assert (stale.applied, stale.status, stale.detail) == (False, "ok", "stale")
    assert [v.row_version for v in graph.node_versions(user, P).items] == [3]
    with pytest.raises(ValueError, match="user_id"):
        graph.upsert_node(user, P, node, row_version=4, properties={"user_id": str(uuid4())})
    with pytest.raises(ValueError):
        graph.upsert_node(user, "Secret) DETACH DELETE (x", node, row_version=1)  # type: ignore[arg-type]


def test_edges_need_both_endpoints_and_traversal_follows_current_claims(
    graph: GraphRepository,
) -> None:
    user = uuid4()
    ali, project, topic, old_topic = uuid4(), uuid4(), uuid4(), uuid4()
    _person(graph, user, ali)
    graph.upsert_node(user, PR, project, row_version=1)
    graph.upsert_node(user, T, topic, row_version=1)
    graph.upsert_node(user, T, old_topic, row_version=1)

    missing = graph.upsert_edge(
        user, RelType.WORKS_ON, uuid4(), source=(P, ali), target=(PR, uuid4()), row_version=1
    )
    assert (missing.applied, missing.detail) == (False, "missing_endpoint")

    works_on = uuid4()
    assert graph.upsert_edge(
        user, RelType.WORKS_ON, works_on, source=(P, ali), target=(PR, project), row_version=1
    ).applied
    assert graph.upsert_edge(
        user, RelType.ABOUT_TOPIC, uuid4(), source=(PR, project), target=(T, topic), row_version=1
    ).applied
    assert graph.upsert_edge(
        user,
        RelType.ABOUT_TOPIC,
        uuid4(),
        source=(PR, project),
        target=(T, old_topic),
        row_version=2,
        claim_status="superseded",
    ).applied

    one_hop = graph.neighbours(user, P, ali)
    assert (one_hop.status, [(r.label, r.canonical_id, r.depth) for r in one_hop.items]) == (
        "ok",
        [(PR, project, 1)],
    )
    two_hops = graph.neighbours(user, P, ali, hops=2)
    assert {(r.canonical_id, r.depth) for r in two_hops.items} == {(project, 1), (topic, 2)}
    assert next(r for r in two_hops.items if r.canonical_id == topic).via == (
        "WORKS_ON",
        "ABOUT_TOPIC",
    )
    history = graph.neighbours(user, P, ali, hops=2, include_superseded=True)
    assert old_topic in {r.canonical_id for r in history.items}
    only_works_on = graph.neighbours(user, P, ali, hops=2, rel_types=[RelType.WORKS_ON])
    assert [r.canonical_id for r in only_works_on.items] == [project]
    with pytest.raises(ValueError, match="hops"):
        graph.neighbours(user, P, ali, hops=3)
    assert [v.canonical_id for v in graph.edge_versions(user, RelType.WORKS_ON).items] == [works_on]


def test_deletion_leaves_no_residue(graph: GraphRepository) -> None:
    user, a, b, c = uuid4(), uuid4(), uuid4(), uuid4()
    for node in (a, b, c):
        _person(graph, user, node)
    graph.upsert_edge(
        user, RelType.SUPERVISES, uuid4(), source=(P, a), target=(P, b), row_version=1
    )
    assert graph.residue(user).count == 4  # three nodes and one relationship

    assert graph.delete_nodes(user, P, [a]).count == 1  # and its relationship
    assert graph.residue(user, P, [a]).count == 0
    assert graph.residue(user).count == 2
    assert graph.delete_nodes(user, P, []).count == 0

    assert graph.delete_user(user, batch=1).count == 2
    assert graph.residue(user).count == 0


def test_returned_ids_are_revalidated_in_postgresql(
    database: Database, clock: SimulatedClock, graph: GraphRepository
) -> None:
    tenant = make_tenant(database.app, START, label="graph-reval")
    live, deleted, unknown = uuid7(START), uuid7(START), uuid4()
    with tenant_transaction(database.sync, tenant.user_id) as session:
        for entity_id, status in ((live, "active"), (deleted, "deleted")):
            session.add(
                Entity(
                    id=entity_id,
                    user_id=tenant.user_id,
                    entity_type="person",
                    display_name="Sara",
                    name_key="sara",
                    email_key=None,
                    is_self=False,
                    status=status,
                    created_at=START,
                    row_version=1,
                )
            )
    me = uuid4()
    _person(graph, tenant.user_id, me)
    for node in (live, deleted, unknown):
        _person(graph, tenant.user_id, node)
        graph.upsert_edge(
            tenant.user_id,
            RelType.MEMBER_OF,
            uuid4(),
            source=(P, me),
            target=(P, node),
            row_version=1,
        )
    refs = graph.neighbours(tenant.user_id, P, me).items
    assert {r.canonical_id for r in refs} == {live, deleted, unknown}
    with tenant_transaction(database.sync, tenant.user_id) as session:
        checked = revalidate_refs(session, refs)
    assert ([r.canonical_id for r in checked.refs], checked.dropped) == ([live], 2)


def test_capability_off_reports_disabled_and_never_connects() -> None:
    graph = graph_repository_from(Settings(graph_enabled=False))
    assert not graph.enabled
    assert graph.health() == "disabled"
    assert graph.neighbours(uuid4(), P, uuid4()).status == "disabled"
    write = graph.upsert_node(uuid4(), P, uuid4(), row_version=1)
    assert (write.applied, write.degraded) == (False, True)


def test_unreachable_neo4j_degrades_quickly_instead_of_failing() -> None:
    settings = Settings(
        graph_enabled=True,
        neo4j_url="bolt://127.0.0.1:1",
        neo4j_password="unused-password",  # noqa: S106
        neo4j_timeout_s=1.0,
    )
    graph = graph_repository_from(settings)
    try:
        user = uuid4()
        started = time.monotonic()
        assert graph.health() == "unavailable"
        assert graph.neighbours(user, P, uuid4()).status == "unavailable"
        assert graph.node_versions(user, P).degraded
        write = graph.upsert_node(user, P, uuid4(), row_version=1)
        assert (write.applied, write.status) == (False, "unavailable")
        assert graph.residue(user).degraded  # unknown, never reported as zero residue
        assert graph.ensure_schema() == "unavailable"
        # One timeout, then the repository skips Neo4j until retry_after_s has passed.
        assert time.monotonic() - started < 10
    finally:
        graph.close()


def test_neo4j_stopping_mid_run_degrades_and_recovers_on_restart() -> None:
    """A dedicated container, stopped while in use: reads and writes report ``unavailable``
    instead of raising. After a restart a new repository reads what was written before."""
    container, server = start_neo4j()
    try:
        graph = connect(server, retry_after_s=0.0)
        user, node = uuid4(), uuid4()
        assert graph.ensure_schema() == "ok"
        _person(graph, user, node)
        container.get_wrapped_container().stop(timeout=10)
        assert graph.neighbours(user, P, node).status == "unavailable"
        assert graph.upsert_node(user, P, uuid4(), row_version=1).status == "unavailable"
        assert graph.health() == "unavailable"
        graph.close()

        container.get_wrapped_container().start()
        container.get_wrapped_container().reload()
        port = container.get_wrapped_container().ports["7687/tcp"][0]["HostPort"]
        restarted = Neo4jServer(
            f"bolt://{container.get_container_host_ip()}:{port}", server.user, server.password
        )
        deadline = time.monotonic() + 90
        graph = connect(restarted, retry_after_s=0.0)
        while graph.health() != "ok":
            assert time.monotonic() < deadline, "Neo4j did not come back"
            time.sleep(1)
        assert [v.canonical_id for v in graph.node_versions(user, P).items] == [node]
        graph.close()
    finally:
        container.stop()
