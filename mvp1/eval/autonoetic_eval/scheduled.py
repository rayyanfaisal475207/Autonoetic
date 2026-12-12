"""Scheduled evaluation with a trend alert (SRS REQ-4.23-06; MVP 1 Phase 4 MC2).

The nightly and weekly workflows run built worlds through the harness on the deterministic
stub stack (:mod:`autonoetic_eval.harness.scripted`), record ``eval_runs`` rows in a fresh
database, export them, and compare every tracked metric with the previous successful run:

    uv run python -m autonoetic_eval.scheduled WORLD_DIR [WORLD_DIR ...] --limit 30 \\
        --out-dir eval-out [--baseline previous/results.json]

``AUTONOETIC_SCHEDULED_OWNER_URL`` is a PostgreSQL login that may create databases;
``AUTONOETIC_SCHEDULED_CHROMA_URL`` is a Chroma server. Writes ``results.json`` (the metrics
and the exported ``eval_runs`` rows, the next run's baseline) and ``report.md``.

The alert: exit status 1 when a tracked metric dropped against the baseline, or an invariant
(errors, E12 deletion residue, E13 violations) is not zero. The stub stack is deterministic,
so any move is a change in what the pipeline does, not noise. Latency and cost are reported
but not compared (runner timing varies). A baseline recorded on another dataset version (the
gold or the cases changed) is not compared either: its numbers move by design, so only the
invariants are checked, and the run becomes the next baseline.
"""

import argparse
import json
import os
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import text

from autonoetic_eval.harness.conditions import Condition
from autonoetic_eval.harness.database import Database, fresh_database, wait_for_chroma
from autonoetic_eval.harness.report import render
from autonoetic_eval.harness.runner import evaluate_world
from autonoetic_eval.harness.scripted import stub_stack

CONDITIONS = [Condition.A, Condition.B, Condition.B_PRIME, Condition.C]
HIGHER_IS_BETTER = (
    "e06_recall_at_10",
    "e06_mrr",
    "e06_ndcg_at_10",
    "behaviour_accuracy",
    "answer_match_rate",
    "e08_grounded_rate",
    "citation_accuracy",
)
LOWER_IS_BETTER = ("e08_unsupported_rate", "e08_shown_unsupported_rate", "forbidden_claims")
MUST_BE_ZERO = ("errors", "e12_residue", "e13_violations")
TOLERANCE = 0.005  # rounding only: the stub stack gives the same numbers for the same code


@dataclass(frozen=True)
class Finding:
    world: str
    condition: str
    metric: str
    baseline: Any
    current: Any
    kind: str  # "dropped", "invariant" or "missing"

    def line(self) -> str:
        before, now = _fmt(self.baseline), _fmt(self.current)
        where = f"{self.world} · {self.condition} · `{self.metric}`"
        if self.kind == "invariant":
            return f"- {where}: **{now}**, must be 0"
        if self.kind == "missing":
            return f"- {where}: was {before}, now missing"
        return f"- {where}: {before} → **{now}**"


def _fmt(value: Any) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def _worse(metric: str, before: Any, now: Any) -> bool:
    if before is None:
        return False
    if now is None:
        return True
    if metric in HIGHER_IS_BETTER:
        return bool(now < before - TOLERANCE)
    return bool(now > before + TOLERANCE)


def dataset_change(current: dict[str, Any], baseline: dict[str, Any] | None) -> str | None:
    """``"old → new"`` when the baseline was recorded on another dataset version, else None."""
    if baseline is None:
        return None

    def versions(document: dict[str, Any]) -> str:
        found = {r.get("dataset_version") for r in document.get("eval_runs", [])}
        return ", ".join(sorted(v for v in found if v))

    before, now = versions(baseline), versions(current)
    return f"{before} → {now}" if before and now and before != now else None


def compare(current: dict[str, Any], baseline: dict[str, Any] | None) -> list[Finding]:
    """Invariants for every run; drops against the baseline for worlds and conditions in both,
    unless the baseline was recorded on another dataset version."""
    if dataset_change(current, baseline):
        baseline = None
    findings: list[Finding] = []
    for world, entry in current["worlds"].items():
        for condition, metrics in entry["conditions"].items():
            for metric in MUST_BE_ZERO:
                if metrics.get(metric):
                    findings.append(
                        Finding(world, condition, metric, 0, metrics[metric], "invariant")
                    )
            if baseline is None:
                continue
            before = baseline["worlds"].get(world, {}).get("conditions", {}).get(condition)
            if before is None:
                continue
            for metric in (*HIGHER_IS_BETTER, *LOWER_IS_BETTER):
                if _worse(metric, before.get(metric), metrics.get(metric)):
                    kind = "missing" if metrics.get(metric) is None else "dropped"
                    findings.append(
                        Finding(world, condition, metric, before[metric], metrics.get(metric), kind)
                    )
    return findings


def export_runs(db: Database, run_ids: list[str]) -> list[dict[str, Any]]:
    """The recorded ``eval_runs`` rows, read back with the evaluation role."""
    query = text(
        "SELECT r.id::text AS id, r.world_id, r.condition, r.config_version, r.git_sha,"
        " r.model_keys, r.prompt_versions, r.status, r.metrics, r.started_at, r.finished_at,"
        " d.dataset, d.version AS dataset_version, d.partition,"
        " (SELECT count(*) FROM eval_case_results c WHERE c.eval_run_id = r.id) AS case_results"
        " FROM eval_runs r JOIN dataset_versions d ON d.id = r.dataset_version_id"
        " WHERE r.id::text = ANY(:ids) ORDER BY r.world_id, r.condition"
    )
    with db.eval.connect() as conn:
        rows = conn.execute(query, {"ids": run_ids}).mappings().all()
    return [
        {
            **{k: v for k, v in row.items() if k not in ("started_at", "finished_at")},
            "started_at": row["started_at"].isoformat(),
            "finished_at": row["finished_at"].isoformat() if row["finished_at"] else None,
        }
        for row in rows
    ]


def run(worlds: list[Path], *, limit: int | None, owner_url: str, chroma_url: str) -> Any:
    """Evaluate each world on a fresh database; return the results document and reports."""
    wait_for_chroma(chroma_url)
    document: dict[str, Any] = {"schema": 1, "limit": limit, "worlds": {}, "eval_runs": []}
    reports: list[str] = []
    with fresh_database(owner_url) as db, tempfile.TemporaryDirectory() as scratch:
        run_ids: list[str] = []
        for world in worlds:
            with stub_stack(world, db, chroma_url, Path(scratch) / world.name, scripted=True) as s:
                evaluation = evaluate_world(
                    world, s, conditions=CONDITIONS, limit=limit, tag=uuid.uuid4().hex[:8]
                )
            document["git_sha"] = evaluation["git_sha"]
            document["model_keys"] = evaluation["model_keys"]
            document["worlds"][evaluation["world_id"]] = {
                "case_count": evaluation["case_count"],
                "digest": evaluation["digest"],
                "conditions": evaluation["conditions"],
            }
            run_ids.extend(evaluation["run_ids"].values())
            reports.append(render(evaluation))
        document["eval_runs"] = export_runs(db, run_ids)
    return document, reports


def summary(
    document: dict[str, Any],
    findings: list[Finding],
    baseline_from: str | None,
    changed: str | None = None,
) -> str:
    lines = ["# Scheduled evaluation", ""]
    lines.append(
        f"Commit `{document.get('git_sha', '?')}`, stub model (scripted answers),"
        f" {len(document['eval_runs'])} `eval_runs` rows recorded."
    )
    lines.append("")
    if baseline_from is None:
        lines.append("No baseline (first run): invariants checked, nothing compared.")
    elif changed:
        lines.append(
            f"Not compared with {baseline_from}: the dataset changed ({changed}), so the numbers"
            " move by design. Invariants checked; this run is the next baseline."
        )
    else:
        lines.append(f"Compared with {baseline_from}.")
    lines.append("")
    if findings:
        lines.append(f"## Alert: {len(findings)} regression(s)")
        lines.append("")
        lines.extend(f.line() for f in findings)
    else:
        lines.append("No metric dropped and every invariant holds.")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-scheduled-eval")
    parser.add_argument("worlds", type=Path, nargs="+", help="built worlds")
    parser.add_argument("--limit", type=int, default=None, help="stratified case subset size")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, default=None, help="a previous results.json")
    parser.add_argument("--baseline-label", default=None, help="where the baseline came from")
    args = parser.parse_args(argv)

    document, reports = run(
        args.worlds,
        limit=args.limit,
        owner_url=os.environ["AUTONOETIC_SCHEDULED_OWNER_URL"],
        chroma_url=os.environ["AUTONOETIC_SCHEDULED_CHROMA_URL"],
    )
    baseline = None
    if args.baseline is not None and args.baseline.is_file():
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    findings = compare(document, baseline)
    head = summary(
        document,
        findings,
        (args.baseline_label or "the baseline") if baseline else None,
        dataset_change(document, baseline),
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    (args.out_dir / "report.md").write_text("\n".join([head, *reports]), encoding="utf-8")
    sys.stdout.buffer.write(head.encode("utf-8"))
    sys.stdout.flush()
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
