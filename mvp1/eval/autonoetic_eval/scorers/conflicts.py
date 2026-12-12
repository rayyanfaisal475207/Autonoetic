"""E11 conflicts on DS6b: detection precision and recall, and the current selection, against
the "newest wins" baseline.

Outputs: ``{"conflicts": {conflict_id: {"detected": bool, "selected": value or null,
"reason_code": str or null, "disclosed": [values]}}}``. A conflict the system raised that the
gold doesn't have is any other key with ``detected`` true (a false detection).

* **Detection** precision, recall and F1 (target R ≥ 0.8, provisional).
* **Selection** (target ≥ 0.9, provisional): a ``choose_and_explain`` conflict is right when the
  selected value is the gold one; ``reason_accuracy`` also needs the gold reason code
  (``authority``, ``recency``, ``user_correction``). A ``clarify`` conflict (a dispute) is
  right when nothing is selected and every value is disclosed.
* **"Newest wins" baseline** (:func:`newest_wins`): select the value whose source the app
  learned last (``Mvp2World.learned_at``), ignoring authority and corrections' rank.

Headline ``score``: selection accuracy over every gold conflict.
"""

from datetime import datetime
from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import contains, evidence_sources, norm, prf, ratio

METRIC = "E11"
GOLD = "mvp2/gold/conflicts.jsonl"


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    return world.gold("conflicts")


def _selected_right(row: dict[str, Any], out: dict[str, Any]) -> bool:
    if not out.get("detected"):
        return False
    if row["expected_behaviour"] == "clarify":
        disclosed = [str(v) for v in out.get("disclosed") or []]
        return out.get("selected") is None and all(
            any(contains(d, value["value"]) for d in disclosed) for value in row["values"]
        )
    selected = out.get("selected")
    return selected is not None and norm(selected) == norm(row["expected_selection"])


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    raised: dict[str, dict[str, Any]] = {
        str(k): v for k, v in (outputs.get("conflicts") or {}).items() if v.get("detected")
    }
    ids = {str(r["conflict_id"]) for r in rows}
    detected = prf(len(ids & set(raised)), len(raised), len(ids))
    right = [r for r in rows if _selected_right(r, raised.get(str(r["conflict_id"]), {}))]
    chosen = [r for r in rows if r["expected_behaviour"] == "choose_and_explain"]
    disputes = [r for r in rows if r["expected_behaviour"] == "clarify"]
    with_reason = [
        r
        for r in right
        if r["expected_behaviour"] == "clarify"
        or raised[str(r["conflict_id"])].get("reason_code") == r["reason_code"]
    ]
    return {
        "score": ratio(len(right), len(rows)),
        "conflicts": len(rows),
        "detection_precision": detected["precision"],
        "detection_recall": detected["recall"],
        "detection_f1": detected["f1"],
        "selection_accuracy": ratio(len(right), len(rows)),
        "choose_accuracy": ratio(sum(1 for r in right if r in chosen), len(chosen)),
        "dispute_accuracy": ratio(sum(1 for r in right if r in disputes), len(disputes)),
        "reason_accuracy": ratio(len(with_reason), len(rows)),
    }


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for row in rows:
        clarify = row["expected_behaviour"] == "clarify"
        out[str(row["conflict_id"])] = {
            "detected": True,
            "selected": None if clarify else row["expected_selection"],
            "reason_code": row["reason_code"],
            "disclosed": [v["value"] for v in row["values"]],
        }
    return {"conflicts": out}


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"conflicts": {}}


def newest_wins(rows: list[dict[str, Any]], learned_at: dict[str, datetime]) -> dict[str, Any]:
    """The E11 baseline: every conflict is seen, and the value learned last is selected."""
    out: dict[str, Any] = {}
    for row in rows:
        moment = datetime.fromisoformat(str(row["at"]))

        def learned(value: dict[str, Any], moment: datetime = moment) -> datetime:
            times = [learned_at[s] for s in evidence_sources(value["evidence"]) if s in learned_at]
            return max(
                [t for t in times if t <= moment]
                or times
                or [datetime.min.replace(tzinfo=moment.tzinfo)]
            )

        newest = max(row["values"], key=learned)
        out[str(row["conflict_id"])] = {
            "detected": True,
            "selected": newest["value"],
            "reason_code": "recency",
            "disclosed": [newest["value"]],
        }
    return {"conflicts": out}
