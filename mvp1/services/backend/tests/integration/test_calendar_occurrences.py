# ruff: noqa: F811 - the fixtures imported from test_memory are parameters here
"""Recurring calendar events in what reasons about time (``calendar/occurrences.py``).

A synced weekly series is one row; its moved occurrence and its cancelled one are their own
rows, as Google sends them. The planner's busy time, the Timing Engine's, the daily briefing's
schedule and the Need Detector's upcoming meetings all see every occurrence.

Times: the tenant is in Asia/Karachi (UTC+5) and the clock starts on Monday 5 January 2026,
09:00 UTC (14:00 local). The series: Mondays 15:00–16:00 local, from 5 January, 6 weeks.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from autonoetic_contracts.connectors import (
    ItemKind,
    ParticipantObservation,
    ParticipantRole,
    Provider,
    SourceItemEnvelope,
)
from autonoetic_contracts.proactive import NeedType

from autonoetic.briefing.gather import _events as briefing_events
from autonoetic.calendar.occurrences import occurrences
from autonoetic.calendar.sink import CalendarSink
from autonoetic.db.engine import tenant_transaction
from autonoetic.plans.tools import busy_from_calendar
from autonoetic.suggestions.needs.engine import context, evaluate
from autonoetic.timing.store import busy_blocks
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_briefs import BILAL_EMAIL, SARA_EMAIL
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    pipe,
    script,
    tenant,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

PKT = ZoneInfo("Asia/Karachi")
SERIES = "weekly-review"


def local(day: int, hour: int, month: int = 1) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=PKT)


def add(pipe: Pipeline, tenant: Tenant, structured: dict[str, Any]) -> UUID:
    """One Google event resource through the real sink, as a sync writes it."""
    now = pipe.clock.now()
    sink = CalendarSink(
        user_id=tenant.user_id,
        source_id=tenant.source_id,
        data_class="synthetic",
        sensitivity="normal",
        default_tz="Asia/Karachi",
        window_start=now - timedelta(days=30),
        now=now,
    )
    envelope = SourceItemEnvelope(
        provider=Provider.GOOGLE_CALENDAR,
        provider_item_id=structured["id"],
        item_kind=ItemKind.CALENDAR_EVENT,
        provider_version="1",
        structured={"updated": now.isoformat(), **structured},
        participants=[
            ParticipantObservation(
                role=ParticipantRole.ORGANIZER, email=tenant.email, is_self=True
            ),
            ParticipantObservation(
                role=ParticipantRole.ATTENDEE, email=SARA_EMAIL, display_name="Sara Ahmed"
            ),
            ParticipantObservation(
                role=ParticipantRole.ATTENDEE, email=BILAL_EMAIL, display_name="Bilal Raza"
            ),
        ],
        origin_fingerprint=f"gcal:{structured['id']}",
    )
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        assert sink(session, envelope)
    pipe.drain()
    [(row,)] = owner_rows(
        pipe.db,
        "SELECT id FROM calendar_events WHERE provider_event_id = :p AND user_id = :u",
        p=structured["id"],
        u=tenant.user_id,
    )
    return UUID(str(row))


def series(pipe: Pipeline, tenant: Tenant) -> UUID:
    """The weekly review, its 19 January occurrence moved to Tuesday 11:00 and its
    26 January one cancelled."""
    master = add(
        pipe,
        tenant,
        {
            "id": SERIES,
            "status": "confirmed",
            "summary": "StudySync weekly review",
            "start": {"dateTime": "2026-01-05T15:00:00+05:00", "timeZone": "Asia/Karachi"},
            "end": {"dateTime": "2026-01-05T16:00:00+05:00", "timeZone": "Asia/Karachi"},
            "recurrence": ["RRULE:FREQ=WEEKLY;COUNT=6;BYDAY=MO"],
        },
    )
    add(
        pipe,
        tenant,
        {
            "id": f"{SERIES}_20260119T100000Z",
            "status": "confirmed",
            "summary": "StudySync weekly review (moved)",
            "recurringEventId": SERIES,
            "originalStartTime": {"dateTime": "2026-01-19T15:00:00+05:00"},
            "start": {"dateTime": "2026-01-20T11:00:00+05:00"},
            "end": {"dateTime": "2026-01-20T12:00:00+05:00"},
        },
    )
    add(
        pipe,
        tenant,
        {
            "id": f"{SERIES}_20260126T100000Z",
            "status": "cancelled",
            "recurringEventId": SERIES,
            "originalStartTime": {"dateTime": "2026-01-26T15:00:00+05:00"},
        },
    )
    return master


def test_every_occurrence_with_its_exception_and_cancellation(
    pipe: Pipeline, tenant: Tenant
) -> None:
    master = series(pipe, tenant)
    start, end = local(5, 0), local(10, 0, month=2)
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        found = occurrences(session, start, end)
        busy = busy_from_calendar(session, [tenant.source_id], start, end)
        timing = busy_blocks(session, start, end)
    got = [(o.start_at.astimezone(PKT), o.event_id == master) for o in found if o.start_at]
    assert got == [
        (local(5, 15), True),
        (local(12, 15), True),
        (local(20, 11), False),  # the moved occurrence, its own row
        (local(2, 15, month=2), True),
        (local(9, 15, month=2), True),
    ]
    assert all(o.recurring for o in found)
    # The planner's and the Timing Engine's busy time are the same occurrences.
    assert [(b.start, b.end) for b in busy] == [(o.start_at, o.end_at) for o in found]
    assert timing == [(o.start_at, o.end_at) for o in found]
    # Before the fix, the series was busy only on 5 January.
    assert len(busy) == 5


def test_the_briefing_schedule_lists_todays_occurrence(pipe: Pipeline, tenant: Tenant) -> None:
    series(pipe, tenant)
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        monday = briefing_events(session, date(2026, 2, 2), PKT)
        sunday = briefing_events(session, date(2026, 1, 25), PKT)
        cancelled = briefing_events(session, date(2026, 1, 26), PKT)
    assert [(e.title, e.start.astimezone(PKT) if e.start else None) for e in monday] == [
        ("StudySync weekly review", local(2, 15, month=2))
    ]
    assert sunday == [] and cancelled == []


def test_meeting_prep_due_finds_the_next_occurrence(pipe: Pipeline, tenant: Tenant) -> None:
    """A week later the series' first row is in the past; its next occurrence is the meeting
    the need is about."""
    master = series(pipe, tenant)
    at = local(12, 9)  # Monday 12 January, six hours before the review
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        ctx = context(session, user_id=tenant.user_id, now=at, timezone="Asia/Karachi")
        [need] = evaluate(ctx, {NeedType.MEETING_PREP_DUE})
    assert need.finding.subjects[0].id == master
    assert need.finding.valid_until == local(12, 15).astimezone(UTC)
    assert need.finding.state["start"] == local(12, 15).astimezone(UTC).isoformat()
    # On the 19th the occurrence moved: the moved one (its own row) is next, on the 20th.
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        ctx = context(session, user_id=tenant.user_id, now=local(19, 20), timezone="Asia/Karachi")
        [moved] = evaluate(ctx, {NeedType.MEETING_PREP_DUE})
    assert moved.finding.subjects[0].id != master
    assert moved.finding.valid_until == local(20, 11).astimezone(UTC)
