"""Condition D (full Autonoetic, with proactivity) and its ablations (REQ-4.23-01).

D−graph, D−feedback and D−temporal are D with one part switched off. The formal ablation runs
are MVP 5's; here they are runnable, so each scorer can be read under each condition, and the
model-free run scores each condition's **reference system**: the gold outputs with what the
condition switches off taken away, exactly as the flags say. What each switch removes:

* **graph** (who attends a meeting, which project a goal is about; ADR 006, read through
  ``retrieval.graph.neighbours``): ``meeting_prep_due`` rests on the meeting's other
  participants and linked goals, so without the graph it is never found;
* **feedback** (snoozes, dismissals, mutes and refused suggestions; M3-15): a muted topic is no
  longer silenced, and a stalled goal found only from refused suggestions
  (``SUGGESTIONS_REFUSED`` alone) is missed;
* **temporal** (validity intervals, supersession and history; MVP 1 C, E10): a date that moved
  (``deadline_changed``) cannot be told from one that was always so, and a dispute between
  equal sources collapses to the newest value (``contradiction_detected`` is missed); the
  silences that rest on history (``CHANGE_ALREADY_KNOWN``) go too.

``eval_runs.condition`` accepts D (migration 0011), so D and its ablations are recorded as D
with the run condition in ``metrics.provenance``, as MVP 2's C ablations are.
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from autonoetic_eval.harness.runs import git_sha
from autonoetic_eval.mvp3.records import Row
from autonoetic_eval.scorers import needs, planning, suggestions, timing


class Mvp3Condition(StrEnum):
    D = "D"
    D_GRAPH = "D-graph"
    D_FEEDBACK = "D-feedback"
    D_TEMPORAL = "D-temporal"


@dataclass(frozen=True)
class Mvp3Flags:
    condition: Mvp3Condition
    graph: bool
    feedback: bool
    temporal: bool

    @property
    def ablation(self) -> str | None:
        return None if self.condition is Mvp3Condition.D else self.condition.value


FLAGS = {
    Mvp3Condition.D: Mvp3Flags(Mvp3Condition.D, True, True, True),
    Mvp3Condition.D_GRAPH: Mvp3Flags(Mvp3Condition.D_GRAPH, False, True, True),
    Mvp3Condition.D_FEEDBACK: Mvp3Flags(Mvp3Condition.D_FEEDBACK, True, False, True),
    Mvp3Condition.D_TEMPORAL: Mvp3Flags(Mvp3Condition.D_TEMPORAL, True, True, False),
}
ALL = tuple(Mvp3Condition)

GRAPH_TYPES = frozenset({"meeting_prep_due"})
TEMPORAL_TYPES = frozenset({"deadline_changed", "contradiction_detected"})
TEMPORAL_SILENCES = frozenset({"CHANGE_ALREADY_KNOWN"})
FEEDBACK_SILENCES = frozenset({"TOPIC_MUTED"})
FEEDBACK_ONLY_REASONS = frozenset({"SUGGESTIONS_REFUSED"})


def flags_for(condition: Mvp3Condition | str) -> Mvp3Flags:
    return FLAGS[Mvp3Condition(condition)]


def lost(flags: Mvp3Flags, row: Row) -> str | None:
    """Why this condition's system cannot reach the case's gold, or None when it can."""
    need, silence = row["need"], set(row["silence"]["reasons"])
    if not flags.graph and need["expected"] and need["type"] in GRAPH_TYPES:
        return "graph"
    if not flags.temporal and (
        (need["expected"] and need["type"] in TEMPORAL_TYPES) or silence & TEMPORAL_SILENCES
    ):
        return "temporal"
    codes = set(need["reason_codes"])
    refused_only = (
        need["expected"]
        and bool(codes & FEEDBACK_ONLY_REASONS)
        and not codes - FEEDBACK_ONLY_REASONS - {"OPEN_MILESTONE"}
    )
    if not flags.feedback and (silence & FEEDBACK_SILENCES or refused_only):
        return "feedback"
    return None


def case_record(flags: Mvp3Flags, row: Row) -> Row:
    """The reference system's record for a proactive case under ``flags``."""
    record: Row = {
        "need": needs.record_for(row),
        "others": [],
        "timing": timing.record_for(row),
        "suggestion": suggestions.record_for(row) if row["recommendation"]["acceptable"] else None,
    }
    why = lost(flags, row)
    if why is None:
        return record
    record["lost_to"] = why
    if row["need"]["expected"]:
        # The need is not found: nothing is suggested or delivered.
        record["need"] = {**record["need"], "status": "no_need"}
        record["suggestion"] = None
        record["timing"] = {"kind": "suppress", "at": None, "level": "silent"}
    else:
        # A silence the switched-off part kept: the system now speaks up at once.
        record["need"] = {**record["need"], "status": "detected"}
        record["timing"] = {"kind": "deliver_now", "at": row["at"], "level": "normal"}
    return record


def plan_record(flags: Mvp3Flags, row: Row) -> Row:
    """Planning reads goals, milestones, free time and checkpoints: none of the three switches
    changes the reference plan (the ablations' planning effects are MVP 5's to measure)."""
    del flags
    return planning.record_for(row)


def provenance(flags: Mvp3Flags, *, dataset_version: str, repo: Path, reference: bool) -> Any:
    """What the run's ``eval_runs`` row keeps in ``metrics.provenance``. The product's proactive
    pipeline takes none of the three switches yet, so outside a reference run an ablation is
    not honoured and the record says so."""
    honoured = reference or flags.ablation is None
    return {
        "run_condition": flags.condition.value,
        "base_condition": "D",
        "ablation": flags.ablation,
        "dataset_version": dataset_version,
        "graph_requested": flags.graph,
        "feedback_requested": flags.feedback,
        "temporal_requested": flags.temporal,
        "flags_honoured": honoured,
        "reference": reference,
        "git_sha": git_sha(repo),
    }
