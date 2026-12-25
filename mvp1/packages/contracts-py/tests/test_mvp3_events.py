"""MVP 3 outbox events and the consumer version rule (contracts 1.7.0, M3-00, TC-QUAL-01)."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonoetic_contracts.events import (
    EVENT_PAYLOADS,
    EVENT_SCHEMA_MAJOR,
    EVENT_SCHEMA_VERSION,
    MAX_PAYLOAD_STRING,
    EventEnvelope,
    EventType,
    GoalStatusChangedPayload,
    NotificationCancelledPayload,
    PlanProposedPayload,
    TaskChange,
    TaskChangedPayload,
    UnsupportedSchemaVersionError,
    accept_event,
)
from autonoetic_contracts.goals import GoalStatus, StatusActor, TaskStatus
from autonoetic_contracts.notifications import NotificationChannel
from autonoetic_contracts.planning import PlanTrigger


def _id(n: int) -> UUID:
    return UUID(f"0190f5c9-0000-7000-8000-{n:012d}")


USER, AGG, EVENT = _id(1), _id(2), _id(3)
AT = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)


def _envelope(event_type: EventType, payload: dict[str, Any], **kw: Any) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=EVENT,
        event_type=event_type,
        user_id=USER,
        aggregate_type=kw.pop("aggregate_type", "goal"),
        aggregate_id=AGG,
        aggregate_version=kw.pop("aggregate_version", 2),
        occurred_at=AT,
        payload=payload,
    )


def _goal_status() -> GoalStatusChangedPayload:
    return GoalStatusChangedPayload(
        goal_id=AGG,
        from_status=GoalStatus.ACTIVE,
        to_status=GoalStatus.ABANDONED,
        actor=StatusActor.USER,
    )


MVP3_TYPES = {
    "goal.created",
    "goal.status_changed",
    "milestone.changed",
    "checkpoint.reported",
    "plan.proposed",
    "plan.session_decided",
    "plan.status_changed",
    "task.changed",
    "activity_event.created",
    "observation.changed",
    "notification.scheduled",
    "notification.cancelled",
    "notification.receipt",
}


def test_the_mvp3_event_types_have_typed_payloads() -> None:
    typed = {t.value for t in EVENT_PAYLOADS}
    assert typed >= MVP3_TYPES
    assert {t.value for t in EventType} >= MVP3_TYPES


def test_every_typed_payload_holds_ids_and_small_enums_only() -> None:
    for model in EVENT_PAYLOADS.values():
        schema = model.model_json_schema()
        for name, prop in schema["properties"].items():
            text = json.dumps(prop)
            assert '"object"' not in text, f"{model.__name__}.{name} nests an object"
            if prop.get("type") == "string" and "format" not in prop and "$ref" not in prop:
                assert prop.get("maxLength", 0) <= MAX_PAYLOAD_STRING or "pattern" in prop, (
                    f"{model.__name__}.{name} is free text"
                )


def test_a_goal_status_event_round_trips() -> None:
    event = _envelope(EventType.GOAL_STATUS_CHANGED, _goal_status().to_payload())
    assert event.schema_version == EVENT_SCHEMA_VERSION
    assert event.payload == {
        "goal_id": str(AGG),
        "from_status": "active",
        "to_status": "abandoned",
        "actor": "user",
    }
    assert EventEnvelope.model_validate_json(event.model_dump_json()) == event


def test_the_envelope_checks_typed_mvp3_payloads() -> None:
    with pytest.raises(ValidationError):
        _envelope(EventType.GOAL_STATUS_CHANGED, {"goal_id": str(AGG), "to_status": "done"})
    with pytest.raises(ValidationError):
        _envelope(EventType.GOAL_STATUS_CHANGED, _goal_status().to_payload() | {"title": "x"})


def test_plan_task_and_notification_payloads() -> None:
    plan = PlanProposedPayload(
        plan_id=AGG,
        trigger=PlanTrigger.USER_REQUEST,
        goal_ids=[_id(4), _id(5)],
        session_count=4,
        conflict_count=1,
        infeasible_count=0,
        has_runner_up=True,
    )
    event = _envelope(EventType.PLAN_PROPOSED, plan.to_payload(), aggregate_type="plan")
    assert event.payload["goal_ids"] == [str(_id(4)), str(_id(5))]
    task = TaskChangedPayload(
        task_id=AGG,
        change=TaskChange.COMPLETED,
        status=TaskStatus.DONE,
        provider_verified=True,
    )
    assert _envelope(EventType.TASK_CHANGED, task.to_payload(), aggregate_type="task")
    cancelled = NotificationCancelledPayload(
        notification_id=AGG,
        suggestion_id=_id(6),
        channel=NotificationChannel.IN_APP,
        reason_code="STATE_CHANGED",
        subject_ids=[_id(7)],
    )
    assert _envelope(
        EventType.NOTIFICATION_CANCELLED,
        cancelled.to_payload(),
        aggregate_type="scheduled_notification",
    )
    with pytest.raises(ValidationError):
        NotificationCancelledPayload(
            notification_id=AGG,
            suggestion_id=_id(6),
            channel=NotificationChannel.IN_APP,
            reason_code="state changed because the user finished it",
        )


def test_untyped_mvp1_events_validate_unchanged() -> None:
    event = _envelope(EventType.FACT_VERSION_CREATED, {"fact_id": str(_id(8))})
    assert event.payload == {"fact_id": str(_id(8))}


# --- TC-QUAL-01: N and N−1 accepted, an unknown major refused ---------------------------------


def _raw(schema_version: str, **overrides: Any) -> dict[str, Any]:
    event = _envelope(EventType.GOAL_STATUS_CHANGED, _goal_status().to_payload())
    return event.model_dump(mode="json") | {"schema_version": schema_version} | overrides


def test_the_consumer_major_is_the_envelope_major() -> None:
    assert EVENT_SCHEMA_MAJOR == 1


@pytest.mark.parametrize("version", ["1.1", "1.0", "1.9", "0.0", "0.3"])
def test_current_and_n_minus_1_events_are_accepted(version: str) -> None:
    event = accept_event(_raw(version))
    assert event.schema_version == version
    assert event.event_type is EventType.GOAL_STATUS_CHANGED


def test_an_mvp1_event_written_at_1_0_is_accepted_from_json() -> None:
    raw = json.dumps(_raw("1.0"))
    assert accept_event(raw).schema_version == "1.0"
    assert accept_event(raw.encode()).schema_version == "1.0"


@pytest.mark.parametrize("version", ["2.0", "3.1", "10.0"])
def test_an_unknown_major_is_refused(version: str) -> None:
    with pytest.raises(UnsupportedSchemaVersionError, match=version):
        accept_event(_raw(version))


def test_an_unknown_major_is_refused_before_its_body_is_read() -> None:
    future = _raw("2.0", payload={"anything": {"nested": True}}, new_field="x")
    with pytest.raises(UnsupportedSchemaVersionError):
        accept_event(future)


def test_a_consumer_one_major_ahead_still_takes_today_s_events() -> None:
    assert accept_event(_raw("1.1"), consumer_major=2).schema_version == "1.1"
    with pytest.raises(UnsupportedSchemaVersionError):
        accept_event(_raw("0.9"), consumer_major=2)


def test_a_malformed_version_or_body_is_a_validation_error() -> None:
    with pytest.raises(ValueError, match="MAJOR.MINOR"):
        accept_event(_raw("v1"))
    with pytest.raises(ValueError, match="MAJOR.MINOR"):
        accept_event(_raw("1.0") | {"schema_version": 1})
    with pytest.raises(ValueError, match="JSON object"):
        accept_event("[]")
    with pytest.raises(ValidationError):
        accept_event(_raw("1.0", idempotency_key="wrong"))
