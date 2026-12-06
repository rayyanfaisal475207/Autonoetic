"""Record runs in ``dataset_versions``, ``eval_runs`` and ``eval_case_results`` (eval role)."""

import json
import os
import subprocess  # noqa: S404 - only to read the current git commit
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text

DATASET_VERSION = "datasets-mvp1-v0.1.0-dev.2"  # untagged until the DS1 audit (datasets/CHANGELOG)
CONFIG_VERSION = "f10-skeleton-1"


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


def dataset_version(
    engine: Engine, *, world_id: str, partition: str, content_hash: str, now: datetime
) -> uuid.UUID:
    dataset = "worlds_val" if partition == "validation" else "worlds_dev"
    with engine.begin() as conn:
        found = conn.execute(
            text(
                "SELECT id FROM dataset_versions"
                " WHERE dataset = :d AND version = :v AND content_hash = :h"
            ),
            {"d": dataset, "v": DATASET_VERSION, "h": content_hash},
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
                "v": DATASET_VERSION,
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
