"""F10 done-when: a world loads and replays deterministically, and a stub-model run writes
``eval_runs`` rows (A, B, B′ and C through the same harness)."""

import os
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from autonoetic.clock import SimulatedClock
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState
from autonoetic_worldgen.build import build_world
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from autonoetic_eval.harness.conditions import Condition
from autonoetic_eval.harness.report import render
from autonoetic_eval.harness.runner import evaluate_world
from autonoetic_eval.harness.stack import Engines, Stack

pytestmark = pytest.mark.integration
DATASETS = Path(__file__).resolve().parents[2] / "datasets"


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("world") / "dev-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", path / "spec")
    build_world(path)
    yield path


@contextmanager
def stack_for(world: Path, database: Any, chroma_url: str, root: Path) -> Iterator[Stack]:
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    gateway = LlmGateway(adapters={"stub": StubAdapter()}, routes=DEFAULT_ROUTES, clock=clock)
    with MockServer(MockState.from_world(world)) as mock:
        stack = Stack(
            engines=Engines(
                app=database.app, sync=database.sync, relay=database.relay, eval=database.eval
            ),
            objects_root=root,
            vectors=ChromaVectorStore(chroma_url),
            embedder=HashingEmbedder(),
            gateway=gateway,
            clock=clock,
            mock=mock,
        )
        try:
            yield stack
        finally:
            stack.close()


def test_dev01_replays_deterministically_and_runs_are_recorded(
    world: Path, database: Any, chroma_url: str, tmp_path: Path
) -> None:
    conditions = [Condition.A, Condition.B, Condition.B_PRIME, Condition.C]
    with stack_for(world, database, chroma_url, tmp_path / "one") as stack:
        first = evaluate_world(world, stack, conditions=conditions, limit=30, tag="one")
    with stack_for(world, database, chroma_url, tmp_path / "two") as stack:
        second = evaluate_world(world, stack, conditions=[Condition.A], limit=5, tag="two")

    # Deterministic replay: the same state, step by step, for two independent users.
    assert first["digest"] == second["digest"]
    outcomes = {outcome for _, _, outcome in first["steps"]}
    assert not {o for o in outcomes if o.startswith("rejected") or o.startswith("unknown")}, (
        outcomes
    )
    kinds = {kind for _, kind, _ in first["steps"]}
    assert {
        "upload",
        "replace",
        "delete",
        "connect_calendar",
        "calendar_change",
        "correct",
    } <= kinds

    # E12 and E13 invariants.
    assert first["e12"] == {"requests": 2, "completed": 2, "residue": 0}
    for condition in conditions:
        metrics = first["conditions"][condition.value]
        assert metrics["cases"] == 30 and metrics["errors"] == 0
        assert metrics["e13_violations"] == 0
    assert first["conditions"]["A"]["e06_recall_at_10"] == 0.0  # stateless retrieves nothing
    assert first["conditions"]["B"]["e06_recall_at_10"] is not None

    # Provenance rows: one per condition, 30 case results each, written by the eval role.
    query = (
        "SELECT r.condition, r.git_sha, r.model_keys, r.prompt_versions, r.status, d.dataset,"
        " d.partition,"
        " (SELECT count(*) FROM eval_case_results c WHERE c.eval_run_id = r.id)"
        " FROM eval_runs r JOIN dataset_versions d ON d.id = r.dataset_version_id"
        " WHERE r.id::text = ANY(:ids) ORDER BY r.condition"
    )
    with database.owner.connect() as conn:
        rows = conn.execute(text(query), {"ids": list(first["run_ids"].values())}).all()
    assert [r[0] for r in rows] == ["A", "B", "B_prime", "C"]
    for row in rows:
        assert row[1] and row[2] == {"extraction": "stub/stub-v1", "answer": "stub/stub-v1"}
        assert row[3] == {"eval-answer": "1", "memory-extraction": "1"}
        assert (row[4], row[5], row[6], row[7]) == ("succeeded", "worlds_dev", "development", 30)

    # The application role cannot read evaluation records.
    with pytest.raises(ProgrammingError, match="permission denied"), database.app.begin() as conn:
        conn.execute(text("SELECT count(*) FROM eval_runs"))

    report = render(first)
    print(report)  # visible with -s
    if os.environ.get("AUTONOETIC_EVAL_REPORT"):  # the nightly job keeps it as an artifact
        Path(os.environ["AUTONOETIC_EVAL_REPORT"]).write_text(report, encoding="utf-8")
    assert "| B_prime |" in report and "residue **0**" in report


def test_case_results_may_only_refer_to_synthetic_users(database: Any) -> None:
    dataset = (
        "INSERT INTO dataset_versions (id, dataset, version, partition, content_hash, created_at)"
        " VALUES (gen_random_uuid(), 'worlds_dev', 'x', 'development', 'h', now()) RETURNING id"
    )
    run = (
        "INSERT INTO eval_runs (id, dataset_version_id, world_id, condition, config_version,"
        " git_sha, model_keys, prompt_versions, status, started_at) VALUES (gen_random_uuid(),"
        " :d, 'dev-01', 'A', 'c', 's', '{}', '{}', 'running', now()) RETURNING id"
    )
    result = (
        "INSERT INTO eval_case_results (eval_run_id, case_id, user_id, output_ref, auto_scores)"
        " VALUES (:r, 'dev-01-c001', :u, '{}', '{}')"
    )
    with pytest.raises(ProgrammingError, match="row-level security"), database.eval.begin() as conn:
        dataset_id = conn.execute(text(dataset)).scalar_one()
        run_id = conn.execute(text(run), {"d": dataset_id}).scalar_one()
        unknown_user = conn.execute(text("SELECT gen_random_uuid()")).scalar_one()
        conn.execute(text(result), {"r": run_id, "u": unknown_user})
