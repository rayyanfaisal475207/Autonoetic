"""Extraction proposal schemas.

``ExtractionResult`` is the structured output a model must return for one document version.
Every proposal cites at least one evidence span: there is no fact without evidence. Proposals
are not canonical state; the world-state service validates them before writing anything.

References between proposals use local ``mention_ref`` strings (for example ``"m1"``) that are
unique within one result.

MVP 2 adds relation proposals (REQ-4.8-07, for prompt ``relations/v1``) and the commitment
fields prompt ``commitments/v2`` fills (REQ-4.12-08). Both stay proposals: the world-state
service decides the relationship version, its status and whether a commitment owner is
established (REQ-4.7-04).

1.12.0 (MVP 1–3 completion R6):

* every proposal names its ``extractor``, ``model`` or ``deterministic`` (a pattern
  extractor's complement: dates, addresses, URLs, course codes, durations; REQ-4.7-01);
* ``url_of`` and ``duration_of`` predicates;
* a typed ``PreferenceProposal`` (REQ-4.7-02): subject, kind, value, polarity and evidence. It
  rides on the existing claim path: :func:`preference_of` reads one from a ``prefers_*``
  claim, and :meth:`PreferenceProposal.as_claim` writes one back, so stored ``prefers_*``
  facts keep their meaning.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from autonoetic_contracts.enums import ClaimStability, CommitmentStatus, InfoType, RelationStatus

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
    RELATIONS = "relations"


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
    # 1.12.0: the web address of an entity, and how long an event or piece of work lasts.
    URL_OF = "url_of"
    DURATION_OF = "duration_of"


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
    Predicate.URL_OF: ClaimStability.STABLE,
    Predicate.DURATION_OF: ClaimStability.TIME_SENSITIVE,
}


RELATION_PREDICATES: frozenset[Predicate] = frozenset(
    {Predicate.SUPERVISED_BY, Predicate.MEMBER_OF, Predicate.WORKS_ON}
)
"""Predicates that hold between two entities and become ``relationships`` rows (MVP2 2)."""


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


class Extractor(StrEnum):
    """What proposed it: the model, or a deterministic pattern extractor (REQ-4.7-01)."""

    MODEL = "model"
    DETERMINISTIC = "deterministic"


class _Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    confidence: Confidence
    evidence: Annotated[list[EvidenceSpan], Field(min_length=1)]
    extractor: Extractor = Extractor.MODEL  # 1.12.0; a stored proposal without it: the model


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


class RelationProposal(_Proposal):
    """A relationship between two mentioned entities, with its owner (REQ-4.8-07).

    ``owner_ref`` says whose relationship it is. A relationship belongs to its subject, the one
    supervised, the member or the one working on something: in "Ali's supervisor is Dr Noor"
    (Ali ``supervised_by`` Dr Noor) it belongs to Ali, not to the user or to Dr Noor; in "my
    supervisor" it belongs to the user's ``is_self`` mention (REQ-4.8-07).

    ``status`` is what the text says: ``former`` for an ended relationship ("used to work on"),
    ``possible`` for a hedged one ("I think Ali is on the vendor team"). The world-state
    service decides the stored version and keeps former versions (MVP2 2).
    """

    kind: Literal["relation"] = "relation"
    subject_ref: Ref
    predicate: Predicate
    object_ref: Ref
    owner_ref: Ref
    status: RelationStatus = RelationStatus.CURRENT
    valid_from: TemporalValue | None = None
    valid_until: TemporalValue | None = None
    qualifier: Annotated[str, Field(max_length=100)] | None = None
    info_type: InfoType = InfoType.ASSERTED_FACT

    @model_validator(mode="after")
    def _relation_rules(self) -> "RelationProposal":
        if self.predicate not in RELATION_PREDICATES:
            allowed = ", ".join(sorted(p.value for p in RELATION_PREDICATES))
            raise ValueError(f"predicate {self.predicate.value!r} is not a relation ({allowed})")
        if self.subject_ref == self.object_ref:
            raise ValueError("a relation needs two different entities")
        if self.owner_ref != self.subject_ref:
            raise ValueError("owner_ref must be the relation's subject (the one supervised)")
        return self


class CommitmentProposal(_Proposal):
    """Something a person said they will do (MVP 1; commitment fields v2 for MVP2 7).

    ``owner_confidence`` is how sure the text makes the owner. A proposal with no
    ``owner_ref``, or with an owner confidence below the policy threshold, is stored as
    ``uncertain`` and is never assigned silently (REQ-4.12-08); the threshold is world-state
    policy, not part of this contract. ``status`` is what the text says (a commitment reported
    as done or called off); ``uncertain`` is never proposed.
    """

    kind: Literal["commitment"] = "commitment"
    description: Annotated[str, Field(min_length=1, max_length=500)]
    owner_ref: Ref | None = None
    counterparty_ref: Ref | None = None
    due: TemporalValue | None = None
    owner_confidence: Confidence
    status: CommitmentStatus = CommitmentStatus.OPEN

    @model_validator(mode="after")
    def _status_is_stated(self) -> "CommitmentProposal":
        if self.status is CommitmentStatus.UNCERTAIN:
            raise ValueError("'uncertain' is set by the world-state service, not proposed")
        return self


class GoalProposal(_Proposal):
    kind: Literal["goal"] = "goal"
    description: Annotated[str, Field(min_length=1, max_length=500)]
    owner_ref: Ref | None = None
    target: TemporalValue | None = None


class PreferenceKind(StrEnum):
    """What a stated preference is about. Each kind is a ``prefers_*`` claim predicate."""

    FORMAT = "format"
    NOTIFICATION_STYLE = "notification_style"


class PreferencePolarity(StrEnum):
    PREFERS = "prefers"
    AVOIDS = "avoids"


PREFERENCE_PREDICATES: dict[PreferenceKind, Predicate] = {
    PreferenceKind.FORMAT: Predicate.PREFERS_FORMAT,
    PreferenceKind.NOTIFICATION_STYLE: Predicate.PREFERS_NOTIFICATION_STYLE,
}
AVOID_QUALIFIER = "avoid"
"""The claim qualifier of an ``avoids`` preference. A ``prefers`` one has none, as every
``prefers_*`` claim before 1.12.0 had, so stored preferences keep their meaning."""


class PreferenceProposal(_Proposal):
    """A preference the text states (REQ-4.7-02): ``value`` is what is preferred or avoided,
    as written ("bullet points", "no email after 9 pm" → avoids "email after 9 pm"). It is
    stated, never inferred from behaviour; behaviour observations are SRS 4.14's."""

    kind: Literal["preference"] = "preference"
    subject_ref: Ref
    preference_kind: PreferenceKind
    value_text: Annotated[str, Field(min_length=1, max_length=500)]
    polarity: PreferencePolarity = PreferencePolarity.PREFERS

    def as_claim(self) -> "ClaimProposal":
        """The ``prefers_*`` claim this preference is stored as."""
        return ClaimProposal(
            subject_ref=self.subject_ref,
            predicate=PREFERENCE_PREDICATES[self.preference_kind],
            value_text=self.value_text,
            qualifier=AVOID_QUALIFIER if self.polarity is PreferencePolarity.AVOIDS else None,
            confidence=self.confidence,
            evidence=self.evidence,
            extractor=self.extractor,
        )


def preference_of(claim: "ClaimProposal") -> PreferenceProposal | None:
    """The typed preference a ``prefers_*`` claim states, or None for any other claim. Raises
    ``ValueError`` for a preference claim with no text value."""
    kind = next((k for k, p in PREFERENCE_PREDICATES.items() if p is claim.predicate), None)
    if kind is None:
        return None
    if claim.value_text is None:
        raise ValueError(f"a {claim.predicate.value} claim needs its value as text")
    return PreferenceProposal(
        subject_ref=claim.subject_ref,
        preference_kind=kind,
        value_text=claim.value_text,
        polarity=PreferencePolarity.AVOIDS
        if claim.qualifier == AVOID_QUALIFIER
        else PreferencePolarity.PREFERS,
        confidence=claim.confidence,
        evidence=claim.evidence,
        extractor=claim.extractor,
    )


ExtractionProposal = Annotated[
    EntityMentionProposal
    | ClaimProposal
    | RelationProposal
    | CommitmentProposal
    | GoalProposal
    | PreferenceProposal,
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
            elif isinstance(proposal, RelationProposal):
                refs = [proposal.subject_ref, proposal.object_ref, proposal.owner_ref]
            elif isinstance(proposal, CommitmentProposal):
                refs = [proposal.owner_ref, proposal.counterparty_ref]
            elif isinstance(proposal, GoalProposal):
                refs = [proposal.owner_ref]
            elif isinstance(proposal, PreferenceProposal):
                refs = [proposal.subject_ref]
            for ref in refs:
                if ref is not None and ref not in known:
                    raise ValueError(f"reference {ref!r} does not match any entity mention")
        return self
