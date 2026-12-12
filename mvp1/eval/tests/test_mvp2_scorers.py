"""F13 scorers on DEV-01: each scores an oracle 1.0 and a stub (no output) 0, the named
baselines land in between, and partial outputs move the numbers the way each metric says."""

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import (
    conflicts,
    forgetting,
    graph,
    identity,
    longitudinal,
    rerank,
    trust,
    why_not,
)

SCORERS: list[ModuleType] = [
    identity,
    graph,
    conflicts,
    forgetting,
    longitudinal,
    rerank,
    trust,
    why_not,
]
# Rates where lower is better (the oracle's ideal is 0) or that compare with a baseline.
NOT_ONE = {
    "false_merge_rate",
    "obsolete_use_rate",
    "lift_vs_no_feedback",
    "relevance_at_5_no_feedback",
}


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


@pytest.mark.parametrize("scorer", SCORERS, ids=lambda m: m.__name__.rsplit(".", 1)[-1])
def test_oracle_scores_one_and_stub_zero(scorer: ModuleType, world: Mvp2World) -> None:
    rows = scorer.gold(world)
    assert rows, f"{scorer.METRIC}: no gold in DEV-01"
    best = scorer.score(rows, scorer.oracle(rows))
    worst = scorer.score(rows, scorer.stub(rows))
    assert best["score"] == 1.0 and worst["score"] == 0.0
    for name, value in best.items():
        if isinstance(value, float) and name not in NOT_ONE:
            assert value == 1.0, (scorer.METRIC, name)
    for name, value in worst.items():
        if isinstance(value, float) and name not in NOT_ONE:
            assert value == 0.0, (scorer.METRIC, name)


def test_identity_metrics_and_name_exact_baseline(world: Mvp2World) -> None:
    rows = identity.gold(world)
    best = identity.score(rows, identity.oracle(rows))
    assert best["false_merges"] == 0 and best["ask_band_auto_merges"] == 0
    baseline = identity.score(rows, identity.name_exact_baseline(rows))
    assert baseline["false_merges"] > 0  # name collisions merge under the name-exact rule
    assert 0 < baseline["pairwise_f1"] < 1 and baseline["false_merge_rate"] > 0.02
    # Merging the namesakes into one cluster is a false merge and lowers B-cubed precision.
    out = identity.oracle(rows)
    collision = next(r for r in rows if r["reason"] == "name_collision")
    out["clusters"][collision["b"]["mention_id"]] = out["clusters"][collision["a"]["mention_id"]]
    merged = identity.score(rows, out)
    assert merged["false_merges"] >= 1 and merged["bcubed_precision"] < 1
    # Auto-merging a personal address is counted against the ask-user band.
    out = identity.oracle(rows)
    ask = next(r for r in rows if r["band"] == "ask_user")
    out["bands"][ask["pair_id"]] = "merge"
    assert identity.score(rows, out)["ask_band_auto_merges"] == 1


def test_graph_status_validity_and_false_relations(world: Mvp2World) -> None:
    rows = graph.gold(world)
    out = graph.oracle(rows)
    former = next(r for r in out["relations"] if r["status"] == "former")
    former["status"], former["valid_to"] = "current", None  # forgot that it ended
    out["relations"].append({**out["relations"][0], "object": "someone else"})
    scored = graph.score(rows, out)
    assert scored["recall"] == 1.0 and scored["precision"] < 1.0
    assert scored["status_accuracy"] < 1.0 and scored["validity_accuracy"] < 1.0


def test_conflicts_newest_wins_baseline(world: Mvp2World) -> None:
    rows = conflicts.gold(world)
    baseline = conflicts.score(rows, conflicts.newest_wins(rows, world.learned_at))
    assert baseline["detection_recall"] == 1.0
    assert 0 < baseline["selection_accuracy"] < 1  # authority beats recency in some conflicts
    assert baseline["dispute_accuracy"] == 0.0  # newest wins never discloses a dispute
    out = conflicts.oracle(rows)
    out["conflicts"]["invented"] = {"detected": True, "selected": "x"}
    assert conflicts.score(rows, out)["detection_precision"] < 1.0


def test_forgetting_obsolete_use_and_false_premise(world: Mvp2World) -> None:
    rows = forgetting.gold(world)
    out = forgetting.oracle(rows)
    premise = next(r for r in rows if r["kind"] == "false_premise")
    out["answers"][premise["case_id"]] = {
        "answer": f"Yes, still {premise['premise']}.",
        "abstained": False,
    }
    scored = forgetting.score(rows, out)
    assert scored["obsolete_use_rate"] > 0 and scored["false_premise_correction"] < 1
    trajectory = next(r for r in rows if r["kind"] == "trajectory")
    steps = trajectory["gold_answer"].split(forgetting.ARROW)
    backwards = {"answer": " then ".join(reversed(steps)), "abstained": False}
    assert not forgetting.answer_right(trajectory, backwards)  # order matters
    vanished = next(r for r in rows if r["expected_behaviour"] == "abstain")
    assert forgetting.answer_right(vanished, {"answer": "", "abstained": True})
    assert not forgetting.answer_right(vanished, None)  # no output is wrong, even here


def test_longitudinal_recall_by_gap(world: Mvp2World) -> None:
    rows = longitudinal.gold(world)
    out = longitudinal.oracle(rows)
    out["answers"].pop(rows[0]["case_id"])
    scored = longitudinal.score(rows, out)
    assert scored["recall_rate"] == round((len(rows) - 1) / len(rows), 4)
    assert all(int(gap) >= 2 for gap in scored["recall_by_gap"])  # DS6d: two or more sessions


def test_rerank_lift_over_no_feedback(world: Mvp2World) -> None:
    rows = rerank.gold(world)
    best = rerank.score(rows, rerank.oracle(rows))
    baseline = rerank.score(rows, rerank.no_feedback(rows))
    assert baseline["score"] < best["score"] and best["lift_vs_no_feedback"] > 0.1
    assert rerank.ndcg(["a", "a"], {"a": 2, "b": 1}) == rerank.ndcg(["a"], {"a": 2, "b": 1})


def test_trust_auc_and_response_rate(world: Mvp2World) -> None:
    rows = trust.gold(world)
    assert {r["grounded"] for r in rows} == {True, False}
    everything = {"ratings": {r["item_id"]: "convincing" for r in rows}}
    assert trust.score(rows, everything)["auc"] == 0.5  # convincing about everything: no signal
    half = {"ratings": dict(list(trust.oracle(rows)["ratings"].items())[::2])}
    scored = trust.score(rows, half)
    assert 0.4 < scored["response_rate"] < 0.6 and scored["auc"] == 1.0


def test_why_not_needs_a_recorded_runner_up_and_no_model_call(world: Mvp2World) -> None:
    rows = why_not.gold(world)
    out: dict[str, Any] = why_not.oracle(rows)
    first, second = rows[0]["conflict_id"], rows[1]["conflict_id"]
    out["why_not"][first]["model_calls"] = 1
    out["why_not"][second]["runner_up"] = "a value nobody recorded"
    scored = why_not.score(rows, out)
    assert scored["coverage"] == 1.0
    assert scored["resolved_rate"] < 1 and scored["model_call_free_rate"] < 1
    assert scored["score"] == round((len(rows) - 2) / len(rows), 4)
