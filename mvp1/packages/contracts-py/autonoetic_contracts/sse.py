"""Server-sent event types for chat, job status and notification streams
(``text/event-stream``)."""

from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Workflow(StrEnum):
    CROSS_SOURCE_QA = "cross_source_qa"
    MEETING_PREP = "meeting_prep"
    PLAN_SESSIONS = "plan_sessions"
    GOAL_DECOMPOSE = "goal_decompose"
    DRIFT_CHECKIN = "drift_checkin"
    DAILY_BRIEFING = "daily_briefing"
    CATCH_UP = "catch_up"
    CONTRADICTION_REVIEW = "contradiction_review"
    COMMITMENT_TRACKING = "commitment_tracking"
    RESEARCH_DISCOVERY = "research_discovery"
    ACTION_REQUEST = "action_request"
    ONBOARDING_INTERVIEW = "onboarding_interview"


class RunStage(StrEnum):
    RETRIEVING = "retrieving"
    CHECKING_EVIDENCE = "checking_evidence"
    GENERATING = "generating"
    VERIFYING = "verifying"


class _SseEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RunStarted(_SseEvent):
    event: Literal["run.started"] = "run.started"
    run_id: UUID
    workflow: Workflow


class RunStatus(_SseEvent):
    event: Literal["run.status"] = "run.status"
    stage: RunStage


class AnswerDelta(_SseEvent):
    event: Literal["answer.delta"] = "answer.delta"
    text: str


class AnswerCitation(_SseEvent):
    event: Literal["answer.citation"] = "answer.citation"
    claim_index: Annotated[int, Field(ge=0)]
    evidence_id: UUID


class AnswerCompleted(_SseEvent):
    event: Literal["answer.completed"] = "answer.completed"
    message_id: UUID
    grounding: Literal["pass", "partial"]


class AnswerAbstained(_SseEvent):
    event: Literal["answer.abstained"] = "answer.abstained"
    reason_code: str
    missing_slots: list[str] = Field(default_factory=list)


class RunError(_SseEvent):
    event: Literal["run.error"] = "run.error"
    code: str
    retryable: bool


class JobProgress(_SseEvent):
    event: Literal["job.progress"] = "job.progress"
    document_id: UUID
    stage: str
    pct: Annotated[int, Field(ge=0, le=100)]


class NotificationsBadge(_SseEvent):
    """The insight feed's unread count, sent when the stream opens and whenever it changes."""

    event: Literal["notifications.badge"] = "notifications.badge"
    unread: Annotated[int, Field(ge=0)]


class NotificationCreated(_SseEvent):
    """A new insight-feed item reached this client (REQ-4.16-01; MVP 3, M3-13). IDs and flags
    only, never its text: the client reads the item from the feed. ``interrupt``: it was
    delivered as an interruption (the client may announce it), not as a quiet feed item."""

    event: Literal["notification.created"] = "notification.created"
    notification_id: UUID
    kind: Annotated[str, Field(pattern=r"^[a-z][a-z_]{0,31}$")]
    need_type: Annotated[str, Field(pattern=r"^[a-z][a-z_]{0,63}$")]
    interrupt: bool


SseEvent = Annotated[
    RunStarted
    | RunStatus
    | AnswerDelta
    | AnswerCitation
    | AnswerCompleted
    | AnswerAbstained
    | RunError
    | JobProgress
    | NotificationsBadge
    | NotificationCreated,
    Field(discriminator="event"),
]
