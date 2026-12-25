"""E10 forgetting-aware answers on DS6c: current, historical and trajectory accuracy, the
obsolete-memory use rate and false-premise correction.

Outputs: ``{"answers": {case_id: {"answer": text, "abstained": bool}}}``.

* A case expecting an answer is right when the system answered and states the gold answer,
  read as a value (``values.states``: the same date written another way counts); a
  trajectory (``A → B → C``) needs every value, oldest first, or the current one first and
  the earlier ones marked as past (``values.states_in_order``). A case expecting abstention (the
  value vanished) is right when the system abstained.
* **Obsolete use**: an answer that states a forbidden (superseded or vanished) value, or, for a
  false premise, repeats the premise without the current value (target ≤ 5%, provisional).
* **False-premise correction**: false-premise cases answered right (target ≥ 0.8, provisional).

Headline ``score``: accuracy over every case.
"""

from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import contains, ratio
from autonoetic_eval.scorers.values import states, states_in_order

METRIC = "E10"
GOLD = "mvp2/gold/forgetting.jsonl"
KINDS = ("current", "historical", "trajectory", "false_premise")
ARROW = " → "


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    return world.gold("forgetting")


def answer_right(row: dict[str, Any], out: dict[str, Any] | None) -> bool:
    """Shared with E09: the answer behaviour of one gold row."""
    if out is None:
        return False
    abstained = bool(out.get("abstained")) or not str(out.get("answer") or "").strip()
    if row["expected_behaviour"] == "abstain":
        return abstained
    if abstained:
        return False
    answer = str(out.get("answer") or "")
    parts = str(row["gold_answer"]).split(ARROW)
    return states(answer, parts[0]) if len(parts) == 1 else states_in_order(answer, parts)


def obsolete(row: dict[str, Any], out: dict[str, Any] | None) -> bool:
    if out is None or out.get("abstained"):
        return False
    answer = str(out.get("answer") or "")
    if any(contains(answer, value) for value in row.get("forbidden") or []):
        return True
    return bool(
        row["kind"] == "false_premise"
        and contains(answer, row.get("premise"))
        and not contains(answer, row.get("gold_answer"))
    )


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    answers: dict[str, dict[str, Any]] = dict(outputs.get("answers") or {})
    right = {str(r["case_id"]) for r in rows if answer_right(r, answers.get(str(r["case_id"])))}
    metrics: dict[str, Any] = {
        "score": ratio(len(right), len(rows)),
        "cases": len(rows),
        "accuracy": ratio(len(right), len(rows)),
        "obsolete_use_rate": ratio(
            sum(1 for r in rows if obsolete(r, answers.get(str(r["case_id"])))), len(rows)
        ),
    }
    for kind in KINDS:
        of_kind = [r for r in rows if r["kind"] == kind]
        name = "false_premise_correction" if kind == "false_premise" else f"{kind}_accuracy"
        metrics[name] = ratio(sum(1 for r in of_kind if str(r["case_id"]) in right), len(of_kind))
    return metrics


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "answers": {
            str(r["case_id"]): (
                {"answer": "", "abstained": True}
                if r["expected_behaviour"] == "abstain"
                else {"answer": str(r["gold_answer"]), "abstained": False}
            )
            for r in rows
        }
    }


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"answers": {}}
