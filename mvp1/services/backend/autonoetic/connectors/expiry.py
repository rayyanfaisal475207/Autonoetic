"""The Testing-mode expiry warning (REQ-4.2-16, TC-4.2-06).

A Google account connected while the OAuth app is in Testing mode keeps its refresh token for
7 days (``connected_accounts.reauth_by``). From 24 hours before that time the hourly
``connection_expiry`` job puts one warning in the feed, so the user reconnects before syncing
stops. The connection card shows the same time ("Reconnect by …", ``reauth_warn_from``).

* One warning per account and expiry: its ID comes from the account and ``reauth_by``, so
  later runs, retries and a second worker write nothing more.
* Reconnecting moves ``reauth_by`` on: the old warning is withdrawn, and the next one comes 24
  hours before the new time.
* A disconnected account, or one that already needs reauthorization, is not warned about (the
  card says so already); its unread warning is withdrawn.

The warning is a quiet in-app item that never interrupts. Its text names the provider and the
time only.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from autonoetic_contracts.notifications import NotificationChannel, notification_id_for
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ConnectedAccount, Notification
from autonoetic.notifications.service import receipt
from autonoetic.scheduling.registry import JobContext

JOB_KIND = "connection_expiry"
KIND = "connection_expiry"
WARN_BEFORE = timedelta(hours=24)
PROVIDER_NAMES = {"google": "Google", "github": "GitHub"}
IN_APP = NotificationChannel.IN_APP


def topic_key(account: ConnectedAccount) -> str:
    return f"connection:{account.id}"


def _local(at: datetime, time_zone: str) -> str:
    try:
        zone = ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    local = at.astimezone(zone)
    return f"{local:%a %d %b at %H:%M} ({time_zone})"


def _withdraw(
    session: Session, account: ConnectedAccount, keep: datetime | None, now: datetime
) -> int:
    """Withdraw the account's warnings other than the one for ``keep`` (its current expiry)."""
    query = update(Notification).where(
        Notification.kind == KIND,
        Notification.topic_key == topic_key(account),
        Notification.withdrawn_at.is_(None),
    )
    if keep is not None:
        query = query.where(Notification.scheduled_for != keep)
    result = session.execute(query.values(status="withdrawn", withdrawn_at=now))
    return int(getattr(result, "rowcount", 0) or 0)


def warn(session: Session, *, now: datetime, time_zone: str) -> list[str]:
    """Write the warnings due now; withdraw the stale ones. Returns what was done, per account."""
    done: list[str] = []
    for account in session.scalars(
        select(ConnectedAccount).where(ConnectedAccount.reauth_by.is_not(None))
    ):
        expiry = account.reauth_by
        if expiry is None:  # the query excludes it; narrows the type
            continue
        if account.status != "connected" or expiry <= now:
            if _withdraw(session, account, None, now):
                done.append(f"withdrawn:{account.id}")
            continue
        _withdraw(session, account, expiry, now)  # an earlier expiry, before a reconnect
        if now < expiry - WARN_BEFORE:
            continue
        nid = notification_id_for(account.id, IN_APP, expiry)
        provider = PROVIDER_NAMES.get(account.provider, account.provider)
        written = session.execute(
            insert(Notification)
            .values(
                id=nid,
                user_id=account.user_id,
                kind=KIND,
                suggestion_id=None,
                need_type=KIND,
                topic_key=topic_key(account),
                title=f"Reconnect {provider} to keep syncing",
                body=(
                    f"{provider} ends this connection on {_local(expiry, time_zone)}, while the "
                    "app is in Testing mode. Reconnect before then and syncing carries on."
                ),
                channel=IN_APP.value,
                status="unread",
                created_at=now,
                interrupt=False,
                scheduled_for=expiry,
                reason_codes=["REAUTH_DUE"],
            )
            .on_conflict_do_nothing()
            .returning(Notification.id)
        ).first()
        if written is not None:
            receipt(session, account.user_id, nid, "sent", now)
            done.append(f"warned:{account.id}")
    return done


def run(ctx: JobContext) -> str:
    """The hourly ``connection_expiry`` job."""
    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        done = warn(session, now=ctx.clock.now(), time_zone=ctx.time_zone)
    return ",".join(done) or "none_due"
