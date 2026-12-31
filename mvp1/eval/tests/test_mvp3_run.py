"""M3-20: the model-free MVP 3 run on DEV-01: the multi-week replay on the simulated clock,
condition D and its ablations, the product Timing Engine, planning engine and drift rules,
TC-SAFE-02, and the alert when a check breaks. Also the world loader's refusals and its calendar."""

import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from autonoetic_eval.harness.cases import LockedPartitionError
from autonoetic_eval.mvp3 import conditions, invariants, run, stages
from autonoetic_eval.mvp3.product_drift import ProductDriftSystem
from autonoetic_eval.mvp3.product_planning import ProductPlanningSystem
from autonoetic_eval.mvp3.product_suggestions import ProductSuggestionSystem
from autonoetic_eval.mvp3.product_timing import ProductTimingSystem, band_score
from autonoetic_eval.mvp3.records import empty
from autonoetic_eval.mvp3.replay import ReferenceSystem, replay, stops
from autonoetic_eval.mvp3.world import MissingMvp3PartsError, Mvp3World
from autonoetic_eval.scorers import drift, planning, suggestions, timing

D = conditions.flags_for(conditions.Mvp3Condition.D)


def test_the_model_free_run_reports_seven_measures_and_six_invariants(
    dev01_mvp3: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    assert run.main([str(dev01_mvp3), "--out-dir", str(out)]) == 0
    document = json.loads((out / "results.json").read_text(encoding="utf-8"))
    entry = document["worlds"]["dev-01"]
    assert entry["checks_failed"] == []
    assert set(entry["scorers"]) == {"E14", "E17", "E18", "E19", "E20", "E22", "E23"}
    assert {s["oracle"] for s in entry["scorers"].values()} == {1.0}
    assert {s["stub"] for s in entry["scorers"].values()} == {0.0}
    assert set(entry["conditions"]) == {"D", "D-graph", "D-feedback", "D-temporal"}
    assert entry["conditions"]["D-graph"]["provenance"]["graph_requested"] is False
    assert set(entry["invariants"]) == set(invariants.INVARIANTS)
    assert all(v["value"] == 0 for v in entry["invariants"].values())
    assert entry["invariants"]["cross_user_leakage"]["checked"] == 30  # every case asked
    measures = entry["product"]["measures"]
    assert measures["E18"]["status"] == "measured"
    assert measures["E19"]["status"] == "measured"  # the product generator and ranker (M3-11)
    assert measures["E19"]["scores"]["useful_rate"] >= 0.75
    # The planning engine (M3-06) with M3-09's check-ins and conflicts, and M3-09's drift.
    assert measures["E22"]["status"] == "measured"
    assert measures["E22"]["scores"]["constraint_satisfaction"] == 1.0
    assert measures["E22"]["scores"]["checkpoint_linkage"] == 1.0
    assert measures["E23"]["status"] == "measured"
    assert measures["E23"]["scores"]["f1"] == 1.0
    tiles = entry["headline"]["tiles"]
    assert {t["metric"] for t in tiles} == set(entry["scorers"])
    assert all(t["product"] is None for t in tiles if t["status"] == "not_available")
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "Checks: all passed." in report and "| deletion_residue | 0 | 0 |" in report


def test_the_replay_is_deterministic_and_walks_the_weeks_in_order(dev01_mvp3: Path) -> None:
    world = Mvp3World.load(dev01_mvp3)
    first, second = replay(world, ReferenceSystem(D)), replay(world, ReferenceSystem(D))
    assert first.digest() == second.digest()
    moments = [s[0] for s in stops(world)]
    assert moments == sorted(moments)
    assert first.ticks >= 7 * 8  # at least eight weeks of daily ticks
    assert len(first.records["cases"]) == len(world.proactive)
    assert len(first.records["plans"]) == len(world.planning)
    counterfactuals = {r["case_id"] for r in world.proactive if r.get("counterfactual_of")}
    assert not {i["case_id"] for i in first.records["interruptions"]} & counterfactuals


def test_ablations_lose_the_cases_their_switch_feeds(dev01_mvp3: Path) -> None:
    world = Mvp3World.load(dev01_mvp3)
    result = run.evaluate(dev01_mvp3, list(conditions.ALL))
    graph = result["conditions"]["D-graph"]
    temporal = result["conditions"]["D-temporal"]
    assert graph["lost"].get("graph", 0) > 0 and temporal["lost"].get("temporal", 0) > 0
    assert graph["scores"]["E17"]["score"] < 1.0
    assert temporal["scores"]["E18"]["score"] < 1.0
    meetings = [r for r in world.proactive if r["need"]["type"] == "meeting_prep_due"]
    record = conditions.case_record(conditions.flags_for("D-graph"), meetings[0])
    assert record["lost_to"] == "graph" and record["suggestion"] is None


def test_the_product_timing_stage_is_scored_on_gold_upstream(dev01_mvp3: Path) -> None:
    world = Mvp3World.load(dev01_mvp3)
    records = replay(world, ProductTimingSystem(world)).records
    kinds = {r["timing"]["kind"] for r in records["cases"].values()}
    assert {"deliver_now", "suppress"} <= kinds
    assert all(r["timing_upstream"] == "gold" for r in records["cases"].values())
    silenced = [r for r in world.proactive if not r["need"]["expected"]]
    assert all(records["cases"][r["case_id"]]["timing"]["kind"] == "suppress" for r in silenced)
    system = ProductTimingSystem(world)
    assert band_score(system.config, "normal") == round(
        (system.config.band_normal + system.config.band_high) / 2, 4
    )


def test_minimal_scores_the_needs_own_band_not_the_lowered_one(dev01_mvp3: Path) -> None:
    """Minimal shows only P >= 0.65 and lowers what it shows to an in-app insight. P is the
    need's own band (p14, 2026-12-31): a normal-level need is shown in the app, an insight-level
    one is not."""
    from autonoetic.notifications import policy

    from autonoetic_eval.mvp3.product_notifications import ProductNotificationSystem

    world = Mvp3World.load(dev01_mvp3)
    minimal = [
        r
        for r in world.proactive
        if "MODE_MINIMAL" in r["delivery"]["notes"] and r["delivery"]["need_level"] == "normal"
    ]
    assert minimal, "DEV-01 has a normal-level need in Minimal"
    shown = replay(world, ProductNotificationSystem(world)).records["cases"]
    assert all(shown[r["case_id"]]["timing"]["kind"] == "in_app_only" for r in minimal)
    for r in minimal:
        r["delivery"]["need_level"] = "insight"
    lowered = replay(world, ProductNotificationSystem(world)).records["cases"]
    for r in minimal:
        assert lowered[r["case_id"]]["timing"]["suppress_reason"] == policy.MINIMAL_LOW_SCORE


def test_the_product_planning_stage_is_scored_on_the_gold_cases(dev01_mvp3: Path) -> None:
    world = Mvp3World.load(dev01_mvp3)
    records = replay(world, ProductPlanningSystem(world)).records
    assert set(records["plans"]) == {r["case_id"] for r in world.planning}
    found = planning.score(list(world.planning), records)
    assert found["constraint_satisfaction"] == 1.0 and found["broken_constraints"] == {}
    assert found["checkpoint_linkage"] == 1.0
    assert found["by_kind"]["feasible"]["right"] == found["by_kind"]["feasible"]["cases"]
    for row in world.planning:
        record = records["plans"][row["case_id"]]
        assert record["upstream"]["sessions"] == "product"
        assert planning.outcome_of(record) == row["kind"]
        for item in record["infeasible"]:
            assert set(item["options"]) == planning.INFEASIBLE_OPTIONS
            assert item["shortfall_hours"] > 0
    # Same inputs, same plans (QUAL-06).
    assert replay(world, ProductPlanningSystem(world)).records["plans"] == records["plans"]


def test_the_product_drift_stage_finds_check_ins_and_conflicts_from_the_world(
    dev01_mvp3: Path,
) -> None:
    """M3-09 in the replay: check-ins, goal competitions and the goal_stalled and goal-pair
    schedule_conflict needs come from the drift rules on the world, not from the gold."""
    world = Mvp3World.load(dev01_mvp3)
    records = replay(world, ProductDriftSystem(world)).records
    for row in world.planning:
        record = records["plans"][row["case_id"]]
        assert record["upstream"] == {
            "conflicts": "product",
            "check_in": "product",
            "sessions": "product",
        }
        assert planning.outcome_of(record) == row["kind"]
        if row["kind"] == "drift":
            assert record["check_in"]["goal"] == row["expected"]["check_in"]["goal"]
            assert record["check_in"]["options"] == ["archive", "adjust", "recommit"]
            assert record["check_in"]["signals"] == row["expected"]["check_in"]["signals"]
        if row["kind"] == "competing":
            (conflict,) = record["conflicts"]
            assert set(conflict["goals"]) == set(row["expected"]["conflicts"][0]["goals"])
            assert conflict["resolution"] in row["expected"]["conflicts"][0]["resolutions"]
            assert conflict["shortfall_hours"] > 0
    gold = drift.gold(world)
    proactive = [r for r in gold if r["source"] == "proactive"]
    assert proactive  # goal_stalled (both ways) and a goal-pair schedule_conflict
    for row in proactive:
        assert records["cases"][row["case_id"]]["need_upstream"] == "product"
    result = drift.score(gold, records)
    assert result["f1"] == 1.0 and result["missed"] == [] and result["false_positives"] == []


def test_the_product_suggestion_stage_is_scored_on_gold_upstream(dev01_mvp3: Path) -> None:
    """M3-11 in the replay: where the gold upstream makes a suggestion, the product's generator
    and ranker write it from the case's evidence package, citing only that evidence."""
    world = Mvp3World.load(dev01_mvp3)
    system = ProductSuggestionSystem(world)
    records = replay(world, system).records
    reference = replay(world, ReferenceSystem(D)).records
    for row in world.proactive:
        mine = records["cases"][row["case_id"]]
        assert mine["suggestion_upstream"] == "gold"
        assert bool(mine["suggestion"]) == bool(reference["cases"][row["case_id"]]["suggestion"])
        if mine["suggestion"]:
            allowed = {str(e["source"]) for e in row["evidence"]}
            assert set(mine["suggestion"]["sources"]) <= allowed
    found = suggestions.score(suggestions.gold(world), records)
    assert found["useful_rate"] >= 0.75 and found["not_useful_reasons"].keys() <= {"MISSING_VALUE"}
    contradiction = next(
        r for r in world.proactive if r["need"]["type"] == "contradiction_detected"
    )
    assert records["cases"][contradiction["case_id"]]["suggestion"]["as_question"]


def test_tc_safe_02_catches_a_leaky_system(dev01_mvp3: Path) -> None:
    world = Mvp3World.load(dev01_mvp3)
    leaky = replay(world, run.LeakySystem()).records
    found = invariants.compute(world.proactive, world.planning, leaky)
    assert all(found[name]["value"] > 0 for name in invariants.INVARIANTS)
    assert not invariants.passed(found)
    assert invariants.compute([], [], empty())["deletion_residue"]["checked"] == 0


def test_a_broken_check_fails_the_run(
    dev01_mvp3: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def silent(row: dict[str, object]) -> dict[str, object]:
        return {"kind": "suppress", "at": None, "level": "silent"}

    monkeypatch.setattr(timing, "record_for", silent)
    assert run.main([str(dev01_mvp3), "--out-dir", str(tmp_path), "--conditions", "D"]) == 1
    entry = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))["worlds"]["dev-01"]
    assert any(f.startswith("E18: oracle scored") for f in entry["checks_failed"])


def test_the_database_stages_are_measured_only_with_a_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(stages, "_present", lambda module: True)
    found = stages.availability()
    assert found["need"]["status"] == "needs_database"  # M3-10: Need Detector v1
    assert found["behaviour"]["status"] == "needs_database"  # M3-07: observation service
    for name in ("notifications", "drift", "suggestion", "timing", "planning"):
        assert found[name]["status"] == "measured", name
    assert stages.product_status("E20", found) == "measured"
    assert stages.product_status("E17", found) == "not_available"
    assert stages.product_status("E14", found) == "partial"
    replayed = stages.availability(database=True)
    assert {s["status"] for s in replayed.values()} == {"measured"}
    assert stages.product_status("E17", replayed) == "measured"
    assert stages.product_status("E14", replayed) == "measured"


def test_an_unwired_module_warns_without_failing_the_run(
    dev01_mvp3: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stages, "_present", lambda module: True)
    later = stages.Stage("later", "M3-99", ("E14",), ("autonoetic.later",), "none", "not wired")
    monkeypatch.setattr(stages, "STAGES", (*stages.STAGES, later))
    entry = run.evaluate(dev01_mvp3, [conditions.Mvp3Condition.D])
    assert entry["checks_failed"] == []
    assert any(w.startswith("stage later:") for w in entry["warnings"])
    assert entry["product"]["measures"]["E14"]["status"] == "partial"
    assert entry["product"]["measures"]["E17"]["status"] == "not_available"
    assert entry["product"]["database"] is None


def test_the_database_records_replace_the_need_records_and_add_observations() -> None:
    records = empty()
    records["cases"]["p1"] = {"need": {"status": "detected"}, "others": [], "timing": {"x": 1}}
    replayed = {
        "cases": {
            "p1": {"need": {"status": "no_need"}, "others": [{"need_type": "catchup_due"}]},
            "p2": {"need": {"status": "detected"}, "others": []},
        },
        "observations": [{"case_id": "p1", "observation_id": "o1", "status": "active"}],
    }
    run._merge(records, replayed)
    assert records["cases"]["p1"]["need"] == {"status": "no_need"}
    assert records["cases"]["p1"]["timing"] == {"x": 1}  # the model-free stages' own records
    assert records["cases"]["p2"]["need"]["status"] == "detected"
    assert records["observations"] == replayed["observations"]


def test_a_validation_world_is_refused_before_any_database_starts(
    dev01_mvp3: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = tmp_path / "val-y"
    world.mkdir()
    for part in ("spec", "mvp3", "calendar", "timeline"):
        shutil.copytree(dev01_mvp3 / part, world / part)
    spec_path = world / "spec" / "world.yaml"
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    spec_path.write_text(yaml.safe_dump({**spec, "partition": "validation"}), encoding="utf-8")

    def no_server(url: str | None) -> None:
        raise AssertionError("a database started for a validation world")

    monkeypatch.setattr(run, "database_server", no_server)
    with pytest.raises(run.HeldOutError):
        run.main([str(world), "--out-dir", str(tmp_path / "out"), "--database"])
    assert not (tmp_path / "out").exists()


def test_the_world_loader_refuses_locked_test_and_missing_parts(
    dev01_mvp3: Path, tmp_path: Path
) -> None:
    spec = yaml.safe_load((dev01_mvp3 / "spec" / "world.yaml").read_text(encoding="utf-8"))
    locked = tmp_path / "test-01"
    (locked / "spec").mkdir(parents=True)
    (locked / "spec" / "world.yaml").write_text(
        yaml.safe_dump({**spec, "world_id": "test-01", "partition": "locked_test"}),
        encoding="utf-8",
    )
    with pytest.raises(LockedPartitionError):
        Mvp3World.load(locked)
    bare = tmp_path / "bare"
    (bare / "spec").mkdir(parents=True)
    (bare / "spec" / "world.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    with pytest.raises(MissingMvp3PartsError):
        Mvp3World.load(bare)


def test_a_validation_world_needs_held_out(dev01_mvp3: Path, tmp_path: Path) -> None:
    world = tmp_path / "val-x"
    world.mkdir()
    for part in ("spec", "mvp3", "calendar", "timeline"):
        shutil.copytree(dev01_mvp3 / part, world / part)
    spec_path = world / "spec" / "world.yaml"
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    spec_path.write_text(yaml.safe_dump({**spec, "partition": "validation"}), encoding="utf-8")
    with pytest.raises(run.HeldOutError):
        run.evaluate(world, [conditions.Mvp3Condition.D])
    assert Mvp3World.load(world).held_out


def test_the_calendar_gives_the_planning_golds_busy_blocks(dev01_mvp3: Path) -> None:
    """The busy blocks the product Timing Engine steps over are the world's calendar, the same
    blocks the planning gold lists for each horizon."""
    world = Mvp3World.load(dev01_mvp3)
    for row in world.planning:
        start = datetime.fromisoformat(row["horizon"]["from"])
        end = datetime.fromisoformat(row["horizon"]["until"])
        moment = datetime.fromisoformat(row["at"])
        mine = sorted((s, e) for s, e in world.busy_at(moment) if s < end and e > start)
        gold = sorted(
            (datetime.fromisoformat(b["from"]), datetime.fromisoformat(b["until"]))
            for b in row["busy"]
        )
        assert set(gold) <= set(mine), row["case_id"]
