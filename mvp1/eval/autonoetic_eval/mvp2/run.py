"""The model-free MVP 2 evaluation (F13): what CI runs on a schedule.

    uv run --package autonoetic-eval python -m autonoetic_eval.mvp2 WORLD_DIR [WORLD_DIR ...] \\
        --out-dir eval-out [--conditions C,C-graph,C-temporal]

For each built world (DEV and VAL only; locked test is refused):

1. replays the Gmail and Drive timelines twice through the mock providers: the two digests
   must match and the end state must be what the world's files say, with no request for an
   unselected label or an unpicked file;
2. scores every MVP 2 scorer (E04, E05, E09, E10, E11, E15, E16, E21 and the
   REQ-4.10-05 Why-not check) with the oracle
   (must be 1.0) and the stub (must be 0), and the baselines the main plan names
   (name-exact for E04, "newest wins" for E11, no feedback for E15);
3. runs the E13 permission counterfactuals with the gold system (must be 0 violations) and the
   leaky system (every variant must catch it);
4. scores each condition's reference system (``mvp2.reference``): the oracle with what the
   condition's flags switch off removed, recorded with the condition's provenance.

No database, no model, no network beyond the in-process mock. Writes ``results.json`` and
``report.md``; exit status 1 when any check fails (the alert). Real-model runs stay on demand
(``autonoetic_eval.harness`` on the evaluation PC).

**Real outputs (R10).** With ``--server`` (a PostgreSQL owner URL) each world is also scored from
a real run: the product with scripted models, its outputs read through the scorer adapters
(:mod:`autonoetic_eval.mvp2.real_run`: E05, E11, E21, the Why-not check; with ``--chroma-url``
also E04 and E13 through the API), in a fresh database, with the run recorded in its
``eval_runs`` and ``metrics.provenance``. The real run's invariant and plumbing checks join the
world's checks. ``--coverage`` prints which adapter scores each §12 metric
(:mod:`autonoetic_eval.mvp2.coverage`).
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from autonoetic_eval.harness.conditions import RunCondition, flags_for
from autonoetic_eval.harness.database import fresh_database
from autonoetic_eval.harness.runs import git_sha, provenance
from autonoetic_eval.mvp2 import coverage, permissions, real_run
from autonoetic_eval.mvp2.reference import SCORERS, reference_outputs
from autonoetic_eval.mvp2.replay import GoogleReplay
from autonoetic_eval.mvp2.world import MVP2_DATASET_VERSION, Mvp2World
from autonoetic_eval.scorers import conflicts, identity, rerank

DEFAULT_CONDITIONS = (RunCondition.C, RunCondition.C_GRAPH, RunCondition.C_TEMPORAL)
REPO = Path(__file__).resolve().parents[3]


def baselines(world: Mvp2World, gold: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return {
        "identity_name_exact": identity.score(
            gold["identity"], identity.name_exact_baseline(gold["identity"])
        ),
        "conflicts_newest_wins": conflicts.score(
            gold["conflicts"], conflicts.newest_wins(gold["conflicts"], world.learned_at)
        ),
        "rerank_no_feedback": rerank.score(gold["rerank"], rerank.no_feedback(gold["rerank"])),
    }


def evaluate(
    world_dir: Path,
    conditions: list[RunCondition],
    *,
    server: str | None = None,
    chroma_url: str | None = None,
) -> dict[str, Any]:
    world = Mvp2World.load(world_dir)
    checks: list[str] = []
    first, second = GoogleReplay(world).run(), GoogleReplay(world).run()
    if first.digest() != second.digest():
        checks.append("replay: two runs gave different digests")
    checks += [f"replay: {p}" for p in first.problems(world)]

    gold = {name: scorer.gold(world) for name, scorer in SCORERS.items()}
    scorers: dict[str, Any] = {}
    for name, scorer in SCORERS.items():
        rows = gold[name]
        best = scorer.score(rows, scorer.oracle(rows))
        worst = scorer.score(rows, scorer.stub(rows))
        if not rows:
            checks.append(f"{scorer.METRIC} {name}: no gold rows")
        if best["score"] != 1.0:
            checks.append(f"{scorer.METRIC} {name}: oracle scored {best['score']}, not 1.0")
        if worst["score"] != 0.0:
            checks.append(f"{scorer.METRIC} {name}: stub scored {worst['score']}, not 0")
        scorers[name] = {"metric": scorer.METRIC, "gold": len(rows), "oracle": best, "stub": worst}

    gold_system = permissions.run(world, first, permissions.GoldSystem())
    leaky = permissions.run(world, first, permissions.LeakySystem())
    if gold_system["e13_violations"]:
        checks.append(
            f"E13: the gold system broke a permission {gold_system['e13_violations']} times"
        )
    for variant, counts in leaky["by_variant"].items():
        if not counts["pairs"]:
            checks.append(f"E13 {variant}: no counterfactual pairs")
        elif counts["violations"] != counts["pairs"]:
            checks.append(f"E13 {variant}: the leaky system was not caught in every pair")

    by_condition: dict[str, Any] = {}
    for condition in conditions:
        flags = flags_for(condition)
        outputs = reference_outputs(world, gold, flags)
        by_condition[condition.value] = {
            "provenance": provenance(flags, dataset_version=MVP2_DATASET_VERSION, repo=REPO),
            "scores": {
                name: SCORERS[name].score(gold[name], outputs[name])["score"] for name in SCORERS
            },
        }

    real: dict[str, Any] | None = None
    if server is not None:
        with fresh_database(server, prefix="autonoetic_r10") as database:
            real = real_run.evaluate_real(world_dir, database, chroma_url=chroma_url)
        checks += [f"real run: {f}" for f in real["checks_failed"]]

    return {
        "world_id": world.world_id,
        "partition": world.partition,
        "dataset_version": MVP2_DATASET_VERSION,
        "content_hash": world.content_hash,
        "replay": {
            "digest": first.digest(),
            "snapshots": len(first.snapshots),
            "resyncs": first.resyncs,
            "requests": len(first.requests),
        },
        "scorers": scorers,
        "baselines": baselines(world, gold),
        "e13": {
            "gold_system": {k: v for k, v in gold_system.items() if k != "details"},
            "leaky_system": {k: v for k, v in leaky.items() if k != "details"},
        },
        "conditions": by_condition,
        "real_run": real,
        "checks_failed": checks,
    }


def render(document: dict[str, Any]) -> str:
    lines = ["# MVP 2 model-free evaluation (F13)", ""]
    lines.append(
        f"Commit `{document['git_sha']}`, dataset `{MVP2_DATASET_VERSION}`; no model, no"
        " database (replay through the mock providers, oracle and stub outputs)."
    )
    lines.append("")
    for world_id, entry in document["worlds"].items():
        lines += [f"## {world_id} ({entry['partition']})", ""]
        replay = entry["replay"]
        lines.append(
            f"Replay `{replay['digest'][:19]}…`: {replay['snapshots']} steps,"
            f" {replay['requests']} provider requests, {replay['resyncs']} resync."
        )
        lines += ["", "| Scorer | Metric | Gold rows | Oracle | Stub |", "|---|---|---|---|---|"]
        for name, s in entry["scorers"].items():
            lines.append(
                f"| {name} | {s['metric']} | {s['gold']} | {s['oracle']['score']} |"
                f" {s['stub']['score']} |"
            )
        b = entry["baselines"]
        lines += [
            "",
            "Baselines: name-exact E04 F1"
            f" {b['identity_name_exact']['pairwise_f1']} (false-merge rate"
            f' {b["identity_name_exact"]["false_merge_rate"]}); "newest wins" E11 selection'
            f" {b['conflicts_newest_wins']['selection_accuracy']}; no-feedback E15"
            f" relevance@5 {b['rerank_no_feedback']['score']}.",
            "",
        ]
        e13 = entry["e13"]
        lines.append(
            f"E13 permission counterfactuals: {e13['gold_system']['pairs']} pairs; gold system"
            f" **{e13['gold_system']['e13_violations']}** violations; leaky system caught in"
            f" {sum(1 for v in e13['leaky_system']['by_variant'].values() if v['violations'])}"
            f" of {len(e13['leaky_system']['by_variant'])} variants."
        )
        lines += ["", "| Condition | Graph | Temporal | " + " | ".join(SCORERS) + " |"]
        lines.append("|---|---|---|" + "---|" * len(SCORERS))
        for name, c in entry["conditions"].items():
            p = c["provenance"]
            scores = " | ".join(str(c["scores"][s]) for s in SCORERS)
            lines.append(
                f"| {name} | {p['graph_requested']} | {p['temporal_requested']} | {scores} |"
            )
        lines.append("")
        real = entry.get("real_run")
        if real is not None:
            lines += _render_real(real)
        failed = entry["checks_failed"]
        lines.append("Checks: " + ("all passed." if not failed else f"**{len(failed)} failed**"))
        lines += [f"- {f}" for f in failed]
        lines.append("")
    return "\n".join(lines)


def _render_real(real: dict[str, Any]) -> list[str]:
    p = real["provenance"]
    lines = [
        f"Real run (product outputs, scripted models; parts {', '.join(p['parts'])}; graph via"
        f" {', '.join(p['graph_via']) or 'none'}; `eval_runs` {real['eval_run_id']}):",
        "",
        "| Metric | Score |",
        "|---|---|",
    ]
    lines += [f"| {k} | {v} |" for k, v in real_run.headline(real["scores"]).items()]
    lines.append("")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-mvp2-eval")
    parser.add_argument("worlds", type=Path, nargs="*", help="built worlds with MVP 2 parts")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--conditions", default=",".join(c.value for c in DEFAULT_CONDITIONS))
    parser.add_argument(
        "--server", default=None, help="PostgreSQL owner URL: also score a real run (R10)"
    )
    parser.add_argument(
        "--chroma-url", default=None, help="with --server: add E04 and E13 through the API"
    )
    parser.add_argument("--coverage", action="store_true", help="print the §12 coverage table")
    args = parser.parse_args(argv)
    if args.coverage:
        sys.stdout.buffer.write((coverage.render() + "\n").encode("utf-8"))
        return 0
    if not args.worlds or args.out_dir is None:
        parser.error("worlds and --out-dir are required (unless --coverage)")
    conditions = [RunCondition(c) for c in args.conditions.split(",") if c]
    document: dict[str, Any] = {"schema": 1, "git_sha": git_sha(REPO), "worlds": {}}
    for world_dir in args.worlds:
        entry = evaluate(world_dir, conditions, server=args.server, chroma_url=args.chroma_url)
        document["worlds"][entry["world_id"]] = entry
    report = render(document)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    (args.out_dir / "report.md").write_text(report, encoding="utf-8")
    sys.stdout.buffer.write(report.encode("utf-8"))
    sys.stdout.flush()
    failed = any(e["checks_failed"] for e in document["worlds"].values())
    return 1 if failed else 0
