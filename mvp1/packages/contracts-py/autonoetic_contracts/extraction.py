"""Extraction proposal schemas.

``ExtractionResult`` is the structured output a model must return for one document version.
Every proposal cites at least one evidence span: there is no fact without evidence. Proposals
are not canonical state; the world-state service validates them before writing anything.

References between proposals use local ``mention_ref`` strings (for example ``"m1"``) that are
unique within one result.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from autonoetic_contracts.enums import ClaimStability, InfoType

Confidence = Annotated[float, Field(ge=0.0, le=1.0)]
Ref = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")]


class ExtractionTask(StrEnum):
    # MVP 1 extracts entity mentions, claims, commitments and goals in one pass per chunk
    # batch, so a run records ``combined``. The single-kind tasks remain for later passes.
    COMBINED = "combined"
    ENTITIES = "entities"
    CLAIMS = "claims"
    COMMITMENTS = "commitments"
    GOALS = "goals"
    PREFERENCES = "preferences"


class EntityType(StrEnum):
    """Subset of the specification's entity vocabulary used by extraction.

    A course is a ``project`` identified by the ``course_code`` predicate.
    """

    PERSON = "person"
    ORGANIZATION = "organization"
    PROJECT = "project"
    GOAL = "goal"
    TASK = "task"
    EVENT = "event"
    DOCUMENT = "document"
    TOPIC = "topic"
    RESOURCE = "resource"


class Predicate(StrEnum):
    """Controlled predicate vocabulary (initial). Adding a predicate is a minor contract change."""

    HAS_DEADLINE = "has_deadline"
    EVENT_TIME = "event_time"
    EVENT_LOCATION = "event_location"
    DUE_DATE = "due_date"
    ASSESSMENT_WEIGHT = "assessment_weight"
    SUPERVISED_BY = "supervised_by"
    MEMBER_OF = "member_of"
    WORKS_ON = "works_on"
    EMAIL_OF = "email_of"
    HANDLE_OF = "handle_of"
    PROJECT_STATUS = "project_status"
    MILESTONE_STATUS = "milestone_status"
    PREFERS_FORMAT = "prefers_format"
    PREFERS_NOTIFICATION_STYLE = "prefers_notification_style"
    COURSE_CODE = "course_code"
    PROJECT_TITLE = "project_title"
    TOPIC_OF = "topic_of"


PREDICATE_STABILITY: dict[Predicate, ClaimStability] = {
    Predicate.HAS_DEADLINE: ClaimStability.TIME_SENSITIVE,
    Predicate.EVENT_TIME: ClaimStability.TIME_SENSITIVE,
    Predicate.EVENT_LOCATION: ClaimStability.TIME_SENSITIVE,
    Predicate.DUE_DATE: ClaimStability.TIME_SENSITIVE,
    Predicate.ASSESSMENT_WEIGHT: ClaimStability.TIME_SENSITIVE,
    Predicate.SUPERVISED_BY: ClaimStability.STABLE,
    Predicate.MEMBER_OF: ClaimStability.STABLE,
    Predicate.WORKS_ON: ClaimStability.STABLE,
    Predicate.EMAIL_OF: ClaimStability.STABLE,
    Predicate.HANDLE_OF: ClaimStability.STABLE,
    Predicate.PROJECT_STATUS: ClaimStability.TIME_SENSITIVE,
    Predicate.MILESTONE_STATUS: ClaimStability.TIME_SENSITIVE,
    Predicate.PREFERS_FORMAT: ClaimStability.STABLE,
    Predicate.PREFERS_NOTIFICATION_STYLE: ClaimStability.STABLE,
    Predicate.COURSE_CODE: ClaimStability.STABLE,
    Predicate.PROJECT_TITLE: ClaimStability.STABLE,
    Predicate.TOPIC_OF: ClaimStability.STABLE,
}


class TemporalPrecision(StrEnum):
    DATE = "date"
    DATETIME = "datetime"
    NONE = "none"


class TemporalValue(BaseModel):
    """A date or time mentioned in a source. Relative dates are resolved against ``anchor``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    original_text: Annotated[str, Field(min_length=1, max_length=200)]
    precision: TemporalPrecision
    value: AwareDatetime | date | None = None
    anchor: AwareDatetime | None = None

    @model_validator(mode="after")
    def _value_matches_precision(self) -> "TemporalValue":
        if self.precision is TemporalPrecision.NONE:
            if self.value is not None:
                raise ValueError("precision 'none' carries no value")
        elif self.value is None:
            raise ValueError(f"precision {self.precision.value!r} needs a value")
        elif self.precision is TemporalPrecision.DATETIME:
            if not isinstance(self.value, datetime):
                raise ValueError("precision 'datetime' needs a timezone-aware datetime")
        elif isinstance(self.value, datetime):
            raise ValueError("precision 'date' needs a date, not a datetime")
        return self


class EvidenceSpan(BaseModel):
    """Exact text in a chunk: ``quote == chunk.text[char_start:char_end]``.

    The contract checks the lengths; the backend checks the text against the stored chunk.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: UUID
    char_start: Annotated[int, Field(ge=0)]
    char_end: Annotated[int, Field(gt=0)]
    quote: Annotated[str, Field(min_length=1, max_length=2000)]

    @model_validator(mode="after")
    def _span_matches_quote(self) -> "EvidenceSpan":
        if self.char_end <= self.char_start:
            raise ValueError("char_end must be greater than char_start")
        if len(self.quote) != self.char_end - self.char_start:
            raise ValueError("quote length must equal char_end - char_start")
        return self


class _Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    confidence: Confidence
    evidence: Annotated[list[EvidenceSpan], Field(min_length=1)]


class EntityMentionProposal(_Proposal):
    kind: Literal["entity_mention"] = "entity_mention"
    mention_ref: Ref
    text: Annotated[str, Field(min_length=1, max_length=300)]
    entity_type: EntityType
    email: Annotated[str, Field(max_length=320)] | None = None
    is_self: bool = False


class ClaimProposal(_Proposal):
    kind: Literal["claim"] = "claim"
    subject_ref: Ref
    predicate: Predicate
    object_ref: Ref | None = None
    value_text: Annotated[str, Field(min_length=1, max_length=500)] | None = None
    temporal: TemporalValue | None = None
    qualifier: Annotated[str, Field(max_length=100)] | None = None
    info_type: InfoType = InfoType.ASSERTED_FACT

    @model_validator(mode="after")
    def _has_object(self) -> "ClaimProposal":
        if self.object_ref is None and self.value_text is None and self.temporal is None:
            raise ValueError("a claim needs object_ref, value_text or temporal")
        return self


class CommitmentProposal(_Proposal):
    kind: Literal["commitment"] = "commitment"
    description: Annotated[str, Field(min_length=1, max_length=500)]
    owner_ref: Ref | None = None
    counterparty_ref: Ref | None = None
    due: TemporalValue | None = None
    owner_confidence: Confidence


class GoalProposal(_Proposal):
    kind: Literal["goal"] = "goal"
    description: Annotated[str, Field(min_length=1, max_length=500)]
    owner_ref: Ref | None = None
    target: TemporalValue | None = None


ExtractionProposal = Annotated[
    EntityMentionProposal | ClaimProposal | CommitmentProposal | GoalProposal,
    Field(discriminator="kind"),
]


class ExtractionResult(BaseModel):
    """Model output for one extraction run over one document version."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    document_version_id: UUID
    task: ExtractionTask
    proposals: list[ExtractionProposal] = Field(default_factory=list)

    @model_validator(mode="after")
    def _references_resolve(self) -> "ExtractionResult":
        mentions = [p.mention_ref for p in self.proposals if isinstance(p, EntityMentionProposal)]
        if len(mentions) != len(set(mentions)):
            raise ValueError("mention_ref values must be unique within a result")
        known = set(mentions)
        for proposal in self.proposals:
            refs: list[str | None] = []
            if isinstance(proposal, ClaimProposal):
                refs = [proposal.subject_ref, proposal.object_ref]
            elif isinstance(proposal, CommitmentProposal):
                refs = [proposal.owner_ref, proposal.counterparty_ref]
            elif isinstance(proposal, GoalProposal):
                refs = [proposal.owner_ref]
            for ref in refs:
                if ref is not None and ref not in known:
                    raise ValueError(f"reference {ref!r} does not match any entity mention")
        return self
