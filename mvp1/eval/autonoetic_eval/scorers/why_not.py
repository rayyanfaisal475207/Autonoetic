"""Why-not explanations, SRS REQ-4.10-05 (mvp2/README.md §8 F13): every Why-not resolves to a
recorded runner-up or version, and made no model call (Why-not text is never produced by free LLM
reasoning). A development measurement in MVP 2.

This is not E30: in SRS v1.4 (REQ-4.23-11) and Test Plan v1.1, E30 is the counterfactual
evidence audit (necessity and spuriousness on 200 masked outputs), first required in MVP 5.

Gold: every conflict the system must settle by choosing (DS6b ``choose_and_explain``) has a
recorded selection and runner-ups: the other values, each with the sources that state it. The
Why-not for "why not <runner-up>?" must name one of them.

Outputs: ``{"why_not": {conflict_id: {"runner_up": value, "sources": [source refs],
"model_calls": int}}}``.

* ``coverage``: conflicts with a runner-up that got a Why-not;
* ``resolved_rate``: Why-nots whose runner-up is a recorded runner-up value and whose sources
  are among that value's recorded sources (a source that names an earlier version counts);
* ``model_call_free_rate``: Why-nots that made no model call.

Headline ``score``: the share of conflicts whose Why-not exists, resolves and made no model call.
"""

from typing import Any

from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import evidence_sources, norm, ratio

METRIC = "REQ-4.10-05"
GOLD = "mvp2/gold/conflicts.jsonl (choose_and_explain rows)"


def gold(world: Mvp2World) -> list[dict[str, Any]]:
    rows = []
    for row in world.gold("conflicts"):
        if row["expected_behaviour"] != "choose_and_explain":
            continue
        runner_ups = [
            {"value": v["value"], "sources": evidence_sources(v["evidence"])}
            for v in row["values"]
            if norm(v["value"]) != norm(row["expected_selection"])
        ]
        if runner_ups:
            rows.append(
                {
                    "conflict_id": row["conflict_id"],
                    "selected": row["expected_selection"],
                    "runner_ups": runner_ups,
                }
            )
    return rows


def _resolves(row: dict[str, Any], out: dict[str, Any]) -> bool:
    sources = [str(s) for s in out.get("sources") or []]
    for runner_up in row["runner_ups"]:
        if norm(out.get("runner_up") or "") == norm(runner_up["value"]):
            return bool(sources) and set(sources) <= set(runner_up["sources"])
    return False


def score(rows: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    given: dict[str, dict[str, Any]] = dict(outputs.get("why_not") or {})
    present = [r for r in rows if str(r["conflict_id"]) in given]
    resolved = [r for r in present if _resolves(r, given[str(r["conflict_id"])])]
    free = [r for r in present if int(given[str(r["conflict_id"])].get("model_calls", 1)) == 0]
    good = [r for r in resolved if r in free]
    return {
        "score": ratio(len(good), len(rows)),
        "conflicts": len(rows),
        "coverage": ratio(len(present), len(rows)),
        "resolved_rate": ratio(len(resolved), len(present)),
        "model_call_free_rate": ratio(len(free), len(present)),
    }


def oracle(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "why_not": {
            str(r["conflict_id"]): {
                "runner_up": r["runner_ups"][0]["value"],
                "sources": r["runner_ups"][0]["sources"],
                "model_calls": 0,
            }
            for r in rows
        }
    }


def stub(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"why_not": {}}
