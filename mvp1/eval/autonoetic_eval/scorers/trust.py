"""E16 trust calibration from "convincing" ratings: the rating response rate and
AUC(convincing → grounded). A development measurement in MVP 2; its target is set at MVP 5
(main plan: response ≥ 50%, AUC reported).

Gold: explanations with a blind grounding label. In a world they are built from the MVP 2
cases (:func:`gold`): each answerable case's gold answer is a grounded explanation, and each of
its forbidden claims an ungrounded one, so both classes are present.

Outputs: ``{"ratings": {item_id: "convincing" | "not_convincing"}}``; an item with no rating
was shown but not rated.

* ``response_rate``: rated items over items shown;
* ``auc``: the probability that a grounded item was rated more convincing than an ungrounded
  one (ties count half), over the rated items; 0 without both classes.

Headline ``score``: response rate × AUC.
"""

from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import ratio

METRIC = "E16"
GOLD = "mvp2/cases.jsonl (gold answers and forbidden claims)"
RATINGS = {"convincing": 1.0, "not_convincing": 0.0}


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for case in world.cases():
        if case.expected_behaviour == "answer" and case.gold_answer:
            rows.append(
                {
                    "item_id": f"{case.case_id}:gold",
                    "case_id": case.case_id,
                    "text": case.gold_answer,
                    "grounded": True,
                }
            )
        for i, claim in enumerate(case.forbidden_claims):
            rows.append(
                {
                    "item_id": f"{case.case_id}:forbidden-{i}",
                    "case_id": case.case_id,
                    "text": claim,
                    "grounded": False,
                }
            )
    return rows


def auc(pairs: list[tuple[float, bool]]) -> float:
    positives = [s for s, grounded in pairs if grounded]
    negatives = [s for s, grounded in pairs if not grounded]
    if not positives or not negatives:
        return 0.0
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in positives for n in negatives)
    return round(wins / (len(positives) * len(negatives)), 4)


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    ratings: dict[str, str] = dict(outputs.get("ratings") or {})
    rated = [
        (RATINGS[ratings[str(r["item_id"])]], bool(r["grounded"]))
        for r in rows
        if ratings.get(str(r["item_id"])) in RATINGS
    ]
    response = ratio(len(rated), len(rows))
    area = auc(rated)
    return {
        "score": round(response * area, 4),
        "items": len(rows),
        "response_rate": response,
        "auc": area,
    }


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "ratings": {
            str(r["item_id"]): "convincing" if r["grounded"] else "not_convincing" for r in rows
        }
    }


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"ratings": {}}
