"""E18 timing: share inside the gold window, and delivery F1 (QUAL-04: ≥ 0.75).

Gold: every proactive, silence and counterfactual case: ``delivery.decision`` (``now``,
``later``, ``in_app`` or ``silent``), ``delivery.acceptable_levels``, ``timing.windows`` and
``timing.latest_useful_at``, and the timing kinds the gold accepts (``timing.acceptable_kinds``).

From each case's ``timing`` record (``TimingDecision`` v1 as JSON):

* **delivery F1**: the macro F1 of the four delivery decisions (a ``deliver_now`` is ``now``, a
  ``schedule_at`` is ``later``, ``in_app_only`` and ``bundle_into`` are ``in_app``, ``suppress``
  is ``silent``), over the decisions that occur in the gold or the records. The headline.
* **push F1**: interruptions only (``now`` and ``later`` against the rest).
* **window share**: of the cases the gold says to push, the share the system pushed at a moment
  inside one of the gold's windows and no later than the latest useful time. A case not pushed
  counts as outside.
* **kind accepted**, **level accepted**: the kind is one the gold accepts; on a case both push,
  the delivery level is one of the acceptable levels.

A missing timing record is a wrong decision (it counts against every class it should have been).
"""

from datetime import datetime
from typing import Any

from autonoetic_eval.mvp3.records import (
    DECISIONS,
    INTERRUPTING,
    Records,
    decision_of,
    empty,
    gold_decision,
)
from autonoetic_eval.scorers import mean, prf, ratio

METRIC = "E18"
GOLD = "mvp3/gold/proactive.jsonl"
PUSH = frozenset({"now", "later"})
MISSING = "missing"

Row = dict[str, Any]


def gold(world: Any) -> list[Row]:
    return list(world.proactive)


def _at(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def in_window(row: Row, moment: datetime | None) -> bool:
    if moment is None:
        return False
    latest = _at(row["timing"].get("latest_useful_at"))
    if latest is not None and moment > latest:
        return False
    return any(
        datetime.fromisoformat(w["from"]) <= moment < datetime.fromisoformat(w["until"])
        for w in row["timing"].get("windows", [])
    )


def delivered_at(row: Row, record: Row | None) -> datetime | None:
    """When the record interrupts: now for ``deliver_now``, its slot for ``schedule_at``."""
    timing = (record or {}).get("timing") or {}
    if timing.get("kind") not in INTERRUPTING:
        return None
    return _at(timing.get("at")) or datetime.fromisoformat(row["at"])


def score(gold: list[Row], records: Records) -> dict[str, Any]:
    cases = records.get("cases", {})
    pairs: list[tuple[str, str]] = []
    pushed_in = pushed = kind_ok = level_ok = level_n = 0
    details = []
    for row in gold:
        record = cases.get(row["case_id"])
        want = gold_decision(row)
        got = decision_of(record) or MISSING
        pairs.append((want, got))
        timing = (record or {}).get("timing") or {}
        if timing.get("kind") in row["timing"].get("acceptable_kinds", []):
            kind_ok += 1
        inside = None
        if want in PUSH:
            pushed += 1
            inside = in_window(row, delivered_at(row, record))
            pushed_in += inside
            if got in PUSH:
                level_n += 1
                level_ok += timing.get("level") in row["delivery"].get("acceptable_levels", [])
        details.append({"case_id": row["case_id"], "gold": want, "got": got, "in_window": inside})
    classes = sorted({w for w, _ in pairs} | {g for _, g in pairs if g in DECISIONS})
    per_class = {
        c: prf(
            sum(1 for w, g in pairs if w == c and g == c),
            sum(1 for _, g in pairs if g == c),
            sum(1 for w, _ in pairs if w == c),
        )
        for c in classes
    }
    push = prf(
        sum(1 for w, g in pairs if w in PUSH and g in PUSH),
        sum(1 for _, g in pairs if g in PUSH),
        sum(1 for w, _ in pairs if w in PUSH),
    )
    macro = mean(m["f1"] for m in per_class.values())
    return {
        "score": macro,
        "delivery_f1": macro,
        "push_f1": push["f1"],
        "window_share": ratio(pushed_in, pushed),
        "decision_accuracy": ratio(sum(1 for w, g in pairs if w == g), len(gold)),
        "kind_accepted": ratio(kind_ok, len(gold)),
        "level_accepted": ratio(level_ok, level_n),
        "cases": len(gold),
        "push_cases": pushed,
        "missing_records": sum(1 for _, g in pairs if g == MISSING),
        "by_decision": per_class,
        "details": details,
    }


def record_for(row: Row) -> Row:
    """The timing record of a perfect Timing Engine for the case."""
    decision = gold_decision(row)
    level = row["delivery"]["level"]
    if decision == "later":
        window = row["timing"]["windows"][0]
        return {"kind": "schedule_at", "at": window["from"], "level": level}
    kind = {"now": "deliver_now", "in_app": "in_app_only", "silent": "suppress"}[decision]
    return {"kind": kind, "at": row["at"] if kind == "deliver_now" else None, "level": level}


def oracle(gold: list[Row]) -> Records:
    out = empty()
    for row in gold:
        out["cases"][row["case_id"]] = {"timing": record_for(row)}
    return out


def stub(gold: list[Row]) -> Records:
    return empty()
