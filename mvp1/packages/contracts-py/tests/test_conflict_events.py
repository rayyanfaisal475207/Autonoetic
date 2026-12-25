"""``conflict.opened`` and ``conflict.resolved`` (contracts 1.6.0, MVP2 2)."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonoetic_contracts.events import (
    EVENT_PAYLOADS,
    ConflictGroupKind,
    ConflictGroupResolution,
    ConflictOpenedPayload,
    ConflictResolvedPayload,
    EventEnvelope,
    EventType,
)

USER = UUID("0190f5c9-0000-7000-8000-000000000001")
GROUP = UUID("0190f5c9-0000-7000-8000-000000000002")
FACT = UUID("0190f5c9-0000-7000-8000-000000000003")
V1 = UUID("0190f5c9-0000-7000-8000-000000000004")
V2 = UUID("0190f5c9-0000-7000-8000-000000000005")
EVENT = UUID("0190f5c9-0000-7000-8000-000000000006")
AT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
KEY = "a" * 64


def _opened(**overrides: Any) -> ConflictOpenedPayload:
    fields: dict[str, Any] = {
        "group_id": GROUP,
        "fact_id": FACT,
        "claim_key": KEY,
        "predicate": "topic_of",
        "kind": ConflictGroupKind.VALUE_CONFLICT,
        "version_ids": [V1, V2],
        "reason_code": "UNRESOLVED_CONFLICT",
        "needs_review": True,
    }
    fields.update(overrides)
    return ConflictOpenedPayload(**fields)


def _resolved(**overrides: Any) -> ConflictResolvedPayload:
    fields: dict[str, Any] = {
        "group_id": GROUP,
        "fact_id": FACT,
        "claim_key": KEY,
        "predicate": "topic_of",
        "kind": ConflictGroupKind.VALUE_CONFLICT,
        "version_ids": [V1, V2],
        "opened_reason": "UNRESOLVED_CONFLICT",
        "resolution": ConflictGroupResolution.USER_CORRECTION,
        "reason_code": "USER_CORRECTION",
        "selected_version_id": V2,
    }
    fields.update(overrides)
    return ConflictResolvedPayload(**fields)


def _envelope(event_type: EventType, payload: dict[str, Any], version: int = 1) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=EVENT,
        event_type=event_type,
        user_id=USER,
        aggregate_type="conflict_group",
        aggregate_id=GROUP,
        aggregate_version=version,
        occurred_at=AT,
        payload=payload,
    )


def test_the_event_types_are_in_the_catalogue() -> None:
    assert EventType("conflict.opened") is EventType.CONFLICT_OPENED
    assert EventType("conflict.resolved") is EventType.CONFLICT_RESOLVED
    assert EVENT_PAYLOADS[EventType.CONFLICT_OPENED] is ConflictOpenedPayload
    assert EVENT_PAYLOADS[EventType.CONFLICT_RESOLVED] is ConflictResolvedPayload


def test_payloads_round_trip_through_the_envelope() -> None:
    opened = _envelope(EventType.CONFLICT_OPENED, _opened().to_payload())
    assert opened.idempotency_key == f"conflict.opened:{GROUP}:1"
    assert opened.payload["version_ids"] == [str(V1), str(V2)]
    assert ConflictOpenedPayload.model_validate(opened.payload) == _opened()
    resolved = _envelope(EventType.CONFLICT_RESOLVED, _resolved().to_payload(), 2)
    assert EventEnvelope.model_validate_json(resolved.model_dump_json()) == resolved
    assert ConflictResolvedPayload.model_validate(resolved.payload) == _resolved()


def test_a_resolution_may_leave_no_current_version() -> None:
    payload = _resolved(
        resolution=ConflictGroupResolution.EVIDENCE_CHANGED,
        reason_code="FACT_DELETED",
        selected_version_id=None,
    ).to_payload()
    assert _envelope(EventType.CONFLICT_RESOLVED, payload).payload["selected_version_id"] is None


def test_the_envelope_checks_a_typed_payload() -> None:
    with pytest.raises(ValidationError):
        _envelope(EventType.CONFLICT_OPENED, {"group_id": str(GROUP)})
    # A resolved payload is not an opened one.
    with pytest.raises(ValidationError):
        _envelope(EventType.CONFLICT_OPENED, _resolved().to_payload())


@pytest.mark.parametrize(
    "field",
    [
        {"value": "Federated Learning"},  # values are named by version ID, never by text
        {"value_display": "12 March"},
        {"excerpt": "the deadline moved"},
    ],
)
def test_payloads_carry_no_content(field: dict[str, str]) -> None:
    with pytest.raises(ValidationError, match="extra"):
        _opened(**field)
    with pytest.raises(ValidationError):
        _envelope(EventType.CONFLICT_OPENED, {**_opened().to_payload(), **field})


@pytest.mark.parametrize(
    "overrides",
    [
        {"reason_code": "not a code"},
        {"reason_code": "X" * 65},
        {"predicate": "Topic Of"},
        {"claim_key": ""},
        {"claim_key": "k" * 129},
        {"version_ids": []},
        {"version_ids": [V1] * 65},
        {"kind": "something_else"},
    ],
)
def test_opened_payload_limits(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _opened(**overrides)


def test_resolution_must_be_known() -> None:
    with pytest.raises(ValidationError):
        _resolved(resolution="newest_wins")


def test_untyped_event_payloads_are_unchanged() -> None:
    """MVP 1 events keep the generic IDs-and-enums payload."""
    event = EventEnvelope.create(
        event_id=EVENT,
        event_type=EventType.FACT_DISPUTED,
        user_id=USER,
        aggregate_type="fact",
        aggregate_id=FACT,
        aggregate_version=3,
        occurred_at=AT,
        payload={"fact_id": str(FACT), "version_id": str(V1), "claim_status": "disputed"},
    )
    assert event.event_type not in EVENT_PAYLOADS
    assert event.payload["claim_status"] == "disputed"
