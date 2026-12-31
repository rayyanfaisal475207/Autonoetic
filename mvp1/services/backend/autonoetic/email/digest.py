"""The optional email digest, to the account holder only (MVP3 M3-14; REQ-4.16-09, SAFE-06).

The in-app feed stays the required channel (SRS 4.16.1). A user may turn on a digest in
Settings; once a day (``email_digest`` in ``config/scheduling/schedules-v1.yaml``, 18:00 in the
user's zone, proposed, not in SRS) the unread feed items written since the switch was turned
on, and not yet emailed, go out as one email through the operator's SMTP relay (SRS 3.3).

Who it goes to (SAFE-06):

* The recipient is the account's own address, ``users.email``, and only once that address is
  verified: a Google identity linked to the account has confirmed it (``email_verified``).
  Nothing else is ever an envelope recipient or a header address: no Cc, Bcc or Reply-To, no
  address from a source, a contact or an item. :func:`check_only_to_holder` re-checks the
  built message before it leaves.
* The sender is the operator's ``AUTONOETIC_SMTP_FROM``, never the user: nothing is sent on the
  user's behalf.
* This module is the only one that imports ``smtplib`` (a unit test keeps it so).

What it holds (REQ-4.16-09; REQ-4.15-12):

* Suggestion items and goal check-ins only. A suggestion item is left out when any source item
  it rests on is no longer active or its source is no longer eligible for ``proactive`` use;
  withdrawn, archived and read items are left out too.
* Titles only, never bodies or quoted source text (proposed, not in SRS; M3-16 §26).
* Related items are bundled: items about the same subject (the part of ``topic_key`` after the
  need type) form one group, and items about a goal or one of its milestones are grouped under
  the goal's title.

Sending: the day (the user's local date) is claimed first, so a retried job sends that day's
digest at most once. A refused or failed send records ``failed`` with the error's class name and
raises, so the scheduler retries it; a later attempt the same day may claim it again. Each item
sent gets an ``email`` ``sent`` receipt (REQ-4.16-07) and is never sent again. A crash after the
relay accepted the mail but before the receipts were written leaves the day ``sending``: no
second mail that day; the items go in the next day's digest.
"""

import re
import smtplib
import ssl
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, make_msgid, parseaddr
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.enums import SourcePurpose
from autonoetic_contracts.notifications import NotificationChannel
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.sql.expression import Exists

from autonoetic.clock import Clock
from autonoetic.config.settings import Settings, get_settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    DeliveryReceipt,
    DigestSettings,
    GoalRow,
    GoogleIdentity,
    MilestoneRow,
    Notification,
    SourceItem,
    SuggestionEvidence,
    User,
)
from autonoetic.goals.store import CHECKIN_KIND
from autonoetic.notifications.service import receipt
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.scheduling.registry import JobContext

JOB_KIND = "email_digest"
EMAIL = NotificationChannel.EMAIL
KINDS = ("suggestion", CHECKIN_KIND)
MAX_ITEMS = 20  # per digest (proposed, not in SRS); the rest wait for the next one
MAX_TITLE = 200
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


class DigestSendError(RuntimeError):
    """The relay refused or failed the digest; the job is retried."""


@dataclass(frozen=True)
class DigestGroup:
    heading: str
    titles: tuple[str, ...]


@dataclass(frozen=True)
class Digest:
    recipient: str
    local_date: date
    notification_ids: tuple[UUID, ...]
    groups: tuple[DigestGroup, ...]


Sender = Callable[[Settings, EmailMessage, str], None]


# --- who and what -------------------------------------------------------------------------


def verified_address(session: Session, user: User) -> str | None:
    """The account's own address, if a Google identity on the account has verified it."""
    verified = session.scalar(
        select(
            exists().where(
                GoogleIdentity.user_id == user.id,
                GoogleIdentity.email == user.email,
                GoogleIdentity.email_verified.is_(True),
            )
        )
    )
    return user.email if verified else None


def _ineligible_evidence() -> Exists:
    """A suggestion item rests on a source item that is gone, inactive or not eligible."""
    return exists().where(
        SuggestionEvidence.suggestion_id == Notification.suggestion_id,
        SuggestionEvidence.source_item_id.is_not(None),
        ~exists().where(
            SourceItem.id == SuggestionEvidence.source_item_id,
            SourceItem.status == "active",
            func.source_eligible(SourceItem.source_id, SourcePurpose.PROACTIVE.value),
        ),
    )


def eligible_items(
    session: Session, *, since: datetime, limit: int = MAX_ITEMS
) -> list[Notification]:
    """The user's unread feed items written since ``since`` that may be emailed, newest first.
    Under the user's tenant."""
    emailed = exists().where(
        DeliveryReceipt.notification_id == Notification.id,
        DeliveryReceipt.channel == EMAIL.value,
        DeliveryReceipt.status == "sent",
    )
    return list(
        session.scalars(
            select(Notification)
            .where(
                Notification.kind.in_(KINDS),
                Notification.status == "unread",
                Notification.withdrawn_at.is_(None),
                Notification.archived_at.is_(None),
                Notification.created_at >= since,
                ~emailed,
                or_(
                    Notification.kind != "suggestion",
                    and_(Notification.suggestion_id.is_not(None), ~_ineligible_evidence()),
                ),
            )
            .order_by(Notification.created_at.desc(), Notification.id)
            .limit(limit)
        )
    )


def _subject(topic_key: str) -> str:
    return topic_key.split(":", 1)[1] if ":" in topic_key else topic_key


def _uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except ValueError:
        return None


def clean(text: str) -> str:
    """One line, no control characters, at most ``MAX_TITLE`` characters."""
    line = " ".join(_CONTROL.sub(" ", text).split())
    return line if len(line) <= MAX_TITLE else line[: MAX_TITLE - 1].rstrip() + "…"


def bundle(session: Session, items: Sequence[Notification]) -> tuple[DigestGroup, ...]:
    """Related items in one group: the same subject, or the same goal (directly or through one
    of its milestones). Groups in the order of their newest item."""
    ids = {u for n in items if (u := _uuid(_subject(n.topic_key))) is not None}
    goals: dict[UUID, tuple[UUID, str]] = {}
    if ids:
        for gid, title in session.execute(
            select(GoalRow.id, GoalRow.title).where(GoalRow.id.in_(ids))
        ):
            goals[gid] = (gid, title)
        for mid, gid, title in session.execute(
            select(MilestoneRow.id, GoalRow.id, GoalRow.title)
            .join(GoalRow, GoalRow.id == MilestoneRow.goal_id)
            .where(MilestoneRow.id.in_(ids))
        ):
            goals[mid] = (gid, title)
    order: list[str] = []
    headings: dict[str, str | None] = {}
    titles: dict[str, list[str]] = {}
    for n in items:
        subject = _subject(n.topic_key)
        goal = goals.get(u) if (u := _uuid(subject)) is not None else None
        key = f"goal:{goal[0]}" if goal else subject
        if key not in titles:
            order.append(key)
            headings[key] = goal[1] if goal else None
            titles[key] = []
        title = clean(n.title)
        if title not in titles[key]:
            titles[key].append(title)
    groups = []
    for key in order:
        heading = headings[key]
        if heading is None and len(titles[key]) == 1:
            groups.append(DigestGroup(titles[key][0], ()))
        else:
            groups.append(DigestGroup(clean(heading or titles[key][0]), tuple(titles[key])))
    return tuple(groups)


# --- the message --------------------------------------------------------------------------


def _sender_address(settings: Settings) -> str:
    _, address = parseaddr(settings.smtp_from or "")
    if "@" not in address:
        raise DigestSendError("AUTONOETIC_SMTP_FROM has no address")
    return address


def render(digest: Digest, settings: Settings, now: datetime) -> EmailMessage:
    """A plain-text email to the account holder (layout proposed, not in SRS; M3-16 §26)."""
    d = digest.local_date
    lines: list[str] = []
    for group in digest.groups:
        if group.titles:
            count = len(group.titles)
            lines.append(f"{group.heading} ({count} item{'s' if count != 1 else ''})")
            lines.extend(f"  · {title}" for title in group.titles)
        else:
            lines.append(group.heading)
        lines.append("")
    lines.append("Open Autonoetic to see the sources. Change this in Settings.")
    message = EmailMessage()
    message["From"] = settings.smtp_from or ""
    message["To"] = Address(addr_spec=digest.recipient)
    message["Subject"] = f"Your Autonoetic digest — {d.day} {d:%b}"
    message["Date"] = format_datetime(now)
    message["Message-ID"] = make_msgid(domain=_sender_address(settings).rsplit("@", 1)[1])
    message["Auto-Submitted"] = "auto-generated"  # RFC 3834: no auto-replies to it
    message["X-Auto-Response-Suppress"] = "All"
    message.set_content("\n".join(lines) + "\n")
    return message


def check_only_to_holder(message: EmailMessage, recipient: str) -> None:
    """SAFE-06: the account holder is the only address the message names as a recipient."""
    for header in ("Cc", "Bcc", "Reply-To", "Resent-To", "Resent-Cc", "Resent-Bcc"):
        if message.get(header) is not None:
            raise DigestSendError(f"a digest never carries {header}")
    to = [a.lower() for _, a in getaddresses(message.get_all("To", []))]
    if to != [recipient.lower()]:
        raise DigestSendError("a digest goes to the account holder only")


def smtp_send(settings: Settings, message: EmailMessage, recipient: str) -> None:
    """Hand the message to the operator's relay, for ``recipient`` alone."""
    if not settings.smtp_host:
        raise DigestSendError("no SMTP relay is configured")
    check_only_to_holder(message, recipient)
    timeout = settings.smtp_timeout_s
    smtp: smtplib.SMTP
    if settings.smtp_security == "tls":
        smtp = smtplib.SMTP_SSL(
            settings.smtp_host,
            settings.smtp_port,
            timeout=timeout,
            context=ssl.create_default_context(),
        )
    else:
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=timeout)
    with smtp:
        if settings.smtp_security == "starttls":
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_username:
            password = settings.smtp_password.get_secret_value() if settings.smtp_password else ""
            smtp.login(settings.smtp_username, password)
        smtp.send_message(message, from_addr=_sender_address(settings), to_addrs=[recipient])


# --- the run ------------------------------------------------------------------------------


def _locked(session: Session, user_id: UUID) -> DigestSettings | None:
    return session.scalar(
        select(DigestSettings).where(DigestSettings.user_id == user_id).with_for_update()
    )


def prepare(engine: Engine, user_id: UUID, now: datetime) -> Digest | str:
    """Claim today's digest and collect it, or say why there is none."""
    with tenant_transaction(engine, user_id) as session:
        state = _locked(session, user_id)
        if state is None or not state.enabled or state.enabled_at is None:
            return "off"
        user = session.get(User, user_id)
        if user is None or user.status != "active":
            return "inactive"
        recipient = verified_address(session, user)
        if recipient is None:
            return "unverified"
        local_date = now.astimezone(ZoneInfo(user.timezone)).date()
        if state.last_digest_date == local_date and state.last_status in ("sending", "sent"):
            return "already_sent"
        items = eligible_items(session, since=state.enabled_at)
        if not items:
            return "nothing_new"
        state.last_digest_date = local_date
        state.last_status = "sending"
        state.last_error = None
        state.updated_at = now
        state.row_version += 1
        return Digest(recipient, local_date, tuple(n.id for n in items), bundle(session, items))


def run_digest(
    engine: Engine,
    clock: Clock,
    user_id: UUID,
    settings: Settings,
    send: Sender = smtp_send,
) -> str:
    """One user's digest for today, if it is on and there is something new. The outcome code."""
    if not settings.smtp_enabled:
        return "relay_off"
    now = clock.now()
    digest = prepare(engine, user_id, now)
    if isinstance(digest, str):
        return digest
    try:
        send(settings, render(digest, settings, now), digest.recipient)
    except (smtplib.SMTPException, OSError, DigestSendError) as exc:
        with tenant_transaction(engine, user_id) as session:
            state = session.get(DigestSettings, user_id)
            if state is not None:
                state.last_status = "failed"
                state.last_error = type(exc).__name__[:64]
                state.updated_at = clock.now()
                state.row_version += 1
        raise DigestSendError(type(exc).__name__) from exc
    sent_at = clock.now()
    with tenant_transaction(engine, user_id) as session:
        state = session.get(DigestSettings, user_id)
        if state is not None:
            state.last_status = "sent"
            state.last_sent_at = sent_at
            state.updated_at = sent_at
            state.row_version += 1
        for nid in digest.notification_ids:
            receipt(session, user_id, nid, "sent", sent_at, channel=EMAIL)
        write_audit(
            session,
            at=sent_at,
            actor=Actor.SYSTEM,
            action="digest.sent",
            user_id=user_id,
            target_type="user",
            target_id=str(user_id),
            details={"items": len(digest.notification_ids), "groups": len(digest.groups)},
        )
    return "sent"


def run(ctx: JobContext) -> str:
    """The ``email_digest`` job (M3-01 scheduler)."""
    return run_digest(ctx.engine, ctx.clock, ctx.user_id, get_settings())


# --- the switch ---------------------------------------------------------------------------


def set_enabled(session: Session, user_id: UUID, enabled: bool, now: datetime) -> DigestSettings:
    """Turn the digest on or off. Turning it on starts from now: nothing older is emailed."""
    state = session.get(DigestSettings, user_id)
    if state is None:
        state = DigestSettings(user_id=user_id, enabled=False, updated_at=now, row_version=1)
        session.add(state)
    if state.enabled != enabled:
        state.enabled = enabled
        if enabled:
            state.enabled_at = now
        state.updated_at = now
        state.row_version += 1
    session.flush()
    return state
