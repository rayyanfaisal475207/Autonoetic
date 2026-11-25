"""Run a suite through the gateway and write a repeatable report.

Each task runs ``repeats`` times (three for stochastic configurations, per the plan) and is
reported as mean ± SD. The report splits into ``results``, which must be identical when the
same suite runs on the same deterministic configuration, and ``timing``, which is not.

Scores:

* ``exact``: 1 if the normalized reply equals the expected text, else 0;
* ``contains``: the share of expected phrases found in the reply (case-insensitive);
* ``fields``: the share of expected fields with exactly the expected value. An output that
  stays invalid after the gateway's one repair scores 0 and counts against schema validity.
"""

import hashlib
import json
import statistics
from datetime import datetime
from typing import Any

from autonoetic.llm_gateway import (
    CallContext,
    GatewayError,
    GenerationParams,
    LlmGateway,
    Message,
    StructuredOutputError,
    UsageLog,
)
from pydantic import BaseModel

from autonoetic_eval.scorecards.outputs import OUTPUT_TYPES
from autonoetic_eval.scorecards.suite import Suite, Task

REPORT_VERSION = 1


def _normalize(text: str) -> str:
    return " ".join(text.lower().split()).strip(" .")


def score_text(task: Task, text: str) -> float:
    if task.scorer == "exact":
        return 1.0 if _normalize(text) == _normalize(str(task.expected)) else 0.0
    phrases = [str(p) for p in task.expected]
    found = sum(1 for p in phrases if _normalize(p) in _normalize(text))
    return found / len(phrases)


def score_fields(expected: dict[str, Any], value: BaseModel) -> float:
    actual = value.model_dump()
    matches = sum(1 for key, want in expected.items() if actual.get(key) == want)
    return matches / len(expected)


def _run_task(gateway: LlmGateway, task: Task) -> tuple[float, str]:
    ctx = CallContext.synthetic(
        purpose="scorecard", prompt_id=task.prompt_id, prompt_version=task.prompt_version
    )
    messages = [Message(m.role, m.content) for m in task.messages]
    params = None
    if task.max_tokens is not None:
        params = GenerationParams(max_tokens=task.max_tokens)
    try:
        if task.kind == "generate":
            result = gateway.generate(ctx, task.route, messages, params=params)
            return score_text(task, result.text), result.usage.outcome.value
        assert task.output_type is not None  # checked by the suite model  # noqa: S101
        structured = gateway.generate_structured(
            ctx, task.route, messages, OUTPUT_TYPES[task.output_type], params=params
        )
        return score_fields(task.expected, structured.value), structured.usage.outcome.value
    except StructuredOutputError:
        return 0.0, "invalid"
    except GatewayError as exc:
        return 0.0, type(exc).__name__


def _mean_sd(values: list[float]) -> tuple[float, float]:
    mean = statistics.fmean(values)
    return round(mean, 6), round(statistics.stdev(values), 6) if len(values) > 1 else 0.0


def run_suite(
    suite: Suite, gateway: LlmGateway, *, repeats: int, started_at: datetime
) -> dict[str, Any]:
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    usage = UsageLog()
    gateway_usage = gateway.add_usage_sink(usage)
    try:
        tasks: list[dict[str, Any]] = []
        per_repeat: list[list[float]] = [[] for _ in range(repeats)]
        for task in suite.tasks:
            scores, outcomes = [], []
            for repeat in range(repeats):
                score, outcome = _run_task(gateway, task)
                scores.append(score)
                outcomes.append(outcome)
                per_repeat[repeat].append(score)
            mean, sd = _mean_sd(scores)
            tasks.append(
                {
                    "task_id": task.task_id,
                    "kind": task.kind,
                    "route": task.route,
                    "scores": scores,
                    "mean": mean,
                    "sd": sd,
                    "outcomes": outcomes,
                }
            )
    finally:
        gateway.remove_usage_sink(gateway_usage)

    structured = [o for t in tasks if t["kind"] == "structured" for o in t["outcomes"]]
    valid = sum(1 for o in structured if o in ("ok", "repaired"))
    run_means = [statistics.fmean(scores) for scores in per_repeat]
    mean, sd = _mean_sd(run_means)
    routes_used = sorted({t.route for t in suite.tasks})
    configuration = {
        route: {
            "adapter": gateway.routes[route].adapter,
            "model": gateway.routes[route].model,
            "max_tokens": gateway.routes[route].params.max_tokens,
        }
        for route in routes_used
        if route in gateway.routes
    }
    identity = json.dumps(
        {"suite": suite.sha256, "configuration": configuration, "repeats": repeats},
        sort_keys=True,
    )
    summary = usage.summary()
    return {
        "report_version": REPORT_VERSION,
        "run_id": hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16],
        "results": {
            "suite": {"id": suite.suite_id, "version": suite.version, "sha256": suite.sha256},
            "configuration": configuration,
            "repeats": repeats,
            "score": {"mean": mean, "sd": sd},
            "schema_validity": {
                "structured_calls": len(structured),
                "valid": valid,
                "repaired": structured.count("repaired"),
                "rate": round(valid / len(structured), 6) if structured else None,
            },
            "tasks": tasks,
            "usage": {
                "calls": summary["calls"],
                "outcomes": summary["outcomes"],
                "by_model": summary["by_model"],
                "cost_usd": round(summary["cost_usd"], 6),
            },
        },
        "timing": {
            "started_at": started_at.isoformat(),
            "latency_ms_p50": summary["latency_ms_p50"],
            "latency_ms_total": round(sum(r.latency_ms for r in usage.records), 3),
        },
    }
