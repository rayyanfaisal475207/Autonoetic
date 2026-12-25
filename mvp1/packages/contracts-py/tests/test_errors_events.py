from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from autonoetic_contracts.compat import SchemaVersion, consumer_accepts
from autonoetic_contracts.errors import (
    ErrorClass,
    ErrorCode,
    ProblemDetails,
    classify_http_status,
)
from autonoetic_contracts.events import (
    EVENT_SCHEMA_VERSION,
    EventEnvelope,
    EventType,
    event_idempotency_key,
)
from autonoetic_contracts.sse import AnswerAbstained, RunStage, RunStatus, SseEvent

USER = UUID("0190f5c9-0000-7000-8000-000000000001")
AGG = UUID("0190f5c9-0000-7000-8000-000000000002")
EVENT = UUID("0190f5c9-0000-7000-8000-000000000003")
AT = datetime(2026, 11, 4, 9, 12, tzinfo=UTC)


# --- errors ---------------------------------------------------------------------------------


def test_problem_details_build_for_not_found() -> None:
    problem = ProblemDetails.build(404, ErrorCode.NOT_FOUND)
    assert problem.type == "urn:autonoetic:problem:not_found"
    assert problem.title == "Not Found"
    assert problem.retryable is False


def test_problem_details_retryable_with_retry_after() -> None:
    problem = ProblemDetails.build(429, ErrorCode.RATE_LIMITED, retry_after_s=30)
    assert problem.retryable is True
    assert problem.retry_after_s == 30


def test_retry_after_requires_retryable() -> None:
    with pytest.raises(ValidationError):
        ProblemDetails.build(422, ErrorCode.VALIDATION_FAILED, retry_after_s=5)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (408, ErrorClass.RETRYABLE),
        (429, ErrorClass.RETRYABLE),
        (503, ErrorClass.RETRYABLE),
        (401, ErrorClass.AUTH),
        (403, ErrorClass.PERMISSION),
        (404, ErrorClass.NOT_FOUND),
        (412, ErrorClass.CONFLICT),
        (400, ErrorClass.VALIDATION),
        (413, ErrorClass.VALIDATION),
        (422, ErrorClass.VALIDATION),
    ],
)
def test_classify_http_status(status: int, expected: ErrorClass) -> None:
    assert classify_http_status(status) is expected


def test_cursor_expiry_overrides_status() -> None:
    assert classify_http_status(410, cursor_expired=True) is ErrorClass.CURSOR_INVALID
    assert classify_http_status(404, cursor_expired=True) is ErrorClass.CURSOR_INVALID


# --- events ---------------------------------------------------------------------------------


def _event(**overrides: object) -> EventEnvelope:
    fields: dict[str, object] = {
        "event_id": EVENT,
        "event_type": EventType.FACT_VERSION_CREATED,
        "user_id": USER,
        "aggregate_type": "fact",
        "aggregate_id": AGG,
        "aggregate_version": 7,
        "occurred_at": AT,
        "payload": {"claim_status": "current", "version_id": str(EVENT)},
    }
    fields.update(overrides)
    return EventEnvelope.create(**fields)  # type: ignore[arg-type]


def test_event_create_sets_idempotency_key() -> None:
    event = _event()
    assert event.idempotency_key == f"fact.version_created:{AGG}:7"
    assert event.schema_version == EVENT_SCHEMA_VERSION == "1.1"


def test_event_rejects_wrong_idempotency_key() -> None:
    data = _event().model_dump()
    data["idempotency_key"] = "something-else"
    with pytest.raises(ValidationError, match="idempotency_key"):
        EventEnvelope.model_validate(data)


def test_event_payload_rejects_content_text() -> None:
    with pytest.raises(ValidationError, match="never content text"):
        _event(payload={"excerpt": "x" * 129})


def test_event_requires_aware_time() -> None:
    with pytest.raises(ValidationError):
        _event(occurred_at=datetime(2026, 11, 4, 9, 12))  # noqa: DTZ001 - deliberately naive


def test_event_rejects_bad_schema_version() -> None:
    data = _event().model_dump()
    data["schema_version"] = "v1"
    with pytest.raises(ValidationError):
        EventEnvelope.model_validate(data)


def test_event_json_round_trip() -> None:
    event = _event()
    assert EventEnvelope.model_validate_json(event.model_dump_json()) == event


def test_idempotency_key_helper() -> None:
    key = event_idempotency_key(EventType.CHUNKS_CREATED, AGG, 1)
    assert key == f"chunks.created:{AGG}:1"


# --- compatibility --------------------------------------------------------------------------


def test_schema_version_parse() -> None:
    assert SchemaVersion.parse("2.3") == SchemaVersion(2, 3)
    assert str(SchemaVersion(1, 0)) == "1.0"
    with pytest.raises(ValueError):
        SchemaVersion.parse("1.0.0")


@pytest.mark.parametrize(
    ("consumer", "version", "accepted"),
    [(2, "2.0", True), (2, "2.9", True), (2, "1.4", True), (2, "0.9", False), (2, "3.0", False)],
)
def test_consumer_accepts_n_and_n_minus_1(consumer: int, version: str, accepted: bool) -> None:
    assert consumer_accepts(consumer, version) is accepted


# --- SSE ------------------------------------------------------------------------------------


def test_sse_events_parse_by_discriminator() -> None:
    adapter: TypeAdapter[SseEvent] = TypeAdapter(SseEvent)
    status = adapter.validate_python({"event": "run.status", "stage": "verifying"})
    assert isinstance(status, RunStatus)
    assert status.stage is RunStage.VERIFYING
    abstained = adapter.validate_json('{"event": "answer.abstained", "reason_code": "no_evidence"}')
    assert isinstance(abstained, AnswerAbstained)
    with pytest.raises(ValidationError):
        adapter.validate_python(
            {"event": "job.progress", "document_id": str(AGG), "stage": "x", "pct": 101}
        )
