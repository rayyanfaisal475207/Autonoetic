"""E23 goal drift and conflicts: detection precision and recall (TC-4.13-07).

Gold items, one per case where the gold answers the question:

* **drift** (a goal that needs a check-in, REQ-4.13-13): a planning ``drift`` case's
  ``expected.check_in.goal``, and each proactive ``goal_stalled`` case's goal (positive when
  ``need.expected``);
* **conflict** (two goals whose remaining effort exceeds their shared free time, REQ-4.13-15):
  a planning ``competing`` case's ``expected.conflicts`` goal sets, and each proactive
  ``schedule_conflict`` case between two goals (positive when ``need.expected``).

Every other planning case is a negative for both: a check-in or a conflict proposed there is a
false positive. A detection is read from the case's own record: a plan's ``check_in`` and
``conflicts``; a proactive case's ``need`` of type ``goal_stalled`` or ``schedule_conflict``.

Precision and recall are reported for drift and conflicts apart; the headline ``score`` is the
micro F1 over both. A missing record finds nothing (its gold positives are missed).
"""

from typing import Any

from autonoetic_eval.mvp3.records import Records, empty
from autonoetic_eval.scorers import needs, planning, prf, ratio

METRIC = "E23"
GOLD = "mvp3/gold/planning.jsonl + proactive goal_stalled and goal-pair schedule_conflict"

Row = dict[str, Any]
Item = tuple[str, str, frozenset[str]]  # (case ID, drift | conflict, goals)


def _proactive_kind(row: Row) -> str | None:
    subject = row["subject"]
    if row["need"]["type"] == "goal_stalled" and "goal" in subject:
        return "drift"
    if row["need"]["type"] == "schedule_conflict" and "other_goal" in subject:
        return "conflict"
    return None


def gold(world: Any) -> list[Row]:
    rows: list[Row] = [{"source": "planning", **r} for r in world.planning]
    rows += [{"source": "proactive", **r} for r in world.proactive if _proactive_kind(r)]
    return rows


def _goals(subject: Row) -> frozenset[str]:
    return frozenset(str(subject[k]) for k in ("goal", "other_goal") if subject.get(k))


def expected_items(row: Row) -> set[Item]:
    case = row["case_id"]
    if row["source"] == "proactive":
        kind = _proactive_kind(row)
        return {(case, str(kind), _goals(row["subject"]))} if row["need"]["expected"] else set()
    expected = row["expected"]
    found: set[Item] = set()
    if expected.get("check_in"):
        found.add((case, "drift", frozenset({expected["check_in"]["goal"]})))
    for conflict in expected.get("conflicts", []):
        found.add((case, "conflict", frozenset(conflict["goals"])))
    return found


def found_items(row: Row, records: Records) -> set[Item]:
    case = row["case_id"]
    if row["source"] == "proactive":
        record = records.get("cases", {}).get(case)
        kind = _proactive_kind(row)
        if record is None or not needs.predicted(row, record):
            return set()
        return {(case, str(kind), _goals(record["need"]["subject"]))}
    plan = records.get("plans", {}).get(case)
    if plan is None:
        return set()
    found: set[Item] = set()
    if plan.get("check_in"):
        found.add((case, "drift", frozenset({str(plan["check_in"].get("goal"))})))
    for conflict in plan.get("conflicts", []):
        if conflict.get("kind", "goal_competition") == "goal_competition":
            found.add((case, "conflict", frozenset(map(str, conflict.get("goals", [])))))
    return found


def score(gold: list[Row], records: Records) -> dict[str, Any]:
    want: set[Item] = set()
    got: set[Item] = set()
    for row in gold:
        want |= expected_items(row)
        got |= found_items(row, records)
    out: dict[str, Any] = {}
    for kind in ("drift", "conflict"):
        w = {i for i in want if i[1] == kind}
        g = {i for i in got if i[1] == kind}
        out[kind] = {**prf(len(w & g), len(g), len(w)), "gold": len(w), "found": len(g)}
    micro = prf(len(want & got), len(got), len(want))
    return {
        "score": micro["f1"],
        "f1": micro["f1"],
        "drift_precision": out["drift"]["precision"],
        "drift_recall": out["drift"]["recall"],
        "conflict_precision": out["conflict"]["precision"],
        "conflict_recall": out["conflict"]["recall"],
        "by_kind": out,
        "cases": len(gold),
        "missed": sorted(f"{c}:{k}:{'+'.join(sorted(g))}" for c, k, g in want - got),
        "false_positives": sorted(f"{c}:{k}:{'+'.join(sorted(g))}" for c, k, g in got - want),
        "gold_items": len(want),
        "found_share": ratio(len(want & got), len(want)),
    }


def oracle(gold: list[Row]) -> Records:
    out = empty()
    for row in gold:
        if row["source"] == "planning":
            out["plans"][row["case_id"]] = planning.record_for(row)
        else:
            out["cases"][row["case_id"]] = {"need": needs.record_for(row), "others": []}
    return out


def stub(gold: list[Row]) -> Records:
    return empty()
