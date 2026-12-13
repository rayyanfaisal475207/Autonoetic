"""R10 on DEV-01: the MVP 2 metrics scored from a real run (the product with scripted models),
through the scorer adapters, and the run recorded in ``eval_runs`` with ``metrics.provenance``.

PostgreSQL only (the ``world_model`` part): the graph is read through the PostgreSQL fallback
traversal, so no Neo4j container is started. E04 and E13 through the API (the ``api`` part, with
Chroma) have their own integration tests (``test_mvp2_identity_replay.py``,
``test_mvp2_api_replay.py``)."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from autonoetic_eval.harness.database import Database
from autonoetic_eval.mvp2 import coverage, real_run, run
from autonoetic_eval.mvp2.world import MVP2_DATASET_VERSION

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def real(dev01: Path, database: Database) -> dict[str, Any]:
    return real_run.evaluate_real(dev01, database)


def test_every_world_model_metric_is_scored_from_the_product(real: dict[str, Any]) -> None:
    scores = real["scores"]
    print("R10 real run:", json.dumps(real_run.headline(scores)))  # for the evidence
    assert set(scores) == coverage.real_run_outputs("world_model")
    assert real["checks_failed"] == []
    diagnostics = real["diagnostics"]["world_model"]
    # E05: relations and commitments read from the graph through the fallback traversal.
    assert real["provenance"]["graph_via"] == ["postgres"]
    assert diagnostics["graph"]["unreached"] == 0 and diagnostics["graph"]["unnamed"] == 0
    assert scores["graph"]["predicted"] > 0 and scores["graph"]["f1"] > 0
    # Why-not through GET /why-not: every settled conflict asked, never a model call.
    assert diagnostics["why_not_asked"] == scores["why_not"]["conflicts"] > 0
    assert scores["why_not"]["coverage"] > 0
    assert scores["why_not"]["model_call_free_rate"] == 1.0
    # E21 through POST and GET /briefs: every base scenario briefed, every citation placed.
    assert diagnostics["briefs"] == scores["brief"]["scenarios"] > 0
    assert diagnostics["brief_unresolved_citations"] == []
    assert scores["brief"]["on_time"] == 1.0
    assert 0 < scores["brief"]["traceability"] <= 1
    # E11 from the product's world state.
    assert scores["conflicts"]["detection_recall"] > 0
    assert diagnostics["commitments_never_stated"] == 0


def test_the_run_is_recorded_in_eval_runs_with_its_provenance(
    real: dict[str, Any], database: Database
) -> None:
    assert real["eval_run_id"]
    with database.owner.connect() as conn:
        row = conn.execute(
            text(
                "SELECT r.condition, r.status, r.world_id, r.metrics, d.version"
                " FROM eval_runs r JOIN dataset_versions d ON d.id = r.dataset_version_id"
                " WHERE r.id = :i"
            ),
            {"i": real["eval_run_id"]},
        ).one()
    condition, status, world_id, metrics, version = row
    assert (condition, status, world_id) == ("C", "succeeded", "dev-01")
    assert version == MVP2_DATASET_VERSION
    recorded = metrics["provenance"]
    assert recorded["run_condition"] == "C" and recorded["base_condition"] == "C"
    assert recorded["dataset_version"] == MVP2_DATASET_VERSION
    assert recorded["outputs"] == "product" and recorded["model"] == "scripted"
    assert recorded["graph_via"] == ["postgres"] and recorded["parts"] == ["world_model"]
    assert recorded["graph_requested"] is True and recorded["graph_enabled"] is True
    assert recorded["flags_honoured"] is True
    assert recorded["identity_policy_version"].startswith("identity-policy")
    assert recorded == real["provenance"]
    assert metrics["scorers"] == json.loads(json.dumps(real["scores"]))
    assert metrics["checks_failed"] == []


def test_the_runner_scores_a_real_run_with_server(
    dev01: Path,
    server_owner_url: str,
    database: Database,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A fresh database resets the server-wide login roles' passwords, which would break the
    # session's ``database`` for the tests after this one: the runner gets the session's.
    @contextmanager
    def session_database(url: str, *, prefix: str) -> Iterator[Database]:
        assert url == server_owner_url and prefix == "autonoetic_r10"
        yield database

    monkeypatch.setattr(run, "fresh_database", session_database)
    out = tmp_path / "out"
    code = run.main(
        [str(dev01), "--out-dir", str(out), "--conditions", "C"]
        + [
            "--server",
            server_owner_url,
        ]
    )
    document = json.loads((out / "results.json").read_text(encoding="utf-8"))
    entry = document["worlds"]["dev-01"]
    assert entry["checks_failed"] == [] and code == 0
    assert set(entry["real_run"]["scores"]) == coverage.real_run_outputs("world_model")
    assert entry["real_run"]["eval_run_id"]
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "Real run (product outputs, scripted models; parts world_model" in report
    assert "| E05 |" in report and "| REQ-4.10-05 |" in report
