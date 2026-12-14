"""The tier weight after fusion and feedback (MVP2 6; implementation plan, "Retrieval plan")."""

from uuid import UUID

import pytest

from autonoetic.retrieval.retrievers import Candidate
from autonoetic.retrieval.tiers import (
    NO_TIER_WEIGHT,
    TIER_WEIGHTS,
    TierChangedPackageError,
    TierInfo,
    reorder,
    weight_of,
)


def _id(n: int) -> UUID:
    return UUID(f"0190f5c9-0000-7000-8000-{n:012d}")


def _c(kind: str, n: int, score: float) -> Candidate:
    return Candidate(kind, _id(n), "structured", n, score)  # type: ignore[arg-type]


def test_the_plan_weights() -> None:
    assert TIER_WEIGHTS == {"durable": 1.0, "possible_interest": 0.5, "temporary": 0.3}
    assert weight_of(None) == NO_TIER_WEIGHT == 1.0
    with pytest.raises(KeyError):
        weight_of("forever")


def test_all_durable_or_untiered_keeps_the_order_and_scores() -> None:
    fused = [
        _c("fact_version", 1, 0.032),
        _c("chunk", 2, 0.032),  # a tie keeps its fused order
        _c("calendar_event", 3, 0.016),
        _c("fact_version", 4, 0.015),
    ]
    out, info = reorder(fused, {str(_id(1)): "durable", str(_id(4)): "durable"})
    assert [c.id for c in out] == [c.id for c in fused]
    assert [c.score for c in out] == [c.score for c in fused]
    assert [c.rank for c in out] == [1, 2, 3, 4]
    assert info == TierInfo(weighted=0, moved=0)
    assert out[1].meta["tier"] == {"tier": None, "weight": 1.0, "score_before": 0.032}


def test_a_lower_tier_moves_an_item_down_and_records_the_weight() -> None:
    fused = [
        _c("fact_version", 1, 0.032),
        _c("chunk", 2, 0.03),
        _c("fact_version", 3, 0.02),
        _c("chunk", 4, 0.012),
    ]
    out, info = reorder(fused, {str(_id(1)): "temporary", str(_id(3)): "possible_interest"})
    # 0.032 × 0.3 = 0.0096 and 0.02 × 0.5 = 0.01 fall below the passage at 0.012.
    assert [c.id for c in out] == [_id(2), _id(4), _id(3), _id(1)]
    assert [c.score for c in out] == [0.03, 0.012, 0.01, 0.0096]
    assert [c.rank for c in out] == [1, 2, 3, 4]
    first = next(c for c in out if c.id == _id(1))
    assert first.meta["tier"] == {"tier": "temporary", "weight": 0.3, "score_before": 0.032}
    assert first.score == round(0.032 * 0.3, 6)
    assert info == TierInfo(weighted=2, moved=3)


def test_it_never_changes_what_is_in_the_package() -> None:
    fused = [_c("fact_version", n, 0.03 - n / 1000) for n in range(1, 8)]
    names = list(TIER_WEIGHTS)
    tiers = {str(_id(n)): names[n % len(names)] for n in range(1, 8)}
    out, _ = reorder(fused, tiers)
    assert sorted(c.id for c in out) == sorted(c.id for c in fused)
    assert [c.rank for c in out] == list(range(1, 8))
    assert [c.score for c in out] == sorted((c.score for c in out), reverse=True)


def test_the_set_check_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    import autonoetic.retrieval.tiers as tiers_module

    def dropping(c: Candidate, **changes: object) -> Candidate:
        return Candidate("chunk", _id(99), c.retriever, 1, 0.0)

    monkeypatch.setattr(tiers_module, "replace", dropping)
    with pytest.raises(TierChangedPackageError):
        reorder([_c("chunk", 1, 0.03)], {})
