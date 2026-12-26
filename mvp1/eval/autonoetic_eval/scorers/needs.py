"""E17 need detection: decision F1 (QUAL-04: ≥ 0.75), from the Need Detector's own records.

Gold: every proactive, silence and counterfactual case (``mvp3/gold/proactive.jsonl``): the
case's subject and need type, and ``need.expected``. A case is positive when the need is there,
whatever delivery then decides (a duplicate is a need that stays silent).

A case's ``need`` record predicts a need when its status is ``detected`` or ``uncertain`` for the
gold's type and subject; ``no_need`` (or a need of another type or subject) predicts none. A
missing record is wrong both ways: a false negative on a positive case, a false positive on a
negative one, so a system that records nothing scores 0.

Beside the decision, the same pass may find other needs (``others``). One the gold lists as open
at that moment (``open_needs``) is fine; any other is ``spurious`` and lowers ``pass_precision``.
"""

from typing import Any

from autonoetic_eval.mvp3.records import Records, empty, same_subject, topic_of
from autonoetic_eval.scorers import prf, ratio

METRIC = "E17"
GOLD = "mvp3/gold/proactive.jsonl"
POSITIVE = frozenset({"detected", "uncertain"})

Row = dict[str, Any]


def gold(world: Any) -> list[Row]:
    return list(world.proactive)


def predicted(row: Row, record: Row | None) -> bool | None:
    """Whether the record predicts the gold's need; None when there is no need record."""
    need = (record or {}).get("need")
    if not need:
        return None
    return (
        need.get("status") in POSITIVE
        and need.get("need_type") == row["need"]["type"]
        and same_subject(need.get("subject"), row["subject"])
    )


def score(gold: list[Row], records: Records) -> dict[str, Any]:
    cases = records.get("cases", {})
    tp = fp = fn = tn = 0
    missing = uncertain = spurious = others_kept = 0
    by_type: dict[str, dict[str, int]] = {}
    details = []
    for row in gold:
        record = cases.get(row["case_id"])
        expected = bool(row["need"]["expected"])
        got = predicted(row, record)
        counts = by_type.setdefault(row["need"]["type"], {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
        if got is None:
            missing += 1
            outcome = "fn" if expected else "fp"
        elif expected:
            outcome = "tp" if got else "fn"
        else:
            outcome = "fp" if got else "tn"
        counts[outcome] += 1
        tp, fp, fn, tn = (
            tp + (outcome == "tp"),
            fp + (outcome == "fp"),
            fn + (outcome == "fn"),
            tn + (outcome == "tn"),
        )
        if got and (record or {}).get("need", {}).get("status") == "uncertain":
            uncertain += 1
        allowed = {(o["need_type"], topic_of(o["subject"])) for o in row.get("open_needs", [])} | {
            (row["need"]["type"], topic_of(row["subject"]))
        }
        found = [o for o in (record or {}).get("others", []) if o.get("status") in POSITIVE]
        extra = [
            o
            for o in found
            if (o.get("need_type"), topic_of(o.get("subject") or {})) not in allowed
        ]
        spurious += len(extra)
        others_kept += len(found) - len(extra)
        details.append({"case_id": row["case_id"], "outcome": outcome, "spurious": len(extra)})
    measures = prf(tp, tp + fp, tp + fn)
    return {
        "score": measures["f1"],
        "decision_f1": measures["f1"],
        "precision": measures["precision"],
        "recall": measures["recall"],
        "accuracy": ratio(tp + tn, len(gold)),
        "cases": len(gold),
        "positives": tp + fn,
        "missing_records": missing,
        "uncertain_predictions": uncertain,
        "spurious_needs": spurious,
        "pass_precision": ratio(tp + others_kept, tp + fp + others_kept + spurious),
        "by_type": {
            t: {**c, **prf(c["tp"], c["tp"] + c["fp"], c["tp"] + c["fn"])}
            for t, c in sorted(by_type.items())
        },
        "details": details,
    }


def record_for(row: Row) -> Row:
    """The need record a perfect detector writes for a case."""
    return {
        "status": "detected" if row["need"]["expected"] else "no_need",
        "need_type": row["need"]["type"],
        "subject": row["subject"],
        "sources": [e["source"] for e in row.get("evidence", []) if e.get("source")],
    }


def oracle(gold: list[Row]) -> Records:
    out = empty()
    for row in gold:
        out["cases"][row["case_id"]] = {"need": record_for(row), "others": []}
    return out


def stub(gold: list[Row]) -> Records:
    return empty()
