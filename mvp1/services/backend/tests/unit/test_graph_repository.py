"""GraphRepository without a server (MVP2 3): scoping, validation and degraded results.

The behaviour against a real Neo4j is in ``tests/integration/test_graph.py`` and the tenant
isolation suite.
"""

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from neo4j.exceptions import (
    ConstraintError,
    Neo4jError,
    ServiceUnavailable,
    SessionExpired,
    TransientError,
)
from prometheus_client import REGISTRY

from autonoetic.config import Settings
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.repository import (
    GraphConflictError,
    GraphRepository,
    graph_repository_from,
)

P = NodeLabel.PERSON


class _Record:
    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def data(self) -> dict[str, Any]:
        return dict(self._data)


class FakeDriver:
    """Records queries; answers with ``rows`` or raises ``error``."""

    def __init__(
        self,
        rows: Callable[[str, dict[str, Any]], list[dict[str, Any]]] | None = None,
        error: BaseException | None = None,
    ) -> None:
        self.rows = rows or (lambda _q, _p: [])
        self.error = error
        self.calls: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        self.closed = False

    def execute_query(self, query: str, params: dict[str, Any], **kwargs: Any) -> Any:
        self.calls.append((query, params, kwargs))
        if self.error is not None:
            raise self.error
        return [_Record(r) for r in self.rows(query, params)], None, None

    def verify_connectivity(self) -> None:
        if self.error is not None:
            raise self.error

    def close(self) -> None:
        self.closed = True


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _hydrate(code: str) -> Neo4jError:
    return Neo4jError._hydrate_neo4j(code=code, message="m")  # noqa: SLF001


def _degraded_count(operation: str, reason: str) -> float:
    return (
        REGISTRY.get_sample_value(
            "autonoetic_graph_degraded_total", {"operation": operation, "reason": reason}
        )
        or 0.0
    )


def _every_operation(graph: GraphRepository, user: UUID) -> list[Any]:
    node, other = uuid4(), uuid4()
    return [
        graph.upsert_node(user, P, node, row_version=1),
        graph.upsert_edge(
            user, RelType.WORKS_ON, uuid4(), source=(P, node), target=(P, other), row_version=1
        ),
        graph.delete_nodes(user, P, [node]),
        graph.delete_edges(user, RelType.WORKS_ON, [uuid4()]),
        graph.delete_user(user),
        graph.residue(user),
        graph.node_versions(user, P),
        graph.edge_versions(user, RelType.WORKS_ON),
        graph.neighbours(user, P, node, hops=2),
    ]


def test_capability_off_is_disabled_everywhere_and_never_raises() -> None:
    graph = GraphRepository(None)
    before = _degraded_count("neighbours", "disabled")
    assert not graph.enabled
    assert graph.health() == "disabled"
    assert graph.ensure_schema() == "disabled"
    assert graph.schema_names().status == "disabled"
    assert all(result.status == "disabled" for result in _every_operation(graph, uuid4()))
    assert all(result.degraded for result in _every_operation(graph, uuid4()))
    assert _degraded_count("neighbours", "disabled") == before + 2
    graph.close()  # nothing to close


def test_settings_flag_off_builds_no_driver() -> None:
    assert not graph_repository_from(Settings(graph_enabled=False)).enabled


def test_settings_flag_on_builds_a_driver_without_connecting() -> None:
    settings = Settings(
        graph_enabled=True,
        neo4j_url="bolt://127.0.0.1:1",
        neo4j_password="never-used",  # noqa: S106
    )
    graph = graph_repository_from(settings)
    try:
        assert graph.enabled  # constructing it does not touch the network
    finally:
        graph.close()


def test_every_query_is_scoped_by_the_callers_user_id() -> None:
    driver = FakeDriver(rows=lambda q, p: [{"present": True}] if "present" in q else [])
    graph = GraphRepository(driver)
    user = uuid4()
    _every_operation(graph, user)
    assert len(driver.calls) >= 9
    for query, params, kwargs in driver.calls:
        assert "$user_id" in query, query
        assert params["user_id"] == str(user)
        assert kwargs["database_"] == "neo4j"


@pytest.mark.parametrize(
    "error",
    [
        ServiceUnavailable("down"),
        SessionExpired("gone"),
        TransientError("busy"),
        OSError("reset"),
        _hydrate("Neo.ClientError.Security.Unauthorized"),
        _hydrate("Neo.ClientError.Database.DatabaseNotFound"),
    ],
)
def test_neo4j_failures_degrade_instead_of_raising(error: BaseException) -> None:
    clock = Clock()
    driver = FakeDriver(error=error)
    graph = GraphRepository(driver, retry_after_s=15, monotonic=clock)
    user = uuid4()
    first = graph.neighbours(user, P, uuid4())
    assert (first.status, first.items, first.degraded) == ("unavailable", (), True)
    assert len(driver.calls) == 1
    # Within retry_after_s the repository does not call Neo4j again: one timeout, not one
    # per caller.
    assert all(r.status == "unavailable" for r in _every_operation(graph, user))
    assert graph.health() == "unavailable"
    assert len(driver.calls) == 1
    clock.now += 16
    driver.error = None
    assert graph.neighbours(user, P, uuid4()).status == "ok"
    assert len(driver.calls) == 2


def test_query_bugs_and_constraint_conflicts_raise() -> None:
    graph = GraphRepository(FakeDriver(error=_hydrate("Neo.ClientError.Statement.SyntaxError")))
    with pytest.raises(Neo4jError):
        graph.node_versions(uuid4(), P)
    conflict = GraphRepository(FakeDriver(error=ConstraintError("taken")))
    with pytest.raises(GraphConflictError):
        conflict.upsert_node(uuid4(), P, uuid4(), row_version=1)


def test_records_of_another_user_are_dropped_and_counted() -> None:
    me, other = uuid4(), uuid4()
    mine, theirs = uuid4(), uuid4()

    def rows(_query: str, _params: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            {"canonical_id": str(mine), "row_version": 1, "user_id": str(me)},
            {"canonical_id": str(theirs), "row_version": 1, "user_id": str(other)},
        ]

    before = REGISTRY.get_sample_value("autonoetic_graph_tenant_mismatches_total") or 0.0
    result = GraphRepository(FakeDriver(rows=rows)).node_versions(me, P)
    assert [v.canonical_id for v in result.items] == [mine]
    assert REGISTRY.get_sample_value("autonoetic_graph_tenant_mismatches_total") == before + 1


def test_inputs_outside_the_vocabulary_are_refused_before_any_query() -> None:
    driver = FakeDriver()
    graph = GraphRepository(driver)
    user, node = uuid4(), uuid4()
    with pytest.raises(ValueError):
        graph.upsert_node(user, "Person {x: 1}) DETACH DELETE (n", node, row_version=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        graph.delete_edges(user, "KNOWS", [node])  # type: ignore[arg-type]
    for reserved in ("user_id", "canonical_id", "row_version", "claim_status"):
        with pytest.raises(ValueError, match=reserved):
            graph.upsert_node(user, P, node, row_version=1, properties={reserved: "x"})
    with pytest.raises(ValueError, match="maps"):
        graph.upsert_node(user, P, node, row_version=1, properties={"x": {"a": 1}})  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="claim_status"):
        graph.upsert_node(user, P, node, row_version=1, claim_status="Current' OR 1=1")
    for hops in (0, 3):
        with pytest.raises(ValueError, match="hops"):
            graph.neighbours(user, P, node, hops=hops)
    assert driver.calls == []


def test_neighbours_keep_the_nearest_path_per_node_and_known_labels_only() -> None:
    me, a, b = uuid4(), uuid4(), uuid4()

    def rows(_query: str, _params: dict[str, Any]) -> list[dict[str, Any]]:
        base = {"user_id": str(me), "row_version": 1, "claim_status": "current"}
        return [
            {
                **base,
                "canonical_id": str(a),
                "labels": ["Project"],
                "depth": 1,
                "via": ["WORKS_ON"],
            },
            {**base, "canonical_id": str(a), "labels": ["Project"], "depth": 2, "via": ["X", "Y"]},
            {
                **base,
                "canonical_id": str(b),
                "labels": ["Unknown"],
                "depth": 1,
                "via": ["MENTIONS"],
            },
            {**base, "canonical_id": "not-a-uuid", "labels": ["Topic"], "depth": 1, "via": []},
        ]

    result = GraphRepository(FakeDriver(rows=rows)).neighbours(me, P, uuid4(), hops=2, limit=10**6)
    assert [(r.label, r.canonical_id, r.depth, r.via) for r in result.items] == [
        (NodeLabel.PROJECT, a, 1, ("WORKS_ON",))
    ]


def test_edge_upsert_reports_missing_endpoints_without_writing() -> None:
    driver = FakeDriver(rows=lambda q, p: [{"present": False}] if "present" in q else [])
    graph = GraphRepository(driver)
    write = graph.upsert_edge(
        uuid4(), RelType.OWES, uuid4(), source=(P, uuid4()), target=(P, uuid4()), row_version=1
    )
    assert (write.applied, write.status, write.detail) == (False, "ok", "missing_endpoint")
    assert len(driver.calls) == 1
