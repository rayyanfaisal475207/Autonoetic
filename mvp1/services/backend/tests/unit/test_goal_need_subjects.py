"""``schedule_conflict`` for a scheduled session names the session (``plan``) among its subjects,
after the goal a card targets (MVP3 M3-09; the E17 replay matches on it)."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from autonoetic_contracts.proactive import SubjectKind

from autonoetic.goals import drift as reader
from autonoetic.planning import drift as rules
from autonoetic.planning.drift import ScheduledSession
from autonoetic.planning.model import BusyBlock
from autonoetic.suggestions.needs import goal_needs

NOW = datetime(2027, 1, 4, 8, 0, tzinfo=ZoneInfo("Asia/Karachi"))


def uid(n: int) -> UUID:
    return UUID(int=n)


def test_an_overlap_names_its_goal_first_then_the_event_or_other_goal_and_the_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = NOW + timedelta(hours=2)
    s1 = ScheduledSession(uid(31), uid(1), None, start, start + timedelta(hours=1))
    s2 = ScheduledSession(
        uid(32), uid(2), None, start + timedelta(minutes=30), start + timedelta(hours=2)
    )
    event = BusyBlock(start + timedelta(minutes=15), start + timedelta(minutes=45), uid(500))
    stub: Any = SimpleNamespace(records={}, config=None)
    monkeypatch.setattr(goal_needs, "_view", lambda ctx: stub)
    monkeypatch.setattr(goal_needs, "_request", lambda ctx: stub)
    monkeypatch.setattr(rules, "competitions", lambda *a, **k: [])
    monkeypatch.setattr(reader, "scheduled_sessions", lambda *a, **k: [s1, s2])
    monkeypatch.setattr(reader, "calendar_busy", lambda *a, **k: [event])
    monkeypatch.setattr(goal_needs, "_events", lambda ctx, ids: {uid(500): (uid(600), "cal:1")})
    ctx: Any = SimpleNamespace(
        session=None,
        user_id=uid(9),
        now=NOW,
        cache={},
        spec=lambda kind: SimpleNamespace(lead=None),
        until=lambda kind: NOW + timedelta(days=7),
    )
    found = {
        tuple((s.kind, s.id) for s in f.subjects): f.topic_key
        for f in goal_needs.schedule_conflict(ctx)
    }
    goal, event_ref, plan = SubjectKind.GOAL, SubjectKind.CALENDAR_EVENT, SubjectKind.PLAN
    assert set(found) == {
        ((goal, uid(1)), (event_ref, uid(500)), (plan, uid(31))),
        ((goal, uid(2)), (event_ref, uid(500)), (plan, uid(32))),
        ((goal, uid(1)), (goal, uid(2)), (plan, uid(31)), (plan, uid(32))),
    }
    # The topics are unchanged: one per session and what it overlaps.
    assert set(found.values()) == {
        f"schedule_conflict:session:{uid(31)}:{uid(500)}",
        f"schedule_conflict:session:{uid(32)}:{uid(500)}",
        f"schedule_conflict:session:{uid(31)}:{uid(32)}",
    }
