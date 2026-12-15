"""Record runs in ``dataset_versions``, ``eval_runs`` and ``eval_case_results`` (eval role)."""

import json
import os
import subprocess  # noqa: S404 - only to read the current git commit
import uuid
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import Engine, text

from autonoetic_eval.harness.conditions import ConditionFlags

DATASET_VERSION = "datasets-mvp1-v0.1.0-dev.3"  # untagged until the DS1 audit (datasets/CHANGELOG)
CONFIG_VERSION = "f10-skeleton-1"
# The identity policy before MVP2 1 lands: MVP 1's exact-name match (resolve_entity).
NO_IDENTITY_POLICY = "none:mvp1-exact-match"


def git_sha(repo: Path) -> str:
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        result = subprocess.run(  # noqa: S603 - fixed command, no user input
            ["git", "rev-parse", "HEAD"],  # noqa: S607 - git from PATH
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip()


def identity_policy_version(repo: Path) -> str:
    """The identity policy a run used: ``config/identity/policy-v<N>.yaml`` (MVP2 1), its
    ``policy_version`` (or ``version``) field, else the file's name; the newest file wins."""
    folder = repo / "config" / "identity"
    found = sorted(
        folder.glob("policy-v*.yaml"),
        key=lambda p: int("".join(ch for ch in p.stem.rsplit("-v", 1)[-1] if ch.isdigit()) or 0),
    )
    if not found:
        return NO_IDENTITY_POLICY
    data = yaml.safe_load(found[-1].read_text(encoding="utf-8")) or {}
    version = data.get("policy_version") or data.get("version") if isinstance(data, dict) else None
    return str(version or found[-1].stem)


def _recorded(switches: Sequence[dict[str, bool] | None], key: str) -> bool | None:
    """One switch across a run's answers: on or off everywhere, else None (mixed). An answer
    that recorded no switch ran before MVP2 6, with everything on."""
    values = {bool((s or {}).get(key, True)) for s in switches}
    return values.pop() if len(values) == 1 else None


def provenance(
    flags: ConditionFlags,
    *,
    dataset_version: str,
    repo: Path,
    graph_available: bool = False,
    temporal_switch: bool = False,
    reference: bool = False,
    recorded: Sequence[dict[str, bool] | None] | None = None,
) -> dict[str, Any]:
    """What an ``eval_runs`` row records about its run besides the base condition, in
    ``metrics.provenance`` (no migration in F13: ``eval_runs.condition`` accepts A to D only).

    ``graph_enabled`` and ``temporal_enabled`` are what the system really did. Since MVP2 6
    every answer run records its switches (``recorded``: the trace's ``switches`` of each
    answer), and they are read from there. Without them, ``graph_available`` says whether the
    stack has a graph retriever at all and ``temporal_switch`` whether temporal memory can be
    switched off. A reference system (``reference=True``, the model-free run) does exactly
    what the flags ask. ``flags_honoured`` is false when a requested ablation was not applied
    (C asks for the graph, C−temporal for temporal memory off) or the answers disagree."""
    if reference:
        graph, temporal = flags.graph, flags.temporal
    elif recorded:
        graph = None if flags.graph is None else _recorded(recorded, "graph")
        temporal = None if flags.temporal is None else _recorded(recorded, "temporal")
    else:
        graph = None if flags.graph is None else bool(flags.graph and graph_available)
        temporal = None if flags.temporal is None else (flags.temporal if temporal_switch else True)
    honoured = (flags.graph is None or graph == flags.graph) and (
        flags.temporal is None or temporal == flags.temporal
    )
    return {
        "run_condition": flags.run_condition.value,
        "base_condition": flags.base.value,
        "ablation": flags.ablation,
        "dataset_version": dataset_version,
        "graph_requested": flags.graph,
        "graph_enabled": graph,
        "temporal_requested": flags.temporal,
        "temporal_enabled": temporal,
        "flags_honoured": honoured,
        "identity_policy_version": identity_policy_version(repo),
    }


def dataset_version(
    engine: Engine,
    *,
    world_id: str,
    partition: str,
    content_hash: str,
    now: datetime,
    version: str = DATASET_VERSION,
) -> uuid.UUID:
    """The ``dataset_versions`` row of a world (made once); ``version`` is the dataset
    release the run reads (MVP 2 runs pass ``MVP2_DATASET_VERSION``)."""
    dataset = "worlds_val" if partition == "validation" else "worlds_dev"
    with engine.begin() as conn:
        found = conn.execute(
            text(
                "SELECT id FROM dataset_versions"
                " WHERE dataset = :d AND version = :v AND content_hash = :h"
            ),
            {"d": dataset, "v": version, "h": content_hash},
        ).scalar()
        if found is not None:
            return uuid.UUID(str(found))
        new_id = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO dataset_versions (id, dataset, version, partition, world_ids,"
                " content_hash, created_at) VALUES (:i, :d, :v, :p, :w, :h, :t)"
            ),
            {
                "i": new_id,
                "d": dataset,
                "v": version,
                "p": partition,
                "w": [world_id],
                "h": content_hash,
                "t": now,
            },
        )
        return new_id


def record_run(
    engine: Engine,
    *,
    dataset_version_id: uuid.UUID,
    world_id: str,
    condition: str,
    sha: str,
    model_keys: dict[str, Any],
    prompt_versions: dict[str, Any],
    metrics: dict[str, Any],
    results: list[dict[str, Any]],
    started_at: datetime,
    finished_at: datetime,
) -> uuid.UUID:
    run_id = uuid.uuid4()
    status = "failed" if metrics.get("errors") else "succeeded"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO eval_runs (id, dataset_version_id, world_id, condition,"
                " config_version,"
                " git_sha, model_keys, prompt_versions, status, metrics, started_at, finished_at)"
                " VALUES (:i, :d, :w, :c, :cv, :g, CAST(:m AS jsonb), CAST(:p AS jsonb), :s,"
                " CAST(:x AS jsonb), :st, :ft)"
            ),
            {
                "i": run_id,
                "d": dataset_version_id,
                "w": world_id,
                "c": condition,
                "cv": CONFIG_VERSION,
                "g": sha,
                "m": json.dumps(model_keys),
                "p": json.dumps(prompt_versions),
                "s": status,
                "x": json.dumps(metrics),
                "st": started_at,
                "ft": finished_at,
            },
        )
        for row in results:
            conn.execute(
                text(
                    "INSERT INTO eval_case_results (eval_run_id, case_id, user_id, output_ref,"
                    " auto_scores, latency_ms, error, run_id) VALUES (:r, :c, :u,"
                    " CAST(:o AS jsonb), CAST(:a AS jsonb), :l, :e, :run)"
                ),
                {
                    "r": run_id,
                    "c": row["case_id"],
                    "u": row["user_id"],
                    "o": json.dumps(row["output"]),
                    "a": json.dumps(row["scores"]),
                    "l": row["latency_ms"],
                    "e": row["error"],
                    "run": row["output"].get("run_id"),
                },
            )
    return run_id
