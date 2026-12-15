"""E11 with the real conflict hierarchy (MVP2 2): the replay's timeline, and DEV-01 scored
against the targets and the "newest wins" baseline on a real database."""

from pathlib import Path

import pytest

from autonoetic_eval.harness.database import Database
from autonoetic_eval.mvp2 import conflict_replay
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import conflicts


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


def test_the_timeline_is_ordered_and_covers_every_kind_of_change(world: Mvp2World) -> None:
    steps = conflict_replay.timeline(world)
    assert steps == sorted(steps)
    kinds = {s.kind for s in steps}
    assert {"source", "gone", "correct"} <= kinds
    sources = {s.source for s in steps if s.kind == "source"}
    assert any(s.startswith("gmail:") for s in sources)
    assert any(s.startswith("drive:") for s in sources)
    assert any(s.startswith("calendar:") for s in sources)
    # Every statement a gold conflict cites is read from a source the replay delivers.
    for row in conflicts.gold(world):
        for value in row["values"]:
            assert set(value["sources"]) <= sources


def test_item_keys_drop_the_version() -> None:
    assert conflict_replay.item_key("cs401-syllabus@2") == ("cs401-syllabus", 2)
    assert conflict_replay.item_key("drive:demo-checklist@1") == ("drive:demo-checklist", 1)
    assert conflict_replay.item_key("gmail:exam-hall/m1") == ("gmail:exam-hall/m1", 1)


@pytest.mark.integration
def test_e11_meets_its_targets_and_beats_newest_wins(database: Database, world: Mvp2World) -> None:
    outputs = conflict_replay.replay_world(world, database.app)
    result = conflict_replay.summary(world, outputs)
    system, baseline = result["system"], result["newest_wins"]
    assert system["detection_recall"] >= 0.8
    assert system["selection_accuracy"] >= 0.9
    assert system["selection_accuracy"] > baseline["selection_accuracy"]
    assert system["dispute_accuracy"] == 1.0  # a stable tie is left to the user, never chosen
