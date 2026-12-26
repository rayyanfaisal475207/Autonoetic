"""What a need rule is given and what it returns.

A rule is a function ``(RuleContext) -> list[Finding]`` for one need type. It answers "is there
a meaningful unresolved need?" from the user's current state, in the caller's tenant
transaction: it never writes and never calls a model. A ``Finding`` names what it is about, the
signals it rests on and the rule's margin; the engine (``engine.py``) then pre-filters, scores
and classifies it, the same way for every type.

Register a rule with :func:`register`. Two rules may serve one type under different names: a
stated deadline and, from M3-09, a goal's negative slack are both ``deadline_at_risk``.

Relationships (who attends a meeting, who works on a project) are graph reads, so they go
through ``RuleContext.neighbours``: Neo4j when it is on, the same answer from PostgreSQL when
it is off or down.
"""

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from autonoetic_contracts.proactive import NeedType, SubjectKind, SubjectRef
from sqlalchemy.orm import Session

from autonoetic.projection.graph.model import GraphRef, NodeLabel, RelType
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.retrieval.graph import neighbours
from autonoetic.suggestions.detector import Need
from autonoetic.suggestions.needs.confidence import Signal
from autonoetic.suggestions.needs.config import NeedsConfig, NeedSpec

PURPOSE = "proactive"  # the permission every cited source needs (REQ-4.15-02)


@dataclass
class RuleContext:
    session: Session
    user_id: UUID
    now: datetime
    timezone: str
    config: NeedsConfig
    graph: GraphRepository | None = None
    requested: bool = False  # "Suggest now": rules look as far as their horizon
    cache: dict[str, Any] = field(default_factory=dict)  # reads several rules share

    def spec(self, need_type: NeedType) -> NeedSpec:
        return self.config.spec(need_type)

    def until(self, need_type: NeedType) -> datetime:
        """How far ahead the type's rule looks in this pass."""
        spec = self.spec(need_type)
        window = spec.horizon if self.requested else spec.lead
        if window is None:
            raise ValueError(f"{need_type.value} has no window")
        return self.now + window

    def valid(self, need_type: NeedType) -> timedelta:
        window = self.spec(need_type).valid
        if window is None:
            raise ValueError(f"{need_type.value} has no validity period")
        return window

    def neighbours(
        self,
        label: NodeLabel,
        canonical_id: UUID,
        *,
        hops: int = 1,
        rel_types: Sequence[RelType] | None = None,
    ) -> tuple[GraphRef, ...]:
        found = neighbours(
            self.session,
            self.graph,
            self.user_id,
            label,
            canonical_id,
            hops=hops,
            rel_types=rel_types,
        )
        return found.refs


@dataclass
class Finding:
    """A rule fired. Nothing here is text from a source except inside ``card``."""

    need_type: NeedType
    topic_key: str  # what the need is about: one open need per topic
    state: dict[str, Any]  # what it was derived from: a material change makes it a new need
    subjects: list[SubjectRef]
    signals: list[Signal]
    entity_confidence: float
    reasons: list[str]  # reason codes of the rule itself, most telling first
    valid_until: datetime
    margin: float | None = None  # see config/proactive/needs-v1.yaml
    # Pre-filters (REQ-4.15-02, REQ-4.15-11), known to the rule.
    target_current: bool = True  # not cancelled, done, abandoned or superseded
    disputed: bool = False  # its sources disagree about the very value it rests on
    check_in_only: bool = False  # a changed, abandoned or past-deadline goal
    beyond_lead: bool = False  # found only because "Suggest now" looks further ahead
    card: Need | None = None  # MVP 1's card for it, until M3-11's generator

    @property
    def state_hash(self) -> str:
        raw = json.dumps(self.state, sort_keys=True, separators=(",", ":"), default=str)
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


Rule = Callable[[RuleContext], list[Finding]]

_registry: dict[NeedType, dict[str, Rule]] = {}


def register(need_type: NeedType, name: str, rule: Rule) -> None:
    """Add a rule for an allow-listed type (replaces a rule of the same type and name)."""
    _registry.setdefault(NeedType(need_type), {})[name] = rule


def unregister(need_type: NeedType, name: str) -> None:
    _registry.get(need_type, {}).pop(name, None)


def rules_for(need_type: NeedType) -> list[Rule]:
    found = _registry.get(need_type, {})
    return [found[name] for name in sorted(found)]


def registered_types() -> frozenset[NeedType]:
    return frozenset(t for t, found in _registry.items() if found)


def subject(kind: SubjectKind, ref: UUID) -> SubjectRef:
    return SubjectRef(kind=kind, id=ref)


def subject_of(card: Need) -> UUID:
    """The ID a v0 topic key ends with (``rule:<id>``)."""
    return UUID(card.topic_key.rsplit(":", 1)[1])
