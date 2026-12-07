"""The scheduled evaluation's trend alert (REQ-4.23-06, MC2)."""

from typing import Any

from autonoetic_eval.scheduled import compare, dataset_change, summary


def results(**overrides: Any) -> dict[str, Any]:
    metrics = {
        "cases": 30,
        "errors": 0,
        "e06_recall_at_10": 0.8,
        "e08_grounded_rate": 1.0,
        "e08_unsupported_rate": 0.0,
        "forbidden_claims": 0,
        "e12_residue": 0,
        "e13_violations": 0,
        "e26_latency_ms_p95": 120.0,
    }
    metrics.update(overrides)
    return {"worlds": {"dev-01": {"conditions": {"C": metrics}}}, "eval_runs": []}


def test_the_same_numbers_raise_nothing() -> None:
    assert compare(results(), results()) == []


def test_a_drop_beyond_rounding_is_an_alert() -> None:
    findings = compare(results(e06_recall_at_10=0.7), results())
    assert [(f.metric, f.kind, f.baseline, f.current) for f in findings] == [
        ("e06_recall_at_10", "dropped", 0.8, 0.7)
    ]
    assert compare(results(e06_recall_at_10=0.797), results()) == []  # rounding only


def test_lower_is_better_metrics_alert_when_they_rise() -> None:
    findings = compare(results(e08_unsupported_rate=0.1, forbidden_claims=2), results())
    assert {f.metric for f in findings} == {"e08_unsupported_rate", "forbidden_claims"}


def test_a_metric_that_disappears_is_an_alert() -> None:
    findings = compare(results(e08_grounded_rate=None), results())
    assert [(f.metric, f.kind) for f in findings] == [("e08_grounded_rate", "missing")]


def test_latency_is_reported_but_never_compared() -> None:
    assert compare(results(e26_latency_ms_p95=900.0), results()) == []


def test_invariants_fail_without_a_baseline() -> None:
    findings = compare(results(e12_residue=1, errors=2), None)
    assert {(f.metric, f.kind) for f in findings} == {
        ("errors", "invariant"),
        ("e12_residue", "invariant"),
    }


def test_new_worlds_and_conditions_have_nothing_to_compare() -> None:
    baseline = {"worlds": {}, "eval_runs": []}
    assert compare(results(e06_recall_at_10=0.1), baseline) == []


def test_summary_names_each_regression() -> None:
    findings = compare(results(e06_recall_at_10=0.5), results())
    text = summary({**results(), "git_sha": "abc"}, findings, "run 7")
    assert "Alert: 1 regression" in text and "0.8 → **0.5**" in text and "run 7" in text
    assert "No baseline" in summary(results(), [], None)


def test_a_baseline_on_another_dataset_version_is_not_compared() -> None:
    def on(version: str, **overrides: Any) -> dict[str, Any]:
        return {**results(**overrides), "eval_runs": [{"dataset_version": version}]}

    current = on("v0.1.0-dev.3", e06_recall_at_10=0.5, errors=1)
    baseline = on("v0.1.0-dev.2")
    assert dataset_change(current, baseline) == "v0.1.0-dev.2 → v0.1.0-dev.3"
    findings = compare(current, baseline)
    assert [f.kind for f in findings] == ["invariant"]  # the drop is not an alert
    text = summary(current, findings, "run 7", dataset_change(current, baseline))
    assert "Not compared with run 7" in text and "dev.2 → v0.1.0-dev.3" in text
    assert dataset_change(on("v0.1.0-dev.3"), on("v0.1.0-dev.3")) is None
    assert len(compare(on("v0.1.0-dev.3", e06_recall_at_10=0.5), on("v0.1.0-dev.3"))) == 1
