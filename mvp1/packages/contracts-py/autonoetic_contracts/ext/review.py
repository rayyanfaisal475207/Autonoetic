"""Memory and identity review (``/memory``, ``/identity-reviews``; decision D04)."""

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from autonoetic_contracts.enums import RetentionTier
from autonoetic_contracts.ext.common import (
    Label,
    Probability,
    Sha256,
    ShortText,
    Title,
    UUIDv7,
)

_FROZEN = ConfigDict(extra="forbid", frozen=True)


class MemoryEvidence(BaseModel):
    model_config = _FROZEN

    url_id: Sha256
    title: Title | None = None
    observed_at: AwareDatetime


class CorrectionState(StrEnum):
    NONE = "none"
    CORRECTED = "corrected"
    DISPUTED = "disputed"


class MemoryItem(BaseModel):
    """A browser-derived memory in the temporary, possible-interest or durable tier."""

    model_config = _FROZEN

    memory_id: UUID
    tier: RetentionTier
    label: Label
    confidence: Probability
    correction_state: CorrectionState
    saved: bool
    evidence: Annotated[list[MemoryEvidence], Field(min_length=1, max_length=50)]
    updated_at: AwareDatetime


class MemoryPage(BaseModel):
    """``GET /ext/v1/memory?tier=&cursor=``."""

    model_config = _FROZEN

    items: Annotated[list[MemoryItem], Field(max_length=100)]
    next_cursor: Annotated[str, Field(min_length=1, max_length=512)] | None = None


class MemoryActionType(StrEnum):
    SAVE = "save"
    IGNORE = "ignore"
    DELETE = "delete"
    CORRECT = "correct"


class MemoryAction(BaseModel):
    """``POST /ext/v1/memory/{id}/actions``. ``request_id`` is the idempotency key."""

    model_config = _FROZEN

    request_id: UUIDv7
    action: MemoryActionType
    corrected_label: Label | None = None

    @model_validator(mode="after")
    def _label_only_for_correct(self) -> "MemoryAction":
        if (self.action is MemoryActionType.CORRECT) != (self.corrected_label is not None):
            raise ValueError("corrected_label is required for correct and allowed only there")
        return self


class IdentityCandidate(BaseModel):
    model_config = _FROZEN

    candidate_id: UUID
    display_name: Label
    context: ShortText
    source: Annotated[str, Field(min_length=1, max_length=64)]


class IdentityReview(BaseModel):
    """A possible duplicate person. Only the ask-the-user band (50-90% confidence) is reviewed:
    higher merges automatically, lower stays separate without prompting (extension spec §13)."""

    model_config = _FROZEN

    review_id: UUID
    candidates: Annotated[list[IdentityCandidate], Field(min_length=2, max_length=5)]
    confidence: Annotated[float, Field(ge=0.5, le=0.9)]
    created_at: AwareDatetime


class IdentityReviewList(BaseModel):
    """``GET /ext/v1/identity-reviews``."""

    model_config = _FROZEN

    reviews: Annotated[list[IdentityReview], Field(max_length=100)]


class IdentityDecisionType(StrEnum):
    SAME = "same"
    DIFFERENT = "different"
    NOT_SURE = "not_sure"


class IdentityDecision(BaseModel):
    """``POST /ext/v1/identity-reviews/{id}``. ``not_sure`` never merges."""

    model_config = _FROZEN

    request_id: UUIDv7
    decision: IdentityDecisionType
