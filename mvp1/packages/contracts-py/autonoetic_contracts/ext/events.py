"""Activity, content and feedback events sent by the extension (``POST /ext/v1/events:batch``,
``POST /ext/v1/content``, ``POST /ext/v1/feedback``)."""

from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ext.common import (
    ENGAGEMENT_CAP_S,
    MAX_BATCH_EVENTS,
    MAX_READABLE_TEXT_BYTES,
    Domain,
    NormalizedUrl,
    Percent,
    SemVer,
    Sha256,
    Title,
    UUIDv7,
    VersionTag,
    WirePrivacyLevel,
)
from autonoetic_contracts.ids import content_hash

_FROZEN = ConfigDict(extra="forbid", frozen=True)


def _major(version: str) -> int:
    return int(version.split(".", 1)[0])


class RuleScope(StrEnum):
    SITE = "site"
    PAGE = "page"
    DEFAULT = "default"


class PrivacyRuleRef(BaseModel):
    """The local rule that produced the privacy level (extension spec §20.1)."""

    model_config = _FROZEN

    scope: RuleScope
    rule_version: Annotated[int, Field(ge=0)]


class ScoreComponents(BaseModel):
    """Normalized 0-100 components of the importance score (extension spec §10)."""

    model_config = _FROZEN

    G: Percent = Field(description="Goal relevance")
    P: Percent = Field(description="Project relevance")
    I: Percent = Field(description="Interest relevance")  # noqa: E741 - spec component name
    V: Percent = Field(description="Visit frequency with the single recency decay")
    E: Percent = Field(description="Capped active engagement")
    F: Percent = Field(description="Explicit feedback (100 when saved)")


class Importance(BaseModel):
    model_config = _FROZEN

    score: Percent
    components: ScoreComponents
    weights_version: VersionTag


class ProcessingState(StrEnum):
    METADATA_ONLY = "metadata_only"
    ELIGIBLE = "eligible"
    QUEUED_CONTENT = "queued_content"


class MetadataEvent(BaseModel):
    """One visit session of one normalized URL (main plan, ``metadata-event``)."""

    model_config = _FROZEN

    event_id: UUIDv7
    event_version: SemVer
    install_id: UUID
    consent_epoch: AwareDatetime
    observed_at: AwareDatetime
    visit_session_id: UUID
    privacy_level: WirePrivacyLevel
    privacy_rule_ref: PrivacyRuleRef
    url_id: Sha256
    normalized_url: NormalizedUrl | None = None
    domain: Domain
    title: Title | None = None
    visit_count_in_session: Annotated[int, Field(ge=1, le=1000)]
    engagement_active_s: Annotated[int, Field(ge=0, le=ENGAGEMENT_CAP_S)]
    is_revisit: bool
    importance: Importance
    content_version_id: Sha256 | None = None
    processing_state: ProcessingState
    retry_count: Annotated[int, Field(ge=0, le=100)] = 0

    @model_validator(mode="after")
    def _rules(self) -> "MetadataEvent":
        if _major(self.event_version) != 1:
            raise ValueError("metadata events must use event_version 1.x.y")
        if self.observed_at < self.consent_epoch:
            raise ValueError("observed_at is before the consent epoch")
        if self.privacy_level is WirePrivacyLevel.METADATA_ONLY:
            if self.processing_state is not ProcessingState.METADATA_ONLY:
                raise ValueError("a metadata-only page must have processing_state metadata_only")
            if self.content_version_id is not None:
                raise ValueError("a metadata-only page has no content_version_id")
        if (
            self.processing_state is ProcessingState.QUEUED_CONTENT
            and self.content_version_id is None
        ):
            raise ValueError("queued_content needs the content_version_id of the queued text")
        return self


class ContentEvent(BaseModel):
    """Readable text of one full-processing page (main plan, ``content-event``).

    Accepted only for an accepted metadata event of the same ``url_id`` with privacy ``full``.
    """

    model_config = _FROZEN

    event_id: UUIDv7
    event_version: SemVer
    install_id: UUID
    metadata_event_id: UUIDv7
    observed_at: AwareDatetime
    privacy_level: Literal[WirePrivacyLevel.FULL]
    url_id: Sha256
    content_version_id: Sha256
    readable_text: Annotated[str, Field(min_length=1, max_length=MAX_READABLE_TEXT_BYTES)]
    truncated: bool
    extraction_method: Annotated[str, Field(pattern=r"^[a-z0-9_.-]{1,32}@[0-9A-Za-z.+-]{1,32}$")]
    language: Annotated[str, Field(pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")] | None = None

    @model_validator(mode="after")
    def _rules(self) -> "ContentEvent":
        if _major(self.event_version) != 1:
            raise ValueError("content events must use event_version 1.x.y")
        if len(self.readable_text.encode("utf-8")) > MAX_READABLE_TEXT_BYTES:
            raise ValueError(f"readable_text is larger than {MAX_READABLE_TEXT_BYTES} bytes")
        if content_hash(self.readable_text) != self.content_version_id:
            raise ValueError("content_version_id must be the sha256 of readable_text")
        return self


class BatchRequest(BaseModel):
    """``POST /ext/v1/events:batch``. The batch also carries an ``Idempotency-Key`` header."""

    model_config = _FROZEN

    events: Annotated[list[MetadataEvent], Field(min_length=1, max_length=MAX_BATCH_EVENTS)]

    @model_validator(mode="after")
    def _unique_ids(self) -> "BatchRequest":
        ids = [event.event_id for event in self.events]
        if len(ids) != len(set(ids)):
            raise ValueError("event_id values in a batch must be unique")
        return self


class EventStatus(StrEnum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"


class EventResult(BaseModel):
    model_config = _FROZEN

    event_id: UUID
    status: EventStatus
    code: ErrorCode | None = None
    retryable: bool = False

    @model_validator(mode="after")
    def _code_rules(self) -> "EventResult":
        if self.status is EventStatus.REJECTED:
            if self.code is None:
                raise ValueError("a rejected event needs a code")
        elif self.code is not None or self.retryable:
            raise ValueError("accepted and duplicate events carry no code and are not retryable")
        return self


class BatchResult(BaseModel):
    model_config = _FROZEN

    results: Annotated[list[EventResult], Field(max_length=MAX_BATCH_EVENTS)]


class FeedbackType(StrEnum):
    SAVE = "save"
    IGNORE = "ignore"
    DELETE = "delete"


class FeedbackTarget(BaseModel):
    model_config = _FROZEN

    url_id: Sha256 | None = None
    content_version_id: Sha256 | None = None
    memory_id: UUID | None = None

    @model_validator(mode="after")
    def _has_target(self) -> "FeedbackTarget":
        if self.url_id is None and self.memory_id is None:
            raise ValueError("feedback needs a url_id or a memory_id")
        if self.content_version_id is not None and self.url_id is None:
            raise ValueError("content_version_id needs the url_id it belongs to")
        return self


class FeedbackEvent(BaseModel):
    """``POST /ext/v1/feedback``: Save, Ignore or Delete, applied exactly once by ``event_id``."""

    model_config = _FROZEN

    event_id: UUIDv7
    event_version: SemVer
    install_id: UUID
    observed_at: AwareDatetime
    feedback_type: FeedbackType
    target: FeedbackTarget

    @model_validator(mode="after")
    def _version(self) -> "FeedbackEvent":
        if _major(self.event_version) != 1:
            raise ValueError("feedback events must use event_version 1.x.y")
        return self
