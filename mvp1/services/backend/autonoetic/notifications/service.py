"""The insight feed and scoped snoozes (REQ-4.16-01, REQ-4.16-05, REQ-4.16-11; MC5).

* A delivered suggestion becomes one in-app notification. Its ID is derived from the
  suggestion's, so a retried delivery never adds a second item, and a receipt records the
  delivery. Reading it records a second receipt.
* Withdrawing the suggestion (its evidence was deleted or no longer holds) redacts the
  notification: no text from a source that can't be used survives in the feed.
* A snooze holds back one source item, a topic or a need type until a time. Snoozed needs
  fail the duplicate gate; when the snooze ends they are gated again like any other need.
"""

from datetime import datetime
from uuid import UUID, uuid5

from autonoetic_contracts.ids import uuid7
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

NAMESPACE = UUID("6f2d1c1e-5b0a-4d3e-9a51-2c8e0f4b7a90")
FEED_LIMIT = 50
WITHDRAWN_TITLE = "Withdrawn insight"
SCOPES = ("item", "topic", "need_type")


def notification_id(suggestion_id: UUID) -> UUID:
    """Deterministic: the same suggestion always has the same notification."""
    return uuid5(NAMESPACE, f"suggestion:{suggestion_id}")


def notify(session: Session, s: Suggestion, now: datetime) -> UUID:
    """Put a delivered suggestion in the feed (once) and record its delivery."""
    nid = notification_id(s.id)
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
            channel="in_app",
            status="unread",
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["id"])
        .returning(Notification.id)
    ).first()
    if inserted is not None:
        _receipt(session, s.user_id, nid, "delivered", now)
    return nid


def _receipt(session: Session, user_id: UUID, nid: UUID, status: str, now: datetime) -> None:
    session.add(
        DeliveryReceipt(
            id=uuid7(now),
            user_id=user_id,
            notification_id=nid,
            channel="in_app",
            status=status,
            at=now,
        )
    )


def withdraw_for(session: Session, suggestion_id: UUID, body: str, now: datetime) -> None:
    """Redact the feed item of a withdrawn suggestion."""
    n = session.get(Notification, notification_id(suggestion_id))
    if n is None or n.status == "withdrawn":
        return
    n.title = WITHDRAWN_TITLE
    n.body = body
    n.status = "withdrawn"
    n.withdrawn_at = now


def unread(session: Session) -> int:
    return int(
        session.scalar(
            select(func.count()).select_from(Notification).where(Notification.status == "unread")
        )
        or 0
    )


def feed(session: Session) -> list[Notification]:
    return list(
        session.scalars(
            select(Notification)
            .order_by(Notification.created_at.desc(), Notification.id)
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
    _receipt(session, n.user_id, n.id, "read", now)


def read_all(session: Session, now: datetime) -> int:
    items = list(session.scalars(select(Notification).where(Notification.status == "unread")))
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
