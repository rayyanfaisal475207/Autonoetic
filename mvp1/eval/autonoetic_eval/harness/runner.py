"""Evaluate a world: replay its timeline and answer each case, under each condition, at the
case's own step. Records one ``eval_runs`` row per condition with its case results."""

import json
import math
import time
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from autonoetic.answers.service import AnswerOptions
from autonoetic.answers.service import prompt_versions as answer_prompt_versions
from autonoetic.extraction.prompt import PROMPT_ID as EXTRACTION_PROMPT_ID
from autonoetic.llm_gateway.sinks import UsageLog
from autonoetic.llm_gateway.types import CallRecord

from autonoetic_eval.harness.cases import load_cases, subset
from autonoetic_eval.harness.conditions import Condition, RunCondition, answer, flags_for
from autonoetic_eval.harness.replay import WorldReplay
from autonoetic_eval.harness.runs import (
    DATASET_VERSION,
    dataset_version,
    git_sha,
    provenance,
    record_run,
)
from autonoetic_eval.harness.scoring import aggregate, score_case
from autonoetic_eval.harness.stack import Stack

REPO = Path(__file__).resolve().parents[3]


class _ByPhase:
    """Gateway usage split by what the harness is doing: the replay (extraction and
    embeddings) or answering under one condition (E28)."""

    def __init__(self) -> None:
        self.phase = "replay"
        self.logs: dict[str, UsageLog] = defaultdict(UsageLog)

    def record(self, record: CallRecord) -> None:
        self.logs[self.phase].record(record)


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile; None when there is nothing to rank."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(q * len(ordered)) - 1)], 3)


def _values(results: list[dict[str, Any]], key: str) -> list[float]:
    return [float(r[key]) for r in results if r.get(key) is not None]


def cost_metrics(
    results: list[dict[str, Any]], usage: UsageLog, api_ms: list[float] | None = None
) -> dict[str, Any]:
    """E26 latency and E28 model use and cost.

    E26 is the end-to-end answer (API time per question, PERF-04), and apart from it retrieval
    (PERF-02) and the first answer content (PERF-03) as each answer run recorded them, and
    every other API request of the replay (PERF-01)."""
    latencies = _values(results, "latency_ms")
    retrieval = _values(results, "retrieval_ms")
    first_token = _values(results, "first_token_ms")
    summary = usage.summary()
    stages = {
        "e26_retrieval_ms_p50": percentile(retrieval, 0.50),
        "e26_retrieval_ms_p95": percentile(retrieval, 0.95),
        "e26_first_token_ms_p50": percentile(first_token, 0.50),
        "e26_first_token_ms_p95": percentile(first_token, 0.95),
    }
    if api_ms is not None:
        stages["e26_api_ms_p95"] = percentile(api_ms, 0.95)
    return {
        "e26_latency_ms_p50": percentile(latencies, 0.50),
        "e26_latency_ms_p95": percentile(latencies, 0.95),
        **stages,
        "e28_model_calls": summary["calls"],
        "e28_tokens": sum(r.input_tokens + r.output_tokens for r in usage.records),
        "e28_cost_usd": round(float(summary["cost_usd"]), 6),
    }


class ApiTimer:
    """Times every replay request except asking a question (PERF-01: API and database)."""

    def __init__(self) -> None:
        self.values: list[float] = []

    def attach(self, client: Any) -> None:
        client.event_hooks["request"].append(self._start)
        client.event_hooks["response"].append(self._stop)

    @staticmethod
    def _is_answer(request: Any) -> bool:
        path = str(request.url.path)
        return (
            str(request.method) == "POST"
            and path.startswith("/api/v1/chat/")
            and (path.endswith("/messages") or path.endswith("/regenerate"))
        )

    def _start(self, request: Any) -> None:
        request.extensions["autonoetic_started"] = time.perf_counter()

    def _stop(self, response: Any) -> None:
        started = response.request.extensions.get("autonoetic_started")
        if started is not None and not self._is_answer(response.request):
            self.values.append(round((time.perf_counter() - started) * 1000, 3))


def evaluate_world(
    world: Path,
    stack: Stack,
    *,
    conditions: Sequence[Condition | RunCondition],
    limit: int | None = None,
    tag: str,
) -> dict[str, Any]:
    cases = subset(load_cases(world), limit)
    by_step: dict[int, list[Any]] = defaultdict(list)
    for case in cases:
        by_step[case.time_point].append(case)
    replay = WorldReplay(world, stack, tag=tag)
    timer = ApiTimer()
    timer.attach(replay.client)
    user_id = replay.start()
    started = stack.clock.now()
    unselected = {calendar for calendar, chosen in replay.selection.items() if not chosen}
    flags = [flags_for(c) for c in conditions]
    results: dict[str, list[dict[str, Any]]] = {f.run_condition.value: [] for f in flags}

    usage = _ByPhase()
    stack.gateway.add_usage_sink(usage)
    chat = replay.client.post("/api/v1/chat/sessions", json={"title": f"eval {replay.world_id}"})
    chat_id = str(chat.json()["id"])
    for step in replay.timeline:
        usage.phase = "replay"
        replay.apply(step)
        for case in by_step.get(int(step["step"]), []):
            for flag in flags:
                usage.phase = flag.run_condition.value
                wall_start = time.time()
                out = answer(flag.base, stack, replay.client, chat_id, user_id, case.question, flag)
                wall_end = time.time()
                scores = score_case(case, out, items=replay.items, unselected=unselected)
                results[flag.run_condition.value].append(
                    {
                        "case_id": case.case_id,
                        "user_id": user_id,
                        "output": out.as_json(),
                        "scores": scores,
                        "latency_ms": round(out.latency_ms, 3),
                        "retrieval_ms": out.retrieval_ms,
                        "first_token_ms": out.first_token_ms,
                        "steps": out.steps,  # timed steps of the run (PERF-02/03 profile)
                        "model_calls": out.model_calls,
                        # Wall-clock bounds (epoch s): to match a case with network retries
                        "wall": [round(wall_start, 3), round(wall_end, 3)],
                        "error": out.error,
                    }
                )

    usage.phase = "replay"
    stack.gateway.remove_usage_sink(usage)
    e12 = replay.deletion_residue()
    digest = replay.digest()
    finished: datetime = stack.clock.now()
    routes = stack.gateway.routes
    model_keys = {
        name: f"{routes[name].adapter}/{routes[name].model}" for name in ("extraction", "answer")
    }
    options = AnswerOptions.from_settings(stack.settings)
    prompt_versions = {
        **answer_prompt_versions(options),
        EXTRACTION_PROMPT_ID: stack.settings.extraction_prompt_version,
    }
    sha = git_sha(REPO)
    evaluation: dict[str, Any] = {
        "world_id": replay.world_id,
        "git_sha": sha,
        "model_keys": model_keys,
        "prompt_versions": prompt_versions,
        "answer_options": options.as_dict(),
        "case_count": len(cases),
        "digest": digest,
        "e12": e12,
        "steps": [(r.step, r.kind, r.outcome) for r in replay.results],
        "conditions": {},
        "provenance": {},
        "run_ids": {},
        "replay_usage": usage.logs["replay"].summary(),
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
    for flag in flags:
        name = flag.run_condition.value
        metrics = aggregate([r["scores"] for r in results[name]])
        metrics["e12_residue"] = e12["residue"]
        metrics.update(cost_metrics(results[name], usage.logs[name], timer.values))
        evaluation["conditions"][name] = metrics
        # What the answers really did: each run records its graph and temporal switches
        # (MVP2 6), so an ablation is honoured only when every answer ran with it.
        run_provenance = provenance(
            flag,
            dataset_version=DATASET_VERSION,
            repo=REPO,
            graph_available=True,  # the graph retriever: Neo4j, or its PostgreSQL fallback
            temporal_switch=True,
            recorded=[r["output"].get("switches") for r in results[name]],
        )
        evaluation["provenance"][name] = run_provenance
        if stack.engines.eval is not None and dataset_id is not None:
            evaluation["run_ids"][name] = str(
                record_run(
                    stack.engines.eval,
                    dataset_version_id=dataset_id,
                    world_id=replay.world_id,
                    condition=flag.base.value,
                    sha=sha,
                    model_keys=model_keys,
                    prompt_versions=prompt_versions,
                    metrics={**metrics, "digest": digest, "provenance": run_provenance},
                    results=results[name],
                    started_at=started,
                    finished_at=finished,
                )
            )
    # Per-case outputs and scores, for diagnostics (callers decide whether to write them).
    evaluation["case_results"] = results
    replay.client.close()
    return evaluation
