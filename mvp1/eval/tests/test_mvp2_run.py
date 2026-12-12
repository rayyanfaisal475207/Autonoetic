"""F13: the model-free MVP 2 run that CI schedules (replay, oracle and stub scoring, E13,
conditions) passes on DEV-01, and fails (the alert) when a check breaks."""

import json
from pathlib import Path

import pytest

from autonoetic_eval.mvp2 import permissions, run


def test_the_model_free_run_passes_on_dev01(dev01: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert run.main([str(dev01), "--out-dir", str(out)]) == 0
    document = json.loads((out / "results.json").read_text(encoding="utf-8"))
    entry = document["worlds"]["dev-01"]
    assert entry["checks_failed"] == []
    assert {s["oracle"]["score"] for s in entry["scorers"].values()} == {1.0}
    assert {s["stub"]["score"] for s in entry["scorers"].values()} == {0.0}
    assert set(entry["scorers"]) == set(run.SCORERS)
    assert entry["e13"]["gold_system"]["e13_violations"] == 0
    assert set(entry["conditions"]) == {"C", "C-graph", "C-temporal"}
    graph_off = entry["conditions"]["C-graph"]["provenance"]
    assert graph_off["graph_requested"] is False and graph_off["flags_honoured"]
    assert graph_off["dataset_version"] == entry["dataset_version"]
    assert graph_off["identity_policy_version"]
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "Checks: all passed." in report and "| brief | E21 |" in report


def test_a_broken_check_fails_the_run(
    dev01: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(permissions, "GoldSystem", permissions.LeakySystem)
    assert run.main([str(dev01), "--out-dir", str(tmp_path), "--conditions", "C"]) == 1
    document = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    failed = document["worlds"]["dev-01"]["checks_failed"]
    assert failed and all(f.startswith("E13") for f in failed)
