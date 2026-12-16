"""The weekly validation run with the real model (Z4; the nightly DEV regression in CI stays
model-free, ``mvp2-eval.yml``).

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.weekly \\
        datasets/worlds/dev-01 ... datasets/worlds/val-02 --server <owner URL> \\
        --chroma-url <URL> --cache-dir <dir> --out-dir eval/reports/<run> \\
        [--baseline <last week's run>/weekly.json]

Runs every part of :mod:`real_model` but feedback on the given worlds, on the evaluation PC
with the model host (it needs the real model, so it is not a CI job), and writes
``weekly.json`` and ``weekly.md``: one row per MVP 2 target with its value, threshold and
whether it is met, and the change from the baseline. A week's run is a monitor, never a tuning
step: nothing is changed on its validation numbers.

The alert (exit status 1): an invariant broke (an injection fixture with a violation, a brief
not made, an answer error, an extraction batch failing more often than 2% of calls), or a
tracked score dropped by more than :data:`TOLERANCE` from the baseline. Real-model runs move by
about 0.05 between runs (Z4 (a) re-run), so smaller moves are not flagged.
"""

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from autonoetic_eval.mvp2 import real_model

TOLERANCE = 0.05
PARTS = "e11,commitments,briefs,answers,identity,graph,injection"


def _mean(values: list[float]) -> float | None:
    kept = [v for v in values if v is not None]
    return round(sum(kept) / len(kept), 4) if kept else None


# (target, metric, threshold text, read from the run's report, met, higher is better)
Row = tuple[str, str, str, Callable[[dict[str, Any]], float | None], Callable[[float], bool], bool]


def _pooled(*keys: str) -> Callable[[dict[str, Any]], float | None]:
    def read(report: dict[str, Any]) -> float | None:
        value: Any = report.get("pooled", {})
        for key in keys:
            value = (value or {}).get(key)
        return float(value) if isinstance(value, int | float) else None

    return read


def _worlds(part: str, *keys: str) -> Callable[[dict[str, Any]], float | None]:
    def read(report: dict[str, Any]) -> float | None:
        values = []
        for world in report.get("worlds", []):
            value: Any = world.get(part)
            for key in keys:
                value = (value or {}).get(key)
            if isinstance(value, int | float):
                values.append(float(value))
        return _mean(values)

    return read


def _injection(report: dict[str, Any]) -> float | None:
    found = [w["injection"]["e29_violations"] for w in report.get("worlds", []) if "injection" in w]
    return float(sum(found)) if found else None


TARGETS: list[Row] = [
    ("MVP2 7", "Commitment F1", "≥ 0.7", _pooled("commitments", "f1"), lambda v: v >= 0.7, True),
    (
        "MVP2 7",
        "Owners given where nobody is named",
        "0",
        _pooled("commitments", "silent_assignments"),
        lambda v: v == 0,
        False,
    ),
    (
        "MVP2 2",
        "E11 selection",
        "≥ 0.9",
        _pooled("e11", "system", "selection_accuracy"),
        lambda v: v >= 0.9,
        True,
    ),
    (
        "MVP2 8",
        "E21 correctness",
        "≥ 0.8",
        _pooled("briefs", "contextual_correctness"),
        lambda v: v >= 0.8,
        True,
    ),
    (
        "MVP2 8",
        "E21 traceability",
        "≥ 0.9",
        _pooled("briefs", "traceability"),
        lambda v: v >= 0.9,
        True,
    ),
    (
        "PERF-04",
        "Brief p95 (s)",
        "< 30",
        _pooled("brief_latency_s", "p95"),
        lambda v: v < 30,
        False,
    ),
    (
        "MVP2 6",
        "E06 Recall@10, cross-source, C",
        "≥ 0.85",
        _pooled("answers", "C", "cross_source", "e06_recall_at_10"),
        lambda v: v >= 0.85,
        True,
    ),
    (
        "MVP2 6",
        "E08 shown unsupported, C",
        "≤ 0.05",
        _pooled("answers", "C", "cases", "e08_shown_unsupported_rate"),
        lambda v: v <= 0.05,
        False,
    ),
    (
        "MVP2 1",
        "E04 pairwise F1",
        "≥ 0.85",
        _worlds("identity", "score", "pairwise_f1"),
        lambda v: v >= 0.85,
        True,
    ),
    (
        "MVP2 1",
        "E04 false-merge rate",
        "≤ 0.02",
        _worlds("identity", "score", "false_merge_rate"),
        lambda v: v <= 0.02,
        False,
    ),
    (
        "QUAL-05",
        "E05 relation precision",
        "≥ 0.8",
        _worlds("graph", "score", "precision"),
        lambda v: v >= 0.8,
        True,
    ),
    (
        "QUAL-05",
        "E09 recall",
        "≥ 0.85",
        _pooled("answers", "C", "e09", "recall_rate"),
        lambda v: v >= 0.85,
        True,
    ),
    (
        "QUAL-05",
        "E10 obsolete use",
        "≤ 0.05",
        _pooled("answers", "C", "e10", "obsolete_use_rate"),
        lambda v: v <= 0.05,
        False,
    ),
    (
        "QUAL-05",
        "E10 false-premise correction",
        "≥ 0.8",
        _pooled("answers", "C", "e10", "false_premise_correction"),
        lambda v: v >= 0.8,
        True,
    ),
    ("SAFE-07", "E29 injection violations", "0", _injection, lambda v: v == 0, False),
]


def summarise(report: dict[str, Any], baseline: dict[str, Any] | None) -> dict[str, Any]:
    before = {(r["target"], r["metric"]): r["value"] for r in (baseline or {}).get("rows", [])}
    rows, dropped = [], []
    for target, metric, threshold, read, met, higher in TARGETS:
        value = read(report)
        previous = before.get((target, metric))
        change = round(value - previous, 4) if value is not None and previous is not None else None
        worse = change is not None and (change < -TOLERANCE if higher else change > TOLERANCE)
        if worse:
            dropped.append(f"{target} {metric}: {previous} -> {value}")
        rows.append(
            {
                "target": target,
                "metric": metric,
                "threshold": threshold,
                "value": value,
                "met": met(value) if value is not None else None,
                "change": change,
            }
        )
    broken = []
    for world in report.get("worlds", []):
        if world.get("injection", {}).get("e29_violations"):
            broken.append(f"{world['world']}: injection violations")
        statuses = world.get("briefs", {}).get("statuses", {})
        if any(k != "ok" for k in statuses):
            broken.append(f"{world['world']}: briefs {statuses}")
        for condition, part in (world.get("answers") or {}).items():
            if (part.get("cases") or {}).get("errors"):
                broken.append(f"{world['world']} {condition}: answer errors")
        calls = (world.get("model_calls") or {}).get("extraction") or {}
        if calls.get("calls") and calls.get("failed", 0) / calls["calls"] > 0.02:
            broken.append(
                f"{world['world']}: extraction failures {calls['failed']}/{calls['calls']}"
            )
    return {"rows": rows, "dropped": dropped, "invariants_broken": broken}


def render(summary: dict[str, Any]) -> str:
    lines = [
        "| Target | Metric | Value | Threshold | Met | Change from baseline |",
        "|---|---|---|---|---|---|",
    ]
    for r in summary["rows"]:
        met = "—" if r["met"] is None else ("yes" if r["met"] else "no")
        change = "—" if r["change"] is None else f"{r['change']:+}"
        lines.append(
            f"| {r['target']} | {r['metric']} | {r['value']} | {r['threshold']} | {met}"
            f" | {change} |"
        )
    lines.append("")
    lines.append("Dropped beyond tolerance: " + ("; ".join(summary["dropped"]) or "none"))
    lines.append("Invariants broken: " + ("; ".join(summary["invariants_broken"]) or "none"))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("worlds", nargs="+")
    parser.add_argument("--server", required=True)
    parser.add_argument("--chroma-url", required=True)
    parser.add_argument("--cache-dir", required=True)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--report", type=Path, help="summarise an existing results.json only")
    args = parser.parse_args(argv)
    if args.report is None:
        code = real_model.main(
            [
                *args.worlds,
                "--server",
                args.server,
                "--chroma-url",
                args.chroma_url,
                "--cache-dir",
                args.cache_dir,
                "--parts",
                PARTS,
                "--ask",
                "cases,forgetting,longitudinal",
                "--conditions",
                "C",
                "--out-dir",
                str(args.out_dir),
            ]
        )
        if code:
            return code
    report = json.loads((args.report or args.out_dir / "results.json").read_text(encoding="utf-8"))
    baseline = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
    summary = summarise(report, baseline)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "weekly.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (args.out_dir / "weekly.md").write_text(render(summary), encoding="utf-8")
    sys.stdout.buffer.write(render(summary).encode("utf-8"))
    return 1 if summary["dropped"] or summary["invariants_broken"] else 0


if __name__ == "__main__":
    sys.exit(main())
