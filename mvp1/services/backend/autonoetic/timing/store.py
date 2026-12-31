"""The timing stage's database side: its inputs and its ``timing_decisions`` rows (v1).

* :func:`context` reads what a decision needs from the user's state: the notification mode,
  quiet hours and critical opt-in (``user_profiles``), the IANA zone, busy Calendar blocks, and
  the interruptions already delivered (the daily budget; M3-13's feed items).
* :func:`record` writes one ``TimingDecision`` v1 under the pass's run.
* :func:`deferrals` reads the timing feedback statistics (M3-15, ``timing_feedback_stats``):
  :func:`context` passes them on only when ``receptiveness.enabled`` is on (MVP 4).

Both run in the caller's tenant transaction.
"""

from datetime import datetime, timedelta
from uuid import UUID

from autonoetic_contracts.notifications import NotificationMode
from autonoetic_contracts.proactive import TimingDecision as TimingRecord
from autonoetic_contracts.proactive import TimingKind
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from autonoetic.db.models import CalendarEvent, TimingDecision, User, UserProfile
from autonoetic.runs.config import register
from autonoetic.timing.config import TimingConfig, default_config
from autonoetic.timing.engine import TimingContext
from autonoetic.timing.windows import Busy, QuietHours

BUSY_LOOKAHEAD = timedelta(days=15)  # covers every need type's horizon (needs-v1, 14 days)
BUDGET_LOOKBACK = timedelta(days=2)  # covers the user's local day in any zone
FEEDBACK_WINDOW = timedelta(days=28)  # main plan: outcome rates over 28 days


def _mode(raw: str | None) -> NotificationMode:
    try:
        return NotificationMode(raw or NotificationMode.BALANCED)
    except ValueError:
        return NotificationMode.BALANCED


def busy_blocks(
    session: Session, now: datetime, until: datetime
) -> list[tuple[datetime, datetime]]:
    """Timed Calendar events that make the user busy: not cancelled, not all-day, not marked
    free (``transparency`` "transparent"), overlapping [now, until)."""
    rows = session.execute(
        select(CalendarEvent.start_at, CalendarEvent.end_at, CalendarEvent.transparency).where(
            CalendarEvent.status != "cancelled",
            CalendarEvent.all_day.is_(False),
            CalendarEvent.start_at.is_not(None),
            CalendarEvent.end_at.is_not(None),
            CalendarEvent.start_at < until,
            CalendarEvent.end_at > now,
        )
    ).all()
    return [
        (start, end)
        for start, end, transparency in rows
        if start is not None and end is not None and transparency != "transparent"
    ]


def interruptions(session: Session, now: datetime) -> list[datetime]:
    """The interruptions delivered lately: feed items delivered as interruptions (M3-13), and
    v1 ``deliver_now`` decisions whose card was shown before the feed recorded that (rows from
    before migration 0050)."""
    rows = session.execute(
        text(
            "SELECT n.created_at FROM notifications n"
            " WHERE n.interrupt AND n.created_at > :since"
            " UNION ALL"
            " SELECT t.decided_at FROM timing_decisions t"
            " WHERE t.engine = 'v1' AND t.decision = :kind AND t.suggestion_id IS NOT NULL"
            "   AND t.decided_at > :since"
            "   AND NOT EXISTS (SELECT 1 FROM notifications n"
            "                   WHERE n.suggestion_id = t.suggestion_id AND n.interrupt)"
        ),
        {"since": now - BUDGET_LOOKBACK, "kind": TimingKind.DELIVER_NOW.value},
    )
    return [r[0] for r in rows]


def deferrals(session: Session, now: datetime) -> dict[tuple[str, int], int]:
    """Per (need type, local three-hour bin): the suggestions snoozed or put off in the weeks
    of the last :data:`FEEDBACK_WINDOW` (the typed feedback's timing statistics)."""
    since = (now - FEEDBACK_WINDOW).date()
    rows = session.execute(
        text(
            "SELECT rule, hour_bin, sum(snoozed + not_now) FROM timing_feedback_stats"
            " WHERE week >= :w - 6 GROUP BY rule, hour_bin"
        ),
        {"w": since},
    )
    return {(rule, int(bin_)): int(n) for rule, bin_, n in rows}


def context(
    session: Session, user_id: UUID, now: datetime, config: TimingConfig | None = None
) -> TimingContext:
    profile = session.get(UserProfile, user_id)
    user = session.get(User, user_id)
    timezone = user.timezone if user else "UTC"
    receptive = (config or default_config()).receptiveness_enabled
    return TimingContext(
        now=now,
        timezone=timezone,
        mode=_mode(profile.notification_mode if profile else None),
        quiet=QuietHours.from_profile(profile.quiet_hours if profile else None, timezone),
        critical_opt_in=bool(profile and profile.critical_opt_in),
        busy=Busy.of(busy_blocks(session, now, now + BUSY_LOOKAHEAD)),
        interruptions=interruptions(session, now),
        deferrals=deferrals(session, now) if receptive else {},
    )


def primary_reason(decision: TimingRecord) -> str:
    """The short reason MVP 1's ``reason`` column keeps: the suppress reason, or the first
    reason code."""
    return (decision.suppress_reason or decision.reason_codes[0])[:64]


def record(
    session: Session,
    decision: TimingRecord,
    *,
    user_id: UUID,
    run_id: UUID,
    config: TimingConfig,
    suggestion_id: UUID | None = None,
    reentry_key: str | None = None,
) -> TimingDecision:
    """Store one v1 decision. ``suggestion_id``: the card shown for it, if any."""
    register(session, config.version, config.content, decision.decided_at)
    row = TimingDecision(
        id=decision.decision_id,
        user_id=user_id,
        run_id=run_id,
        candidate_id=decision.candidate_id,
        decision=decision.kind.value,
        reason=primary_reason(decision),
        suggestion_id=suggestion_id,
        decided_at=decision.decided_at,
        engine="v1",
        scheduled_for=decision.scheduled_for,
        digest_id=decision.digest_id,
        suppress_reason=decision.suppress_reason,
        latest_useful_at=decision.latest_useful_at,
        timing_confidence=decision.timing_confidence,
        components=decision.components.model_dump(mode="json"),
        reason_codes=list(decision.reason_codes),
        receptiveness_applied=decision.receptiveness_applied,
        config_version=decision.config_version,
        reentry_key=reentry_key,
    )
    session.add(row)
    return row
