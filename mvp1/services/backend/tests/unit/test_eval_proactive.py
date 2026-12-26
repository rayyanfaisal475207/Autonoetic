"""M3-20: the evaluation view's MVP 3 tiles, read from ``metrics.mvp3`` as the harness writes it
(no database)."""

from typing import Any

from autonoetic.api.routes_eval import proactive


def tile(metric: str, key: str, **overrides: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "metric": metric,
        "name": "Timing",
        "key": key,
        "label": f"{key} ({metric})",
        "comparator": ">=",
        "target": 0.7,
        "provisional": True,
        "reference": 1.0,
        "product": 0.85,
        "status": "measured",
    }
    raw.update(overrides)
    return raw


def test_a_run_without_mvp3_metrics_has_no_tiles() -> None:
    assert proactive({}) is None
    assert proactive({"e06_recall_at_10": 0.9}) is None
    assert proactive({"mvp3": "not a dict"}) is None


def test_tiles_compare_the_product_value_with_the_target() -> None:
    out = proactive(
        {
            "mvp3": {
                "tiles": [
                    tile("E18", "delivery_f1"),
                    tile("E20", "unnecessary_rate", comparator="<=", target=0.15, product=0.2),
                    tile("E17", "decision_f1", status="not_available", product=0.5),
                    tile("E20", "budget_overruns", comparator="==", target=None, product=1.0),
                    tile("E14", "score", status="partial", product=1.0, target=0.8),
                ],
                "invariants": {"cross_user_leakage": 0, "deletion_residue": 0},
                "stages": {"timing": "measured", "need": "needs_database"},
            }
        }
    )
    assert out is not None
    by_key = {t.key: t for t in out.tiles}
    assert by_key["delivery_f1"].passed is True and by_key["delivery_f1"].value == 0.85
    assert by_key["unnecessary_rate"].passed is False
    # A stage that is not built shows no product value, so no pass or fail either.
    assert by_key["decision_f1"].value is None and by_key["decision_f1"].passed is None
    assert by_key["decision_f1"].reference == 1.0
    assert by_key["budget_overruns"].passed is None  # reported, no target
    assert by_key["score"].status == "partial" and by_key["score"].passed is True
    assert out.invariants_passed is True
    assert out.stages == {"timing": "measured", "need": "needs_database"}


def test_any_nonzero_invariant_fails_tc_safe_02() -> None:
    out = proactive({"mvp3": {"tiles": [], "invariants": {"a": 0, "b": 1}, "stages": {}}})
    assert out is not None and out.invariants_passed is False and out.invariants["b"] == 1
