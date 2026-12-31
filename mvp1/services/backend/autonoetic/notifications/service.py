"""The insight feed, delivery receipts and scoped snoozes (REQ-4.16-01, -05, -07, -08, -11).

* A delivered suggestion becomes one in-app notification. Its ID is derived from the
  suggestion, the channel and the scheduled time (REQ-4.16-08; ``notification_id_for``), so a
  retried delivery never adds a second item. A suggestion pulled into an open session uses its
  delivery time; a scheduled one keeps the time it was scheduled for (``notifications.schedule``).
* Receipts (REQ-4.16-07): ``queued`` when an item is scheduled, ``sent`` when it is written to
  the feed, ``delivered`` when its client first receives it (an open session's card, the feed
  listing or the SSE stream), ``opened`` when it is read, ``acted`` when the user acts on its
  suggestion, ``cancelled`` and ``failed`` for scheduled items that never reached the feed, and
  ``unknown`` for one sent but not delivered within 24 hours (the hourly reconciliation). At
  most one receipt per notification, channel and status.
* Withdrawing the suggestion (its evidence was deleted or no longer holds) redacts the
  notification: no text from a source that can't be used survives in the feed.
* Feed items older than 14 days are archived: no longer listed or counted (``schedule.reconcile``).
* A snooze holds back one source item, a topic or a need type until a time. Snoozed needs
  fail the duplicate gate; when the snooze ends they are gated again like any other need.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.notifications import NotificationChannel, notification_id_for
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    DeliveryReceipt,
    Notification,
    Snooze,
    SourceItem,
    Suggestion,
    SuggestionEvidence,
)

FEED_LIMIT = 50
WITHDRAWN_TITLE = "Withdrawn insight"
SCOPES = ("item", "topic", "need_type")
IN_APP = NotificationChannel.IN_APP


def notification_id(suggestion_id: UUID, at: datetime) -> UUID:
    """Deterministic: the same suggestion, channel and time always name the same item."""
    return notification_id_for(suggestion_id, IN_APP, at)


def notify(
    session: Session,
    s: Suggestion,
    now: datetime,
    *,
    scheduled_for: datetime | None = None,
    interrupt: bool = False,
    shown: bool = True,
    reasons: Sequence[str] = (),
) -> UUID:
    """Put a delivered suggestion in the feed (once) and record ``sent``; with ``shown`` (an
    open session shows it now) also ``delivered``. ``scheduled_for``: the time the item was
    scheduled for (its ID's time); default the suggestion's delivery time."""
    at = scheduled_for or s.delivered_at
    nid = notification_id(s.id, at)
    inserted = session.execute(
        insert(Notification)
        .values(
            id=nid,
            user_id=s.user_id,
            kind="suggestion",
            suggestion_id=s.id,
            need_type=s.rule,
            topic_key=s.topic_key,
            title=s.title,
            body=s.body,
            channel=IN_APP.value,
            status="unread",
            created_at=now,
            interrupt=interrupt,
            scheduled_for=at,
            delivered_at=now if shown else None,
            reason_codes=list(reasons)[:20],
        )
        .on_conflict_do_nothing()
        .returning(Notification.id)
    ).first()
    if inserted is not None:
        receipt(session, s.user_id, nid, "sent", now)
        if shown:
            receipt(session, s.user_id, nid, "delivered", now)
    return nid


def receipt(
    session: Session,
    user_id: UUID,
    nid: UUID,
    status: str,
    now: datetime,
    channel: NotificationChannel = IN_APP,
) -> bool:
    """Record a receipt once (REQ-4.16-07); False if this status was already recorded."""
    done = session.execute(
        insert(DeliveryReceipt)
        .values(
            id=uuid7(now),
            user_id=user_id,
            notification_id=nid,
            channel=channel.value,
            status=status,
            at=now,
        )
        .on_conflict_do_nothing(index_elements=["notification_id", "channel", "status"])
        .returning(DeliveryReceipt.id)
    ).first()
    return done is not None


def mark_delivered(session: Session, items: Sequence[Notification], now: datetime) -> int:
    """The client received these items (listed or streamed): ``delivered`` once each."""
    count = 0
    for n in items:
        if n.delivered_at is None and n.kind == "suggestion":
            n.delivered_at = now
            count += receipt(session, n.user_id, n.id, "delivered", now)
    return count


def acted(session: Session, suggestion_id: UUID, now: datetime) -> None:
    """The user acted on the suggestion: its feed item's ``acted`` receipt."""
    n = session.scalar(select(Notification).where(Notification.suggestion_id == suggestion_id))
    if n is not None:
        receipt(session, n.user_id, n.id, "acted", now)


def withdraw_for(session: Session, suggestion_id: UUID, body: str, now: datetime) -> None:
    """Redact the feed item of a withdrawn suggestion."""
    n = session.scalar(select(Notification).where(Notification.suggestion_id == suggestion_id))
    if n is None or n.status == "withdrawn":
        return
    n.title = WITHDRAWN_TITLE
    n.body = body
    n.status = "withdrawn"
    n.withdrawn_at = now


def unread(session: Session) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.status == "unread", Notification.archived_at.is_(None))
        )
        or 0
    )


def feed(session: Session) -> list[Notification]:
    return list(
        session.scalars(
            select(Notification)
            .where(Notification.archived_at.is_(None))
            .order_by(Notification.created_at.desc(), Notification.id)
            .limit(FEED_LIMIT)
        )
    )


def since(session: Session, after: datetime) -> list[Notification]:
    """Feed items written at or after ``after``, oldest first (the SSE stream's new items)."""
    return list(
        session.scalars(
            select(Notification)
            .where(Notification.created_at >= after, Notification.archived_at.is_(None))
            .order_by(Notification.created_at, Notification.id)
            .limit(FEED_LIMIT)
        )
    )


def cited_items(session: Session, items: list[Notification]) -> dict[UUID, list[SourceItem]]:
    """The source items each live (not withdrawn) feed item rests on, for the item snooze."""
    live = {n.suggestion_id: n.id for n in items if n.status != "withdrawn" and n.suggestion_id}
    out: dict[UUID, list[SourceItem]] = {n.id: [] for n in items}
    if not live:
        return out
    rows = session.execute(
        select(SuggestionEvidence.suggestion_id, SourceItem)
        .join(SourceItem, SourceItem.id == SuggestionEvidence.source_item_id)
        .where(SuggestionEvidence.suggestion_id.in_(live), SourceItem.status == "active")
        .order_by(SuggestionEvidence.suggestion_id, SuggestionEvidence.ordinal)
    ).all()
    for suggestion_id, item in rows:
        cited = out[live[suggestion_id]]
        if all(c.id != item.id for c in cited):
            cited.append(item)
    return out


def mark_read(session: Session, n: Notification, now: datetime) -> None:
    if n.status != "unread":
        return  # read stays read; a withdrawn item stays withdrawn
    n.status = "read"
    n.read_at = now
    if n.delivered_at is None:  # read before any listing saw it: it reached the client
        mark_delivered(session, [n], now)
    receipt(session, n.user_id, n.id, "opened", now)


def read_all(session: Session, now: datetime) -> int:
    items = list(
        session.scalars(
            select(Notification).where(
                Notification.status == "unread", Notification.archived_at.is_(None)
            )
        )
    )
    for n in items:
        mark_read(session, n, now)
    return len(items)


def active_snoozes(session: Session, now: datetime) -> list[Snooze]:
    return list(
        session.scalars(
            select(Snooze)
            .where(Snooze.cancelled_at.is_(None), Snooze.until > now)
            .order_by(Snooze.until, Snooze.id)
        )
    )


def snoozed(
    session: Session, *, topic_key: str, need_type: str, item_ids: list[str], now: datetime
) -> bool:
    """Is this need held back by an active snooze of its topic, its type or an item it cites?"""
    matches = [
        (Snooze.scope == "topic") & (Snooze.target == topic_key),
        (Snooze.scope == "need_type") & (Snooze.target == need_type),
    ]
    if item_ids:
        matches.append((Snooze.scope == "item") & Snooze.target.in_(item_ids))
    found = session.scalar(
        select(func.count())
        .select_from(Snooze)
        .where(Snooze.cancelled_at.is_(None), Snooze.until > now, or_(*matches))
    )
    return bool(found)


def snooze(
    session: Session, *, user_id: UUID, scope: str, target: str, until: datetime, now: datetime
) -> Snooze:
    row = Snooze(
        id=uuid7(now),
        user_id=user_id,
        scope=scope,
        target=target,
        until=until,
        created_at=now,
    )
    session.add(row)
    session.flush()
    return row


def forget_item(session: Session, item_id: UUID) -> int:
    """Deletion: a snooze of a deleted item has nothing left to hold back."""
    rows = list(
        session.scalars(select(Snooze).where(Snooze.scope == "item", Snooze.target == str(item_id)))
    )
    for row in rows:
        session.delete(row)
    return len(rows)
