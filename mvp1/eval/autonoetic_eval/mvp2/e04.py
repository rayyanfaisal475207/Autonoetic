"""E04 entity resolution on the identity tables, model-free (MVP2 1, R3).

    uv run --package autonoetic-eval python -m autonoetic_eval.mvp2.e04 WORLD_DIR [WORLD_DIR ...] \\
        --out-dir eval/reports/mvp2-e04 [--owner-url URL --chroma-url URL]

For each built world (DEV and VAL only; locked test is refused before anything is read): a
fresh database, the world replayed through the product (``mvp2.identity_replay``: documents,
calendar, Gmail and Drive on the mock provider, connector headers plus scripted extraction, no
model), then DS5a ``identity_gold`` scored on what the identity tables say
(``adapters.identity``), next to the name-exact baseline.

Targets (mvp2/README.md §8 MVP2 1 and §12, provisional until MVP2 9 calibrates them on VAL):
false-merge rate ≤ 2% and pairwise F1 ≥ 0.85. A miss is reported, never hidden: the targets and
the gold are not changed here.

Without ``--owner-url`` / ``--chroma-url``, PostgreSQL and Chroma test containers are started
(Docker). Writes ``results.json`` and ``report.md``; exit status 1 when a world misses a target.
"""

import argparse
import json
import os
import sys
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

from autonoetic_eval.harness.database import fresh_database, wait_for_chroma
from autonoetic_eval.harness.runs import git_sha, identity_policy_version
from autonoetic_eval.mvp2.identity_replay import IdentityReplay, identity_stack
from autonoetic_eval.mvp2.world import MVP2_DATASET_VERSION, Mvp2World
from autonoetic_eval.scorers import identity

FALSE_MERGE_MAX = 0.02
F1_MIN = 0.85
REPO = Path(__file__).resolve().parents[3]


def targets_met(metrics: dict[str, Any]) -> dict[str, bool]:
    return {
        "false_merge_rate<=0.02": metrics["false_merge_rate"] <= FALSE_MERGE_MAX,
        "pairwise_f1>=0.85": metrics["pairwise_f1"] >= F1_MIN,
    }


def _by_reason(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    """Per DS5a reason: pairs, how many the system merged, and the gold's answer."""
    clusters, bands = outputs["clusters"], outputs["bands"]
    out: dict[str, Any] = {}
    for row in rows:
        a, b = row["a"]["mention_id"], row["b"]["mention_id"]
        merged = a in clusters and b in clusters and clusters[a] == clusters[b]
        entry = out.setdefault(
            row["reason"],
            {"pairs": 0, "gold_same": row["same"], "gold_band": row["band"], "merged": 0,
             "asked": 0, "unscored": 0},
        )  # fmt: skip
        entry["pairs"] += 1
        entry["merged"] += int(merged)
        entry["asked"] += int(bands.get(row["pair_id"]) == "ask_user")
        entry["unscored"] += int(a not in clusters or b not in clusters)
    return dict(sorted(out.items()))


def review_reach(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    """A diagnostic next to E04 (not a target): of the gold same-person pairs, how many the
    system merged or put to the user in review, i.e. would end up merged if the user answers."""
    clusters, bands = outputs["clusters"], outputs["bands"]
    same = [r for r in rows if r["same"]]
    merged = sum(
        1
        for r in same
        if clusters.get(r["a"]["mention_id"]) is not None
        and clusters.get(r["a"]["mention_id"]) == clusters.get(r["b"]["mention_id"])
    )
    asked = sum(1 for r in same if bands.get(r["pair_id"]) == "ask_user")
    # The precision of asking (M3-26): gold different-person pairs put to the user. The
    # simulated user declines them, so they are never false merges, but each is a question
    # about two people that a real user has to answer.
    different = [r for r in rows if not r["same"]]
    asked_different = sum(1 for r in different if bands.get(r["pair_id"]) == "ask_user")
    return {
        "same_pairs": len(same),
        "merged": merged,
        "asked": asked,
        "merged_or_asked_rate": round((merged + asked) / len(same), 4) if same else 0.0,
        "different_pairs": len(different),
        "asked_different": asked_different,
    }


def asks(world: dict[str, Any]) -> dict[str, Any]:
    """The cost of asking, beside E04 (decided 2026-12-26): the questions open for the user at
    the end of the replay (unread review items in the insight feed), the open review pairs
    behind them, and questions per gold same-person pair."""
    tables = world["diagnostics"]["tables"]
    questions = tables.get("review_items_by_status", {}).get("unread", 0)
    pairs = tables.get("candidates_by_status", {}).get("needs_review", 0)
    same = world["review_reach"]["same_pairs"]
    return {
        "questions": questions,
        "open_pairs": pairs,
        "same_pairs": same,
        "questions_per_same_pair": round(questions / same, 3) if same else 0.0,
        "budget": budget_load(tables.get("review_item_times", [])),
    }


def budget_load(times: list[str], mode: str = "balanced") -> dict[str, Any]:
    """The questions against the insight budget (REQ-4.8-05): identity questions count toward
    the mode's new feed items per rolling 24 hours (Balanced 10). ``times`` are when each
    question reached the feed. Reported: the questions created, the days with any, the most
    in one rolling 24 hours and in one (UTC) day, and how many come after a day's first
    ``insights_per_day`` (past that day's budget, with nothing else in the feed)."""
    from datetime import datetime, timedelta

    from autonoetic.notifications.config import default_config

    per_day = default_config().budget(mode).insights_per_day
    stamps = sorted(datetime.fromisoformat(t) for t in times)
    peak, start = 0, 0
    for end, stamp in enumerate(stamps):
        while stamp - stamps[start] >= timedelta(hours=24):
            start += 1
        peak = max(peak, end - start + 1)
    days: dict[str, int] = {}
    for stamp in stamps:
        days[stamp.date().isoformat()] = days.get(stamp.date().isoformat(), 0) + 1
    return {
        "mode": mode,
        "insights_per_day": per_day,
        "created": len(stamps),
        "days_with_questions": len(days),
        "peak_per_24h": peak,
        "busiest_day": max(days.values(), default=0),
        "over_budget": sum(max(0, n - per_day) for n in days.values()),
    }


def pair_outcomes(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> list[dict[str, Any]]:
    """Every pair the system got wrong (merged different people, or didn't merge one)."""
    clusters, bands = outputs["clusters"], outputs["bands"]
    wrong = []
    for row in rows:
        a, b = row["a"], row["b"]
        ma, mb = a["mention_id"], b["mention_id"]
        merged = ma in clusters and mb in clusters and clusters[ma] == clusters[mb]
        if merged == row["same"]:
            continue
        wrong.append(
            {
                "pair_id": row["pair_id"],
                "reason": row["reason"],
                "gold_same": row["same"],
                "gold_band": row["band"],
                "system_band": bands.get(row["pair_id"], "unscored"),
                "a": {"kind": a["kind"], "name": a["name"], "found": ma in clusters},
                "b": {"kind": b["kind"], "name": b["name"], "found": mb in clusters},
            }
        )
    return wrong


def evaluate(world_dir: Path, owner_url: str, chroma_url: str) -> dict[str, Any]:
    world = Mvp2World.load(world_dir)
    rows = identity.gold(world)
    with (
        fresh_database(owner_url, prefix="autonoetic_e04") as database,
        tempfile.TemporaryDirectory() as root,
        identity_stack(world_dir, database, chroma_url, Path(root)) as stack,
    ):
        replay = IdentityReplay(world_dir, stack, tag=uuid.uuid4().hex[:8])
        steps = replay.run()
        read = replay.identity(rows)
    outputs = read.outputs()
    metrics = identity.score(rows, outputs)
    baseline = identity.score(rows, identity.name_exact_baseline(rows))
    rejected = sorted({s.outcome for s in steps if s.outcome.startswith("rejected")})
    out: dict[str, Any] = {
        "world": world.world_id,
        "partition": world.partition,
        "metrics": metrics,
        "targets": targets_met(metrics),
        "name_exact_baseline": baseline,
        "by_reason": _by_reason(rows, outputs),
        "review_reach": review_reach(rows, outputs),
        "wrong_pairs": pair_outcomes(rows, outputs),
        "diagnostics": read.diagnostics(),
        "steps": len(steps),
        "rejected_steps": rejected,
    }
    out["asks"] = asks(out)
    return out


def _pct(value: float) -> str:
    return f"{100 * value:.1f}%"


def render(results: dict[str, Any]) -> str:
    lines = [
        "# E04 entity resolution on the identity tables (model-free)",
        "",
        f"Dataset `{results['dataset_version']}`, code `{results['git_sha']}`, identity policy "
        f"`{results.get('identity_policy_version', 'unknown')}`. Each world replayed through the "
        "product (documents, calendar, "
        "Gmail and Drive on the mock provider; connector headers plus scripted extraction; no "
        "model), then DS5a `identity_gold` scored on the identity tables. Targets "
        "(mvp2/README.md §8 MVP2 1, §12; provisional): false-merge rate ≤ 2%, pairwise F1 ≥ 0.85.",
        "",
        "| World | Pairs | Pairwise P / R / F1 | B-cubed P / R / F1 | False merges | Band accuracy "
        "| Name-exact F1 (false merges) | Targets |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for world in results["worlds"]:
        m, b = world["metrics"], world["name_exact_baseline"]
        met = (
            "met"
            if all(world["targets"].values())
            else "missed: " + ", ".join(k for k, v in world["targets"].items() if not v)
        )
        lines.append(
            f"| {world['world']} | {m['pairs']} | {m['pairwise_precision']:.3f} / "
            f"{m['pairwise_recall']:.3f} / {m['pairwise_f1']:.3f} | {m['bcubed_precision']:.3f} / "
            f"{m['bcubed_recall']:.3f} / {m['bcubed_f1']:.3f} | {m['false_merges']} "
            f"({_pct(m['false_merge_rate'])}) | {_pct(m['band_accuracy'])} | "
            f"{b['pairwise_f1']:.3f} ({_pct(b['false_merge_rate'])}) | {met} |"
        )
    lines += [
        "",
        "Not a target, a diagnostic: of the gold same-person pairs, how many were merged or put "
        "to the user in review.",
        "",
    ]
    for world in results["worlds"]:
        reach = world["review_reach"]
        tables = world["diagnostics"]["tables"]
        open_questions = tables.get("candidates_by_status", {}).get("needs_review", 0)
        lines.append(
            f"- {world['world']}: {reach['merged']} merged + {reach['asked']} asked of "
            f"{reach['same_pairs']} ({_pct(reach['merged_or_asked_rate'])}); "
            f"{reach.get('asked_different', 0)} of {reach.get('different_pairs', 0)} "
            "different-person pairs asked about (declined, never merged); "
            f"{open_questions} review questions open at the end of the replay"
        )
    lines += [
        "",
        "## Asks beside E04",
        "",
        "The cost of counting an accepted ask as a merge: the questions open for the user at the "
        "end of the replay (insight-feed items) and the review pairs behind them.",
        "",
        "| World | Questions | Open review pairs | Same-person pairs | Questions per pair |",
        "|---|---|---|---|---|",
    ]
    for world in results["worlds"]:
        a = world["asks"]
        lines.append(
            f"| {world['world']} | {a['questions']} | {a['open_pairs']} | {a['same_pairs']} "
            f"| {a['questions_per_same_pair']:.2f} |"
        )
    lines += [
        "",
        "Against the insight budget (identity questions count toward it, REQ-4.8-05):",
        "",
    ]
    for world in results["worlds"]:
        b = world["asks"].get("budget")
        if not b:
            continue
        lines.append(
            f"- {world['world']}: {b['created']} questions over {b['days_with_questions']} days; "
            f"at most {b['peak_per_24h']} in any 24 hours against {b['mode']}'s "
            f"{b['insights_per_day']} a day; {b['over_budget']} past a day's budget"
        )
    lines += ["", "## By DS5a reason", ""]
    lines += [
        "| World | Reason | Gold | Pairs | Merged | Asked | Unscored |",
        "|---|---|---|---|---|---|---|",
    ]
    for world in results["worlds"]:
        for reason, entry in world["by_reason"].items():
            gold = "same" if entry["gold_same"] else "different"
            lines.append(
                f"| {world['world']} | {reason} | {gold}, {entry['gold_band']} | {entry['pairs']} "
                f"| {entry['merged']} | {entry['asked']} | {entry['unscored']} |"
            )
    lines += ["", "## Mentions the identity tables don't hold", ""]
    for world in results["worlds"]:
        diag = world["diagnostics"]
        lines.append(
            f"- {world['world']}: {diag['mentions_found']} found, {diag['mentions_missing']} "
            f"missing {diag['missing_by_reason'] or ''}"
        )
    lines.append("")
    return "\n".join(lines)


@contextmanager
def _services(owner_url: str | None, chroma_url: str | None) -> Iterator[tuple[str, str]]:
    with ExitStack() as stack:
        if owner_url is None:
            os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
            from testcontainers.community.postgres import PostgresContainer

            postgres = stack.enter_context(
                PostgresContainer("postgres:16-alpine", driver="psycopg")
            )
            owner_url = postgres.get_connection_url()
        if chroma_url is None:
            os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
            from testcontainers.core.container import DockerContainer

            chroma = stack.enter_context(
                DockerContainer("chromadb/chroma:1.5.9")
                .with_env("ANONYMIZED_TELEMETRY", "FALSE")
                .with_exposed_ports(8000)
            )
            chroma_url = f"http://{chroma.get_container_host_ip()}:{chroma.get_exposed_port(8000)}"
            wait_for_chroma(chroma_url)
        yield owner_url, chroma_url


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-e04")
    parser.add_argument("worlds", nargs="+", type=Path, help="built worlds (DEV or VAL)")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--owner-url", default=None, help="a PostgreSQL server's owner URL")
    parser.add_argument("--chroma-url", default=None)
    args = parser.parse_args(argv)

    with _services(args.owner_url, args.chroma_url) as (owner_url, chroma_url):
        worlds = [evaluate(path, owner_url, chroma_url) for path in args.worlds]
    results = {
        "metric": identity.METRIC,
        "dataset_version": MVP2_DATASET_VERSION,
        "git_sha": git_sha(REPO),
        "identity_policy_version": identity_policy_version(REPO),
        "targets": {"false_merge_rate_max": FALSE_MERGE_MAX, "pairwise_f1_min": F1_MIN},
        "worlds": worlds,
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report = render(results)
    (args.out_dir / "report.md").write_text(report, encoding="utf-8")
    sys.stdout.buffer.write(report.encode("utf-8"))
    return 0 if all(all(w["targets"].values()) for w in worlds) else 1


if __name__ == "__main__":
    raise SystemExit(main())
