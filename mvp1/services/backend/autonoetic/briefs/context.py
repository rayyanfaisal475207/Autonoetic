"""Step 1: the brief's run context and the evidence it may cite (REQ-4.12-03).

:class:`BriefContext` is built once per run from the authenticated request, like an agent's
run context (``agents/context.py``), and is frozen: the user, the data class, the run mode
(interactive for "Prepare me", background for the hourly check and the change trigger), the
purpose (always ``planning``) and the sources the Policy Enforcer finds eligible for it. When
no source is eligible the brief is refused with a reason (:class:`NoAllowedSourcesError`).

Every item's evidence is an :class:`EvidenceRef`: one of the kinds ``retrieval_eligible``
checks (a chunk, a fact version or a calendar event), the source item and source it came from,
and whether it is cited as an earlier value (``history``: the before side of a change, a
disputed value).
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from autonoetic_contracts.enums import DataClass, SourcePurpose

from autonoetic.agents.limits import LIMITS, RunLimits, RunMode
from autonoetic.policy.enforcer import PolicyEnforcer

PURPOSE = SourcePurpose.PLANNING
EvidenceKind = Literal["chunk", "fact_version", "calendar_event"]


class NoAllowedSourcesError(Exception):
    """No source may be used for planning: the brief is refused (REQ-4.12-03)."""

    reason_code = "NO_ALLOWED_SOURCES"


@dataclass(frozen=True, slots=True)
class BriefContext:
    run_id: UUID
    user_id: UUID
    data_class: DataClass
    mode: RunMode
    allowed_source_ids: frozenset[UUID]
    timezone: str
    now: datetime
    purpose: SourcePurpose = PURPOSE

    @property
    def limits(self) -> RunLimits:
        return LIMITS[self.mode]


def inject_brief_context(
    enforcer: PolicyEnforcer,
    *,
    run_id: UUID,
    mode: RunMode,
    timezone: str,
    now: datetime,
) -> BriefContext:
    """The run's context, inside its tenant transaction. Product-use consent must be active
    and at least one source eligible for planning."""
    enforcer.require_product_consent()
    allowed = frozenset(enforcer.eligible_source_ids(PURPOSE))
    if not allowed:
        raise NoAllowedSourcesError("no source may be used for meeting preparation")
    return BriefContext(
        run_id=run_id,
        user_id=enforcer.ctx.user_id,
        data_class=enforcer.ctx.data_class,
        mode=mode,
        allowed_source_ids=allowed,
        timezone=timezone,
        now=now,
    )


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    kind: EvidenceKind
    ref: UUID
    source_item_id: UUID | None
    source_id: UUID | None
    history: bool = False


@dataclass
class EvidenceIndex:
    """Every evidence ID the slots found, by ID: the only IDs a brief item may cite."""

    refs: dict[UUID, EvidenceRef] = field(default_factory=dict)

    def add(self, ref: EvidenceRef) -> UUID:
        known = self.refs.get(ref.ref)
        # Cited once as current and once as history: current wins (stricter check).
        if known is None or (known.history and not ref.history):
            self.refs[ref.ref] = ref
        return ref.ref

    def add_all(self, refs: Iterable[EvidenceRef]) -> list[UUID]:
        return [self.add(r) for r in refs]

    def __contains__(self, ref: object) -> bool:
        return ref in self.refs

    def get(self, ref: UUID) -> EvidenceRef | None:
        return self.refs.get(ref)
