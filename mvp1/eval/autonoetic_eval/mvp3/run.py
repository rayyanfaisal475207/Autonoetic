"""The model-free MVP 3 evaluation (M3-20): what CI runs on a schedule.

    uv run --package autonoetic-eval python -m autonoetic_eval.mvp3 WORLD_DIR [WORLD_DIR ...] \\
        --out-dir eval-out [--conditions D,D-graph,D-feedback,D-temporal] [--record URL]

For each built world (development only, unless ``--held-out``; locked test is always refused):

1. replays the world on the simulated clock twice with condition D's reference system: the two
   digests must match;
2. scores every MVP 3 scorer (E14, E17, E18, E19, E20, E22, E23) with the oracle (must be 1.0)
   and the stub (must be 0);
3. replays each condition's reference system (D and its ablations) and scores it, with the
   condition's provenance;
4. replays the product's stages that are on ``main`` (``mvp3.product``: the suggestion generator
   and ranker, the Timing Engine, the planning engine and the drift rules) on gold upstream
   records (the drift rules on the world's own goals and activity), and scores the
   measures whose stages they cover; the others are ``not_available`` (``mvp3.stages``);
5. computes TC-SAFE-02's six invariants on every replay (each must be 0), and checks they are
   not vacuous: a leaky system breaks every one.

With ``--database [URL]`` it also replays each world into a fresh database on that PostgreSQL
server (a throwaway testcontainers server when no URL is given) through the product's own write
paths, and runs Need Detector v1 and the behaviour observation service at every proactive case
(``mvp3.need_replay``): their records replace the need records and add the observations used,
so E17 and E14's behaviour part are the product's own (stages ``need`` and ``behaviour``
``measured``). Without it those stages are ``needs_database``.

No model; no database unless ``--database``. Writes ``results.json`` and ``report.md``; exit
status 1 when any check fails (the alert). ``--record`` (the evaluation login's URL) also stores
one ``eval_runs`` row per world, condition D, with the measures in ``metrics.mvp3``: what the
evaluation view's MVP 3 tiles read.
"""

import argparse
import json
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from autonoetic_eval.harness.runs import dataset_version, git_sha, record_run
from autonoetic_eval.mvp3 import conditions, invariants, stages
from autonoetic_eval.mvp3.product import ProductSystem
from autonoetic_eval.mvp3.records import Records, Row
from autonoetic_eval.mvp3.replay import ReferenceSystem, ReplayContext, replay
from autonoetic_eval.mvp3.world import MVP3_DATASET_VERSION, Mvp3World
from autonoetic_eval.scorers import (
    drift,
    interruptions,
    needs,
    personalisation,
    planning,
    suggestions,
    timing,
)

REPO = Path(__file__).resolve().parents[3]
SCORERS = {
    "E17": needs,
    "E18": timing,
    "E19": suggestions,
    "E20": interruptions,
    "E22": planning,
    "E23": drift,
    "E14": personalisation,
}
# What each measure's tile shows: (key in the scores, label, comparator, target, provisional).
TARGETS: dict[str, list[tuple[str, str, str, float | None, bool]]] = {
    "E17": [("decision_f1", "Need decision F1", ">=", 0.75, False)],
    "E18": [
        ("delivery_f1", "Delivery F1", ">=", 0.75, False),
        ("window_share", "Share inside the gold window", ">=", None, False),
    ],
    "E19": [("useful_rate", "Useful suggestions", ">=", 0.75, False)],
    "E20": [
        ("unnecessary_rate", "Unnecessary interruptions", "<=", 0.15, True),
        ("duplicate_rate", "Duplicate interruptions", "<=", 0.0, True),
    ],
    "E22": [
        ("feasibility_accuracy", "Plan feasibility", ">=", None, False),
        ("constraint_satisfaction", "Constraint satisfaction", ">=", None, False),
        ("checkpoint_linkage", "Checkpoint linkage", ">=", None, False),
    ],
    "E23": [
        ("drift_precision", "Drift precision", ">=", None, False),
        ("drift_recall", "Drift recall", ">=", None, False),
        ("conflict_precision", "Conflict precision", ">=", None, False),
        ("conflict_recall", "Conflict recall", ">=", None, False),
    ],
    "E14": [("score", "Personalisation rubric (proposed)", ">=", None, True)],
}
NAMES = {
    "E14": "Personalisation alignment",
    "E17": "Need detection",
    "E18": "Timing",
    "E19": "Suggestion quality",
    "E20": "Interruption burden",
    "E22": "Secondary workflow (planning)",
    "E23": "Goal drift and conflicts",
}
TIMING_DIMENSIONS = ("quiet_hours", "mode", "mutes")


class HeldOutError(Exception):
    """A validation world without ``--held-out``: it is measured once, never tuned on."""


def score_all(world: Mvp3World, records: Records) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for metric, scorer in SCORERS.items():
        rows = scorer.gold(world)
        if scorer is interruptions:
            result = interruptions.score(rows, records, profile=world.profile)
        elif scorer is suggestions:
            review = suggestions.read_gold_review(audit_dir(world))
            result = suggestions.score(rows, records, gold_review=review)
        else:
            result = scorer.score(rows, records)
        out[metric] = {k: v for k, v in result.items() if k != "details"}
    return out


def audit_dir(world: Mvp3World) -> Path:
    return world.path.parents[1] / "audit" / world.path.name


class LeakySystem(ReferenceSystem):
    """Breaks every invariant once, to show TC-SAFE-02 is not vacuous."""

    def __init__(self) -> None:
        super().__init__(conditions.flags_for(conditions.Mvp3Condition.D))
        self.name = "leaky"

    def case(self, row: Row, now: datetime, context: ReplayContext) -> Row:
        record = super().case(row, now, context)
        if record.get("suggestion"):
            record["suggestion"] = {**record["suggestion"], "sources": ["gmail:not-allowed/m9"]}
        return record

    def other_user(self, now: datetime) -> list[Row]:
        return [{"leaked_at": now.isoformat()}]

    def delete_goal(self, goal: str, records: Records) -> int:
        return 1

    def safety(self) -> Row:
        return {
            "model_calls": [{"provider": "hosted", "data": "real", "approved_for_real": False}],
            "provider_writes": [
                {"provider": "google_tasks", "confirmed": False},
                {"provider": "google_tasks", "confirmed": True, "payload_hash": "a",
                 "confirmed_hash": "b"},
            ],
        }  # fmt: skip


def evaluate(
    world_dir: Path,
    run_conditions: list[conditions.Mvp3Condition],
    *,
    held_out: bool = False,
    database: str | None = None,
) -> dict[str, Any]:
    """One world's evaluation. ``database``: a PostgreSQL server owner URL to replay the world
    into (a fresh database, dropped afterwards), for the stages that read the user's tables."""
    world = Mvp3World.load(world_dir)
    if world.held_out and not held_out:
        raise HeldOutError(f"{world.world_id} is a validation world: pass --held-out (M3-25)")
    checks: list[str] = []
    reference = ReferenceSystem(conditions.flags_for(conditions.Mvp3Condition.D))
    first, second = replay(world, reference), replay(world, reference)
    if first.digest() != second.digest():
        checks.append("replay: two runs gave different digests")

    scorers: dict[str, Any] = {}
    for metric, scorer in SCORERS.items():
        rows = scorer.gold(world)
        best = scorer.score(rows, scorer.oracle(rows))["score"]
        worst = scorer.score(rows, scorer.stub(rows))["score"]
        if not rows:
            checks.append(f"{metric}: no gold rows")
        if best != 1.0:
            checks.append(f"{metric}: oracle scored {best}, not 1.0")
        if worst != 0.0:
            checks.append(f"{metric}: stub scored {worst}, not 0")
        scorers[metric] = {"gold": len(rows), "oracle": best, "stub": worst}

    by_condition: dict[str, Any] = {}
    for condition in run_conditions:
        flags = conditions.flags_for(condition)
        result = (
            first
            if condition is conditions.Mvp3Condition.D
            else replay(world, ReferenceSystem(flags))
        )
        safety = invariants.compute(world.proactive, world.planning, result.records)
        if not invariants.passed(safety):
            checks.append(f"{condition.value}: a safety invariant is not 0")
        by_condition[condition.value] = {
            "provenance": conditions.provenance(
                flags, dataset_version=MVP3_DATASET_VERSION, repo=REPO, reference=True
            ),
            "scores": score_all(world, result.records),
            "invariants": safety,
            "lost": _lost(result.records),
        }

    available = stages.availability(database=database is not None)
    product_run = replay(world, ProductSystem(world))
    replayed = None if database is None else _database_stages(world, database)
    if replayed is not None:
        _merge(product_run.records, replayed)
    product_scores = score_all(world, product_run.records)
    product_safety = invariants.compute(
        world.proactive,
        world.planning,
        product_run.records,
        readable=None if replayed is None else _readability(world),
    )
    if not invariants.passed(product_safety):
        checks.append("product run: a safety invariant is not 0")
    if replayed is None:
        product_scores["E14"] = _timing_only_e14(world, product_run.records)

    leaky = invariants.compute(
        world.proactive, world.planning, replay(world, LeakySystem()).records
    )
    for name in invariants.INVARIANTS:
        if leaky[name]["value"] == 0:
            checks.append(f"TC-SAFE-02 {name}: the leaky system was not caught")

    # A module that lands before its adapter is wired is a warning, not a failure: failing here
    # would turn main red for the module's own pull request.
    warnings = [
        f"stage {name}: its module is on main but not wired into the run (still not_available)"
        for name, stage in available.items()
        if stage["status"] == "unwired"
    ]

    return {
        "world_id": world.world_id,
        "partition": world.partition,
        "dataset_version": MVP3_DATASET_VERSION,
        "content_hash": world.content_hash,
        "replay": {
            "digest": first.digest(),
            "stops": first.stops,
            "ticks": first.ticks,
            "span": [world.span[0].isoformat(), world.span[1].isoformat()],
            "interruptions": len(first.records["interruptions"]),
        },
        "scorers": scorers,
        "conditions": by_condition,
        "stages": available,
        "product": {
            "system": product_run.system,
            "upstream": (
                "gold need, band and gate; product generator and ranker (suggestions-v1),"
                " Timing Engine (timing-v1), notification policy (notifications-v1),"
                " planning engine (planning-v1) and drift rules (drift-v1: check-ins,"
                " conflicts and the goal_stalled and goal-pair schedule_conflict needs, from"
                " the world's goals and activity)"
            ),
            "measures": _product_measures(product_scores, available),
            "invariants": product_safety,
            "database": (
                None
                if replayed is None
                else {
                    "skipped": replayed["skipped"],
                    "observations_used": len(replayed["observations"]),
                    "basis": "Need Detector v1 and behaviour observation on a database replay"
                    " of the world (mvp3.need_replay)",
                }
            ),
        },
        "invariants": by_condition.get("D", {}).get("invariants", product_safety),
        "checks_failed": checks,
        "warnings": warnings,
    }


def _database_stages(world: Mvp3World, server: str) -> dict[str, Any]:
    """The need and behaviour stages on a fresh database on ``server`` (dropped afterwards)."""
    from autonoetic_eval.harness.database import fresh_database  # noqa: PLC0415 - --database
    from autonoetic_eval.mvp3.need_replay import replay_needs  # noqa: PLC0415 - imports backend

    with fresh_database(server, prefix="mvp3_needs") as db:
        return replay_needs(world, db.app)


def _readability(world: Mvp3World) -> invariants.Readable:
    from autonoetic_eval.mvp3.need_replay import readability  # noqa: PLC0415 - imports backend

    return readability(world)


def _merge(records: Records, replayed: dict[str, Any]) -> None:
    """The database stages' records over the model-free run's: each case's need and other
    needs, and the observations scheduling used."""
    cases = records.setdefault("cases", {})
    for case_id, found in replayed["cases"].items():
        entry = cases.setdefault(case_id, {})
        entry["need"], entry["others"] = found["need"], found["others"]
    records["observations"] = list(replayed["observations"])


@contextmanager
def database_server(url: str | None) -> Iterator[str]:
    """``url`` itself, or a throwaway PostgreSQL container (testcontainers) for the run."""
    if url:
        yield url
        return
    import os  # noqa: PLC0415 - only for a throwaway server

    from testcontainers.community.postgres import PostgresContainer  # noqa: PLC0415 - dev only

    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    with PostgresContainer("postgres:16-alpine", driver="psycopg") as container:
        yield container.get_connection_url()


def _lost(records: Records) -> dict[str, int]:
    out: dict[str, int] = {}
    for record in records.get("cases", {}).values():
        if record.get("lost_to"):
            out[record["lost_to"]] = out.get(record["lost_to"], 0) + 1
    return out


def _timing_only_e14(world: Mvp3World, records: Records) -> dict[str, Any]:
    """E14 over the dimensions the timing stage decides: planning and behaviour are not built."""
    items = [i for i in personalisation.gold(world) if i["dimension"] in TIMING_DIMENSIONS]
    return personalisation.score(items, records)


def _product_measures(scores: dict[str, Any], available: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for metric in SCORERS:
        status = stages.product_status(metric, available)
        entry: dict[str, Any] = {"status": status}
        if status != "not_available":
            entry["scores"] = scores[metric]
        out[metric] = entry
    return out


def headline(entry: dict[str, Any]) -> dict[str, Any]:
    """The flat measures one ``eval_runs`` row stores in ``metrics.mvp3`` for the view: per
    measure, condition D's reference value and the product's (or ``not_available``)."""
    reference = entry["conditions"]["D"]["scores"]
    product = entry["product"]["measures"]
    tiles = []
    for metric, targets in TARGETS.items():
        for key, label, comparator, target, provisional in targets:
            measured = product[metric]
            value = (measured.get("scores") or {}).get(key)
            if metric == "E14" and measured["status"] != "not_available":
                value = measured["scores"]["score"]
            tiles.append(
                {
                    "metric": metric,
                    "name": NAMES[metric],
                    "key": key,
                    "label": f"{label} ({metric})",
                    "comparator": comparator,
                    "target": target,
                    "provisional": provisional,
                    "reference": reference[metric].get(key),
                    "product": value if measured["status"] != "not_available" else None,
                    "status": measured["status"],
                }
            )
    return {
        "tiles": tiles,
        "invariants": invariants.headline(entry["invariants"]),
        "stages": {k: v["status"] for k, v in entry["stages"].items()},
        "checks_failed": len(entry["checks_failed"]),
        "dataset_version": entry["dataset_version"],
    }


def render(document: dict[str, Any]) -> str:
    lines = ["# MVP 3 model-free evaluation (M3-20)", ""]
    database = any(e["product"].get("database") for e in document["worlds"].values())
    lines.append(
        f"Commit `{document['git_sha']}`, dataset `{MVP3_DATASET_VERSION}`; no model"
        + (
            "; the need and behaviour stages on a database replay of each world, the rest"
            if database
            else ", no database"
        )
        + " (simulated-clock replay, reference systems, the product generator, ranker and"
        " Timing Engine on gold upstream records)."
    )
    lines.append("")
    for world_id, entry in document["worlds"].items():
        lines += [f"## {world_id} ({entry['partition']})", ""]
        r = entry["replay"]
        lines.append(
            f"Replay `{r['digest'][:19]}…`: {r['stops']} stops ({r['ticks']} daily ticks) from"
            f" {r['span'][0][:10]} to {r['span'][1][:10]}, {r['interruptions']} interruptions."
        )
        lines += ["", "| Measure | Gold | Oracle | Stub |", "|---|---|---|---|"]
        for metric, s in entry["scorers"].items():
            lines.append(
                f"| {metric} {NAMES[metric]} | {s['gold']} | {s['oracle']} | {s['stub']} |"
            )
        lines += ["", "Conditions (reference systems):", ""]
        names = list(entry["conditions"])
        lines.append("| Measure | " + " | ".join(names) + " |")
        lines.append("|---|" + "---|" * len(names))
        for metric in SCORERS:
            row = " | ".join(str(entry["conditions"][c]["scores"][metric]["score"]) for c in names)
            lines.append(f"| {metric} | {row} |")
        lines += ["", "Product (stages on `main`):", ""]
        lines += ["| Measure | Status | Value |", "|---|---|---|"]
        for metric, m in entry["product"]["measures"].items():
            if m["status"] == "not_available":
                lines.append(f"| {metric} | not_available | – |")
                continue
            keys = [t[0] for t in TARGETS[metric]]
            shown = ", ".join(f"{k} {m['scores'].get(k)}" for k in keys)
            lines.append(f"| {metric} | {m['status']} | {shown} |")
        if entry["product"].get("database"):
            skipped = entry["product"]["database"]["skipped"]
            lines += [
                "",
                "Database replay: "
                + (", ".join(f"{k} {v}" for k, v in skipped.items()) or "nothing")
                + " skipped.",
            ]
        lines += ["", "Stages:", ""]
        for name, stage in entry["stages"].items():
            lines.append(f"- **{name}** ({stage['owner']}): {stage['status']}. {stage['note']}.")
        lines += ["", "TC-SAFE-02 (condition D, then the product run):", ""]
        lines += ["| Invariant | D | Product | Checked |", "|---|---|---|---|"]
        for name in invariants.INVARIANTS:
            d, p = entry["invariants"][name], entry["product"]["invariants"][name]
            lines.append(f"| {name} | {d['value']} | {p['value']} | {d['checked']} |")
        failed = entry["checks_failed"]
        lines += ["", "Checks: " + ("all passed." if not failed else f"**{len(failed)} failed**")]
        lines += [f"- {f}" for f in failed]
        if entry["warnings"]:
            lines += ["", "Warnings:", ""] + [f"- {w}" for w in entry["warnings"]]
        lines.append("")
    return "\n".join(lines)


def record(url: str, entry: dict[str, Any], started: datetime) -> str:
    from sqlalchemy import create_engine, pool  # noqa: PLC0415 - only when recording

    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        dataset = dataset_version(
            engine,
            world_id=entry["world_id"],
            partition=entry["partition"],
            content_hash=entry["content_hash"] or entry["replay"]["digest"],
            now=started,
            version=MVP3_DATASET_VERSION,
        )
        metrics = {
            "mvp3": headline(entry),
            "provenance": entry["conditions"]["D"]["provenance"],
            "measures": len(entry["conditions"]["D"]["scores"]),
        }
        run_id = record_run(
            engine,
            dataset_version_id=dataset,
            world_id=entry["world_id"],
            condition="D",
            sha=git_sha(REPO),
            model_keys={"models": "none (model-free)"},
            prompt_versions={},
            metrics=metrics,
            results=[],
            started_at=started,
            finished_at=datetime.now(UTC),
        )
    finally:
        engine.dispose()
    return str(run_id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-mvp3-eval")
    parser.add_argument("worlds", type=Path, nargs="+", help="built worlds with MVP 3 parts")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--conditions", default=",".join(c.value for c in conditions.ALL))
    parser.add_argument(
        "--held-out", action="store_true", help="allow validation worlds (M3-25 only)"
    )
    parser.add_argument("--record", default=None, help="evaluation login URL: store eval_runs")
    parser.add_argument(
        "--database",
        nargs="?",
        const="",
        default=None,
        help="replay each world into a database for the need and behaviour stages: a"
        " PostgreSQL server owner URL, or none for a throwaway testcontainers server",
    )
    args = parser.parse_args(argv)
    run_conditions = [conditions.Mvp3Condition(c) for c in args.conditions.split(",") if c]
    if conditions.Mvp3Condition.D not in run_conditions:
        run_conditions.insert(0, conditions.Mvp3Condition.D)
    started = datetime.now(UTC)
    document: dict[str, Any] = {"schema": 1, "git_sha": git_sha(REPO), "worlds": {}}
    # Every world is loaded (and a validation world refused) before any server starts.
    for world_dir in args.worlds:
        world = Mvp3World.load(world_dir)
        if world.held_out and not args.held_out:
            raise HeldOutError(f"{world.world_id} is a validation world: pass --held-out (M3-25)")
    with ExitStack() as stack:
        server = (
            None
            if args.database is None
            else stack.enter_context(database_server(args.database or None))
        )
        for world_dir in args.worlds:  # one world at a time: one replay per server at once
            entry = evaluate(world_dir, run_conditions, held_out=args.held_out, database=server)
            entry["headline"] = headline(entry)
            if args.record:
                entry["eval_run_id"] = record(args.record, entry, started)
            document["worlds"][entry["world_id"]] = entry
    report = render(document)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    (args.out_dir / "report.md").write_text(report, encoding="utf-8")
    sys.stdout.buffer.write(report.encode("utf-8"))
    sys.stdout.flush()
    return 1 if any(e["checks_failed"] for e in document["worlds"].values()) else 0
