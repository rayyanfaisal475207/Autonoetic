"""E15 through the product's feedback reranker (MVP2 10, R9), model-free: the DS6e pairs of
DEV-01 with the no-feedback baseline's lists and the stub embedder. The real-stack run (the
product's fused lists and embedder) is Z4's."""

from pathlib import Path
from typing import Any

import pytest

from autonoetic_eval.adapters.rerank import (
    SHOWN,
    baseline_retrieve,
    gold_feedback,
    read_rerank,
    score_rerank,
)
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import rerank


def _row(pair: str, at: str, first: dict[str, int], second: dict[str, int]) -> dict[str, Any]:
    def items(grades: dict[str, int]) -> list[dict[str, Any]]:
        return [{"item_id": k, "relevance": v} for k, v in grades.items()]

    return {
        "pair_id": pair,
        "query": "When is the FYP proposal due?",
        "first": {"at": at, "items": items(first)},
        "second": {"at": at, "items": items(second)},
    }


# The deadline moved: doc@1 stated the old date, doc@2 states the new one.
MOVED = _row(
    "w-k001",
    "2026-03-01T09:00:00+00:00",
    {"doc@1": 2, "mail-a": 2, "mail-b": 0},
    {"doc@1": 1, "mail-a": 1, "mail-b": 0, "doc@2": 2},
)


def test_feedback_on_the_first_answer_lifts_the_current_item() -> None:
    read = read_rerank([MOVED])
    second = read.outputs()["rankings"]["w-k001"]["second"]
    assert second[0] == "doc@2"  # the item stating the new date now leads
    assert sorted(second) == sorted(["doc@1", "mail-a", "mail-b", "doc@2"])  # only reordered
    assert read.ratings == 3 and read.adjusted == 3 and read.signatures == 1
    scored = score_rerank([MOVED], read)
    baseline = rerank.score([MOVED], rerank.no_feedback([MOVED]))
    assert scored["relevance_at_5_second"] > baseline["relevance_at_5_second"]
    assert scored["lift_vs_no_feedback"] > 0.1


def test_without_feedback_the_ranking_is_the_baseline() -> None:
    read = read_rerank([MOVED], policy=lambda row, shown: {})
    assert read.outputs() == rerank.no_feedback([MOVED])
    assert score_rerank([MOVED], read)["lift_vs_no_feedback"] == 0.0
    assert read.ratings == read.adjusted == 0


def test_the_simulated_user_rates_only_what_was_shown() -> None:
    shown = [item for item, _ in baseline_retrieve([MOVED])(MOVED, "first")][:SHOWN]
    labels = gold_feedback(MOVED, shown)
    assert set(labels) <= set(shown) and set(labels.values()) == {"not_relevant"}
    assert "doc@2" not in labels


def test_the_simulated_user_rates_an_item_that_still_holds_the_value_relevant() -> None:
    """Team decision of 2026-12-23: the user rates both ways, so feedback can also promote."""
    kept = _row(
        "w-k002",
        "2026-03-01T09:00:00+00:00",
        {"doc@1": 2, "mail-a": 2, "mail-b": 0},
        {"doc@1": 1, "mail-a": 2, "mail-b": 0, "doc@2": 2},
    )
    labels = gold_feedback(kept, ["doc@1", "mail-a", "mail-b"])
    assert labels == {"doc@1": "not_relevant", "mail-a": "relevant", "mail-b": "not_relevant"}


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


def test_e15_on_dev01_through_the_product_reranker(world: Mvp2World) -> None:
    rows = rerank.gold(world)
    read = read_rerank(rows)
    scored = score_rerank(rows, read)
    baseline = rerank.score(rows, rerank.no_feedback(rows))
    assert scored["pairs"] == len(rows) > 0
    assert scored["relevance_at_5_second"] >= baseline["relevance_at_5_second"]
    assert scored["lift_vs_no_feedback"] > 0
    assert scored["items_moved_by_feedback"] > 0
    # The reranker only reorders: each second ranking holds the baseline's items exactly.
    reference = rerank.no_feedback(rows)["rankings"]
    for pair, ranked in read.outputs()["rankings"].items():
        assert sorted(ranked["second"]) == sorted(reference[pair]["second"])
        assert ranked["first"] == reference[pair]["first"]
    print(
        f"E15 DEV-01 (model-free): relevance@5 {scored['relevance_at_5_second']} vs"
        f" no feedback {baseline['relevance_at_5_second']}, lift {scored['lift_vs_no_feedback']}"
    )
