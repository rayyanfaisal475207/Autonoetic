"""Evaluate a world: replay its timeline and answer each case, under each condition, at the
case's own step. Records one ``eval_runs`` row per condition with its case results."""

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from autonoetic.answers.generate import PROMPT_ID, PROMPT_VERSION

from autonoetic_eval.harness.cases import load_cases, subset
from autonoetic_eval.harness.conditions import Condition, answer
from autonoetic_eval.harness.replay import WorldReplay
from autonoetic_eval.harness.runs import dataset_version, git_sha, record_run
from autonoetic_eval.harness.scoring import aggregate, score_case
from autonoetic_eval.harness.stack import Stack

REPO = Path(__file__).resolve().parents[3]


def evaluate_world(
    world: Path,
    stack: Stack,
    *,
    conditions: list[Condition],
    limit: int | None = None,
    tag: str,
) -> dict[str, Any]:
    cases = subset(load_cases(world), limit)
    by_step: dict[int, list[Any]] = defaultdict(list)
    for case in cases:
        by_step[case.time_point].append(case)
    replay = WorldReplay(world, stack, tag=tag)
    user_id = replay.start()
    started = stack.clock.now()
    unselected = {calendar for calendar, chosen in replay.selection.items() if not chosen}
    results: dict[Condition, list[dict[str, Any]]] = {c: [] for c in conditions}

    chat = replay.client.post("/api/v1/chat/sessions", json={"title": f"eval {replay.world_id}"})
    chat_id = str(chat.json()["id"])
    for step in replay.timeline:
        replay.apply(step)
        for case in by_step.get(int(step["step"]), []):
            for condition in conditions:
                out = answer(condition, stack, replay.client, chat_id, user_id, case.question)
                scores = score_case(case, out, items=replay.items, unselected=unselected)
                results[condition].append(
                    {
                        "case_id": case.case_id,
                        "user_id": user_id,
                        "output": out.as_json(),
                        "scores": scores,
                        "latency_ms": round(out.latency_ms, 3),
                        "error": out.error,
                    }
                )

    e12 = replay.deletion_residue()
    digest = replay.digest()
    finished: datetime = stack.clock.now()
    routes = stack.gateway.routes
    model_keys = {
        name: f"{routes[name].adapter}/{routes[name].model}" for name in ("extraction", "answer")
    }
    prompt_versions = {PROMPT_ID: PROMPT_VERSION, "memory-extraction": "1"}
    sha = git_sha(REPO)
    evaluation: dict[str, Any] = {
        "world_id": replay.world_id,
        "git_sha": sha,
        "model_keys": model_keys,
        "prompt_versions": prompt_versions,
        "case_count": len(cases),
        "digest": digest,
        "e12": e12,
        "steps": [(r.step, r.kind, r.outcome) for r in replay.results],
        "conditions": {},
        "run_ids": {},
    }
    manifest = json.loads((world / "manifest.json").read_text(encoding="utf-8"))
    dataset_id = None
    if stack.engines.eval is not None:
        dataset_id = dataset_version(
            stack.engines.eval,
            world_id=replay.world_id,
            partition=str(replay.spec["partition"]),
            content_hash=str(manifest["spec_sha256"]),
            now=finished,
        )
    for condition in conditions:
        metrics = aggregate([r["scores"] for r in results[condition]])
        metrics["e12_residue"] = e12["residue"]
        evaluation["conditions"][condition.value] = metrics
        if stack.engines.eval is not None and dataset_id is not None:
            evaluation["run_ids"][condition.value] = str(
                record_run(
                    stack.engines.eval,
                    dataset_version_id=dataset_id,
                    world_id=replay.world_id,
                    condition=condition.value,
                    sha=sha,
                    model_keys=model_keys,
                    prompt_versions=prompt_versions,
                    metrics={**metrics, "digest": digest},
                    results=results[condition],
                    started_at=started,
                    finished_at=finished,
                )
            )
    replay.client.close()
    return evaluation
