"""The daily briefing (REQ-4.19-01; MVP3 M3-18). A demonstration workflow (BR-11).

* **Scheduled.** M3-01's per-user ``daily_briefing`` job runs at the user's configured local time
  (default 08:00). It makes one briefing for that local day (its ID is derived from the user and
  the day, so a repeated run adds nothing) and delivers it through M3-13's feed: one in-app item
  of kind ``daily_briefing``, never interrupting, with its ``sent`` receipt and an ID derived from
  the briefing, the channel and the slot. In mode Off nothing is made or delivered.
* **On demand.** ``POST /api/v1/briefing`` makes a fresh one whatever the mode: the user asked.
  It is shown, not put in the feed.
* **Contents** (``compose``): schedule, at most three priorities, deadlines, commitments,
  conflicts and a focus recommendation, every item cited; without a connected calendar, goals
  only, with a disclosure.
* **Deletion.** A briefing remembers the source items its citations rest on; deleting one of
  them deletes the briefings citing it (E12: no text of the item survives). The feed item holds
  counts only, never source text.

No model is called and nothing is sent to anyone but the user (SAFE-06).
"""

from datetime import datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.notifications import NotificationChannel, notification_id_for
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.briefing.compose import Composed, compose
from autonoetic.briefing.config import BriefingConfig, default_config
from autonoetic.briefing.gather import gather
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import DailyBriefingRow, Notification, User, UserProfile
from autonoetic.notifications.service import receipt
from autonoetic.runs.config import register
from autonoetic.scheduling.registry import JobContext

KIND = "daily_briefing"
NAMESPACE = uuid5(NAMESPACE_URL, "autonoetic:daily-briefing")
TITLE = "Your daily briefing"
IN_APP = NotificationChannel.IN_APP
COUNTED = ("schedule", "priorities", "deadlines", "commitments", "conflicts")
LABELS = {
    "schedule": ("event", "events"),
    "priorities": ("priority", "priorities"),
    "deadlines": ("deadline", "deadlines"),
    "commitments": ("commitment", "commitments"),
    "conflicts": ("conflict", "conflicts"),
}


def scheduled_id(user_id: UUID, local_date: str) -> UUID:
    return uuid5(NAMESPACE, f"{user_id}:{local_date}")


def _time_zone(session: Session, user_id: UUID) -> str:
    user = session.get(User, user_id)
    return user.timezone if user else "UTC"


def mode_off(session: Session, user_id: UUID) -> bool:
    profile = session.get(UserProfile, user_id)
    return profile is not None and profile.notification_mode == "off"


def summary(row: DailyBriefingRow) -> str:
    """The feed item's text: counts only, never a source's words."""
    parts = []
    for name in COUNTED:
        n = len(row.sections.get(name, []))
        if n:
            one, many = LABELS[name]
            parts.append(f"{n} {one if n == 1 else many}")
    if row.scope == "goals_only":
        return (", ".join(parts) or "No active goals") + ". Goals only: no calendar is connected."
    return (", ".join(parts) or "Nothing scheduled or due") + "."


def _store(
    session: Session,
    *,
    user_id: UUID,
    composed: Composed,
    time_zone: str,
    trigger: str,
    now: datetime,
    config: BriefingConfig,
) -> DailyBriefingRow:
    register(session, config.version, config.content, now)
    day = composed.local_date.isoformat()
    briefing_id = scheduled_id(user_id, day) if trigger == "scheduled" else uuid7(now)
    session.execute(
        insert(DailyBriefingRow)
        .values(
            id=briefing_id,
            user_id=user_id,
            local_date=composed.local_date,
            time_zone=time_zone,
            trigger=trigger,
            scope=composed.scope,
            disclosure=composed.disclosure,
            sections=composed.out(),
            source_item_ids=composed.source_item_ids(),
            config_version=config.version,
            generated_at=now,
        )
        .on_conflict_do_nothing()
    )
    row = session.get(DailyBriefingRow, briefing_id)
    if row is None:  # never: written above, or already there
        raise LookupError(str(briefing_id))
    return row


def build(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    trigger: str = "on_demand",
    config: BriefingConfig | None = None,
) -> DailyBriefingRow:
    """Compose and store a briefing for the user's local day at ``now``."""
    config = config or default_config()
    zone = _time_zone(session, user_id)
    composed = compose(gather(session, now=now, time_zone=zone), config)
    return _store(
        session,
        user_id=user_id,
        composed=composed,
        time_zone=zone,
        trigger=trigger,
        now=now,
        config=config,
    )


def deliver(session: Session, row: DailyBriefingRow, slot: datetime, now: datetime) -> UUID:
    """Put the briefing in the feed once (M3-13): an in-app item that never interrupts."""
    nid = notification_id_for(row.id, IN_APP, slot)
    written = session.execute(
        insert(Notification)
        .values(
            id=nid,
            user_id=row.user_id,
            kind=KIND,
            suggestion_id=None,
            need_type=KIND,
            topic_key=f"briefing:{row.local_date.isoformat()}",
            title=TITLE,
            body=summary(row),
            channel=IN_APP.value,
            status="unread",
            created_at=now,
            interrupt=False,
            scheduled_for=slot,
            reason_codes=["SCHEDULED"],
        )
        .on_conflict_do_nothing()
        .returning(Notification.id)
    ).first()
    if written is not None:
        receipt(session, row.user_id, nid, "sent", now)
    row.notification_id = nid
    return nid


def daily_briefing(ctx: JobContext) -> str:
    """The ``daily_briefing`` job: at the user's configured time, once a local day."""
    now = ctx.clock.now()
    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        if mode_off(session, ctx.user_id):
            return "skipped:mode_off"
        row = build(session, user_id=ctx.user_id, now=now, trigger="scheduled")
        if row.notification_id is not None:
            return "duplicate"
        deliver(session, row, ctx.scheduled_for, now)
        return f"briefed:{row.scope}"


def latest(session: Session) -> DailyBriefingRow | None:
    return session.scalar(
        select(DailyBriefingRow)
        .order_by(DailyBriefingRow.generated_at.desc(), DailyBriefingRow.id.desc())
        .limit(1)
    )


def forget_item(session: Session, item_id: UUID) -> int:
    """Deletion: briefings citing the item are deleted (their feed item holds counts only)."""
    result = session.execute(
        delete(DailyBriefingRow).where(DailyBriefingRow.source_item_ids.contains([item_id]))
    )
    return int(getattr(result, "rowcount", 0) or 0)


def briefing_residue(session: Session, item_id: UUID) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(DailyBriefingRow)
            .where(DailyBriefingRow.source_item_ids.contains([item_id]))
        )
        or 0
    )
