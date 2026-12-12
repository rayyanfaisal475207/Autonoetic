"""Re-score E06 nDCG@10 in saved ``<world>-cases.json`` reports without a model.

Before the fix in ``scoring._new_hit_ranks``, DCG credited every retrieved item that overlapped
any gold item, so several chunks of one gold span were counted several times and nDCG@10 could
exceed 1. The corrected scorer gives one gain per gold item, at its first-ranked hit.

Reports written since the fix keep ``e06_gold_hits`` per case, so they are re-scored exactly.
Older reports kept only each case's Recall@10, MRR and (inflated) nDCG@10:

* the number of gold items covered is ``recall * len(gold)``; the first hit's rank is ``1/MRR``;
* the old DCG is the sum of ``1/log2(rank + 2)`` over every hit rank, so the set of hit ranks
  is recovered from it by subset sum (the values are saved at full precision);
* with one gold item covered, or only one hit rank, the corrected value is exact. Otherwise the
  new gains sit at some of the hit ranks; the report gives the lowest and highest possible value.

``python -m autonoetic_eval.harness.rescore_ndcg <report-folder> [<world dir>...]``
"""

import argparse
import itertools
import json
import math
from pathlib import Path
from typing import Any

from autonoetic_eval.harness.cases import load_cases

DATASETS = Path(__file__).resolve().parents[3] / "datasets" / "worlds"
K = 10


def _gain(rank: int) -> float:
    return 1 / math.log2(rank + 2)


def _ideal(n_gold: int) -> float:
    return sum(_gain(i) for i in range(min(n_gold, K)))


def _hit_ranks(first: int, old_dcg: float) -> list[int] | None:
    rest = old_dcg - _gain(first)
    later = list(range(first + 1, K))
    for size in range(len(later) + 1):
        for combo in itertools.combinations(later, size):
            if abs(sum(_gain(r) for r in combo) - rest) < 1e-6:
                return [first, *combo]
    return None


def rescore_case(row: dict[str, Any], n_gold: int) -> tuple[float, float]:
    """(lowest, highest) corrected nDCG@10 for one saved case; equal when exact."""
    e06 = row["scores"]["e06"]
    ideal = _ideal(n_gold)
    hits = row["scores"].get("e06_gold_hits")
    if hits is not None:  # written by the fixed harness: exact
        seen: set[int] = set()
        dcg = 0.0
        for rank, covered in enumerate(hits[:K]):
            if set(covered) - seen:
                dcg += _gain(rank)
                seen |= set(covered)
        value = dcg / ideal if ideal else 0.0
        return value, value
    if not e06["mrr"]:
        return 0.0, 0.0
    first = round(1 / e06["mrr"]) - 1
    covered = round(e06["recall_at_10"] * n_gold)
    ranks = _hit_ranks(first, e06["ndcg_at_10"] * ideal) or list(range(first, K))
    lowest = _gain(first) / ideal
    if covered <= 1 or len(ranks) == 1:
        return lowest, lowest
    highest = sum(_gain(r) for r in ranks[: min(covered, len(ranks))]) / ideal
    return lowest, highest


def rescore_report(path: Path, world: Path) -> dict[str, dict[str, Any]]:
    gold = {c.case_id: len(c.gold_evidence) for c in load_cases(world)}
    saved = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for condition, rows in saved.items():
        scored = [r for r in rows if r["scores"]["e06"] is not None]
        bounds = [rescore_case(r, gold[r["case_id"]]) for r in scored]
        old = [r["scores"]["e06"]["ndcg_at_10"] for r in scored]
        n = len(bounds)
        out[condition] = {
            "cases": n,
            "old": round(sum(old) / n, 4) if n else None,
            "low": round(sum(b[0] for b in bounds) / n, 4) if n else None,
            "high": round(sum(b[1] for b in bounds) / n, 4) if n else None,
            "exact_cases": sum(1 for b in bounds if b[0] == b[1]),
            "old_above_one": sum(1 for v in old if v > 1 + 1e-9),
            "per_case": {
                r["case_id"]: [round(b[0], 6), round(b[1], 6)]
                for r, b in zip(scored, bounds, strict=True)
            },
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rescore-ndcg")
    parser.add_argument("report", type=Path, help="a report folder with <world>-cases.json")
    parser.add_argument("--json", type=Path, help="also write the result here")
    args = parser.parse_args(argv)
    result = {}
    print("| World | Condition | Old nDCG@10 | Corrected | Exact cases | Old > 1 |")
    print("|---|---|---|---|---|---|")
    for path in sorted(args.report.glob("*-cases.json")):
        world = path.name.removesuffix("-cases.json")
        result[world] = rescore_report(path, DATASETS / world)
        for condition, r in result[world].items():
            value = (
                f"{r['low']:.3f}" if r["low"] == r["high"] else f"{r['low']:.3f}–{r['high']:.3f}"
            )
            print(
                f"| {world} | {condition} | {r['old']:.3f} | {value} |"
                f" {r['exact_cases']}/{r['cases']} | {r['old_above_one']} |"
            )
    if args.json:
        args.json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
