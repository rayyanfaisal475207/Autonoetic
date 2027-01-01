"""Insight feed, read state, the live badge and scoped snoozes (MC5; REQ-4.16-01, -05, -11).

``GET /notifications/stream`` is a Server-Sent Events stream of ``notifications.badge`` with
the unread count, once when it opens and whenever the count changes, and of
``notification.created`` for each feed item that appears while it is open (MVP3 M3-13: its
ID, kind, need type and whether it interrupts; never its text). It closes after
``notification_stream_s``; the browser's EventSource reconnects on its own. An item listed or
streamed has reached its client: its ``delivered`` receipt (REQ-4.16-07).

``GET /notifications/scheduled`` lists the durable schedule (REQ-4.16-04): pending items first,
then the latest sent or cancelled ones, with the cancellation reason (``STATE_CHANGED``,
REQ-4.16-06) and the gate that stopped an item at delivery.
"""

import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Annotated, Literal, get_args
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.sse import NotificationCreated, NotificationsBadge
from fastapi import APIRouter, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep, SettingsDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Notification, ScheduledNotification, Snooze, SourceItem
from autonoetic.goals.store import CHECKIN_KIND
from autonoetic.notifications import schedule as notification_schedule
from autonoetic.notifications.service import (
    active_snoozes,
    cited_items,
    feed,
    mark_delivered,
    mark_read,
    read_all,
    since,
    snooze,
    unread,
)
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.timing import reentry

router = APIRouter(prefix="/api/v1")

# Need Detector v1's nine types (REQ-4.15-01, ``autonoetic_contracts.proactive.NeedType``): with
# v1 on, a suggestion of any of them can be a feed item (v0 makes only the first three).
NeedType = Literal[
    "meeting_prep_due",
    "deadline_at_risk",
    "commitment_due",
    "deadline_changed",
    "contradiction_detected",
    "goal_stalled",
    "missing_milestone",
    "schedule_conflict",
    "catchup_due",
]
# Identity review items (MVP2 1, REQ-4.8-05) are feed items too, so they count toward
# the insight budget; their text names nobody.
# Goal check-ins (MVP3 M3-05, REQ-4.13-13) say that a goal's or milestone's date has passed;
# their topic is "goal:<goal or milestone ID>".
# Connection expiry warnings (R3, REQ-4.2-16) say a Testing-mode connection ends within 24
# hours; their topic is "connection:<account ID>".
FeedKind = Literal[
    "suggestion", "identity_review", "goal_checkin", "daily_briefing", "connection_expiry"
]
FeedNeedType = (
    NeedType | Literal["identity_review", "goal_checkin", "daily_briefing", "connection_expiry"]
)


class CitedItemOut(BaseModel):
    id: UUID
    title: str


class NotificationOut(BaseModel):
    id: UUID
    kind: FeedKind
    suggestion_id: UUID | None
    need_type: FeedNeedType
    topic_key: str
    title: str
    body: str
    status: Literal["unread", "read", "withdrawn"]
    created_at: datetime
    read_at: datetime | None
    # The source items it rests on (none once withdrawn): the targets of an item snooze.
    items: list[CitedItemOut] = []
    # MVP3 M3-13: delivered as an interruption (not a quiet feed item), and the time its ID
    # was derived from (a scheduled item's slot; otherwise its delivery time).
    interrupt: bool = False
    scheduled_for: datetime | None = None


class ScheduledOut(BaseModel):
    """One durable scheduled delivery (``NotificationSchedule``): no text until it is sent."""

    notification_id: UUID
    suggestion_id: UUID
    channel: Literal["in_app", "email"]
    need_type: str
    topic_key: str
    scheduled_for: datetime
    status: Literal["pending", "sent", "cancelled", "failed"]
    interrupt: bool
    cancel_reason: str | None
    failed_gate: str | None
    created_at: datetime
    sent_at: datetime | None
    cancelled_at: datetime | None


class FeedOut(BaseModel):
    items: list[NotificationOut]
    unread: int


class UnreadOut(BaseModel):
    unread: int


# A need type can be snoozed whichever detector made its cards: v0's three are among v1's nine.
SNOOZABLE_TYPES = frozenset({*get_args(NeedType), CHECKIN_KIND})


class SnoozeIn(BaseModel):
    scope: Literal["item", "topic", "need_type"]
    # item: a source item's ID; topic: a feed item's topic_key; need_type: a need type, any of
    # Need Detector v1's nine (NeedType) or goal_checkin (SNOOZABLE_TYPES).
    target: Annotated[str, Field(min_length=1, max_length=200)]
    hours: Annotated[int, Field(ge=1, le=24 * 30)] = 24


class SnoozeOut(BaseModel):
    id: UUID
    scope: Literal["item", "topic", "need_type"]
    target: str
    until: datetime
    created_at: datetime


def _out(n: Notification, items: list[SourceItem] | None = None) -> NotificationOut:
    return NotificationOut(
        id=n.id,
        kind=n.kind,
        suggestion_id=n.suggestion_id,
        need_type=n.need_type,
        topic_key=n.topic_key,
        title=n.title,
        body=n.body,
        status=n.status,
        created_at=n.created_at,
        read_at=n.read_at,
        items=[CitedItemOut(id=i.id, title=i.title) for i in items or []],
        interrupt=n.interrupt,
        scheduled_for=n.scheduled_for,
    )


def _scheduled_out(r: ScheduledNotification) -> ScheduledOut:
    return ScheduledOut(
        notification_id=r.notification_id,
        suggestion_id=r.suggestion_id,
        channel=r.channel,
        need_type=r.need_type,
        topic_key=r.topic_key,
        scheduled_for=r.scheduled_for,
        status=r.status,
        interrupt=r.interrupt,
        cancel_reason=r.cancel_reason,
        failed_gate=r.failed_gate,
        created_at=r.created_at,
        sent_at=r.sent_at,
        cancelled_at=r.cancelled_at,
    )


def _snooze_out(s: Snooze) -> SnoozeOut:
    return SnoozeOut(
        id=s.id,
        scope=s.scope,
        target=s.target,
        until=s.until,
        created_at=s.created_at,
    )


@router.get("/notifications", response_model=FeedOut)
def list_notifications(ctx: ConsentedDep, engine: EngineDep, clock: ClockDep) -> FeedOut:
    """The insight feed, newest first (at most 50), and the unread count. Listing an item
    is its delivery to this client (its ``delivered`` receipt, once)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        rows = feed(session)
        mark_delivered(session, rows, clock.now())
        cited = cited_items(session, rows)
        return FeedOut(items=[_out(n, cited[n.id]) for n in rows], unread=unread(session))


@router.get("/notifications/scheduled", response_model=list[ScheduledOut])
def list_scheduled(ctx: ConsentedDep, engine: EngineDep) -> list[ScheduledOut]:
    """The durable schedule: pending items soonest first, then the latest others (at most 50)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        return [_scheduled_out(r) for r in notification_schedule.listing(session)]


@router.post(
    "/notifications/{notification_id}/read",
    response_model=NotificationOut,
    dependencies=[IdempotentDep],
)
def read_notification(
    notification_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> NotificationOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        n = session.get(Notification, notification_id)  # RLS: another user's is not found
        if n is None:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This notification doesn't exist or was deleted. Reload the page.",
            )
        mark_read(session, n, clock.now())
        return _out(n, cited_items(session, [n])[n.id])


@router.post("/notifications/read-all", response_model=UnreadOut, dependencies=[IdempotentDep])
def read_all_notifications(ctx: ConsentedDep, engine: EngineDep, clock: ClockDep) -> UnreadOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        read_all(session, clock.now())
        return UnreadOut(unread=unread(session))


@router.get("/notifications/stream")
def badge_stream(
    ctx: ConsentedDep, engine: EngineDep, settings: SettingsDep, clock: ClockDep
) -> StreamingResponse:
    """``notifications.badge`` events with the unread count and ``notification.created`` for
    each new feed item (REQ-4.16-01)."""
    user_id = ctx.user_id
    opened = clock.now()

    def poll(after: datetime, seen: set[UUID]) -> tuple[int, list[Notification]]:
        with tenant_transaction(engine, user_id) as session:
            fresh = [n for n in since(session, after) if n.id not in seen]
            mark_delivered(session, fresh, clock.now())  # it reached this client
            return unread(session), fresh

    def stream() -> Iterator[str]:
        seen: set[UUID] = set()
        after = opened
        with tenant_transaction(engine, user_id) as session:
            last = unread(session)
        yield _badge(last)
        deadline = time.monotonic() + settings.notification_stream_s
        while time.monotonic() < deadline:
            time.sleep(settings.notification_poll_s)
            now, fresh = poll(after, seen)
            for n in fresh:
                seen.add(n.id)
                after = max(after, n.created_at)
                yield _created(n)
            if now != last:
                last = now
                yield _badge(now)
            elif not fresh:
                yield ": keep-alive\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
    )


def _badge(unread_count: int) -> str:
    event = NotificationsBadge(unread=unread_count)
    return f"event: {event.event}\ndata: {event.model_dump_json()}\n\n"


def _created(n: Notification) -> str:
    event = NotificationCreated(
        notification_id=n.id, kind=n.kind, need_type=n.need_type, interrupt=n.interrupt
    )
    return f"event: {event.event}\ndata: {event.model_dump_json()}\n\n"


@router.get("/snoozes", response_model=list[SnoozeOut])
def list_snoozes(ctx: ConsentedDep, engine: EngineDep, clock: ClockDep) -> list[SnoozeOut]:
    """Snoozes still in effect, ending soonest first."""
    with tenant_transaction(engine, ctx.user_id) as session:
        return [_snooze_out(s) for s in active_snoozes(session, clock.now())]


@router.post("/snoozes", status_code=201, response_model=SnoozeOut, dependencies=[IdempotentDep])
def create_snooze(
    body: SnoozeIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> SnoozeOut:
    """Hold back an item, a topic or a need type (REQ-4.16-05). At the end, what was held
    back is gated again before anything is shown."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        if body.scope == "item":
            try:
                item = session.get(SourceItem, UUID(body.target))
            except ValueError:
                item = None
            if item is None:  # RLS: another user's item is not found either
                raise ProblemError(
                    404,
                    ErrorCode.NOT_FOUND,
                    "This item doesn't exist or was deleted. Reload the page.",
                )
        if body.scope == "need_type" and body.target not in SNOOZABLE_TYPES:
            raise ProblemError(
                422, ErrorCode.VALIDATION_FAILED, "That kind of item can't be snoozed."
            )
        row = snooze(
            session,
            user_id=ctx.user_id,
            scope=body.scope,
            target=body.target,
            until=now + timedelta(hours=body.hours),
            now=now,
        )
        if settings.timing_engine == "v1":  # back to the timing stage at its end
            reentry.schedule(
                session, scheduling_config(), user_id=ctx.user_id, at=row.until, now=now
            )
        return _snooze_out(row)


@router.delete("/snoozes/{snooze_id}", status_code=204, dependencies=[IdempotentDep])
def cancel_snooze(
    snooze_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> Response:
    """End a snooze now; what it held back is gated again at the next pass."""
    with tenant_transaction(engine, ctx.user_id) as session:
        row = session.get(Snooze, snooze_id)
        if row is None:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This snooze doesn't exist or was deleted. Reload the page.",
            )
        if row.cancelled_at is None:
            row.cancelled_at = clock.now()
    return Response(status_code=204)
