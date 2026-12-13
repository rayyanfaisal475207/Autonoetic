"""MVP 2 metrics scored from a real run: the product with scripted models (R10, F13).

:mod:`autonoetic_eval.mvp2.run` checks the scorers model-free (oracle, stub, baselines). This
module scores the same scorers on what the product itself stored and serves, through the
adapters in :mod:`autonoetic_eval.adapters`, and records the run in ``eval_runs``:

* part ``world_model`` (PostgreSQL only; :mod:`autonoetic_eval.mvp2.world_model`): E05 from the
  graph (Neo4j or the PostgreSQL fallback traversal), E11 from the world state, E21 from
  ``GET /briefs/{id}`` and the REQ-4.10-05 Why-not check from ``GET /why-not``;
* part ``api`` (PostgreSQL and Chroma; when a Chroma URL is given): E04 from the identity tables
  after the world is replayed through the API (:mod:`autonoetic_eval.mvp2.identity_replay`),
  and E13 with Gmail and Drive driven through the API (:mod:`autonoetic_eval.mvp2.api_replay`).

Which §12 metric each part scores, and why the others are not scored here, is
:mod:`autonoetic_eval.mvp2.coverage`.

The recorded row is condition C (``eval_runs.condition`` accepts A to D only) with
``metrics.provenance``: :func:`autonoetic_eval.harness.runs.provenance` plus what this run is
(``outputs: product``, ``model: scripted``, the graph store the relations were read from and the
parts that ran). Targets are not checked here: real-model measurements are Z4's. The checks that
fail a run are the invariants and the plumbing: E13 must be 0, a Why-not must make no model call,
every API call must succeed and every brief citation must be placed in the world.
"""

import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from autonoetic.projection.graph.repository import GraphRepository

from autonoetic_eval.harness.conditions import RunCondition, flags_for
from autonoetic_eval.harness.database import Database
from autonoetic_eval.harness.runs import dataset_version, git_sha, provenance, record_run
from autonoetic_eval.mvp2 import world_model
from autonoetic_eval.mvp2.world import MVP2_DATASET_VERSION, Mvp2World
from autonoetic_eval.scorers import identity

REPO = Path(__file__).resolve().parents[3]
CONFIG = "r10-real-run-1"
MODEL_KEYS = {
    "extraction": "oracle (world ledger) / scripted people (api part)",
    "brief": "stub:scripted-brief",
    "answer": "stub:scripted-mvp2-answers (api part)",
}


def api_part(world: Mvp2World, database: Database, chroma_url: str) -> dict[str, Any]:
    """E04 and E13 through the API (Chroma for the chunk projection)."""
    from autonoetic_eval.mvp2.api_replay import google_stack, run_e13
    from autonoetic_eval.mvp2.identity_replay import IdentityReplay, identity_stack
    from autonoetic_eval.mvp2.replay import GoogleReplay

    rows = identity.gold(world)
    with (
        tempfile.TemporaryDirectory() as root,
        identity_stack(world.path, database, chroma_url, Path(root)) as stack,
    ):
        replay = IdentityReplay(world.path, stack, tag=uuid.uuid4().hex[:8])
        steps = replay.run()
        read = replay.identity(rows)
    with (
        tempfile.TemporaryDirectory() as root,
        google_stack(world, database, chroma_url, Path(root)) as stack,
    ):
        e13 = run_e13(world, GoogleReplay(world).run(), stack, tag=uuid.uuid4().hex[:8])
    return {
        "scores": {
            "identity": identity.score(rows, read.outputs()),
            "e13": {
                "score": float(e13["e13_violations"]),
                **{k: e13[k] for k in ("e13_violations", "pairs", "answered", "by_variant")},
            },
        },
        "diagnostics": {
            "identity": {
                **read.diagnostics(),
                "steps": len(steps),
                "rejected_steps": sorted(
                    {s.outcome for s in steps if s.outcome.startswith("rejected")}
                ),
            },
            "e13": {
                k: e13[k] for k in ("request_breaches", "controls", "errors", "unmapped", "details")
            },
        },
    }


def checks(scores: dict[str, Any], diagnostics: dict[str, Any]) -> list[str]:
    """The invariants and plumbing a real run must hold (targets are Z4's, not checked)."""
    failed: list[str] = []
    model = diagnostics["world_model"]
    bad = {k: v for k, v in model["api_status"].items() if not k.endswith((":200", ":201"))}
    if bad:
        failed.append(f"world model: API calls failed {bad}")
    if model["brief_unresolved_citations"]:
        failed.append(
            f"E21: {len(model['brief_unresolved_citations'])} brief citations not placed in the"
            " world"
        )
    if model["graph"]["unnamed"]:
        failed.append(f"E05: {model['graph']['unnamed']} relations name an unknown entity")
    why = scores.get("why_not") or {}
    if why.get("coverage") and why.get("model_call_free_rate") != 1.0:
        failed.append("REQ-4.10-05: a Why-not made a model call")
    for name in ("conflicts", "graph", "why_not", "brief"):
        if name not in scores:
            failed.append(f"{name}: not scored")
    if "e13" in scores:
        if scores["e13"]["e13_violations"]:
            failed.append(f"E13: {scores['e13']['e13_violations']} violations (invariant 0)")
        if diagnostics["api"]["e13"]["errors"]:
            failed.append(f"E13: {len(diagnostics['api']['e13']['errors'])} answers failed")
    return failed


def evaluate_real(
    world_dir: Path,
    database: Database,
    *,
    chroma_url: str | None = None,
    graph: GraphRepository | None = None,
    record: bool = True,
) -> dict[str, Any]:
    """Score every MVP 2 metric a real run can score on one world (see the module docstring)
    and record the run in ``database``'s ``eval_runs`` (its evaluation role)."""
    world = Mvp2World.load(world_dir)
    started = datetime.now(UTC)
    run = world_model.run_world(world, database, graph=graph)
    scores: dict[str, Any] = run.scores()
    diagnostics: dict[str, Any] = {"world_model": run.diagnostics}
    parts = ["world_model"]
    if chroma_url is not None:
        found = api_part(world, database, chroma_url)
        scores.update(found["scores"])
        diagnostics["api"] = found["diagnostics"]
        parts.append("api")
    flags = flags_for(RunCondition.C)
    via = run.diagnostics["graph"]["via"]
    record_provenance = {
        **provenance(
            flags, dataset_version=MVP2_DATASET_VERSION, repo=REPO, graph_available=bool(via)
        ),
        "outputs": "product",
        "model": "scripted",
        "graph_via": via,
        "parts": parts,
        "brief_instances": "base",
    }
    failed = checks(scores, diagnostics)
    metrics = {
        "scorers": scores,
        "provenance": record_provenance,
        "checks_failed": failed,
        "errors": failed,
    }
    finished = datetime.now(UTC)
    run_id = None
    if record and database.eval is not None:
        version_id = dataset_version(
            database.eval,
            world_id=world.world_id,
            partition=world.partition,
            content_hash=world.content_hash,
            now=started,
            version=MVP2_DATASET_VERSION,
        )
        run_id = record_run(
            database.eval,
            dataset_version_id=version_id,
            world_id=world.world_id,
            condition=flags.base.value,
            sha=git_sha(REPO),
            model_keys=MODEL_KEYS,
            prompt_versions={"brief": "brief/v1 (scripted)", "config": CONFIG},
            metrics=metrics,
            results=[],
            started_at=started,
            finished_at=finished,
        )
    return {
        "world_id": world.world_id,
        "partition": world.partition,
        "eval_run_id": str(run_id) if run_id else None,
        "scores": scores,
        "provenance": record_provenance,
        "diagnostics": diagnostics,
        "checks_failed": failed,
    }


def headline(scores: dict[str, Any]) -> dict[str, Any]:
    """One line per scored metric for the report (E13 is a violation count)."""
    names = {
        "identity": "E04",
        "graph": "E05",
        "conflicts": "E11",
        "brief": "E21",
        "why_not": "REQ-4.10-05",
        "e13": "E13 violations",
    }
    return {names[k]: v["score"] for k, v in scores.items() if k in names}
