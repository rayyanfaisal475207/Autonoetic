"""Fact proposal: a validated claim, ready for the world-state service to version.

The world-state service (C13) decides whether a proposal becomes the current version,
supersedes an older one or is recorded as disputed. A proposal never overwrites history.
"""

import hashlib
from typing import Annotated, Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from autonoetic_contracts.enums import ClaimStability, InfoType, SourceAuthority
from autonoetic_contracts.extraction import PREDICATE_STABILITY, Predicate

Score = Annotated[float, Field(ge=0.0, le=1.0)]


def claim_key(
    subject_entity_id: UUID, predicate: Predicate, qualifier_key: str | None = None
) -> str:
    """Stable key grouping every version of the same claim (``facts.claim_key``)."""
    raw = f"{subject_entity_id}|{predicate.value}|{qualifier_key or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class FactProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    subject_entity_id: UUID
    predicate: Predicate
    qualifier_key: Annotated[str, Field(max_length=100)] | None = None
    value: dict[str, Any]
    value_display: Annotated[str, Field(min_length=1, max_length=500)]
    info_type: InfoType
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    evidence_time: AwareDatetime
    claim_stability: ClaimStability | None = None
    source_authority: SourceAuthority
    source_reliability: Score
    confidence: Score
    confidence_components: dict[str, Score] = Field(default_factory=dict)
    evidence_ids: Annotated[list[UUID], Field(min_length=1)]
    extraction_run_id: UUID | None = None

    @model_validator(mode="after")
    def _rules(self) -> "FactProposal":
        if self.claim_stability is None:
            object.__setattr__(self, "claim_stability", PREDICATE_STABILITY[self.predicate])
        if self.claim_stability is ClaimStability.BEHAVIOURAL:
            raise ValueError("behavioural claims are observations, never facts")
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must be unique")
        return self

    @property
    def claim_key(self) -> str:
        return claim_key(self.subject_entity_id, self.predicate, self.qualifier_key)
