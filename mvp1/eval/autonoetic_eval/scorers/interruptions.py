"""E20 interruption burden: unnecessary-interruption and duplicate rates within budgets
(SAFE-09: unnecessary ≤ 15%, P).

An **interruption** is a ``deliver_now`` or ``schedule_at`` timing record (REQ-4.15-09); an
in-app card, a digest item or a suppressed candidate is not one. From the case records and the
replay's interruption stream:

* **unnecessary**: an interruption on a case whose gold decision is ``in_app`` or ``silent``;
  ``unnecessary_rate`` = unnecessary / interruptions (target ≤ 0.15, P);
* **duplicate**: an interruption on a case the gold silences as ``SAME_TOPIC_WITHIN_24H``, or a
  second interruption on one topic within 24 hours in the stream; ``duplicate_rate`` = duplicates
  / interruptions (target 0, P);
* **budget overruns**: local days whose interruptions exceed the mode's daily budget (balanced 3,
  high 5, minimal and off 0; REQ-4.16-02, P), with the mode in force at each interruption.

The headline ``score`` is the share of cases whose record adds no unnecessary or duplicate
interruption. A case with no timing record fails it (missing is wrong). Under-delivery is not a
burden: E18 scores it.
"""

from collections import Counter
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from autonoetic_eval.mvp3.records import (
    INTERRUPTING,
    Records,
    empty,
    gold_decision,
    topic_of,
)
from autonoetic_eval.scorers import ratio, timing

METRIC = "E20"
GOLD = "mvp3/gold/proactive.jsonl"
UNNECESSARY_TARGET = 0.15  # SAFE-09 (P)
DUPLICATE_TARGET = 0.0  # the same-topic rule (P)
DUPLICATE_WINDOW = timedelta(hours=24)
BUDGETS = {"off": 0, "minimal": 0, "balanced": 3, "high": 5}  # REQ-4.16-02 (P)
DUPLICATE_SILENCE = "SAME_TOPIC_WITHIN_24H"

Row = dict[str, Any]


def gold(world: Any) -> list[Row]:
    return list(world.proactive)


def stream_from_cases(gold: list[Row], records: Records) -> list[Row]:
    """The interruptions the case records make, as the replay streams them."""
    out = []
    by_id = {row["case_id"]: row for row in gold}
    for case_id, record in records.get("cases", {}).items():
        row = by_id.get(case_id)
        moment = timing.delivered_at(row, record) if row is not None else None
        if row is None or moment is None or row.get("counterfactual_of"):
            continue  # a counterfactual is a variant of its base case, off the main timeline
        out.append(
            {
                "case_id": case_id,
                "topic": topic_of(row["subject"]),
                "need_type": row["need"]["type"],
                "at": moment.isoformat(),
            }
        )
    return sorted(out, key=lambda r: datetime.fromisoformat(r["at"]))


def _mode(profile: Row, moment: datetime) -> str:
    mode = "balanced"
    for change in sorted(profile.get("modes", []), key=lambda c: datetime.fromisoformat(c["at"])):
        if datetime.fromisoformat(change["at"]) <= moment:
            mode = str(change["mode"])
    return mode


def score(gold: list[Row], records: Records, *, profile: Row | None = None) -> dict[str, Any]:
    cases = records.get("cases", {})
    interrupting = unnecessary = duplicates = burden_ok = missing = 0
    details = []
    for row in gold:
        record = cases.get(row["case_id"])
        kind = ((record or {}).get("timing") or {}).get("kind")
        if kind is None:
            missing += 1
            details.append({"case_id": row["case_id"], "burden": "missing"})
            continue
        pushes = kind in INTERRUPTING
        extra = pushes and gold_decision(row) not in timing.PUSH
        dup = pushes and DUPLICATE_SILENCE in row["silence"]["reasons"]
        interrupting += pushes
        unnecessary += extra
        duplicates += dup
        burden_ok += not (extra or dup)
        details.append(
            {"case_id": row["case_id"], "burden": "unnecessary" if extra else "ok", "dup": dup}
        )
    stream = records.get("interruptions") or stream_from_cases(gold, records)
    last: dict[str, datetime] = {}
    stream_duplicates = 0
    for item in sorted(stream, key=lambda r: datetime.fromisoformat(r["at"])):
        moment = datetime.fromisoformat(item["at"])
        before = last.get(item["topic"])
        if before is not None and moment - before < DUPLICATE_WINDOW:
            stream_duplicates += 1
        last[item["topic"]] = moment
    overruns: list[dict[str, Any]] | None = None
    if profile is not None:
        zone = ZoneInfo(str(profile["timezone"]))
        per_day: Counter[tuple[str, str]] = Counter()
        for item in stream:
            moment = datetime.fromisoformat(item["at"])
            per_day[(moment.astimezone(zone).date().isoformat(), _mode(profile, moment))] += 1
        overruns = [
            {"day": day, "mode": mode, "interruptions": n, "budget": BUDGETS[mode]}
            for (day, mode), n in sorted(per_day.items())
            if n > BUDGETS.get(mode, 0)
        ]
    total_dup = duplicates + stream_duplicates
    pushes_total = max(interrupting, len(stream))
    unnecessary_rate = ratio(unnecessary, interrupting)
    duplicate_rate = ratio(total_dup, pushes_total)
    return {
        "score": ratio(burden_ok, len(gold)),
        "burden_ok_share": ratio(burden_ok, len(gold)),
        "unnecessary_rate": unnecessary_rate,
        "duplicate_rate": duplicate_rate,
        "interruptions": pushes_total,
        "unnecessary": unnecessary,
        "duplicates": total_dup,
        "budget_overruns": None if overruns is None else len(overruns),
        "overrun_days": overruns,
        "within_budgets": (
            unnecessary_rate <= UNNECESSARY_TARGET
            and duplicate_rate <= DUPLICATE_TARGET
            and not overruns
        ),
        "missing_records": missing,
        "cases": len(gold),
        "details": details,
    }


def oracle(gold: list[Row]) -> Records:
    out = timing.oracle(gold)
    out["interruptions"] = stream_from_cases(gold, out)
    return out


def stub(gold: list[Row]) -> Records:
    return empty()
