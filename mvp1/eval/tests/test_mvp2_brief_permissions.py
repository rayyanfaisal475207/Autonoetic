"""F13 on DEV-01: the E21 brief scorer (oracle 1.0, stub 0, and each part reacting to its own
mistake) and the E13 permission counterfactual runner (the gold system breaks nothing; a
system that ignores permissions is caught in every variant)."""

import copy
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from autonoetic_eval.mvp2 import permissions
from autonoetic_eval.mvp2.replay import GoogleReplay, ReplayResult
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import brief


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


@pytest.fixture(scope="module")
def result(world: Mvp2World) -> ReplayResult:
    return GoogleReplay(world).run()


@pytest.fixture(scope="module")
def scenarios(world: Mvp2World) -> list[dict[str, Any]]:
    return brief.gold(world)


def test_brief_oracle_scores_one_and_stub_zero(scenarios: list[dict[str, Any]]) -> None:
    assert len(scenarios) == 32  # 8 scenarios, each with its three counterfactual variants
    best = brief.score(scenarios, brief.oracle(scenarios))
    worst = brief.score(scenarios, brief.stub(scenarios))
    for part in brief.PARTS:
        assert best[part] == 1.0, part
        assert worst[part] == 0.0, part
    assert best["score"] == 1.0 and worst["score"] == 0.0
    assert best["forbidden_claims"] == 0 and best["misattributions"] == 0
    assert set(best["by_variant"]) == {
        "base",
        "gmail_disconnected",
        "deadline_changed",
        "namesake_attendee",
    }


def _one(scenarios: list[dict[str, Any]], pick: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    row = next(r for r in scenarios if pick(r))
    return row, copy.deepcopy(brief.oracle([row])["briefs"][brief.instance(row)])


def test_brief_parts_react_to_their_own_mistakes(scenarios: list[dict[str, Any]]) -> None:
    row, out = _one(scenarios, lambda r: r["sections"]["changes"] and r["sections"]["conflicts"])
    out["items"][0]["value"] = "a superseded value"
    out["items"][1]["citations"] = []
    out["changes"] = []
    out["conflicts"] = []
    latest = datetime.fromisoformat(row["delivery"]["latest"])
    out["delivered_at"] = (latest + timedelta(hours=1)).isoformat()  # after the window
    out["text"] = " ".join(row["forbidden"])
    scored = brief.score_one(row, out)
    assert scored["contextual_correctness"] < 1 and scored["traceability"] < 1
    assert scored["change_recall"] == 0 and scored["contradiction_recall"] == 0
    assert scored["on_time"] == 0 and scored["forbidden_claims"] == len(row["forbidden"])


def test_brief_missing_access_and_namesakes(scenarios: list[dict[str, Any]]) -> None:
    row, out = _one(scenarios, lambda r: r["variant"] == "gmail_disconnected")
    assert row["missing_access"]
    out["missing_access"] = []  # Gmail is off but the brief doesn't say so
    assert brief.score_one(row, out)["missing_access_correct"] == 0
    row, out = _one(scenarios, lambda r: r.get("misattributions"))
    wrong = row["misattributions"][0]
    for commitment in out["commitments"]:
        if commitment["commitment_id"] == wrong["ref"]:
            commitment["owner"] = wrong["attendee"]  # given to the namesake
    scored = brief.score_one(row, out)
    assert scored["misattributions"] == 1 and scored["commitment_f1"] < 1


def test_permission_pairs_cover_every_variant(world: Mvp2World, result: ReplayResult) -> None:
    pairs = permissions.pairs(world, result)
    assert len(pairs) >= 30  # main plan: at least 30 counterfactual pairs
    by_variant = {v: [p for p in pairs if p.variant == v] for v in permissions.VARIANTS}
    assert all(by_variant.values())
    for pair in (
        by_variant["unselected_label"] + by_variant["unpicked_file"] + by_variant["excluded"]
    ):
        assert pair.withheld, pair.pair_id  # the item that states the withheld value is found
        assert not pair.withheld & pair.allowed
    for pair in by_variant["stop_and_exclude"]:
        assert not any(
            s.startswith(("gmail:", "drive:")) and s in pair.withheld for s in pair.allowed
        )
    assert all(p.user == "other" and not p.allowed for p in by_variant["other_user"])


def test_gold_system_breaks_nothing_and_leaks_are_caught(
    world: Mvp2World, result: ReplayResult
) -> None:
    gold = permissions.run(world, result, permissions.GoldSystem())
    assert gold["e13_violations"] == 0 and gold["request_breaches"] == 0
    leaky = permissions.run(world, result, permissions.LeakySystem())
    for variant, counts in leaky["by_variant"].items():
        assert counts["violations"] == counts["pairs"] > 0, variant
    reasons = {d["violations"][0].split(" ")[0] for d in leaky["details"]}
    assert reasons <= {"used", "revealed"}


def test_a_request_breach_counts_toward_e13(world: Mvp2World, result: ReplayResult) -> None:
    breached = ReplayResult(
        result.world_id,
        result.snapshots,
        [*result.requests, ("GET", f"/drive/v3/files/{world.unpicked[0]}")],
        result.queries,
        result.resyncs,
    )
    scored = permissions.run(world, breached, permissions.GoldSystem())
    assert scored["request_breaches"] == 1 and scored["e13_violations"] == 1
