"""Activity normalization: one canonical record in, one allow-listed activity event out, with
no content text (REQ-4.14-01). Pure, no database.

Each function takes only IDs, times and flags, never a title, a description, a location, an
attendee or an email address, so no text from a source can reach an activity event; the
``ActivityEvent`` contract checks the type belongs to the source, the duration agrees with
its kind and the attributes are short scalars.

The deduplication key is per user: the same record normalized twice is one event.
"""

import uuid
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.behaviour import (
    ActivityEvent,
    ActivitySource,
    ActivityType,
    DurationKind,
)
from autonoetic_contracts.enums import PrivacyLevel

from autonoetic.behaviour.features import LEAD_ATTRIBUTE

NAMESPACE = uuid.UUID("5b8f0e5e-3b6c-5f3e-9d0a-0c7e4b1a2d07")  # activity event IDs


def event_id(user_id: UUID, dedup_key: str) -> UUID:
    return uuid.uuid5(NAMESPACE, f"{user_id}:{dedup_key}")


def _stamp(at: datetime) -> str:
    return at.astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")


def _event(
    user_id: UUID,
    *,
    source: ActivitySource,
    event_type: ActivityType,
    dedup_key: str,
    evidence_id: UUID,
    occurred_at: datetime,
    observed_at: datetime,
    user_tz: str,
    config_version: str,
    occurred_until: datetime | None = None,
    duration_s: int | None = None,
    duration_kind: DurationKind = DurationKind.NONE,
    source_id: UUID | None = None,
    source_item_id: UUID | None = None,
    goal_id: UUID | None = None,
    project_entity_id: UUID | None = None,
    task_id: UUID | None = None,
    attributes: dict[str, str | int | float | bool | None] | None = None,
) -> ActivityEvent:
    return ActivityEvent(
        activity_event_id=event_id(user_id, dedup_key),
        source_type=source,
        source_id=source_id,
        source_item_id=source_item_id,
        event_type=event_type,
        occurred_at=occurred_at,
        occurred_until=occurred_until,
        observed_at=observed_at,
        user_tz=user_tz,
        duration_s=duration_s,
        duration_kind=duration_kind,
        project_entity_id=project_entity_id,
        goal_id=goal_id,
        task_id=task_id,
        attributes=attributes or {},
        privacy_level=PrivacyLevel.METADATA_ONLY,
        evidence_id=evidence_id,
        dedup_key=dedup_key,
        config_version=config_version,
    )


def calendar_event_elapsed(
    user_id: UUID,
    *,
    calendar_event_id: UUID,
    source_id: UUID,
    source_item_id: UUID,
    start_at: datetime,
    end_at: datetime,
    recurring: bool,
    user_tz: str,
    now: datetime,
    config_version: str,
) -> ActivityEvent:
    """A timed event whose end has passed. Whether the user attended is unknown; the duration
    is the scheduled one."""
    return _event(
        user_id,
        source=ActivitySource.CALENDAR,
        event_type=ActivityType.CALENDAR_EVENT_ELAPSED,
        dedup_key=f"calendar.event_elapsed:{calendar_event_id}:{_stamp(start_at)}",
        evidence_id=calendar_event_id,
        occurred_at=start_at,
        occurred_until=end_at,
        observed_at=now,
        user_tz=user_tz,
        config_version=config_version,
        duration_s=min(7 * 24 * 3600, max(0, int((end_at - start_at).total_seconds()))),
        duration_kind=DurationKind.SCHEDULED,
        source_id=source_id,
        source_item_id=source_item_id,
        attributes={"recurring": recurring},
    )


def document_revised(
    user_id: UUID,
    *,
    version_id: UUID,
    source_id: UUID,
    source_item_id: UUID,
    revised_at: datetime,
    user_tz: str,
    now: datetime,
    config_version: str,
    goal_id: UUID | None = None,
    project_entity_id: UUID | None = None,
) -> ActivityEvent:
    """A new version of a document the user revised themselves."""
    return _event(
        user_id,
        source=ActivitySource.DRIVE,
        event_type=ActivityType.DOC_REVISED,
        dedup_key=f"doc.revised:{version_id}",
        evidence_id=version_id,
        occurred_at=revised_at,
        observed_at=now,
        user_tz=user_tz,
        config_version=config_version,
        source_id=source_id,
        source_item_id=source_item_id,
        goal_id=goal_id,
        project_entity_id=project_entity_id,
    )


def app_session(
    user_id: UUID,
    *,
    session_id: UUID,
    started_at: datetime,
    last_seen_at: datetime,
    user_tz: str,
    now: datetime,
    config_version: str,
) -> ActivityEvent:
    """A signed-in session of the app. Its length is not active time, so it carries no
    duration (``none``)."""
    return _event(
        user_id,
        source=ActivitySource.APP,
        event_type=ActivityType.APP_SESSION,
        dedup_key=f"app.session:{session_id}",
        evidence_id=session_id,
        occurred_at=started_at,
        occurred_until=max(started_at, last_seen_at),
        observed_at=now,
        user_tz=user_tz,
        config_version=config_version,
    )


def task_completed(
    user_id: UUID,
    *,
    task_id: UUID,
    evidence_id: UUID,
    completed_at: datetime,
    due: datetime | date | None,
    user_tz: str,
    now: datetime,
    config_version: str,
    source_id: UUID | None = None,
    source_item_id: UUID | None = None,
    goal_id: UUID | None = None,
    project_entity_id: UUID | None = None,
) -> ActivityEvent:
    """A completed task (M3-02 calls this through ``behaviour.ingest.record``). A date-only due
    counts until the end of that day in the user's zone; the lead is kept in seconds."""
    attributes: dict[str, str | int | float | bool | None] = {}
    if due is not None:
        if isinstance(due, datetime):
            due_at = due
        else:
            next_day = due + timedelta(days=1)
            due_at = datetime.combine(next_day, time(0), tzinfo=ZoneInfo(user_tz))
        attributes[LEAD_ATTRIBUTE] = int((due_at - completed_at).total_seconds())
    return _event(
        user_id,
        source=ActivitySource.TASKS,
        event_type=ActivityType.TASK_COMPLETED,
        dedup_key=f"task.completed:{task_id}:{_stamp(completed_at)}",
        evidence_id=evidence_id,
        occurred_at=completed_at,
        observed_at=now,
        user_tz=user_tz,
        config_version=config_version,
        source_id=source_id,
        source_item_id=source_item_id,
        goal_id=goal_id,
        project_entity_id=project_entity_id,
        task_id=task_id,
        attributes=attributes,
    )
