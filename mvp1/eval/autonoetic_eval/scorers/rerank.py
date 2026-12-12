"""E15 feedback reranking on DS6e: the same question asked before and after a fact changed,
with each item's graded relevance (2 states the current value, 1 an outranked or earlier one,
0 the same subject only).

Outputs: ``{"rankings": {pair_id: {"first": [item_id, ...], "second": [item_id, ...]}}}``: the
items as ranked for the first question, and for the second after the negative feedback on the
first answer.

* ``relevance_at_5``: nDCG@5 with the graded gains, for each state; an item the gold doesn't
  grade counts 0, a missing ranking scores 0.
* ``lift_vs_no_feedback``: the second state's relevance@5 over the no-feedback baseline's
  (:func:`no_feedback`, the first ranking's order carried over); target +10%, provisional.
  "Correctness unchanged on a control set" needs the answers too: measured with the real
  model (MVP2 10), not here.

Headline ``score``: relevance@5 of the second state (after feedback).
"""

import math
from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import mean

METRIC = "E15"
GOLD = "mvp2/gold/rerank.jsonl"
K = 5


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    return world.gold("rerank")


def ndcg(ranking: list[str], grades: dict[str, int], k: int = K) -> float | None:
    """nDCG@k with graded gains; None when no item is relevant (nothing to rank)."""
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = sum(((1 << g) - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    if idcg == 0:
        return None
    seen: set[str] = set()
    dcg = 0.0
    for i, item in enumerate(ranking[:k]):
        if item in seen:
            continue
        seen.add(item)
        dcg += ((1 << grades.get(item, 0)) - 1) / math.log2(i + 2)
    return round(dcg / idcg, 4)


def _grades(state: dict[str, Any]) -> dict[str, int]:
    return {str(i["item_id"]): int(i["relevance"]) for i in state["items"]}


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    rankings: dict[str, dict[str, list[str]]] = dict(outputs.get("rankings") or {})
    first: list[float | None] = []
    second: list[float | None] = []
    baseline: list[float | None] = []
    reference = no_feedback(rows)["rankings"]
    for row in rows:
        ranked = rankings.get(str(row["pair_id"])) or {}
        g1, g2 = _grades(row["first"]), _grades(row["second"])
        first.append(ndcg(list(ranked.get("first") or []), g1) if g1 else None)
        second.append(ndcg(list(ranked.get("second") or []), g2))
        baseline.append(ndcg(reference[str(row["pair_id"])]["second"], g2))
    after, before = mean(v or 0.0 for v in second if v is not None), mean(baseline)
    return {
        "score": after,
        "pairs": len(rows),
        "relevance_at_5_first": mean(v or 0.0 for v in first if v is not None),
        "relevance_at_5_second": after,
        "relevance_at_5_no_feedback": before,
        "lift_vs_no_feedback": round(after / before - 1, 4) if before else 0.0,
    }


def _by_relevance(state: dict[str, Any]) -> list[str]:
    items = list(enumerate(state["items"]))
    items.sort(key=lambda pair: (-int(pair[1]["relevance"]), pair[0]))
    return [str(item["item_id"]) for _, item in items]


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "rankings": {
            str(r["pair_id"]): {
                "first": _by_relevance(r["first"]),
                "second": _by_relevance(r["second"]),
            }
            for r in rows
        }
    }


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"rankings": {}}


def no_feedback(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The E15 baseline: the second question ranked as the first was, ignoring the feedback
    (items the first ranking didn't have follow in gold order)."""
    out: dict[str, Any] = {}
    for row in rows:
        first = _by_relevance(row["first"])
        later = [
            str(i["item_id"]) for i in row["second"]["items"] if str(i["item_id"]) not in first
        ]
        out[str(row["pair_id"])] = {"first": first, "second": first + later}
    return {"rankings": out}
