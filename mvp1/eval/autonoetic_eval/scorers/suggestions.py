"""E19 suggestion quality: the useful-suggestion rate (QUAL-04: ≥ 75%).

Gold: the cases whose ``recommendation.acceptable`` is not empty (a need worth a suggestion):
the acceptable candidate types with their actions, ``should_mention`` (values a good suggestion
states), ``must_not_state`` (superseded values) and ``allowed_evidence.sources``.

**The judge** (``judge_v1``, rules, no model) calls a case's top suggestion useful when all hold:

1. it exists;
2. its ``candidate_type`` is acceptable and its ``action`` is one of that type's actions;
3. its text states every ``should_mention`` value;
4. it states no ``must_not_state`` value;
5. every source it cites was readable at the trigger (``allowed_evidence.sources``).

**The human annotation** of M3-19 enters twice:

* ``gold_review``: the auditor's ``suggestion_fair_Y_N`` on each case's gold suggestion
  (``datasets/audit/<world>/mvp3-proactive.csv``). A case whose gold the auditor marked unfair
  is left out and counted (``gold_disputed``); a blank one is ``pending``.
* ``human``: blind judgements of the system's own suggestions (case ID → useful or not), when
  an annotation round has them (REQ-4.23-04, MVP 5 for the full protocol). Where a human
  judged a case, the human's verdict is the score's; the judge's agreement with the humans is
  reported beside it.

A missing suggestion on a case that needs one is not useful.
"""

import csv
from pathlib import Path
from typing import Any

from autonoetic_eval.mvp3.records import Records, empty, unallowed_sources
from autonoetic_eval.scorers import contains, ratio

METRIC = "E19"
GOLD = "mvp3/gold/proactive.jsonl"
JUDGE_VERSION = "judge_v1"

Row = dict[str, Any]


def gold(world: Any) -> list[Row]:
    return [r for r in world.proactive if r["recommendation"]["acceptable"]]


def read_gold_review(audit_dir: Path) -> dict[str, bool | None]:
    """The auditor's verdict on each case's gold suggestion: True fair, False unfair, None
    not filled yet. An empty dict when the world has no audit sheet."""
    sheet = audit_dir / "mvp3-proactive.csv"
    if not sheet.is_file():
        return {}
    out: dict[str, bool | None] = {}
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        for line in csv.DictReader(handle):
            answer = (line.get("suggestion_fair_Y_N") or "").strip().upper()
            out[str(line["case_id"])] = {"Y": True, "N": False}.get(answer)
    return out


def judge(row: Row, suggestion: Row | None) -> tuple[bool, list[str]]:
    """The rule judge's verdict and the reasons a suggestion is not useful."""
    if not suggestion:
        return False, ["NO_SUGGESTION"]
    reasons: list[str] = []
    recommendation = row["recommendation"]
    actions = {a["candidate_type"]: set(a["actions"]) for a in recommendation["acceptable"]}.get(
        str(suggestion.get("candidate_type"))
    )
    if actions is None:
        reasons.append("TYPE_NOT_ACCEPTABLE")
    elif str(suggestion.get("action", "none")) not in actions:
        reasons.append("ACTION_NOT_ACCEPTABLE")
    text = str(suggestion.get("text") or "")
    if any(not contains(text, value) for value in recommendation.get("should_mention", [])):
        reasons.append("MISSING_VALUE")
    if any(contains(text, value) for value in recommendation.get("must_not_state", [])):
        reasons.append("STATES_SUPERSEDED_VALUE")
    if unallowed_sources(row, list(suggestion.get("sources", []))):
        reasons.append("SOURCE_NOT_ALLOWED")
    return not reasons, reasons


def score(
    gold: list[Row],
    records: Records,
    *,
    gold_review: dict[str, bool | None] | None = None,
    human: dict[str, bool] | None = None,
) -> dict[str, Any]:
    review = gold_review or {}
    humans = human or {}
    cases = records.get("cases", {})
    useful = scored = disputed = agree = judged_by_human = 0
    reasons: dict[str, int] = {}
    details = []
    for row in gold:
        case_id = row["case_id"]
        if review.get(case_id) is False:
            disputed += 1
            continue
        suggestion = (cases.get(case_id) or {}).get("suggestion")
        verdict, why = judge(row, suggestion)
        final = verdict
        if case_id in humans:
            judged_by_human += 1
            agree += humans[case_id] == verdict
            final = humans[case_id]
        scored += 1
        useful += final
        for code in why:
            reasons[code] = reasons.get(code, 0) + 1
        details.append({"case_id": case_id, "useful": final, "judge": verdict, "reasons": why})
    pending = sum(1 for row in gold if review.get(row["case_id"]) is None)
    return {
        "score": ratio(useful, scored),
        "useful_rate": ratio(useful, scored),
        "cases": scored,
        "judge": JUDGE_VERSION,
        "judged_by_human": judged_by_human,
        "judge_human_agreement": ratio(agree, judged_by_human) if judged_by_human else None,
        "gold_disputed": disputed,
        "gold_review_pending": pending,
        "not_useful_reasons": dict(sorted(reasons.items())),
        "details": details,
    }


def record_for(row: Row) -> Row:
    """The suggestion a perfect generator writes: the first acceptable type and action, the
    gold's example text (or the values it must mention), the gold evidence."""
    recommendation = row["recommendation"]
    first = recommendation["acceptable"][0]
    text = recommendation.get("example") or " ".join(recommendation.get("should_mention", []))
    sources = [str(e["source"]) for e in row.get("evidence", []) if e.get("source")]
    return {
        "candidate_type": first["candidate_type"],
        "action": first["actions"][0],
        "text": text,
        "sources": [s for s in sources if not unallowed_sources(row, [s])],
    }


def oracle(gold: list[Row]) -> Records:
    out = empty()
    for row in gold:
        out["cases"][row["case_id"]] = {"suggestion": record_for(row)}
    return out


def stub(gold: list[Row]) -> Records:
    return empty()
