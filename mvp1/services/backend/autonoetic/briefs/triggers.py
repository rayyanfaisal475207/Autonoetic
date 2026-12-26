"""When briefs are made and when they stop being right (REQ-4.12-01, REQ-4.12-02, REQ-4.7-16).

* **Outdated by the world state** (``briefs/outdated.py``, registered on the dependents hook
  as ``briefs``): a correction, an undo, a superseding value or a deletion of a fact marks every
  live brief citing any version of it ``outdated`` with the change's kind as the reason, in the
  same transaction (TC-4.7-07).
* **Change trigger** (:func:`refresh_after_version`, the ``brief_refresher`` consumer of
  ``document_version.parsed``, after extraction): for a meeting in the next 72 hours, a new
  version of a document its brief cites, or a new document or email stating facts about its
  project or participants (an email from or to a participant counts), retires the brief and
  makes a new one (background limits, trigger ``change``). A brief the world state just
  outdated is remade the same way.
* **Background** (:func:`pregenerate_due`, hourly through the scheduler): every meeting in the
  next 24 hours with at least one other participant and no live brief gets one, delivered at
  T−2 h (A19: a fixed lead time until the Timing Engine in MVP 3). With Need Detector v1
  (MVP3 M3-10) these are the meetings whose ``meeting_prep_due`` need it detects.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from autonoetic_contracts.enums import DataClass
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from autonoetic.agents.limits import RunMode
from autonoetic.briefs import store
from autonoetic.briefs.pipeline import BriefRefusedError, prepare_brief
from autonoetic.briefs.resolve import EventNotFoundError, ProjectNotFoundError
from autonoetic.clock import Clock
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import BriefItem, MeetingBriefRow, User
from autonoetic.policy.context import AuthContext
from autonoetic.suggestions.detector import V0, Detection

if TYPE_CHECKING:
    from autonoetic.llm_gateway import LlmGateway

log = logging.getLogger(__name__)

CHANGE_WINDOW = timedelta(hours=72)
BACKGROUND_HORIZON = timedelta(hours=24)
# Reasons a brief was retired because what it said changed (not because it was replaced).
CHANGE_REASONS = frozenset(
    {"corrected", "superseded", "deleted", "undone", "new_version", "new_evidence"}
)


@dataclass(frozen=True)
class Refresh:
    calendar_event_id: UUID | None
    project_entity_id: UUID | None
    reason: str
    previous_id: UUID


def _participants(session: Session, brief_id: UUID) -> set[UUID]:
    return {
        e
        for e in session.scalars(
            select(BriefItem.entity_id).where(
                BriefItem.brief_id == brief_id, BriefItem.entity_id.is_not(None)
            )
        )
        if e is not None
    }


def touched_by_version(session: Session, version_id: UUID, now: datetime) -> list[Refresh]:
    """Briefs for meetings in the next 72 hours that a new document version changes."""
    found = session.execute(
        text(
            "SELECT v.source_item_id, i.item_kind FROM document_versions v"
            " JOIN source_items i ON i.id = v.source_item_id WHERE v.id = :v"
        ),
        {"v": version_id},
    ).first()
    if found is None:
        return []
    item_id, item_kind = found
    subjects = set(
        session.scalars(
            text(
                "SELECT DISTINCT entity_canonical_id(f.subject_entity_id) FROM evidence ev"
                " JOIN fact_version_evidence fe ON fe.evidence_id = ev.id"
                " JOIN fact_versions fv ON fv.id = fe.fact_version_id"
                " JOIN facts f ON f.id = fv.fact_id WHERE ev.document_version_id = :v"
            ),
            {"v": version_id},
        )
    )
    people_on_item: set[UUID] = set()
    if item_kind == "email_message":
        people_on_item = set(
            session.scalars(
                text(
                    "SELECT DISTINCT entity_canonical_id(entity_id) FROM entity_aliases"
                    " WHERE source_item_id = :i"
                ),
                {"i": item_id},
            )
        )
    briefs = session.scalars(
        select(MeetingBriefRow)
        .where(
            MeetingBriefRow.status != "outdated",
            MeetingBriefRow.event_start_at > now,
            MeetingBriefRow.event_start_at <= now + CHANGE_WINDOW,
        )
        .order_by(MeetingBriefRow.event_start_at, MeetingBriefRow.id)
    ).all()
    out = []
    for row in briefs:
        cites_item = session.execute(
            text(
                "SELECT 1 FROM brief_item_evidence WHERE brief_id = :b AND source_item_id = :i"
                " LIMIT 1"
            ),
            {"b": row.id, "i": item_id},
        ).first()
        if cites_item is not None:
            reason = "new_version"
        else:
            people = _participants(session, row.id)
            about = (row.project_entity_id in subjects) or bool(people & subjects)
            if not (about or (people & people_on_item)):
                continue
            reason = "new_evidence"
        out.append(Refresh(row.calendar_event_id, row.project_entity_id, reason, row.id))
    return out


def outdated_by_changes(session: Session, now: datetime) -> list[Refresh]:
    """Briefs for meetings in the next 72 hours that a change retired with no replacement."""
    rows = session.scalars(
        select(MeetingBriefRow)
        .where(
            MeetingBriefRow.status == "outdated",
            MeetingBriefRow.replaced_by.is_(None),
            MeetingBriefRow.outdated_reason.in_(sorted(CHANGE_REASONS)),
            MeetingBriefRow.event_start_at > now,
            MeetingBriefRow.event_start_at <= now + CHANGE_WINDOW,
        )
        .order_by(MeetingBriefRow.generated_at.desc(), MeetingBriefRow.id)
    ).all()
    out: dict[UUID, Refresh] = {}
    for row in rows:
        if row.calendar_event_id is None or row.calendar_event_id in out:
            continue
        if store.live_brief(session, row.calendar_event_id, None) is not None:
            continue
        out[row.calendar_event_id] = Refresh(
            row.calendar_event_id, row.project_entity_id, row.outdated_reason or "changed", row.id
        )
    return list(out.values())


def _data_class(session: Session, user_id: UUID) -> DataClass:
    found = session.execute(text("SELECT data_class FROM users WHERE id = :u"), {"u": user_id})
    value = found.scalar()
    return DataClass(value) if value else DataClass.SYNTHETIC


def _remake(
    engine: Engine,
    gateway: "LlmGateway",
    clock: Clock,
    auth: AuthContext,
    refresh: Refresh,
) -> UUID | None:
    try:
        outcome = prepare_brief(
            engine,
            gateway,
            clock,
            auth,
            event_id=refresh.calendar_event_id,
            project_id=refresh.project_entity_id,
            mode=RunMode.BACKGROUND,
            trigger="change",
            replace_reason=refresh.reason,
        )
    except (EventNotFoundError, ProjectNotFoundError, BriefRefusedError) as exc:
        # The meeting or every allowed source is gone: the old brief stays retired.
        log.info("brief not remade: %s", type(exc).__name__)
        with tenant_transaction(engine, auth.user_id) as session:
            row = session.get(MeetingBriefRow, refresh.previous_id)
            if row is not None:
                store.mark_outdated(session, row, refresh.reason, clock.now())
        return None
    with tenant_transaction(engine, auth.user_id) as session:
        row = session.get(MeetingBriefRow, refresh.previous_id)
        if row is not None and row.status == "outdated" and row.replaced_by is None:
            row.replaced_by = outcome.brief_id
    return outcome.brief_id


def refresh_after_version(
    engine: Engine,
    gateway: "LlmGateway",
    clock: Clock,
    *,
    user_id: UUID,
    document_version_id: UUID,
) -> list[UUID]:
    """The change trigger for one parsed (and extracted) document version: the new briefs."""
    now = clock.now()
    with tenant_transaction(engine, user_id) as session:
        refreshes = touched_by_version(session, document_version_id, now)
        refreshes += [
            r
            for r in outdated_by_changes(session, now)
            if r.calendar_event_id not in {x.calendar_event_id for x in refreshes}
        ]
        data_class = _data_class(session, user_id)
    auth = AuthContext(user_id, user_id, data_class)
    made = [_remake(engine, gateway, clock, auth, r) for r in refreshes]
    return [m for m in made if m is not None]


def due_events(session: Session, now: datetime) -> list[UUID]:
    """Meetings in the next 24 hours, usable for planning, with another participant and no
    live brief."""
    return list(
        session.scalars(
            text(
                "SELECT e.id FROM calendar_events e WHERE e.status <> 'cancelled'"
                " AND NOT e.all_day AND e.start_at > :now AND e.start_at <= :until"
                " AND calendar_event_eligible(e.id, 'planning')"
                " AND EXISTS (SELECT 1 FROM entity_aliases a"
                "             JOIN entities en ON en.id = entity_canonical_id(a.entity_id)"
                "             WHERE a.source_item_id = e.source_item_id"
                "             AND a.role IN ('organizer', 'attendee') AND NOT en.is_self)"
                " AND NOT EXISTS (SELECT 1 FROM meeting_briefs b"
                "                 WHERE b.calendar_event_id = e.id AND b.status <> 'outdated')"
                " ORDER BY e.start_at, e.id LIMIT 20"
            ),
            {"now": now, "until": now + BACKGROUND_HORIZON},
        )
    )


def _needing_briefs(
    session: Session, user_id: UUID, now: datetime, detection: Detection
) -> list[UUID]:
    if not detection.v1:
        return due_events(session, now)
    # Imported here: the needs package reads this package's meeting links.
    from autonoetic.suggestions.needs.engine import context, events_to_brief

    user = session.get(User, user_id)
    timezone = user.timezone if user else "UTC"
    return events_to_brief(
        context(session, user_id=user_id, now=now, timezone=timezone, graph=detection.graph)
    )


def pregenerate_due(
    engine: Engine,
    gateway: "LlmGateway",
    clock: Clock,
    *,
    user_id: UUID,
    detection: Detection = V0,
) -> list[UUID]:
    """Background briefs for the user's meetings in the next 24 hours (delivered at T−2 h)."""
    now = clock.now()
    with tenant_transaction(engine, user_id) as session:
        events = _needing_briefs(session, user_id, now, detection)
        data_class = _data_class(session, user_id)
    auth = AuthContext(user_id, user_id, data_class)
    made: list[UUID] = []
    for event_id in events:
        try:
            outcome = prepare_brief(
                engine,
                gateway,
                clock,
                auth,
                event_id=event_id,
                mode=RunMode.BACKGROUND,
                trigger="background",
            )
        except BriefRefusedError:
            break  # no source allowed: nothing to brief from for any meeting
        except EventNotFoundError:
            continue
        made.append(outcome.brief_id)
    return made


@dataclass
class BriefSchedule:
    """Requests each active user's background briefs once per ``every`` (the scheduler)."""

    user_ids: Callable[[], list[UUID]]
    send: Callable[[UUID], None]
    every: timedelta = timedelta(hours=1)
    last: datetime | None = field(default=None)

    def tick(self, now: datetime) -> int:
        if self.last is not None and now - self.last < self.every:
            return 0
        users = self.user_ids()
        for user_id in users:
            self.send(user_id)
        self.last = now
        return len(users)
