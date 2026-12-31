"""MVP3 M3-26: the MVP 3 demonstration passes end to end, deterministically (proposed, not in
SRS; WORK_PLAN §6 G-06)."""

import json
from pathlib import Path
from typing import Any

import pytest

from autonoetic_eval.harness.stack import Engines
from autonoetic_eval.mvp3_demonstration import (
    WORLD,
    load_world,
    run_demonstration,
    transcript,
    write_calendar,
)

TITLES = [
    "Sign up and connect the calendar",
    "Set a goal",
    "Plan the week",
    "The scheduler runs her jobs",
    "A proactive suggestion, with its timing",
    "The notification in her feed",
    "Drift and the check-in",
    "The daily briefing",
]


def test_the_world_is_dev01_as_of_the_start() -> None:
    world = load_world()
    assert world.email.endswith("@student.example.edu")  # DEV-01's synthetic persona
    assert world.quiet_hours == {"start": "23:30", "end": "07:00"}
    # Two milestones were done before Monday 6 April; the demo has 8 hours left (4 April).
    assert [(m["milestone_id"], m["estimate_hours"]) for m in world.milestones] == [
        ("ms-demo-ready", 8),
        ("ms-final-report", 45),
    ]
    assert "family-siddiqui@group.calendar.example.com" not in world.selected


def test_the_calendar_fixtures_are_the_mock_providers_format(tmp_path: Path) -> None:
    out = write_calendar(WORLD, tmp_path)
    listing = json.loads((out / "calendar" / "calendar_list.json").read_text(encoding="utf-8"))
    assert len(listing["items"]) == 3  # the family calendar is there, only not shared
    assert all("selected_in_world" not in c for c in listing["items"])
    assert len(list((out / "calendar" / "events").glob("*.json"))) == 3


@pytest.mark.integration
def test_the_mvp3_demonstration_passes_every_check(database: Any, chroma_url: str) -> None:
    steps = run_demonstration(
        Engines(app=database.app, sync=database.sync, relay=database.relay), chroma_url
    )
    report = transcript(steps)
    failed = [f"{s.number}. {s.title}: {name}" for s in steps for name, ok in s.checks if not ok]
    assert not failed, report
    assert [s.title for s in steps] == TITLES
    # The defects it found on main, recorded until fixed; a fixed one shows as fixed.
    deviations = {name: ok for s in steps for name, ok, _ in s.deviations}
    assert set(deviations) == {
        "no session over a weekly event",
        "the card shows the meeting as a citation",
    }, report
    assert "checks passed" in report
