"""The daily briefing's composition (MVP3 M3-18; REQ-4.19-01): pure, no database."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from autonoetic.briefing.compose import (
    NO_CALENDAR,
    SECTIONS,
    CommitmentIn,
    ConflictIn,
    EventIn,
    GoalIn,
    Inputs,
    MilestoneIn,
    TaskIn,
    compose,
    free_block,
)
from autonoetic.briefing.config import BriefingConfigError, default_config, parse_config

CONFIG = default_config()
ZONE = "Asia/Karachi"  # UTC+5
NOW = datetime(2026, 3, 2, 3, 0, tzinfo=UTC)  # 08:00 on 2 March in Karachi
TODAY = date(2026, 3, 2)


def at(hour: int, minute: int = 0, day: int = 2) -> datetime:
    return datetime(2026, 3, day, hour - 5, minute, tzinfo=UTC)  # Karachi local time


def event(title: str, start: datetime, end: datetime, busy: bool = True) -> EventIn:
    return EventIn(uuid4(), uuid4(), title, start, end, busy=busy)


def goal(title: str, priority: str = "normal", target: date | None = None, **kw: object) -> GoalIn:
    return GoalIn(uuid4(), title, priority, target, **kw)  # type: ignore[arg-type]


def inputs(**kw: object) -> Inputs:
    return Inputs(now=NOW, time_zone=ZONE, calendar_connected=True, **kw)  # type: ignore[arg-type]


def ids(items: list[dict[str, object]]) -> list[object]:
    return [i["text"] for i in items]


def test_every_section_is_present_and_every_item_is_cited() -> None:
    g = goal("Thesis", "high", date(2026, 3, 20))
    m = MilestoneIn(uuid4(), g.id, "Draft chapter 2", date(2026, 3, 3))
    g = GoalIn(g.id, g.title, g.priority, g.target_date, m)
    out = compose(
        inputs(
            events=[event("Standup", at(9), at(9, 30)), event("Review", at(11), at(12))],
            goals=[g],
            milestones=[m],
            tasks=[TaskIn(uuid4(), "Submit form", TODAY)],
            commitments=[
                CommitmentIn(uuid4(), "Send slides", "mine", TODAY, None, ((uuid4(), uuid4()),))
            ],
            conflicts=[ConflictIn(uuid4(), "Ali, office room")],
        ),
        CONFIG,
    ).out()
    assert list(out) == list(SECTIONS)
    assert all(out[s] for s in SECTIONS)
    for items in out.values():
        for item in items:
            assert item["citations"], item
    assert ids(out["schedule"]) == ["09:00–09:30 Standup", "11:00–12:00 Review"]
    assert out["priorities"][0]["text"] == "Thesis: next, Draft chapter 2"
    assert {c["kind"] for c in out["priorities"][0]["citations"]} == {"goal", "milestone"}
    assert "Draft chapter 2" in out["focus"][0]["text"]
    assert "12:00–18:00" in out["focus"][0]["text"]  # the longest free block of the working day


def test_at_most_three_priorities_ranked_by_priority_then_nearest_date() -> None:
    goals = [
        goal("Low", "low", date(2026, 3, 3)),
        goal("Later", "normal", date(2026, 6, 1)),
        goal("Sooner", "normal", date(2026, 3, 10)),
        goal("Urgent", "high"),
        goal("Undated", "normal"),
    ]
    out = compose(inputs(goals=goals), CONFIG).out()
    assert ids(out["priorities"]) == ["Urgent", "Sooner", "Later"]


def test_without_a_calendar_only_goals_are_listed_with_a_disclosure() -> None:
    composed = compose(
        Inputs(
            now=NOW,
            time_zone=ZONE,
            calendar_connected=False,
            goals=[goal("Thesis")],
            tasks=[TaskIn(uuid4(), "Submit form", TODAY)],
        ),
        CONFIG,
    )
    out = composed.out()
    assert composed.scope == "goals_only"
    assert composed.disclosure == NO_CALENDAR
    assert ids(out["priorities"]) == ["Thesis"]
    assert all(not out[s] for s in SECTIONS if s != "priorities")


def test_deadlines_include_overdue_items_and_stop_at_the_window() -> None:
    tasks = [
        TaskIn(uuid4(), "Overdue", TODAY - timedelta(days=2)),
        TaskIn(uuid4(), "Today", TODAY),
        TaskIn(uuid4(), "In three days", TODAY + timedelta(days=3)),
        TaskIn(uuid4(), "Next week", TODAY + timedelta(days=7)),
    ]
    out = compose(inputs(tasks=tasks), CONFIG).out()
    texts = ids(out["deadlines"])
    assert texts == [
        "Overdue (overdue since 2026-02-28)",
        "Today (due today)",
        "In three days (due 2026-03-05)",
    ]
    assert out["deadlines"][0]["overdue"] is True


def test_commitments_show_whose_they_are_and_unclear_owners() -> None:
    e = ((uuid4(), uuid4()),)
    out = compose(
        inputs(
            commitments=[
                CommitmentIn(uuid4(), "Send the report", "awaiting_others", None, "Ali", e),
                CommitmentIn(uuid4(), "Book the room", "owner_unclear", None, None, e),
                CommitmentIn(uuid4(), "Pay the fee", "mine", TODAY + timedelta(days=30), None, e),
            ]
        ),
        CONFIG,
    ).out()
    assert ids(out["commitments"]) == [
        "Owner unclear: Book the room",
        "Awaiting Ali: Send the report",
    ]  # undated ones by description; the fee is due after the commitments window


def test_overlapping_events_are_conflicts_citing_both() -> None:
    a, b = event("Class", at(10), at(11)), event("Meeting", at(10, 30), at(11, 30))
    free = event("Lunch (free)", at(10), at(11), busy=False)
    out = compose(inputs(events=[a, b, free]), CONFIG).out()
    [overlap] = out["conflicts"]
    assert overlap["text"] == "Class (10:00) overlaps Meeting (10:30)"
    assert {c["id"] for c in overlap["citations"]} == {str(a.id), str(b.id)}


def test_events_of_other_days_are_not_scheduled() -> None:
    out = compose(
        inputs(
            events=[event("Tomorrow", at(9, day=3), at(10, day=3)), event("Now", at(9), at(10))]
        ),
        CONFIG,
    ).out()
    assert ids(out["schedule"]) == ["09:00–10:00 Now"]


def test_free_block_is_the_longest_gap_after_now_or_none() -> None:
    events = [event("A", at(9), at(13)), event("B", at(14), at(17, 45))]
    block = free_block(events, TODAY, NOW, __import__("zoneinfo").ZoneInfo(ZONE), CONFIG)
    assert block == (at(13), at(14))
    busy = [event("All day", at(8), at(19))]
    assert free_block(busy, TODAY, NOW, __import__("zoneinfo").ZoneInfo(ZONE), CONFIG) is None


def test_no_goals_means_no_priorities_and_no_focus() -> None:
    out = compose(inputs(), CONFIG).out()
    assert out["priorities"] == [] and out["focus"] == []


def test_source_items_of_every_citation_are_collected() -> None:
    e = event("Standup", at(9), at(10))
    eid, sid = uuid4(), uuid4()
    composed = compose(
        inputs(
            events=[e], commitments=[CommitmentIn(uuid4(), "X", "mine", None, None, ((eid, sid),))]
        ),
        CONFIG,
    )
    assert set(composed.source_item_ids()) == {e.source_item_id, sid}


def test_the_shipped_config_and_its_limits() -> None:
    assert CONFIG.max_priorities == 3
    raw = (
        Path(__file__).resolve().parents[4] / "config" / "briefing" / "briefing-v1.yaml"
    ).read_text()
    with pytest.raises(BriefingConfigError):
        parse_config(raw.replace('"max_priorities": 3', '"max_priorities": 4'))
    with pytest.raises(BriefingConfigError):
        parse_config(raw.replace('["09:00", "18:00"]', '["18:00", "09:00"]'))
    assert isinstance(UUID(int=0), UUID)
