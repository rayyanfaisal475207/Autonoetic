"""Snooze re-entry (REQ-4.16-05): a snoozed item comes back to the timing stage when its snooze
ends, and is gated again first.

Through M3-01's scheduler: each user has a ``snooze_reentry`` job (an hourly sweep in
``config/scheduling/schedules-v1.yaml``). The job's next run is always the earliest of the
sweep and the end of the next pending snooze: snoozing pulls it forward (:func:`schedule`), and
each run moves it to the next snooze end still to come (:func:`follow_up`), so an item
re-enters at its snooze's end, not at the next sweep. The handler (``scheduling/handlers.py``)
runs ``suggestions.service.reenter``.

What re-enters (:func:`due`):

* a snoozed card (``suggestions.status`` ``snoozed``) whose ``snoozed_until`` has passed:
  key ``suggestion:<id>``, its topic;
* a scoped snooze (``snoozes``) that ran to its end, not cancelled: key ``snooze:<id>``, the
  needs of its item, topic or need type.

Each key re-enters once: the decisions made for it carry it in ``timing_decisions.reentry_key``.
A cancelled snooze ends at once and needs no re-entry: the next pass gates it again.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import ScheduledJob, Snooze, Suggestion, TimingDecision, User
from autonoetic.scheduling.config import SchedulingConfig
from autonoetic.scheduling.jobs import ensure_job

KIND = "snooze_reentry"
LOOKBACK = timedelta(days=2)  # snoozes that ended longer ago than this re-enter no more


@dataclass(frozen=True)
class Reentry:
    key: str  # suggestion:<id> | snooze:<id>
    scope: str  # topic | need_type | item
    target: str
    ended_at: datetime


def schedule(
    session: Session, config: SchedulingConfig, *, user_id: UUID, at: datetime, now: datetime
) -> None:
    """Run the user's re-entry job at ``at`` (a snooze's end), unless it runs sooner."""
    user = session.get(User, user_id)
    job = ensure_job(
        session,
        config,
        user_id=user_id,
        kind=KIND,
        time_zone=user.timezone if user else "UTC",
        now=now,
    )
    _pull_forward(job, at, now)


def _pull_forward(job: ScheduledJob, at: datetime, now: datetime) -> None:
    if job.enabled and (job.next_run_at is None or at < job.next_run_at):
        job.next_run_at = at
        job.updated_at = now


def next_end(session: Session, now: datetime) -> datetime | None:
    """The earliest snooze end still to come: a snoozed card's or a scoped snooze's."""
    card = session.scalar(
        select(Suggestion.snoozed_until)
        .where(Suggestion.status == "snoozed", Suggestion.snoozed_until > now)
        .order_by(Suggestion.snoozed_until)
        .limit(1)
    )
    scoped = session.scalar(
        select(Snooze.until)
        .where(Snooze.cancelled_at.is_(None), Snooze.until > now)
        .order_by(Snooze.until)
        .limit(1)
    )
    ends = [t for t in (card, scoped) if t is not None]
    return min(ends) if ends else None


def follow_up(session: Session, *, user_id: UUID, now: datetime) -> datetime | None:
    """After a run (which moved the job to its next sweep): the next run is the next snooze end
    when that comes first. Returns that end, if any."""
    end = next_end(session, now)
    job = session.scalar(
        select(ScheduledJob).where(
            ScheduledJob.user_id == user_id,
            ScheduledJob.job_kind == KIND,
            ScheduledJob.job_key == "",
        )
    )
    if end is not None and job is not None:
        _pull_forward(job, end, now)
    return end


def due(session: Session, now: datetime) -> list[Reentry]:
    """The snoozes that ended (within ``LOOKBACK``) and have not re-entered yet, oldest first."""
    since = now - LOOKBACK
    done = set(
        session.scalars(
            select(TimingDecision.reentry_key).where(
                TimingDecision.reentry_key.is_not(None), TimingDecision.decided_at > since
            )
        )
    )
    found: list[Reentry] = []
    cards = session.scalars(
        select(Suggestion).where(
            Suggestion.status == "snoozed",
            Suggestion.snoozed_until.is_not(None),
            Suggestion.snoozed_until <= now,
            Suggestion.snoozed_until > since,
        )
    )
    for s in cards:
        if s.snoozed_until is not None:
            found.append(Reentry(f"suggestion:{s.id}", "topic", s.topic_key, s.snoozed_until))
    rows = session.scalars(
        select(Snooze).where(
            Snooze.cancelled_at.is_(None), Snooze.until <= now, Snooze.until > since
        )
    )
    found.extend(Reentry(f"snooze:{r.id}", r.scope, r.target, r.until) for r in rows)
    return sorted((r for r in found if r.key not in done), key=lambda r: (r.ended_at, r.key))
