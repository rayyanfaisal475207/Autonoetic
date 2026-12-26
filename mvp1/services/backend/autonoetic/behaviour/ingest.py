"""Activity from the approved sources into ``activity_events`` (REQ-4.14-01, -10).

:func:`normalize_user` reads the user's canonical records, under the user's tenant:

* **calendar**: timed events of an eligible calendar that ended in the last
  ``sources.lookback_days``, not cancelled and not declined by the user;
* **drive**: the newest version of an eligible Drive file, when the user is the one who last
  modified it (a collaborator's edit is not the user's activity, REQ-4.14-09); its first
  version is not a revision;
* **app**: the user's own signed-in sessions of at least ``sources.min_session_s``.

Tasks (M3-02) and repository activity (M3-04) come through :func:`record`. Only the approved
sources are read, and a source only while it is eligible for the ``planning`` purpose, so
nothing comes from an unconnected application, a blocked or excluded source, Gmail or the
browser (REQ-4.14-10). Events are written once per deduplication key; each new one is announced
with ``activity_event.created``.
"""

from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.behaviour import ActivityEvent, ActivitySource, ActivityType
from autonoetic_contracts.events import ActivityEventCreatedPayload, EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import and_, delete, exists, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.behaviour.config import BehaviourConfig
from autonoetic.behaviour.normalize import app_session, calendar_event_elapsed, document_revised
from autonoetic.db.models import (
    ActivityEventRow,
    AppSession,
    CalendarEvent,
    DocumentVersion,
    Evidence,
    GoalEvidence,
    GoalRow,
    IdentityObservation,
    SourceItem,
    User,
)
from autonoetic.db.outbox import add_event

SOURCE_TYPES: dict[ActivitySource, str] = {
    ActivitySource.CALENDAR: "gcal_calendar",
    ActivitySource.DRIVE: "gdrive_file",
    ActivitySource.TASKS: "gtasks_list",
    ActivitySource.GITHUB: "github_repo",
}
"""The ``sources.source_type`` of each activity source that has one (``app`` has none)."""


class SourceNotApprovedError(ValueError):
    """The activity's source is not approved, or not eligible for planning right now."""


def consent_active(session: Session) -> bool:
    return bool(session.execute(text("SELECT product_consent_active()")).scalar_one())


def eligible_sources(session: Session, config: BehaviourConfig) -> dict[UUID, str]:
    """Source ID -> source type, for the approved kinds that may be used for planning now."""
    kinds = [SOURCE_TYPES[s] for s in config.approved_sources if s in SOURCE_TYPES]
    rows = session.execute(
        text(
            "SELECT id, source_type FROM sources"
            " WHERE source_type = ANY(:kinds) AND source_eligible(id, :purpose)"
        ),
        {"kinds": kinds, "purpose": config.purpose.value},
    )
    return {row[0]: row[1] for row in rows}


def _row(
    event: ActivityEvent, user_id: UUID, now: datetime, config: BehaviourConfig
) -> dict[str, Any]:
    return {
        "id": event.activity_event_id,
        "user_id": user_id,
        "source_type": event.source_type.value,
        "source_id": event.source_id,
        "source_item_id": event.source_item_id,
        "event_type": event.event_type.value,
        "occurred_at": event.occurred_at,
        "occurred_until": event.occurred_until,
        "observed_at": event.observed_at,
        "user_tz": event.user_tz,
        "duration_s": event.duration_s,
        "duration_kind": event.duration_kind.value,
        "project_entity_id": event.project_entity_id,
        "goal_id": event.goal_id,
        "task_id": event.task_id,
        "attributes": dict(event.attributes),
        "privacy_level": event.privacy_level.value,
        "evidence_id": event.evidence_id,
        "dedup_key": event.dedup_key,
        "config_version": event.config_version,
        "retention_expires_at": event.occurred_at + config.activity_retention,
        "created_at": now,
    }


def store(
    session: Session,
    events: Iterable[ActivityEvent],
    *,
    user_id: UUID,
    now: datetime,
    config: BehaviourConfig,
    refresh_on_conflict: frozenset[str] = frozenset(),
) -> list[UUID]:
    """Write the events; one per deduplication key. Returns the IDs that are new, each
    announced with ``activity_event.created``. A key whose record moves on (an app session's
    last activity) has its end time refreshed."""
    made: list[UUID] = []
    for event in events:
        values = _row(event, user_id, now, config)
        statement = insert(ActivityEventRow).values(**values)
        if event.event_type.value in refresh_on_conflict:
            existed = session.scalar(
                select(ActivityEventRow.id).where(ActivityEventRow.dedup_key == event.dedup_key)
            )
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=["user_id", "dedup_key"],
                    set_={"occurred_until": values["occurred_until"], "observed_at": now},
                )
            )
            new = existed is None
        else:
            new = (
                session.execute(
                    statement.on_conflict_do_nothing(
                        index_elements=["user_id", "dedup_key"]
                    ).returning(ActivityEventRow.id)
                ).scalar_one_or_none()
                is not None
            )
        if new:
            made.append(event.activity_event_id)
            _announce(session, event, user_id, now)
    return made


def _announce(session: Session, event: ActivityEvent, user_id: UUID, now: datetime) -> None:
    payload = ActivityEventCreatedPayload(
        activity_event_id=event.activity_event_id,
        source_type=event.source_type,
        activity_type=event.event_type,
        duration_kind=event.duration_kind,
        goal_id=event.goal_id,
        task_id=event.task_id,
        project_entity_id=event.project_entity_id,
    )
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=EventType.ACTIVITY_EVENT_CREATED,
            user_id=user_id,
            aggregate_type="activity_event",
            aggregate_id=event.activity_event_id,
            aggregate_version=1,
            occurred_at=now,
            payload=payload.to_payload(),
        ),
        created_at=now,
    )


def _calendar(
    session: Session,
    user_id: UUID,
    sources: dict[UUID, str],
    zone: str,
    now: datetime,
    config: BehaviourConfig,
) -> list[ActivityEvent]:
    calendars = [s for s, kind in sources.items() if kind == "gcal_calendar"]
    if not calendars:
        return []
    declined = exists().where(
        IdentityObservation.source_item_id == CalendarEvent.source_item_id,
        IdentityObservation.is_self.is_(True),
        IdentityObservation.response_status == "declined",
    )
    rows = session.execute(
        select(
            CalendarEvent.id,
            CalendarEvent.source_id,
            CalendarEvent.source_item_id,
            CalendarEvent.start_at,
            CalendarEvent.end_at,
            CalendarEvent.recurring_event_id,
            CalendarEvent.recurrence,
        )
        .join(SourceItem, SourceItem.id == CalendarEvent.source_item_id)
        .where(
            CalendarEvent.source_id.in_(calendars),
            CalendarEvent.status != "cancelled",
            CalendarEvent.all_day.is_(False),
            CalendarEvent.start_at.is_not(None),
            CalendarEvent.end_at.is_not(None),
            CalendarEvent.end_at <= now,
            CalendarEvent.end_at >= now - config.scan_lookback,
            SourceItem.status == "active",
            ~declined,
        )
    )
    return [
        calendar_event_elapsed(
            user_id,
            calendar_event_id=r.id,
            source_id=r.source_id,
            source_item_id=r.source_item_id,
            start_at=r.start_at,
            end_at=r.end_at,
            recurring=bool(r.recurring_event_id or r.recurrence),
            user_tz=zone,
            now=now,
            config_version=config.version,
        )
        for r in rows
    ]


def _goal_of_item(session: Session, item_id: UUID) -> tuple[UUID | None, UUID | None]:
    """The user's goal (and its project) that the item is evidence of, if any."""
    row = session.execute(
        select(GoalRow.id, GoalRow.project_entity_id)
        .join(GoalEvidence, GoalEvidence.goal_id == GoalRow.id)
        .join(Evidence, Evidence.id == GoalEvidence.evidence_id)
        .where(Evidence.source_item_id == item_id)
        .order_by(GoalRow.created_at, GoalRow.id)
        .limit(1)
    ).first()
    return (row[0], row[1]) if row else (None, None)


def _drive(
    session: Session,
    user_id: UUID,
    sources: dict[UUID, str],
    zone: str,
    now: datetime,
    config: BehaviourConfig,
) -> list[ActivityEvent]:
    files = [s for s, kind in sources.items() if kind == "gdrive_file"]
    if not files:
        return []
    newest = (
        select(DocumentVersion.source_item_id, func.max(DocumentVersion.version_no).label("n"))
        .group_by(DocumentVersion.source_item_id)
        .subquery()
    )
    by_self = exists().where(
        IdentityObservation.source_item_id == SourceItem.id,
        IdentityObservation.role == "author",
        IdentityObservation.is_self.is_(True),
    )
    rows = session.execute(
        select(
            DocumentVersion.id, SourceItem.id, SourceItem.source_id, SourceItem.provider_modified_at
        )
        .join(SourceItem, SourceItem.id == DocumentVersion.source_item_id)
        .join(
            newest,
            and_(
                newest.c.source_item_id == DocumentVersion.source_item_id,
                newest.c.n == DocumentVersion.version_no,
            ),
        )
        .where(
            SourceItem.source_id.in_(files),
            SourceItem.status == "active",
            DocumentVersion.version_no >= 2,
            SourceItem.provider_modified_at.is_not(None),
            SourceItem.provider_modified_at <= now,
            SourceItem.provider_modified_at >= now - config.scan_lookback,
            by_self,
        )
    )
    out = []
    for version_id, item_id, source_id, modified_at in rows:
        if modified_at is None:  # pragma: no cover - filtered above
            continue
        goal_id, project_id = _goal_of_item(session, item_id)
        out.append(
            document_revised(
                user_id,
                version_id=version_id,
                source_id=source_id,
                source_item_id=item_id,
                revised_at=modified_at,
                user_tz=zone,
                now=now,
                config_version=config.version,
                goal_id=goal_id,
                project_entity_id=project_id,
            )
        )
    return out


def _sessions(
    session: Session, user_id: UUID, zone: str, now: datetime, config: BehaviourConfig
) -> list[ActivityEvent]:
    rows = session.execute(
        select(AppSession.id, AppSession.created_at, AppSession.last_seen_at).where(
            AppSession.user_id == user_id,
            AppSession.created_at >= now - config.scan_lookback,
            AppSession.created_at <= now,
            AppSession.last_seen_at - AppSession.created_at >= config.min_session,
        )
    )
    return [
        app_session(
            user_id,
            session_id=r.id,
            started_at=r.created_at,
            last_seen_at=min(r.last_seen_at, now),
            user_tz=zone,
            now=now,
            config_version=config.version,
        )
        for r in rows
    ]


def _forget_calendar_changes(
    session: Session, user_id: UUID, wanted: set[str], now: datetime, config: BehaviourConfig
) -> int:
    """An elapsed event that no longer qualifies (cancelled, declined, moved, its calendar no
    longer eligible) is not activity any more: its event goes."""
    conditions = [
        ActivityEventRow.user_id == user_id,
        ActivityEventRow.event_type == ActivityType.CALENDAR_EVENT_ELAPSED.value,
        ActivityEventRow.occurred_until >= now - config.scan_lookback,
    ]
    if wanted:
        conditions.append(ActivityEventRow.dedup_key.not_in(sorted(wanted)))
    result = session.execute(delete(ActivityEventRow).where(*conditions))
    return int(getattr(result, "rowcount", 0) or 0)


def normalize_user(
    session: Session, *, user_id: UUID, now: datetime, config: BehaviourConfig
) -> int:
    """Normalize what the approved sources hold for the user. The number of new events."""
    user = session.get(User, user_id)
    if user is None or user.status != "active" or not consent_active(session):
        return 0
    zone = user.timezone
    sources = eligible_sources(session, config)
    made = 0
    if ActivitySource.CALENDAR in config.approved_sources:
        calendar = _calendar(session, user_id, sources, zone, now, config)
        _forget_calendar_changes(session, user_id, {e.dedup_key for e in calendar}, now, config)
        made += len(store(session, calendar, user_id=user_id, now=now, config=config))
    if ActivitySource.DRIVE in config.approved_sources:
        docs = _drive(session, user_id, sources, zone, now, config)
        made += len(store(session, docs, user_id=user_id, now=now, config=config))
    if ActivitySource.APP in config.approved_sources:
        apps = _sessions(session, user_id, zone, now, config)
        made += len(
            store(
                session,
                apps,
                user_id=user_id,
                now=now,
                config=config,
                refresh_on_conflict=frozenset({ActivityType.APP_SESSION.value}),
            )
        )
    return made


def record(
    session: Session, event: ActivityEvent, *, user_id: UUID, now: datetime, config: BehaviourConfig
) -> bool:
    """A connector's activity (a completed task, M3-02; repository activity, M3-04): written
    if its source is approved and eligible for planning. True if it is new. The caller pulls
    the user's refresh forward (``behaviour.jobs.request_refresh``)."""
    if event.source_type not in config.approved_sources:
        raise SourceNotApprovedError(f"{event.source_type.value} is not an approved source")
    if event.source_id is not None and event.source_id not in eligible_sources(session, config):
        raise SourceNotApprovedError("the source may not be used for planning")
    if not consent_active(session):
        raise SourceNotApprovedError("product-use consent is not active")
    return bool(store(session, [event], user_id=user_id, now=now, config=config))
