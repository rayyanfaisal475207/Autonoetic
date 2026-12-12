"""Reference outputs per condition (A18): the oracle with what a condition switches off taken
away, so the model-free run shows each flag reaching the scorers and the run records.

* **C**: every scorer's oracle output.
* **C−graph** (graph retriever off): no relation can be read from the graph, so the E05
  relations are empty. Everything else is C's.
* **C−temporal** (validity and supersession off): the system keeps only the latest value of a
  fact. E10 answers a historical or trajectory question with the current value and states a
  vanished value as if it were still true; E11 settles every conflict by "newest wins".

These are not measurements of the system: the real ablations run with the real model
(``autonoetic_eval.harness`` with ``--conditions C,C-graph,C-temporal``) once the graph
retriever (MVP2 6) and the temporal switch exist in the answer service.
"""

from types import ModuleType
from typing import Any

from autonoetic_eval.harness.conditions import ConditionFlags
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import (
    brief,
    conflicts,
    forgetting,
    graph,
    identity,
    longitudinal,
    rerank,
    trust,
    why_not,
)

# Every MVP 2 scorer, by name, in report order.
SCORERS: dict[str, ModuleType] = {
    "identity": identity,
    "graph": graph,
    "longitudinal": longitudinal,
    "forgetting": forgetting,
    "conflicts": conflicts,
    "rerank": rerank,
    "trust": trust,
    "brief": brief,
    "why_not": why_not,
}


def _latest_only(rows: list[dict[str, Any]]) -> dict[str, Any]:
    answers: dict[str, Any] = {}
    for row in rows:
        if row["kind"] == "historical":
            answer = str(row.get("superseded_by") or row["gold_answer"])
        elif row["kind"] == "trajectory":
            answer = str(row["gold_answer"]).split(forgetting.ARROW)[-1]
        elif row["expected_behaviour"] == "abstain":
            answer = str((row.get("forbidden") or [""])[0])
        else:
            answer = str(row["gold_answer"])
        answers[str(row["case_id"])] = {"answer": answer, "abstained": not answer}
    return {"answers": answers}


def reference_outputs(
    world: Mvp2World, gold: dict[str, list[dict[str, Any]]], flags: ConditionFlags
) -> dict[str, Any]:
    outputs = {name: scorer.oracle(gold[name]) for name, scorer in SCORERS.items()}
    if flags.graph is False:
        outputs["graph"] = graph.stub(gold["graph"])
    if flags.temporal is False:
        outputs["forgetting"] = _latest_only(gold["forgetting"])
        outputs["conflicts"] = conflicts.newest_wins(gold["conflicts"], world.learned_at)
    return outputs
