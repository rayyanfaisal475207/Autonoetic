"""The durable notification schedule (REQ-4.16-04, -06, -07, -08; OTH-08; MVP3 M3-13).

A ``schedule_at`` timing decision (M3-12) becomes one pending ``scheduled_notifications`` row
(the ``NotificationSchedule`` contract). PostgreSQL is its only home: Redis carries at most the
copy of the delivery job's request, so a lost queue, worker or Redis loses nothing and never
delivers twice.

* **Scheduling** (:func:`schedule`, from ``suggestions.service._sync_schedule`` after every
  pass that records v1 timing decisions): a topic's ``schedule_at`` makes or keeps its pending
  row; a later decision at another time reschedules it (the old row ``cancelled`` with
  ``RESCHEDULED``, the new one keeps the suggestion ID); a decision that stops it (a failed
  gate, expiry, a weak need) cancels it with that reason. A ``LOWER_RANK`` decision or the
  session budget (one card per session) leaves it pending; in the background pass the budget is
  the day's insight cap, and the item is cancelled.
* **Claiming** through M3-01's scheduler: each user has a ``notification_delivery`` job; every
  new row pulls its next run forward to the row's time (:func:`pull_forward`), and the scheduler
  claims due jobs every 60 seconds. The job runs the delivery pass
  (``suggestions.service.deliver``), which locks the due rows (``FOR UPDATE SKIP LOCKED``),
  runs every gate again with ``REVALIDATE_AT_DELIVERY``, and writes each one that passes to the
  feed under its derived ID. A row is ``sent`` in the same transaction as its feed item.
* **IDs**: ``notification_id_for(suggestion, channel, scheduled_for)`` (REQ-4.16-08). The
  suggestion ID is chosen when the topic is first scheduled, so every retry names the same
  suggestion and the same feed item.
* **STATE_CHANGED** (REQ-4.16-06): ``subject_ids`` list what the item rests on (goals and their
  milestones, tasks, calendar events, facts, source items and their sources); triggers
  (migration 0050) cancel the pending rows whose subjects change, in the changing transaction.
* **Receipts** and the hourly reconciliation (REQ-4.16-07): :func:`reconcile`.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import (
    EventEnvelope,
    EventType,
    NotificationCancelledPayload,
    NotificationScheduledPayload,
)
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.notifications import (
    DeliveryGate,
    NotificationChannel,
    NotificationSchedule,
    ScheduleStatus,
    notification_id_for,
)
from autonoetic_contracts.proactive import TimingKind
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    DeliveryReceipt,
    Notification,
    ScheduledJob,
    ScheduledNotification,
    User,
)
from autonoetic.db.outbox import add_event
from autonoetic.notifications.config import NotificationConfig
from autonoetic.notifications.config import default_config as notification_config
from autonoetic.notifications.service import receipt
from autonoetic.scheduling.config import SchedulingConfig
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.scheduling.jobs import ensure_job

KIND = "notification_delivery"
RECONCILE = "notification_reconcile"
IN_APP = NotificationChannel.IN_APP

# Cancellation reasons (ReasonCode). STATE_CHANGED is the contract's (REQ-4.16-06).
STATE_CHANGED = "STATE_CHANGED"
RESCHEDULED = "RESCHEDULED"
EXPIRED = "EXPIRED"
NEED_GONE = "NEED_GONE"
EVIDENCE_DELETED = "EVIDENCE_DELETED"
DELIVERED_IN_APP = "DELIVERED_IN_APP"
# Timing reasons that keep a pending item pending: the card lost only to another this session.
KEEPS_PENDING = frozenset({"LOWER_RANK"})


@dataclass(frozen=True)
class Planned:
    """A ``schedule_at`` decision as the schedule stores it."""

    decision_id: UUID
    need_id: UUID
    topic_key: str
    need_type: str
    state_hash: str
    scheduled_for: datetime
    latest_useful_at: datetime | None
    interrupt: bool
    critical: bool


# --- reads ----------------------------------------------------------------------------------


def pending_for(
    session: Session, topic_key: str, channel: NotificationChannel = IN_APP, *, lock: bool = True
) -> ScheduledNotification | None:
    query = select(ScheduledNotification).where(
        ScheduledNotification.topic_key == topic_key,
        ScheduledNotification.channel == channel.value,
        ScheduledNotification.status == ScheduleStatus.PENDING.value,
    )
    if lock:
        query = query.with_for_update()
    return session.scalar(query)


def due(session: Session, now: datetime, *, limit: int = 100) -> list[ScheduledNotification]:
    """The user's pending items whose time has come, locked for this transaction; another
    delivery pass running at the same moment skips them (``SKIP LOCKED``)."""
    return list(
        session.scalars(
            select(ScheduledNotification)
            .where(
                ScheduledNotification.status == ScheduleStatus.PENDING.value,
                ScheduledNotification.scheduled_for <= now,
            )
            .order_by(ScheduledNotification.scheduled_for, ScheduledNotification.notification_id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )


def next_due(session: Session) -> datetime | None:
    """The earliest pending item's time."""
    return session.scalar(
        select(func.min(ScheduledNotification.scheduled_for)).where(
            ScheduledNotification.status == ScheduleStatus.PENDING.value
        )
    )


def listing(session: Session, *, limit: int = 50) -> list[ScheduledNotification]:
    """Pending items first (soonest first), then the latest others."""
    rows = list(
        session.scalars(
            select(ScheduledNotification)
            .order_by(
                (ScheduledNotification.status != ScheduleStatus.PENDING.value),
                ScheduledNotification.scheduled_for.desc(),
            )
            .limit(limit)
        )
    )
    pending = sorted(
        (r for r in rows if r.status == ScheduleStatus.PENDING.value),
        key=lambda r: (r.scheduled_for, str(r.notification_id)),
    )
    return pending + [r for r in rows if r.status != ScheduleStatus.PENDING.value]


def contract(row: ScheduledNotification) -> NotificationSchedule:
    """The row as its M3-00 contract (validates the ID derivation and the status rules)."""
    return NotificationSchedule(
        notification_id=row.notification_id,
        suggestion_id=row.suggestion_id,
        timing_decision_id=row.timing_decision_id,
        channel=NotificationChannel(row.channel),
        scheduled_for=row.scheduled_for,
        status=ScheduleStatus(row.status),
        cancel_reason=row.cancel_reason,
        failed_gate=DeliveryGate(row.failed_gate) if row.failed_gate else None,
        created_at=row.created_at,
        sent_at=row.sent_at,
    )


# --- subjects -------------------------------------------------------------------------------


def subjects_of(session: Session, need_id: UUID) -> list[UUID]:
    """What a need rests on, as the IDs a state change names: its subjects (a milestone's goal
    too), cited items (a fact version's fact, a calendar event), their source items and those
    items' sources."""
    row = session.execute(
        text("SELECT subject_refs, evidence FROM need_predictions WHERE id = :n"), {"n": need_id}
    ).first()
    if row is None:
        return []
    refs, evidence = row[0] or [], row[1] or []
    ids: set[UUID] = set()
    by_kind: dict[str, list[UUID]] = {"milestone": [], "task": [], "calendar_event": []}
    facts: list[UUID] = []
    items: set[UUID] = set()
    for ref in refs:
        if not ref.get("id"):
            continue
        uid = UUID(str(ref["id"]))
        ids.add(uid)
        by_kind.setdefault(str(ref.get("kind")), []).append(uid)
    for e in evidence:
        if e.get("ref"):
            uid = UUID(str(e["ref"]))
            ids.add(uid)
            if e.get("kind") == "fact_version":
                facts.append(uid)
            elif e.get("kind") == "calendar_event":
                by_kind["calendar_event"].append(uid)
        if e.get("source_item_id"):
            items.add(UUID(str(e["source_item_id"])))
    ids |= items
    found = session.execute(
        text(
            "SELECT goal_id FROM milestones WHERE id = ANY(:m)"
            " UNION SELECT fact_id FROM fact_versions WHERE id = ANY(:f)"
            " UNION SELECT source_id FROM source_items WHERE id = ANY(:i)"
            " UNION SELECT source_id FROM calendar_events WHERE id = ANY(:e)"
            " UNION SELECT source_id FROM tasks WHERE id = ANY(:t)"
        ),
        {
            "m": by_kind["milestone"],
            "f": facts,
            "i": sorted(items, key=str),
            "e": by_kind["calendar_event"],
            "t": by_kind["task"],
        },
    ).scalars()
    ids |= {UUID(str(i)) for i in found if i is not None}
    return sorted((i for i in ids if i is not None), key=str)


# --- writes ---------------------------------------------------------------------------------


def _event(
    session: Session,
    event_type: EventType,
    row: ScheduledNotification,
    payload: NotificationScheduledPayload | NotificationCancelledPayload,
    now: datetime,
) -> None:
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=event_type,
            user_id=row.user_id,
            aggregate_type="scheduled_notification",
            aggregate_id=row.notification_id,
            aggregate_version=row.row_version,
            occurred_at=now,
            payload=payload.to_payload(),
        ),
        created_at=now,
    )


def pull_forward(
    session: Session,
    *,
    user_id: UUID,
    at: datetime,
    now: datetime,
    config: SchedulingConfig | None = None,
) -> None:
    """Run the user's delivery job at ``at`` unless it runs sooner (M3-01 claims it within
    one claim interval of that time)."""
    user = session.get(User, user_id)
    job = ensure_job(
        session,
        config or scheduling_config(),
        user_id=user_id,
        kind=KIND,
        time_zone=user.timezone if user else "UTC",
        now=now,
    )
    if job.enabled and (job.next_run_at is None or at < job.next_run_at):
        job.next_run_at = at
        job.updated_at = now


def follow_up(session: Session, *, user_id: UUID, now: datetime) -> datetime | None:
    """After a delivery run (which moved the job to its next sweep): the next run is the next
    pending item's time when that comes first."""
    nxt = next_due(session)
    if nxt is None:
        return None
    job = session.scalar(
        select(ScheduledJob).where(
            ScheduledJob.user_id == user_id,
            ScheduledJob.job_kind == KIND,
            ScheduledJob.job_key == "",
        )
    )
    if job is not None and job.enabled and (job.next_run_at is None or nxt < job.next_run_at):
        job.next_run_at = max(nxt, now)
        job.updated_at = now
    return nxt


def cancel(
    session: Session,
    row: ScheduledNotification,
    reason: str,
    now: datetime,
    *,
    gate: DeliveryGate | None = None,
    subject_ids: Sequence[UUID] = (),
) -> None:
    if row.status != ScheduleStatus.PENDING.value:
        return
    row.status = ScheduleStatus.CANCELLED.value
    row.cancel_reason = reason[:64]
    row.failed_gate = gate.value if gate is not None else None
    row.cancelled_at = now
    row.updated_at = now
    row.row_version += 1
    receipt(session, row.user_id, row.notification_id, "cancelled", now)
    _event(
        session,
        EventType.NOTIFICATION_CANCELLED,
        row,
        NotificationCancelledPayload(
            notification_id=row.notification_id,
            suggestion_id=row.suggestion_id,
            channel=NotificationChannel(row.channel),
            reason_code=row.cancel_reason,
            failed_gate=gate,
            subject_ids=list(subject_ids)[:50],
        ),
        now,
    )


def schedule(
    session: Session,
    planned: Planned,
    *,
    user_id: UUID,
    now: datetime,
    config: NotificationConfig | None = None,
) -> ScheduledNotification:
    """Make, keep or move the topic's pending item for a ``schedule_at`` decision."""
    old = pending_for(session, planned.topic_key)
    if (
        old is not None
        and old.scheduled_for == planned.scheduled_for
        and old.state_hash == planned.state_hash
    ):
        return old  # the same decision again (each pass decides again)
    suggestion_id = old.suggestion_id if old is not None else uuid7(now)
    if old is not None:
        cancel(session, old, RESCHEDULED, now)
        session.flush()  # the one-pending-per-topic index sees the old row cancelled
    nid = notification_id_for(suggestion_id, IN_APP, planned.scheduled_for)
    existing = session.get(ScheduledNotification, nid)
    if existing is not None:
        # The same suggestion, channel and time again (a reschedule moved back): reopen it.
        existing.status = ScheduleStatus.PENDING.value
        existing.cancel_reason = existing.failed_gate = None
        existing.cancelled_at = None
        existing.timing_decision_id = planned.decision_id
        existing.state_hash = planned.state_hash
        existing.updated_at = now
        existing.row_version += 1
        row = existing
    else:
        row = ScheduledNotification(
            notification_id=nid,
            user_id=user_id,
            suggestion_id=suggestion_id,
            timing_decision_id=planned.decision_id,
            channel=IN_APP.value,
            scheduled_for=planned.scheduled_for,
            status=ScheduleStatus.PENDING.value,
            topic_key=planned.topic_key,
            need_type=planned.need_type,
            state_hash=planned.state_hash,
            interrupt=planned.interrupt,
            critical=planned.critical,
            latest_useful_at=planned.latest_useful_at,
            subject_ids=subjects_of(session, planned.need_id),
            attempts=0,
            row_version=1,
            config_version=(config or notification_config()).version,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    session.flush()
    contract(row)  # the M3-00 rules hold for every stored row
    receipt(session, user_id, nid, "queued", now)
    _event(
        session,
        EventType.NOTIFICATION_SCHEDULED,
        row,
        NotificationScheduledPayload(
            notification_id=nid,
            suggestion_id=suggestion_id,
            timing_decision_id=planned.decision_id,
            channel=IN_APP,
            timing_kind=TimingKind.SCHEDULE_AT,
        ),
        now,
    )
    pull_forward(session, user_id=user_id, at=planned.scheduled_for, now=now)
    return row


def mark_sent(session: Session, row: ScheduledNotification, now: datetime) -> None:
    """The item reached the feed (in the same transaction as its feed item)."""
    row.status = ScheduleStatus.SENT.value
    row.sent_at = now
    row.updated_at = now
    row.row_version += 1


def cancel_topic(
    session: Session,
    topic_key: str,
    reason: str,
    now: datetime,
    *,
    gate: DeliveryGate | None = None,
) -> bool:
    row = pending_for(session, topic_key)
    if row is None:
        return False
    cancel(session, row, reason, now, gate=gate)
    return True


def cancel_decision(
    session: Session,
    decision_id: UUID,
    reason: str,
    now: datetime,
    *,
    gate: DeliveryGate | None = None,
) -> bool:
    """Cancel the pending item one timing decision scheduled (a later decision's item, after a
    reschedule, is left alone)."""
    row = session.scalar(
        select(ScheduledNotification)
        .where(
            ScheduledNotification.timing_decision_id == decision_id,
            ScheduledNotification.status == ScheduleStatus.PENDING.value,
        )
        .with_for_update()
    )
    if row is None:
        return False
    cancel(session, row, reason, now, gate=gate)
    return True


def cancel_for_subjects(
    session: Session, user_id: UUID, subjects: Iterable[UUID], now: datetime, reason: str
) -> int:
    """Cancel the pending items resting on any of ``subjects`` (the triggers do this in SQL).
    Each gets its ``cancelled`` receipt and its ``notification.cancelled`` event (0056)."""
    ids = sorted(set(subjects), key=str)
    if not ids:
        return 0
    return int(
        session.execute(
            text("SELECT cancel_scheduled_notifications(:u, CAST(:s AS uuid[]), :t, :r)"),
            {"u": user_id, "s": ids, "t": now, "r": reason},
        ).scalar_one()
    )


def forget_item(session: Session, item_id: UUID, now: datetime) -> int:
    """Deletion: pending items citing the item are cancelled, and no row keeps its ID."""
    user_ids = set(
        session.scalars(
            select(ScheduledNotification.user_id).where(
                ScheduledNotification.subject_ids.contains([item_id])
            )
        )
    )
    count = 0
    for user_id in user_ids:
        count += cancel_for_subjects(session, user_id, [item_id], now, EVIDENCE_DELETED)
    session.execute(
        update(ScheduledNotification)
        .where(ScheduledNotification.subject_ids.contains([item_id]))
        .values(subject_ids=func.array_remove(ScheduledNotification.subject_ids, item_id))
    )
    return count


def item_residue(session: Session, item_id: UUID) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(ScheduledNotification)
            .where(ScheduledNotification.subject_ids.contains([item_id]))
        )
        or 0
    )


# --- the hourly reconciliation (REQ-4.16-07) -------------------------------------------------


@dataclass(frozen=True)
class Reconciled:
    unknown: int
    archived: int
    expired: int
    overdue: int

    @property
    def outcome(self) -> str:
        return (
            f"unknown_{self.unknown}.archived_{self.archived}"
            f".expired_{self.expired}.overdue_{self.overdue}"
        )


def reconcile(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    config: NotificationConfig | None = None,
) -> Reconciled:
    """Sent without delivery for 24 h → ``unknown``; feed items older than 14 days archived;
    pending items past their latest useful time cancelled (``EXPIRED``); and, when an item is
    overdue, the delivery job pulled forward to now (a safety net for a lost run)."""
    chosen = config or notification_config()
    delivered = (
        select(DeliveryReceipt.id)
        .where(
            DeliveryReceipt.notification_id == Notification.id,
            DeliveryReceipt.status.in_(("delivered", "unknown")),
        )
        .exists()
    )
    stale = list(
        session.scalars(
            select(Notification).where(
                Notification.kind == "suggestion",
                Notification.delivered_at.is_(None),
                Notification.created_at <= now - chosen.unknown_after,
                ~delivered,
                select(DeliveryReceipt.id)
                .where(
                    DeliveryReceipt.notification_id == Notification.id,
                    DeliveryReceipt.status == "sent",
                )
                .exists(),
            )
        )
    )
    unknown = sum(receipt(session, n.user_id, n.id, "unknown", now) for n in stale)
    archived = session.execute(
        update(Notification)
        .where(
            Notification.archived_at.is_(None),
            Notification.created_at <= now - chosen.archive_after,
        )
        .values(archived_at=now)
    ).rowcount  # type: ignore[attr-defined]
    expired = 0
    for row in session.scalars(
        select(ScheduledNotification).where(
            ScheduledNotification.status == ScheduleStatus.PENDING.value,
            ScheduledNotification.latest_useful_at.is_not(None),
            ScheduledNotification.latest_useful_at <= now,
        )
    ):
        cancel(session, row, EXPIRED, now)
        expired += 1
    overdue = int(
        session.scalar(
            select(func.count())
            .select_from(ScheduledNotification)
            .where(
                ScheduledNotification.status == ScheduleStatus.PENDING.value,
                ScheduledNotification.scheduled_for <= now - chosen.overdue_after,
            )
        )
        or 0
    )
    if overdue:
        pull_forward(session, user_id=user_id, at=now, now=now)
    return Reconciled(unknown, int(archived or 0), expired, overdue)
