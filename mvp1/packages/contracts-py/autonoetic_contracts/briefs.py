"""``MeetingBrief v1``: the primary workflow's preparation brief (SRS REQ-4.12-01 to -17).

The brief is built by a typed pipeline (C18, ADR 005). Two models share the same sections:

* ``MeetingBriefDraft`` is what the generation step produces (prompt ``brief/v1``): the
  sections only. A pipeline that shows the model short evidence references maps them back to
  evidence IDs before validating the draft.
* ``MeetingBrief`` is the stored and served brief (``meeting_briefs``, ``GET /briefs/{id}``):
  the draft's sections plus the run record the pipeline adds.

Rules the schema enforces:

* every item carries at least one evidence ID, except a question whose reason is
  ``missing_evidence`` (REQ-4.12-11);
* a commitment with no owner is flagged ``uncertain`` and never assigned silently
  (REQ-4.12-08);
* a fact change cites both its before and after versions (REQ-4.12-07);
* participants carry only a short, cited role context, never a free-form person summary
  (REQ-4.12-14);
* a brief is for a calendar event, a project, or both (REQ-4.12-01).

What the schema cannot check, the pipeline does: that each evidence ID exists, belongs to the
user, is eligible for the planning purpose and supports its item (grounding, REQ-4.12-12),
and that ``missing_access`` lists every source that was not used (REQ-4.12-13).
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from autonoetic_contracts.enums import CommitmentStatus
from autonoetic_contracts.extraction import TemporalPrecision

MEETING_BRIEF_SCHEMA_VERSION: Literal["1.0"] = "1.0"

Score = Annotated[float, Field(ge=0.0, le=1.0)]
Evidence = Annotated[list[UUID], Field(min_length=1, max_length=50)]
ShortText = Annotated[str, Field(min_length=1, max_length=300)]
Text = Annotated[str, Field(min_length=1, max_length=1000)]


class BriefStatus(StrEnum):
    """REQ-4.12-17. ``outdated`` when a newer relevant version appears (REQ-4.12-02, -16)."""

    GENERATED = "generated"
    VIEWED = "viewed"
    OUTDATED = "outdated"


class GenerationMode(StrEnum):
    """How the brief's content was produced (REQ-4.12-10, REQ-4.12-12)."""

    MODEL = "model"
    STRUCTURED_ONLY = "structured_only"  # grounding failed twice: narrative dropped
    TEMPLATE = "template"  # the model failed: built from the structured slots
    MINIMAL = "minimal"  # insufficient evidence: minimal brief with explicit gaps


class BriefSlot(StrEnum):
    """The slots the pipeline retrieves (REQ-4.12-06)."""

    MEETING = "meeting"
    PARTICIPANTS = "participants"
    PROJECT_STATE = "project_state"
    CHANGES_SINCE_LAST = "changes_since_last"
    COMMITMENTS = "commitments"
    DEADLINES = "deadlines"
    DOCUMENTS = "documents"
    OPEN_QUESTIONS = "open_questions"


class SlotStatus(StrEnum):
    FILLED = "filled"
    EMPTY = "empty"  # retrieved, nothing found
    UNAVAILABLE = "unavailable"  # no allowed source could fill it


class ChangeKind(StrEnum):
    FACT_VERSION = "fact_version"
    DOCUMENT_VERSION = "document_version"


class QuestionReason(StrEnum):
    CONFLICT = "conflict"  # a disputed claim touches the brief's evidence (REQ-4.12-09)
    MISSING_EVIDENCE = "missing_evidence"  # e.g. "Which project is this meeting about?"
    UNCERTAIN_OWNER = "uncertain_owner"


class MissingSource(StrEnum):
    CALENDAR = "calendar"
    UPLOAD = "upload"
    GOOGLE_DRIVE = "google_drive"
    GMAIL = "gmail"


class MissingReason(StrEnum):
    NOT_CONNECTED = "not_connected"
    DISCONNECTED = "disconnected"
    NOT_SELECTED = "not_selected"  # e.g. a Gmail label or Drive file the user did not pick
    EXCLUDED = "excluded"
    NOT_ALLOWED = "not_allowed"  # the source is not allowed for the planning purpose
    UNAVAILABLE = "unavailable"  # reauthorization needed, sync failed or provider down


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Cited(_Item):
    evidence_ids: Evidence


class CitedText(_Cited):
    text: Text
    confidence: Score | None = None


class BriefParticipant(_Cited):
    entity_id: UUID
    display_name: ShortText
    role_context: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    last_interaction: date | None = None
    identity_confidence: Score


class Milestone(_Cited):
    title: ShortText
    due: AwareDatetime | date | None = None
    status: Annotated[str, Field(min_length=1, max_length=50)] | None = None


class ProjectState(_Cited):
    project_entity_id: UUID | None = None
    summary: Text
    status: Annotated[str, Field(min_length=1, max_length=50)] | None = None
    milestones: list[Milestone] = Field(default_factory=list)


class BriefChange(_Cited):
    """A fact change (before → after, both cited) or a new document version."""

    change_kind: ChangeKind
    description: Text
    before_version_id: UUID | None = None
    after_version_id: UUID
    changed_at: AwareDatetime

    @model_validator(mode="after")
    def _both_versions(self) -> "BriefChange":
        if self.change_kind is ChangeKind.FACT_VERSION and self.before_version_id is None:
            raise ValueError("a fact change needs before_version_id and after_version_id")
        if self.before_version_id is not None and self.before_version_id == self.after_version_id:
            raise ValueError("before_version_id and after_version_id must differ")
        return self


class BriefCommitment(_Cited):
    commitment_id: UUID | None = None
    owner_entity_id: UUID | None = None
    action: Text
    due: AwareDatetime | date | None = None
    due_precision: TemporalPrecision = TemporalPrecision.NONE
    counterparty_entity_id: UUID | None = None
    status: CommitmentStatus = CommitmentStatus.OPEN
    uncertain: bool = False

    @model_validator(mode="after")
    def _owner_never_silent(self) -> "BriefCommitment":
        if self.owner_entity_id is None and not self.uncertain:
            raise ValueError("a commitment with no owner must be marked uncertain")
        if self.status is CommitmentStatus.UNCERTAIN and not self.uncertain:
            raise ValueError("status 'uncertain' needs uncertain = true")
        _check_precision(self.due, self.due_precision)
        return self


class BriefDeadline(_Cited):
    subject: ShortText
    due: AwareDatetime | date
    precision: TemporalPrecision

    @model_validator(mode="after")
    def _precision(self) -> "BriefDeadline":
        if self.precision is TemporalPrecision.NONE:
            raise ValueError("a deadline needs precision 'date' or 'datetime'")
        _check_precision(self.due, self.precision)
        return self


class DocumentToReview(_Cited):
    document_version_id: UUID
    why: Text


class BriefQuestion(_Item):
    text: Text
    reason: QuestionReason
    evidence_ids: Annotated[list[UUID], Field(max_length=50)] = Field(default_factory=list)

    @model_validator(mode="after")
    def _cited_unless_missing(self) -> "BriefQuestion":
        if self.reason is not QuestionReason.MISSING_EVIDENCE and not self.evidence_ids:
            raise ValueError(f"a {self.reason.value!r} question needs at least one evidence ID")
        return self


class MissingAccess(_Item):
    source_type: MissingSource
    reason: MissingReason
    detail: ShortText | None = None  # e.g. the Gmail label "Vendors"
    effect: ShortText  # e.g. "email commitments not considered"


class BriefConfidence(_Item):
    evidence: Score
    entity: Score
    freshness: Score


class MeetingBriefDraft(BaseModel):
    """The brief's sections, as the generation step returns them (prompt ``brief/v1``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    meeting_purpose: CitedText | None = None
    participants: list[BriefParticipant] = Field(default_factory=list)
    project_state: ProjectState | None = None
    changes_since_last: list[BriefChange] = Field(default_factory=list)
    commitments: list[BriefCommitment] = Field(default_factory=list)
    deadlines: list[BriefDeadline] = Field(default_factory=list)
    documents_to_review: list[DocumentToReview] = Field(default_factory=list)
    talking_points: list[CitedText] = Field(default_factory=list)
    questions: list[BriefQuestion] = Field(default_factory=list)
    narrative: CitedText | None = None

    def evidence_ids(self) -> set[UUID]:
        """Every evidence ID the sections cite (for the grounding and permission checks)."""
        found: set[UUID] = set()
        for item in self._items():
            found.update(item.evidence_ids)
        return found

    def _items(self) -> list[_Cited | BriefQuestion]:
        items: list[_Cited | BriefQuestion] = []
        for single in (self.meeting_purpose, self.project_state, self.narrative):
            if single is not None:
                items.append(single)
        if self.project_state is not None:
            items.extend(self.project_state.milestones)
        for group in (
            self.participants,
            self.changes_since_last,
            self.commitments,
            self.deadlines,
            self.documents_to_review,
            self.talking_points,
            self.questions,
        ):
            items.extend(group)
        return items


class MeetingBrief(MeetingBriefDraft):
    """The stored and served brief: the sections plus the run record (REQ-4.12-17)."""

    schema_version: Literal["1.0"] = MEETING_BRIEF_SCHEMA_VERSION
    brief_id: UUID
    calendar_event_id: UUID | None = None
    project_entity_id: UUID | None = None
    status: BriefStatus = BriefStatus.GENERATED
    generation_mode: GenerationMode
    generated_at: AwareDatetime
    outdated_at: AwareDatetime | None = None
    agent_run_id: UUID | None = None
    config_version: Annotated[str, Field(min_length=1, max_length=64)]
    slot_status: dict[BriefSlot, SlotStatus] = Field(default_factory=dict)
    missing_access: list[MissingAccess] = Field(default_factory=list)
    confidence: BriefConfidence

    @model_validator(mode="after")
    def _record_rules(self) -> "MeetingBrief":
        if self.calendar_event_id is None and self.project_entity_id is None:
            raise ValueError("a brief is for a calendar event, a project or both")
        if (self.status is BriefStatus.OUTDATED) != (self.outdated_at is not None):
            raise ValueError("outdated_at is set exactly when status is 'outdated'")
        if self.outdated_at is not None and self.outdated_at < self.generated_at:
            raise ValueError("outdated_at cannot be before generated_at")
        if self.generation_mode is not GenerationMode.MODEL and self.narrative is not None:
            raise ValueError("only a model-generated brief has a narrative")
        return self


def _check_precision(value: AwareDatetime | date | None, precision: TemporalPrecision) -> None:
    if precision is TemporalPrecision.NONE:
        if value is not None:
            raise ValueError("precision 'none' carries no due value")
    elif value is None:
        raise ValueError(f"precision {precision.value!r} needs a due value")
    elif (precision is TemporalPrecision.DATETIME) != isinstance(value, datetime):
        raise ValueError(f"due does not match precision {precision.value!r}")
