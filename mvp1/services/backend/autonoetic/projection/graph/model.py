"""The graph's vocabulary and result types (mvp2/README.md §7.4). No Cypher here.

Labels and relationship types are closed sets: the repository interpolates them into Cypher
(Cypher has no parameters for labels), so only these values ever reach a query.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
from uuid import UUID


class NodeLabel(StrEnum):
    PERSON = "Person"
    ORGANIZATION = "Organization"
    PROJECT = "Project"
    COURSE = "Course"
    EVENT = "Event"
    DOCUMENT = "Document"
    TOPIC = "Topic"
    COMMITMENT = "Commitment"


class RelType(StrEnum):
    WORKS_ON = "WORKS_ON"
    MEMBER_OF = "MEMBER_OF"
    SUPERVISES = "SUPERVISES"
    ATTENDS = "ATTENDS"
    ORGANIZES = "ORGANIZES"
    HAS_DEADLINE = "HAS_DEADLINE"
    MENTIONS = "MENTIONS"
    ABOUT_TOPIC = "ABOUT_TOPIC"
    EVIDENCED_BY = "EVIDENCED_BY"
    OWES = "OWES"
    SUPERSEDES = "SUPERSEDES"


# Default traversals follow only current claims; superseded edges stay for history.
CURRENT = "current"
CLAIM_STATUS = re.compile(r"^[a-z_]{1,32}$")
# Set by the repository on every node and edge; never taken from a caller's properties.
RESERVED_PROPERTIES = frozenset({"canonical_id", "user_id", "row_version", "claim_status"})
MAX_HOPS = 2  # bounded traversal, as in the PostgreSQL fallback (§7.4)

Scalar = str | int | float | bool | None
PropertyValue = Scalar | list[str] | list[int] | list[float] | list[bool]

# ok: Neo4j answered. disabled: the capability flag is off. unavailable: Neo4j is down or
# refused us; callers carry on without the graph and mark it degraded (§7.4).
GraphStatus = Literal["ok", "disabled", "unavailable"]


@dataclass(frozen=True)
class GraphRef:
    """A node reached in the graph. **Unverified**: revalidate it in PostgreSQL
    (:func:`autonoetic.projection.graph.revalidate.revalidate_refs`) before using it."""

    label: NodeLabel
    canonical_id: UUID
    row_version: int | None
    claim_status: str | None
    depth: int = 0
    via: tuple[str, ...] = ()


@dataclass(frozen=True)
class GraphRead[T]:
    items: tuple[T, ...]
    status: GraphStatus

    @property
    def degraded(self) -> bool:
        return self.status != "ok"


@dataclass(frozen=True)
class GraphWrite:
    """``applied`` is false for a degraded call (queue it and retry), a stale version (the
    graph already holds a newer one) or a missing endpoint (project the nodes first)."""

    applied: bool
    status: GraphStatus
    detail: Literal["stale", "missing_endpoint"] | None = None

    @property
    def degraded(self) -> bool:
        return self.status != "ok"


@dataclass(frozen=True)
class GraphCount:
    count: int
    status: GraphStatus

    @property
    def degraded(self) -> bool:
        return self.status != "ok"


@dataclass(frozen=True)
class Versioned:
    """A canonical ID and the row version the graph holds for it (reconciliation input)."""

    canonical_id: UUID
    row_version: int | None
