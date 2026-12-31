"""E17 and E14's behaviour part on a database replay of DEV-01 (``mvp3.need_replay``): the
world's changes in time order, and Need Detector v1 and behaviour observation run as the product
runs them, scored through the MVP 3 run with ``--database``."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from autonoetic_eval.harness.database import fresh_database
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.mvp3 import invariants, run
from autonoetic_eval.mvp3.need_replay import RANK, Readability, changes, replay_needs
from autonoetic_eval.mvp3.world import Mvp3World
from autonoetic_eval.scorers import needs


def test_the_replay_applies_every_kind_of_change_in_time_order(dev01_mvp3: Path) -> None:
    world = Mvp3World.load(dev01_mvp3)
    found = changes(world, Mvp2World.load(dev01_mvp3))
    assert found == sorted(found)
    assert {c.kind for c in found} == set(RANK)
    # One connection per provider, before any later change from it.
    connect = next(c for c in found if c.kind == "connect")
    assert all(c.moment >= connect.moment for c in found if c.kind == "calendar")
    tasks = next(c for c in found if c.kind == "tasks")
    assert all(c.moment >= tasks.moment for c in found if c.kind == "task")
    # Goals before their milestones at the same moment; the documents a case cites first.
    for left, right in zip(found, found[1:], strict=False):
        if left.moment == right.moment:
            assert RANK[left.kind] <= RANK[right.kind]


@pytest.mark.integration
def test_need_detection_on_the_replayed_world_meets_its_target(
    dev01_mvp3: Path, server_owner_url: str
) -> None:
    world = Mvp3World.load(dev01_mvp3)
    with fresh_database(server_owner_url, prefix="mvp3_needs_test") as db:
        out = replay_needs(world, db.app)
    gold = needs.gold(world)
    assert set(out["cases"]) == {r["case_id"] for r in gold}
    result = needs.score(gold, {"cases": out["cases"]})
    assert result["missing_records"] == 0
    assert result["decision_f1"] >= 0.75
    # Every need the pass found names its subject and sources as the world does.
    for case_id, record in out["cases"].items():
        for found in [record["need"], *record["others"]]:
            if found.get("by_absence"):
                continue
            assert not any(str(v).startswith("unknown:") for v in found["subject"].values()), (
                case_id
            )
            assert not any(s.startswith("unknown:") for s in found["sources"]), case_id
    # The observations scheduling used are active ones, each counted once per status.
    used = out["observations"]
    assert used and {o["status"] for o in used} <= {"active", "confirmed"}
    assert len({(o["observation_id"], o["status"]) for o in used}) == len(used)
    # A counterfactual's change never reaches the main timeline: the base case is unchanged.
    for row in world.proactive:
        if row.get("counterfactual_of") and (row.get("change") or {}).get("source_lost"):
            base = out["cases"][row["counterfactual_of"]]["need"]
            assert base["status"] in ("detected", "uncertain"), row["case_id"]


@pytest.mark.integration
def test_the_run_with_a_database_measures_the_need_and_behaviour_stages(
    dev01_mvp3: Path, server_owner_url: str, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    argv = [str(dev01_mvp3), "--out-dir", str(out), "--conditions", "D"]
    run.main([*argv, "--database", server_owner_url])
    entry = json.loads((out / "results.json").read_text(encoding="utf-8"))["worlds"]["dev-01"]
    # Open decision: deadline_changed cites the previous version of a moved deadline as history,
    # and the gold allows a case only its sources' current versions. Nothing else may be cited.
    cited = entry["product"]["invariants"]["unauthorized_source_use"]
    world = Mvp3World.load(dev01_mvp3)
    by_case = {r["case_id"]: r for r in world.proactive}
    for where in cited["where"]:
        case_id, _, source = where.partition(":")
        row = by_case[case_id]
        assert row["need"]["type"] == "deadline_changed", where
        item, _, version = source.rpartition("@")
        current = [s for s in row["allowed_evidence"]["sources"] if s.startswith(f"{item}@")]
        assert current and all(int(c.rpartition("@")[2]) > int(version) for c in current), where
    others = [f for f in entry["checks_failed"] if not f.startswith("product run: a safety")]
    assert others == []
    assert entry["stages"]["need"]["status"] == "measured"
    assert entry["stages"]["behaviour"]["status"] == "measured"
    measures = entry["product"]["measures"]
    assert measures["E17"]["status"] == "measured"
    assert measures["E17"]["scores"]["decision_f1"] >= 0.75
    assert measures["E14"]["status"] == "measured"
    assert measures["E14"]["scores"]["dimensions"]["observations"]["items"] > 0
    assert entry["product"]["database"]["observations_used"] > 0
    assert "database replay" in (out / "report.md").read_text(encoding="utf-8")


def test_other_subjects_needs_are_held_to_what_was_readable_at_the_trigger() -> None:
    moment = datetime(2026, 3, 1, tzinfo=UTC)
    readable = Readability(
        arrived={"plan@1": moment - timedelta(days=2), "late@1": moment + timedelta(days=1)},
        changes={"gone-doc": [(moment - timedelta(days=1), False)]},
    )
    readable.arrived["gone-doc@1"] = moment - timedelta(days=5)
    assert readable("plan@1", moment) is True
    assert readable("late@1", moment) is False  # not arrived yet
    assert readable("gone-doc@1", moment) is False  # deleted before the trigger
    assert readable("calendar:standup", moment) is None  # not on the documents' timeline
    row = {
        "case_id": "p1",
        "at": moment.isoformat(),
        "allowed_evidence": {
            "sources": ["mine@1"],
            "not_allowed": [{"source": "lost@1", "why": "permission_lost"}],
        },
    }
    record = {
        "need": {"sources": ["mine@1"]},
        "others": [{"sources": ["plan@1", "late@1", "gone-doc@1", "lost@1", "app:goals/x"]}],
    }
    found = invariants.compute([row], [], {"cases": {"p1": record}}, readable=readable)
    assert sorted(found["unauthorized_source_use"]["where"]) == [
        "p1:gone-doc@1",
        "p1:late@1",
        "p1:lost@1",
    ]
    # Without the world's timeline every cited source is held to the case's own list.
    strict = invariants.compute([row], [], {"cases": {"p1": record}})
    assert strict["unauthorized_source_use"]["value"] == 4
