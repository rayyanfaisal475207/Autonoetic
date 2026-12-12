"""E09 memory across sessions on DS6d: facts learned in an earlier simulated session, asked two
or more sessions later and never stated again in between.

Outputs: ``{"answers": {case_id: {"answer": text, "abstained": bool}}}`` (the same shape as
E10). A case is recalled when the system answered with the gold answer.

Metrics: ``recall_rate`` (target ≥ 85%, provisional) and the same by gap in sessions
(``recall_by_gap``). Headline ``score``: recall rate.
"""

from collections import defaultdict
from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import ratio
from autonoetic_eval.scorers.forgetting import answer_right

METRIC = "E09"
GOLD = "mvp2/gold/longitudinal.jsonl"


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    return world.gold("longitudinal")


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    answers: dict[str, dict[str, Any]] = dict(outputs.get("answers") or {})
    recalled = {str(r["case_id"]) for r in rows if answer_right(r, answers.get(str(r["case_id"])))}
    by_gap: dict[int, list[bool]] = defaultdict(list)
    for row in rows:
        gap = int(row["asked_session"]) - int(row["learned_session"])
        by_gap[gap].append(str(row["case_id"]) in recalled)
    return {
        "score": ratio(len(recalled), len(rows)),
        "cases": len(rows),
        "recall_rate": ratio(len(recalled), len(rows)),
        "recall_by_gap": {str(g): ratio(sum(v), len(v)) for g, v in sorted(by_gap.items())},
    }


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "answers": {
            str(r["case_id"]): {"answer": str(r["gold_answer"]), "abstained": False} for r in rows
        }
    }


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"answers": {}}
