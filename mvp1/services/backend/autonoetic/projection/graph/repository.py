"""``GraphRepository``: the only place Cypher lives (MVP2 3; mvp2/README.md A25, §7.4).

Neo4j Community has one database and no row-level security, so tenant isolation rests here:

* every data query matches on a ``$user_id`` parameter, injected by the repository from the
  method's ``user_id`` argument; callers never pass Cypher, labels outside the closed
  vocabulary (:mod:`~autonoetic.projection.graph.model`) or a user ID inside properties;
* every record read back is checked to carry the same ``user_id``; a mismatch is dropped and
  counted (``autonoetic_graph_tenant_mismatches``), never returned;
* every ID returned is a :class:`~autonoetic.projection.graph.model.GraphRef`, which callers
  revalidate in PostgreSQL under RLS before use
  (:func:`~autonoetic.projection.graph.revalidate.revalidate_refs`);
* ``canonical_id`` is unique per label and per relationship type, so a write that names
  another tenant's canonical ID fails on the constraint instead of touching that node
  (:class:`GraphConflictError`).

The CI lint (``python -m autonoetic.projection.graph.cypher_lint``) fails on Cypher outside
this module and on any query here without ``$user_id``; schema statements
(``CREATE CONSTRAINT``, ``CREATE INDEX``, ``SHOW``) are the only exception.

**Degraded, never failing:** when the capability flag is off, or Neo4j is down, slow or
refuses the credentials, every method returns a result whose ``status`` is ``disabled`` or
``unavailable`` instead of raising, so ingestion and answers keep working (§7.4). After a
failure the repository skips Neo4j for ``retry_after_s`` so a dead server costs one timeout,
not one per call. Writes are idempotent and version-checked (``row_version``), so a queued
projection can simply be retried.
"""

import logging
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, LiteralString
from uuid import UUID

from autonoetic.metrics import GRAPH_DEGRADED, GRAPH_TENANT_MISMATCHES
from autonoetic.projection.graph.model import (
    CLAIM_STATUS,
    CURRENT,
    MAX_HOPS,
    RESERVED_PROPERTIES,
    GraphCount,
    GraphRead,
    GraphRef,
    GraphStatus,
    GraphWrite,
    NodeLabel,
    PropertyValue,
    RelType,
    Versioned,
)

log = logging.getLogger(__name__)

DELETE_BATCH = 1000
DEFAULT_LIMIT = 200
MAX_LIMIT = 1000


class GraphConflictError(Exception):
    """A write named a canonical ID the graph already holds elsewhere: on another tenant's
    node (refused by the uniqueness constraint, never merged into it), or on a relationship
    between other endpoints. The projector deletes and re-creates instead."""


def _cypher(text: str) -> LiteralString:
    # Queries are literals except for labels and relationship types, which come only from the
    # closed NodeLabel / RelType enums and a bounded hop count.
    return text


def _label(value: NodeLabel | str) -> NodeLabel:
    return NodeLabel(value)  # ValueError for anything outside the vocabulary


def _rel(value: RelType | str) -> RelType:
    return RelType(value)


def _clean_properties(properties: Mapping[str, PropertyValue] | None) -> dict[str, Any]:
    props = dict(properties or {})
    reserved = RESERVED_PROPERTIES & props.keys()
    if reserved:
        raise ValueError(f"properties set by the repository: {', '.join(sorted(reserved))}")
    for key, value in props.items():
        if isinstance(value, dict):
            raise ValueError(f"property {key!r}: maps are not stored in the graph")
    return props


def _claim_status(value: str) -> str:
    if not CLAIM_STATUS.match(value):
        raise ValueError("claim_status must be a short lower-case code")
    return value


def _first(rows: Sequence[Mapping[str, Any]], key: str) -> int:
    """The count a single-row aggregation returned (0 when no row came back)."""
    return int(rows[0][key]) if rows else 0


def _uuid(value: Any) -> UUID | None:
    try:
        return UUID(str(value))
    except ValueError:
        return None


class GraphRepository:
    """Tenant-scoped access to Neo4j. Build it with :func:`graph_repository_from` or, in
    tests, with a driver; ``driver=None`` means the capability is off."""

    def __init__(
        self,
        driver: Any | None,
        *,
        database: str = "neo4j",
        retry_after_s: float = 15.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._driver = driver
        self._database = database
        self._retry_after_s = retry_after_s
        self._monotonic = monotonic
        self._skip_until = 0.0

    @property
    def enabled(self) -> bool:
        return self._driver is not None

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()

    # -- plumbing ---------------------------------------------------------------------------

    def _gate(self, operation: str) -> GraphStatus | None:
        """``None`` when Neo4j may be called; otherwise the degraded status to report."""
        if self._driver is None:
            GRAPH_DEGRADED.labels(operation, "disabled").inc()
            return "disabled"
        if self._monotonic() < self._skip_until:
            GRAPH_DEGRADED.labels(operation, "unavailable").inc()
            return "unavailable"
        return None

    def _failed(self, operation: str, exc: BaseException) -> GraphStatus:
        self._skip_until = self._monotonic() + self._retry_after_s
        GRAPH_DEGRADED.labels(operation, "unavailable").inc()
        log.warning("graph unavailable during %s: %s", operation, type(exc).__name__)
        return "unavailable"

    def _run(
        self, query: LiteralString, params: dict[str, Any], *, write: bool
    ) -> list[Mapping[str, Any]]:
        from neo4j import RoutingControl

        if self._driver is None:
            raise RuntimeError("the graph capability is off")
        if "user_id" not in params and not query.startswith(("CREATE ", "SHOW ")):
            raise ValueError("every graph data query is scoped by $user_id")
        records, _, _ = self._driver.execute_query(
            query,
            params,
            database_=self._database,
            routing_=RoutingControl.WRITE if write else RoutingControl.READ,
        )
        return [record.data() for record in records]

    def _call[T](
        self,
        operation: str,
        degraded: Callable[[GraphStatus], T],
        work: Callable[[], T],
    ) -> T:
        from neo4j.exceptions import ConstraintError, DriverError, Neo4jError, TransientError

        status = self._gate(operation)
        if status is not None:
            return degraded(status)
        try:
            return work()
        except ConstraintError as exc:
            raise GraphConflictError(operation) from exc
        except (DriverError, TransientError, OSError) as exc:
            return degraded(self._failed(operation, exc))
        except Neo4jError as exc:
            # Authentication, a missing database, a server-side timeout: the graph is not
            # usable right now. Query errors (bugs) still raise.
            if exc.code and exc.code.startswith("Neo.ClientError.Statement."):
                raise
            return degraded(self._failed(operation, exc))

    def _owned(self, user_id: UUID, rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
        """Defence in depth: keep only records whose ``user_id`` is the caller's."""
        kept = []
        for row in rows:
            if row.get("user_id") == str(user_id):
                kept.append(row)
            else:
                GRAPH_TENANT_MISMATCHES.inc()
        return kept

    # -- health and schema ------------------------------------------------------------------

    def health(self) -> GraphStatus:
        """``ok`` when Neo4j answers now; never raises."""

        def check() -> GraphStatus:
            if self._driver is None:
                raise RuntimeError("the graph capability is off")
            self._driver.verify_connectivity()
            return "ok"

        return self._call("health", lambda status: status, check)

    def ensure_schema(self) -> GraphStatus:
        """Constraints (``canonical_id`` unique per label and relationship type) and
        ``user_id`` indexes. Idempotent; run at worker start and before a rebuild."""
        statements: list[str] = []
        for label in NodeLabel:
            name = label.value.lower()
            statements.append(
                f"CREATE CONSTRAINT {name}_canonical_id IF NOT EXISTS "
                f"FOR (n:{label.value}) REQUIRE n.canonical_id IS UNIQUE"
            )
            statements.append(
                f"CREATE INDEX {name}_user_id IF NOT EXISTS FOR (n:{label.value}) ON (n.user_id)"
            )
        for rel in RelType:
            name = rel.value.lower()
            statements.append(
                f"CREATE CONSTRAINT {name}_canonical_id IF NOT EXISTS "
                f"FOR ()-[r:{rel.value}]-() REQUIRE r.canonical_id IS UNIQUE"
            )
            statements.append(
                f"CREATE INDEX {name}_user_id IF NOT EXISTS "
                f"FOR ()-[r:{rel.value}]-() ON (r.user_id)"
            )

        def apply() -> GraphStatus:
            for statement in statements:
                self._run(_cypher(statement), {}, write=True)
            return "ok"

        return self._call("ensure_schema", lambda status: status, apply)

    def schema_names(self) -> GraphRead[str]:
        """Names of the constraints and indexes Neo4j holds (for checks and tests)."""

        def read() -> GraphRead[str]:
            names = [
                row["name"]
                for query in (
                    "SHOW CONSTRAINTS YIELD name RETURN name",
                    "SHOW INDEXES YIELD name RETURN name",
                )
                for row in self._run(_cypher(query), {}, write=False)
            ]
            return GraphRead(tuple(sorted(names)), "ok")

        return self._call("schema_names", lambda status: GraphRead((), status), read)

    # -- writes (the projector only) --------------------------------------------------------

    def upsert_node(
        self,
        user_id: UUID,
        label: NodeLabel,
        canonical_id: UUID,
        *,
        row_version: int,
        claim_status: str = CURRENT,
        properties: Mapping[str, PropertyValue] | None = None,
    ) -> GraphWrite:
        """Create or update a node; an older ``row_version`` than the graph's is ignored."""
        query = _cypher(
            f"MERGE (n:{_label(label).value} {{canonical_id: $canonical_id, user_id: $user_id}}) "
            "WITH n, coalesce(n.row_version, -1) AS stored "
            "WHERE $row_version >= stored "
            "SET n += $properties, n.row_version = $row_version, n.claim_status = $claim_status "
            "RETURN n.canonical_id AS canonical_id"
        )
        params = {
            "user_id": str(user_id),
            "canonical_id": str(canonical_id),
            "row_version": int(row_version),
            "claim_status": _claim_status(claim_status),
            "properties": _clean_properties(properties),
        }

        def write() -> GraphWrite:
            applied = bool(self._run(query, params, write=True))
            return GraphWrite(applied, "ok", None if applied else "stale")

        return self._call("upsert_node", lambda status: GraphWrite(False, status), write)

    def upsert_edge(
        self,
        user_id: UUID,
        rel_type: RelType,
        canonical_id: UUID,
        *,
        source: tuple[NodeLabel, UUID],
        target: tuple[NodeLabel, UUID],
        row_version: int,
        claim_status: str = CURRENT,
        properties: Mapping[str, PropertyValue] | None = None,
    ) -> GraphWrite:
        """Create or update a relationship between two of the user's nodes."""
        src, dst, rel = _label(source[0]).value, _label(target[0]).value, _rel(rel_type).value
        endpoints = _cypher(
            f"OPTIONAL MATCH (a:{src} {{canonical_id: $source_id, user_id: $user_id}}) "
            f"OPTIONAL MATCH (b:{dst} {{canonical_id: $target_id, user_id: $user_id}}) "
            "RETURN a IS NOT NULL AND b IS NOT NULL AS present"
        )
        merge = _cypher(
            f"MATCH (a:{src} {{canonical_id: $source_id, user_id: $user_id}}) "
            f"MATCH (b:{dst} {{canonical_id: $target_id, user_id: $user_id}}) "
            f"MERGE (a)-[r:{rel} {{canonical_id: $canonical_id, user_id: $user_id}}]->(b) "
            "WITH r, coalesce(r.row_version, -1) AS stored "
            "WHERE $row_version >= stored "
            "SET r += $properties, r.row_version = $row_version, r.claim_status = $claim_status "
            "RETURN r.canonical_id AS canonical_id"
        )
        params = {
            "user_id": str(user_id),
            "canonical_id": str(canonical_id),
            "source_id": str(source[1]),
            "target_id": str(target[1]),
            "row_version": int(row_version),
            "claim_status": _claim_status(claim_status),
            "properties": _clean_properties(properties),
        }

        def write() -> GraphWrite:
            present = self._run(endpoints, params, write=False)
            if not (present and present[0]["present"]):
                return GraphWrite(False, "ok", "missing_endpoint")
            applied = bool(self._run(merge, params, write=True))
            return GraphWrite(applied, "ok", None if applied else "stale")

        return self._call("upsert_edge", lambda status: GraphWrite(False, status), write)

    def delete_nodes(
        self, user_id: UUID, label: NodeLabel, canonical_ids: Sequence[UUID]
    ) -> GraphCount:
        """Delete the user's nodes (and their relationships) by canonical ID."""
        query = _cypher(
            f"MATCH (n:{_label(label).value} {{user_id: $user_id}}) "
            "WHERE n.canonical_id IN $canonical_ids "
            "DETACH DELETE n RETURN count(*) AS deleted"
        )
        params = {"user_id": str(user_id), "canonical_ids": [str(i) for i in canonical_ids]}

        def write() -> GraphCount:
            rows = self._run(query, params, write=True) if canonical_ids else []
            return GraphCount(_first(rows, "deleted"), "ok")

        return self._call("delete_nodes", lambda status: GraphCount(0, status), write)

    def delete_edges(
        self, user_id: UUID, rel_type: RelType, canonical_ids: Sequence[UUID]
    ) -> GraphCount:
        query = _cypher(
            f"MATCH ()-[r:{_rel(rel_type).value} {{user_id: $user_id}}]->() "
            "WHERE r.canonical_id IN $canonical_ids "
            "DELETE r RETURN count(*) AS deleted"
        )
        params = {"user_id": str(user_id), "canonical_ids": [str(i) for i in canonical_ids]}

        def write() -> GraphCount:
            rows = self._run(query, params, write=True) if canonical_ids else []
            return GraphCount(_first(rows, "deleted"), "ok")

        return self._call("delete_edges", lambda status: GraphCount(0, status), write)

    def delete_user(self, user_id: UUID, *, batch: int = DELETE_BATCH) -> GraphCount:
        """Remove every node and relationship of the user, in batches (account deletion and
        full rebuild)."""
        params: dict[str, Any] = {"user_id": str(user_id), "batch": int(batch)}

        def write() -> GraphCount:
            total = 0
            for label in NodeLabel:
                query = _cypher(
                    f"MATCH (n:{label.value} {{user_id: $user_id}}) "
                    "WITH n LIMIT $batch DETACH DELETE n RETURN count(*) AS deleted"
                )
                while True:
                    rows = self._run(query, params, write=True)
                    deleted = _first(rows, "deleted")
                    total += deleted
                    if deleted < batch:
                        break
            return GraphCount(total, "ok")

        return self._call("delete_user", lambda status: GraphCount(0, status), write)

    # -- reads ------------------------------------------------------------------------------

    def residue(
        self,
        user_id: UUID,
        label: NodeLabel | None = None,
        canonical_ids: Sequence[UUID] | None = None,
    ) -> GraphCount:
        """Nodes plus relationships still held for the user (optionally one label and some
        IDs): the graph part of E12 deletion verification. Degraded means *unknown*, never 0."""
        labels = [_label(label)] if label is not None else list(NodeLabel)
        ids = None if canonical_ids is None else [str(i) for i in canonical_ids]
        params = {"user_id": str(user_id), "canonical_ids": ids}

        def read() -> GraphCount:
            total = 0
            for each in labels:
                query = _cypher(
                    f"MATCH (n:{each.value} {{user_id: $user_id}}) "
                    "WHERE $canonical_ids IS NULL OR n.canonical_id IN $canonical_ids "
                    "RETURN count(n) AS residue"
                )
                total += _first(self._run(query, params, write=False), "residue")
            if label is None and canonical_ids is None:
                for rel in RelType:
                    query = _cypher(
                        f"MATCH ()-[r:{rel.value} {{user_id: $user_id}}]->() "
                        "RETURN count(r) AS residue"
                    )
                    total += _first(self._run(query, params, write=False), "residue")
            return GraphCount(total, "ok")

        return self._call("residue", lambda status: GraphCount(0, status), read)

    def node_versions(self, user_id: UUID, label: NodeLabel) -> GraphRead[Versioned]:
        """Every node of one label the graph holds for the user, with its row version
        (reconciliation compares these with PostgreSQL)."""
        query = _cypher(
            f"MATCH (n:{_label(label).value} {{user_id: $user_id}}) "
            "RETURN n.canonical_id AS canonical_id, n.row_version AS row_version, "
            "n.user_id AS user_id"
        )
        return self._versions("node_versions", user_id, query)

    def edge_versions(self, user_id: UUID, rel_type: RelType) -> GraphRead[Versioned]:
        query = _cypher(
            f"MATCH ()-[r:{_rel(rel_type).value} {{user_id: $user_id}}]->() "
            "RETURN r.canonical_id AS canonical_id, r.row_version AS row_version, "
            "r.user_id AS user_id"
        )
        return self._versions("edge_versions", user_id, query)

    def _versions(
        self, operation: str, user_id: UUID, query: LiteralString
    ) -> GraphRead[Versioned]:
        def read() -> GraphRead[Versioned]:
            rows = self._owned(user_id, self._run(query, {"user_id": str(user_id)}, write=False))
            items = []
            for row in rows:
                canonical_id = _uuid(row["canonical_id"])
                if canonical_id is not None:
                    items.append(Versioned(canonical_id, row["row_version"]))
            return GraphRead(tuple(items), "ok")

        return self._call(operation, lambda status: GraphRead((), status), read)

    def neighbours(
        self,
        user_id: UUID,
        label: NodeLabel,
        canonical_id: UUID,
        *,
        hops: int = 1,
        rel_types: Sequence[RelType] | None = None,
        include_superseded: bool = False,
        limit: int = DEFAULT_LIMIT,
    ) -> GraphRead[GraphRef]:
        """Nodes within ``hops`` (1–2) of one of the user's nodes, nearest first. Every node
        and relationship on the path belongs to the user; by default only current claims are
        followed. The refs are unverified: revalidate them in PostgreSQL."""
        if not 1 <= hops <= MAX_HOPS:
            raise ValueError(f"hops must be between 1 and {MAX_HOPS}")
        types = "|".join(_rel(t).value for t in rel_types) if rel_types else ""
        pattern = f":{types}*1..{hops}" if types else f"*1..{hops}"
        start = _label(label).value
        query = _cypher(
            f"MATCH (start:{start} {{canonical_id: $canonical_id, user_id: $user_id}}) "
            f"MATCH path = (start)-[{pattern}]-(other) "
            "WHERE other <> start "
            "AND all(n IN nodes(path) WHERE n.user_id = $user_id) "
            "AND all(r IN relationships(path) WHERE r.user_id = $user_id "
            "AND ($include_superseded OR r.claim_status = $current)) "
            "RETURN other.canonical_id AS canonical_id, other.user_id AS user_id, "
            "labels(other) AS labels, other.row_version AS row_version, "
            "other.claim_status AS claim_status, length(path) AS depth, "
            "[r IN relationships(path) | type(r)] AS via "
            "ORDER BY depth, canonical_id LIMIT $limit"
        )
        params = {
            "user_id": str(user_id),
            "canonical_id": str(canonical_id),
            "include_superseded": include_superseded,
            "current": CURRENT,
            "limit": max(1, min(int(limit), MAX_LIMIT)),
        }
        known = {label.value: label for label in NodeLabel}

        def read() -> GraphRead[GraphRef]:
            seen: dict[UUID, GraphRef] = {}
            for row in self._owned(user_id, self._run(query, params, write=False)):
                node_id = _uuid(row["canonical_id"])
                node_label = next((known[x] for x in row["labels"] if x in known), None)
                if node_id is None or node_label is None or node_id in seen:
                    continue
                seen[node_id] = GraphRef(
                    node_label,
                    node_id,
                    row["row_version"],
                    row["claim_status"],
                    int(row["depth"]),
                    tuple(row["via"]),
                )
            return GraphRead(tuple(seen.values()), "ok")

        return self._call("neighbours", lambda status: GraphRead((), status), read)


def graph_repository_from(settings: Any) -> GraphRepository:
    """The repository for these settings: disabled unless ``graph_enabled`` is set. Creating
    it never connects, so a stopped Neo4j cannot stop the API or a worker from starting."""
    if not settings.graph_enabled:
        return GraphRepository(None)
    from neo4j import GraphDatabase

    password = settings.neo4j_password.get_secret_value() if settings.neo4j_password else ""
    timeout = float(settings.neo4j_timeout_s)
    driver = GraphDatabase.driver(
        settings.neo4j_url,
        auth=(settings.neo4j_user, password),
        connection_timeout=timeout,
        connection_acquisition_timeout=timeout,
        max_transaction_retry_time=timeout,
        user_agent="autonoetic",
        notifications_min_severity="OFF",  # schema no-ops and hints only fill the logs
    )
    return GraphRepository(
        driver, database=settings.neo4j_database, retry_after_s=settings.neo4j_retry_after_s
    )
