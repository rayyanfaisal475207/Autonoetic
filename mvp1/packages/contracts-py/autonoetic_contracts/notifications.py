"""Scheduled notifications and the notification enums (SRS 4.16, MVP 3).

``NotificationSchedule`` is one row of the durable schedule (``scheduled_notifications``),
claimed every 60 seconds by the maintenance worker; no cache or queue is ever its only record
(REQ-4.16-04). Its ID is derived from the suggestion, the channel and the scheduled time, so a
retry never makes a second notification (REQ-4.16-08).

Rules the schema enforces:

* ``notification_id`` is ``notification_id_for(suggestion_id, channel, scheduled_for)``;
* a cancelled item has its reason (``STATE_CHANGED`` for REQ-4.16-06), and only a cancelled
  item has one; a sent item has its send time.
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime, model_validator

from autonoetic_contracts._common import ReasonCode, Record
from autonoetic_contracts.ids import AUTONOETIC_NAMESPACE

NOTIFICATION_NAMESPACE = uuid.uuid5(AUTONOETIC_NAMESPACE, "notification")
STATE_CHANGED = "STATE_CHANGED"


class NotificationChannel(StrEnum):
    IN_APP = "in_app"
    EMAIL = "email"  # the optional digest, to the account holder only (REQ-4.16-09)


class NotificationMode(StrEnum):
    """REQ-4.16-02. Balanced is the default."""

    OFF = "off"
    MINIMAL = "minimal"
    BALANCED = "balanced"
    HIGH = "high"


class DeliveryLevel(StrEnum):
    """The delivery bands of REQ-4.15-08."""

    SILENT = "silent"
    INSIGHT = "insight"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class DeliveryGate(StrEnum):
    """The delivery policy's gates, in evaluation order (REQ-4.15-07)."""

    AUTH = "AUTH"
    FRESH = "FRESH"
    CONFLICT = "CONFLICT"
    UNRESOLVED = "UNRESOLVED"
    NOT_DUPLICATE = "NOT_DUPLICATE"
    NOT_BLOCKED = "NOT_BLOCKED"
    BUDGET = "BUDGET"
    REVALIDATE_AT_DELIVERY = "REVALIDATE_AT_DELIVERY"  # scheduled items only


GATE_ORDER: tuple[DeliveryGate, ...] = tuple(DeliveryGate)


class ScheduleStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    CANCELLED = "cancelled"
    FAILED = "failed"


class ReceiptStatus(StrEnum):
    """Delivery receipts (REQ-4.16-07)."""

    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"
    OPENED = "opened"
    ACTED = "acted"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"  # sent without delivery after 24 hours


def notification_id_for(suggestion_id: UUID, channel: NotificationChannel, at: datetime) -> UUID:
    """UUIDv5 of the suggestion, channel and scheduled time (microseconds, UTC)."""
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError("the scheduled time must be timezone-aware")
    stamp = at.astimezone(UTC).isoformat(timespec="microseconds")
    return uuid.uuid5(NOTIFICATION_NAMESPACE, f"{suggestion_id}:{channel.value}:{stamp}")


class NotificationSchedule(Record):
    """``scheduled_notifications``: one durable scheduled delivery."""

    notification_id: UUID
    suggestion_id: UUID
    timing_decision_id: UUID
    channel: NotificationChannel
    scheduled_for: AwareDatetime
    status: ScheduleStatus = ScheduleStatus.PENDING
    cancel_reason: ReasonCode | None = None
    failed_gate: DeliveryGate | None = None  # the gate that cancelled it at delivery
    created_at: AwareDatetime
    sent_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _rules(self) -> "NotificationSchedule":
        expected = notification_id_for(self.suggestion_id, self.channel, self.scheduled_for)
        if self.notification_id != expected:
            raise ValueError("notification_id must be derived from suggestion, channel and time")
        if (self.status is ScheduleStatus.CANCELLED) != (self.cancel_reason is not None):
            raise ValueError("cancel_reason is set exactly when the item is cancelled")
        if self.failed_gate is not None and self.status is not ScheduleStatus.CANCELLED:
            raise ValueError("only a cancelled item names a failed gate")
        if (self.status is ScheduleStatus.SENT) != (self.sent_at is not None):
            raise ValueError("sent_at is set exactly when the item is sent")
        return self

    @classmethod
    def create(
        cls,
        *,
        suggestion_id: UUID,
        timing_decision_id: UUID,
        channel: NotificationChannel,
        scheduled_for: datetime,
        created_at: datetime,
    ) -> "NotificationSchedule":
        return cls(
            notification_id=notification_id_for(suggestion_id, channel, scheduled_for),
            suggestion_id=suggestion_id,
            timing_decision_id=timing_decision_id,
            channel=channel,
            scheduled_for=scheduled_for,
            created_at=created_at,
        )
