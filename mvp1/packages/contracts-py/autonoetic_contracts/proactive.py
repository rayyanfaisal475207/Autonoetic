"""The proactive pipeline's stage records, v1 (SRS 4.15, REQ-4.15-17, MVP 3).

Need detection, suggestion generation and ranking, and timing are separate stages, and each
writes its own record so it can be evaluated on its own (E17, E18, E19):

* ``NeedPrediction`` v1: is there a meaningful unresolved need (C23, ``need_predictions``);
* ``SuggestionCandidate`` v1: what to offer, 1 to 3 per need with the runner-up kept
  (C25, ``suggestion_candidates``); ``CandidateSet`` holds one need's candidates;
* ``TimingDecision`` v1: when and where (C24, ``timing_decisions``).

The delivery policy's gates and the suggestion itself stay in ``suggestions`` (MVP 1 v0).

Rules the schema enforces:

* a need type is one of the nine allow-listed types; its confidence is
  ``rule_strength × evidence_confidence × entity_confidence`` with each part stored
  (REQ-4.15-01, -03); a detected need cites its evidence and has a validity end;
* every natural-language field of a candidate lists its evidence IDs (REQ-4.15-05); a
  runner-up names the winner it lost to and its losing factors; a need has 1 to 3 candidates
  with ranks 1..n;
* a timing decision is one of five kinds, carries exactly the field its kind needs, and its
  confidence is ``window_fit × receptiveness_prior × (1 − conflict_penalty)``.

Thresholds and score weights are provisional configuration (P), not schema: the schema checks
the stored products, never a threshold.
"""

from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from autonoetic_contracts._common import (
    ConfigVersion,
    EvidenceIds,
    FactorName,
    OptionalEvidenceIds,
    ReasonCode,
    ReasonCodes,
    Record,
    Score,
    Text,
    check_product,
)

NEED_PREDICTION_SCHEMA_VERSION: Literal["1.0"] = "1.0"
SUGGESTION_CANDIDATE_SCHEMA_VERSION: Literal["1.0"] = "1.0"
TIMING_DECISION_SCHEMA_VERSION: Literal["1.0"] = "1.0"

MAX_CANDIDATES_PER_NEED = 3


class NeedType(StrEnum):
    """REQ-4.15-01. MVP 1's v0 detector uses the first, second and sixth."""

    MEETING_PREP_DUE = "meeting_prep_due"
    DEADLINE_AT_RISK = "deadline_at_risk"
    GOAL_STALLED = "goal_stalled"
    MISSING_MILESTONE = "missing_milestone"
    SCHEDULE_CONFLICT = "schedule_conflict"
    COMMITMENT_DUE = "commitment_due"
    DEADLINE_CHANGED = "deadline_changed"
    CATCHUP_DUE = "catchup_due"  # detected and recorded in MVP 3; the summary is MVP 4
    CONTRADICTION_DETECTED = "contradiction_detected"


CHECK_IN_NEED_TYPES: frozenset[NeedType] = frozenset({NeedType.GOAL_STALLED})
"""Changed, abandoned or past-deadline goals awaiting a decision produce only these, never
deadline-risk nudges (REQ-4.15-11)."""


class NeedStatus(StrEnum):
    DETECTED = "detected"
    NO_NEED = "no_need"
    UNCERTAIN = "uncertain"  # at most an in-app insight (REQ-4.15-03)
    RESOLVED = "resolved"
    EXPIRED = "expired"


class SubjectKind(StrEnum):
    """What a need, candidate or notification is about (``subject_refs``)."""

    GOAL = "goal"
    MILESTONE = "milestone"
    TASK = "task"
    PLAN = "plan"
    CALENDAR_EVENT = "calendar_event"
    COMMITMENT = "commitment"
    FACT = "fact"
    PROJECT = "project"
    SOURCE = "source"


class SubjectRef(Record):
    kind: SubjectKind
    id: UUID


SubjectRefs = Annotated[list[SubjectRef], Field(min_length=1, max_length=20)]


class NeedComponents(Record):
    rule_strength: Score  # the rule's base value scaled by its margin
    evidence_confidence: Score  # reliability × freshness × independence (C17)
    entity_confidence: Score  # goal, event and person resolved correctly


class NeedPrediction(Record):
    """``NeedPrediction`` v1 (``need_predictions``)."""

    schema_version: Literal["1.0"] = NEED_PREDICTION_SCHEMA_VERSION
    need_id: UUID
    need_type: NeedType
    subject_refs: SubjectRefs
    need_confidence: Score
    components: NeedComponents
    reason_codes: ReasonCodes  # e.g. SLACK_NEGATIVE, NO_BRIEF_VIEWED
    evidence_ids: OptionalEvidenceIds = Field(default_factory=list)
    status: NeedStatus
    detected_at: AwareDatetime
    valid_until: AwareDatetime  # e.g. the meeting's start
    run_id: UUID | None = None
    config_version: ConfigVersion

    @model_validator(mode="after")
    def _rules(self) -> "NeedPrediction":
        c = self.components
        check_product(
            "need_confidence",
            self.need_confidence,
            c.rule_strength,
            c.evidence_confidence,
            c.entity_confidence,
        )
        if self.valid_until < self.detected_at:
            raise ValueError("valid_until cannot be before detected_at")
        if self.status in (NeedStatus.DETECTED, NeedStatus.UNCERTAIN) and not self.evidence_ids:
            raise ValueError(f"a {self.status.value!r} need cites its evidence")
        return self


class CandidateType(StrEnum):
    """The typed templates (main plan, *Suggestion generation*)."""

    REVIEW_DOCUMENTS = "review_documents"
    PREPARE_BRIEF = "prepare_brief"
    SCHEDULE_SESSION = "schedule_session"
    RESOLVE_CONFLICT = "resolve_conflict"
    CONFIRM_DEADLINE = "confirm_deadline"
    FOLLOW_UP_COMMITMENT = "follow_up_commitment"
    READ_CATCHUP = "read_catchup"


class ActionAffordance(StrEnum):
    """REQ-4.15-05. Drafts write nothing to a provider; an external write is a separate
    confirmed action (4.18, MVP 4)."""

    NONE = "none"
    OPEN_BRIEF = "open_brief"
    ACCEPT_PLAN = "accept_plan"
    DRAFT_CALENDAR_EVENT = "draft_calendar_event"
    DRAFT_TASK = "draft_task"


class EvidencePackageStatus(StrEnum):
    SUFFICIENT = "sufficient"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient"


class CandidateField(Record):
    """One natural-language field, filled only from the evidence package."""

    name: FactorName  # e.g. title, body, why_now
    text: Text
    evidence_ids: EvidenceIds


class InterventionComponents(Record):
    """The terms of the intervention score P (REQ-4.15-06), each stored."""

    evidence: Score  # E: reliability and freshness
    context: Score  # C: entity and relationship link
    relevance: Score  # R: active goal relevance
    usefulness: Score  # U: expected usefulness
    actionability: Score  # A
    urgency: Score  # T
    impact: Score  # I


class SuggestionCandidate(Record):
    """``SuggestionCandidate`` v1 (``suggestion_candidates``)."""

    schema_version: Literal["1.0"] = SUGGESTION_CANDIDATE_SCHEMA_VERSION
    candidate_id: UUID
    need_id: UUID
    candidate_type: CandidateType
    fields: Annotated[list[CandidateField], Field(min_length=1, max_length=10)]
    action_affordance: ActionAffordance = ActionAffordance.NONE
    action_target: SubjectRef | None = None  # e.g. the brief or plan the action opens
    rank: Annotated[int, Field(ge=1, le=MAX_CANDIDATES_PER_NEED)]
    p_score: Score
    p_components: InterventionComponents
    need_confidence: Score
    duplicate_risk: Score
    action_safety_confidence: Score
    package_status: EvidencePackageStatus
    package_id: UUID | None = None
    runner_up_of: UUID | None = None  # the winning candidate this one lost to
    losing_factors: Annotated[dict[FactorName, float], Field(max_length=20)] = Field(
        default_factory=dict
    )
    agent_run_id: UUID | None = None
    created_at: AwareDatetime
    config_version: ConfigVersion

    @model_validator(mode="after")
    def _rules(self) -> "SuggestionCandidate":
        names = [f.name for f in self.fields]
        if len(set(names)) != len(names):
            raise ValueError("each field name appears once")
        if self.rank == 1:
            if self.runner_up_of is not None or self.losing_factors:
                raise ValueError("the top candidate is nobody's runner-up")
        elif self.runner_up_of is None or not self.losing_factors:
            raise ValueError("a runner-up names the winner and its losing factors")
        if self.runner_up_of == self.candidate_id:
            raise ValueError("a candidate cannot be its own runner-up")
        if self.action_affordance is ActionAffordance.NONE and self.action_target is not None:
            raise ValueError("an action target needs an action affordance")
        return self

    def evidence_ids(self) -> set[UUID]:
        return {evidence for field in self.fields for evidence in field.evidence_ids}


class CandidateSet(Record):
    """One need's candidates: 1 to 3, ranked 1..n, the runner-ups pointing at rank 1."""

    need_id: UUID
    candidates: Annotated[
        list[SuggestionCandidate], Field(min_length=1, max_length=MAX_CANDIDATES_PER_NEED)
    ]

    @model_validator(mode="after")
    def _rules(self) -> "CandidateSet":
        if any(c.need_id != self.need_id for c in self.candidates):
            raise ValueError("every candidate is for the set's need")
        ranks = sorted(c.rank for c in self.candidates)
        if ranks != list(range(1, len(self.candidates) + 1)):
            raise ValueError("ranks run 1..n without gaps or repeats")
        winner = next(c for c in self.candidates if c.rank == 1)
        for candidate in self.candidates:
            if candidate.rank > 1 and candidate.runner_up_of != winner.candidate_id:
                raise ValueError("a runner-up points at the rank-1 candidate")
        return self

    @property
    def winner(self) -> SuggestionCandidate:
        return next(c for c in self.candidates if c.rank == 1)


class TimingKind(StrEnum):
    """REQ-4.15-09."""

    DELIVER_NOW = "deliver_now"
    SCHEDULE_AT = "schedule_at"
    BUNDLE_INTO = "bundle_into"
    IN_APP_ONLY = "in_app_only"
    SUPPRESS = "suppress"


class TimingComponents(Record):
    window_fit: Score  # 1 inside a preferred window, 0.6 in allowed hours, 0.3 otherwise (P)
    receptiveness_prior: Score  # from an active observation; 0.5 when unknown
    conflict_penalty: Score  # e.g. 0.5 next to a busy block (P)


class TimingDecision(Record):
    """``TimingDecision`` v1 (``timing_decisions``).

    The receptiveness adjustment is MVP 4 (REQ-4.15-09); its hook is
    ``receptiveness_applied``, false until then.
    """

    schema_version: Literal["1.0"] = TIMING_DECISION_SCHEMA_VERSION
    decision_id: UUID
    candidate_id: UUID
    kind: TimingKind
    scheduled_for: AwareDatetime | None = None  # schedule_at
    digest_id: UUID | None = None  # bundle_into
    suppress_reason: ReasonCode | None = None  # suppress, e.g. EXPIRED
    latest_useful_at: AwareDatetime | None = None  # t_latest
    timing_confidence: Score
    components: TimingComponents
    reason_codes: ReasonCodes  # e.g. QUIET_HOURS, BUSY_EVENT, BUDGET_EXHAUSTED
    receptiveness_applied: bool = False
    decided_at: AwareDatetime
    config_version: ConfigVersion

    @model_validator(mode="after")
    def _rules(self) -> "TimingDecision":
        c = self.components
        check_product(
            "timing_confidence",
            self.timing_confidence,
            c.window_fit,
            c.receptiveness_prior,
            1.0 - c.conflict_penalty,
        )
        _exactly_for(self.kind, TimingKind.SCHEDULE_AT, self.scheduled_for, "scheduled_for")
        _exactly_for(self.kind, TimingKind.BUNDLE_INTO, self.digest_id, "digest_id")
        _exactly_for(self.kind, TimingKind.SUPPRESS, self.suppress_reason, "suppress_reason")
        if self.scheduled_for is not None:
            if self.scheduled_for < self.decided_at:
                raise ValueError("scheduled_for cannot be before decided_at")
            if self.latest_useful_at is not None and self.scheduled_for > self.latest_useful_at:
                raise ValueError("scheduled_for cannot be after the latest useful time")
        return self


def _exactly_for(kind: TimingKind, needs: TimingKind, value: object, name: str) -> None:
    if (kind is needs) != (value is not None):
        raise ValueError(f"{name} is set exactly when the decision is {needs.value!r}")
