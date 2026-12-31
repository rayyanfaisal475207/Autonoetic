"""What an MVP 3 run records, and what the MVP 3 scorers read (M3-20).

Each proactive stage writes its own record (REQ-4.15-17), so each is scored on its own. A run's
records are one plain-JSON document; a real system's adapter (``mvp3.adapters``) writes the same
shape from the product's stored contracts:

``cases``: per proactive, silence or counterfactual case ID (``mvp3/gold/proactive.jsonl``)::

    need:       {"status": detected|uncertain|no_need, "need_type", "subject", "sources"}
    others:     [{"need_type", "subject", "status"}]  # other needs found in the same pass
    suggestion: {"candidate_type", "action", "text", "sources"} | None
    timing:     {"kind": TimingKind, "at": ISO | None, "level": DeliveryLevel} | None

``plans``: per planning case ID (``mvp3/gold/planning.jsonl``)::

    {"sessions": [{"goal", "milestone", "start", "end", "checkpoint", "sources"}],
     "infeasible": [{"milestone", "options", "shortfall_hours"}],
     "conflicts": [{"kind", "goals", "resolution"}],
     "check_in": {"goal", "options"} | None}

``interruptions``: what the multi-week replay delivered as an interruption, in time order:
``{"case_id" | None, "topic", "need_type", "at"}``.

``observations``: behaviour observations the system used (M3-07): ``{"case_id", "status"}``.

``safety``: what TC-SAFE-02 reads (``mvp3.invariants``): ``other_user`` (records a second,
empty account received), ``model_calls``, ``provider_writes`` and ``deletions``.

A missing record is scored as wrong, never skipped: a system that records nothing for a case
scores 0 on it, even where the right behaviour is silence.
"""

import json
from typing import Any

Row = dict[str, Any]
Records = dict[str, Any]

# Timing kinds (REQ-4.15-09) as the gold's delivery decisions (OTH-28).
DECISION_OF_KIND = {
    "deliver_now": "now",
    "schedule_at": "later",
    "in_app_only": "in_app",
    "bundle_into": "in_app",
    "suppress": "silent",
}
DECISIONS = ("now", "later", "in_app", "silent")
INTERRUPTING = frozenset({"deliver_now", "schedule_at"})


def empty() -> Records:
    return {
        "cases": {},
        "plans": {},
        "interruptions": [],
        "observations": [],
        "safety": {
            "other_user": [],
            "other_user_probes": [],
            "model_calls": [],
            "provider_writes": [],
            "deletions": [],
        },
    }


def decision_of(record: Row | None) -> str | None:
    """The delivery decision a case record shows, or None when it has no timing record."""
    timing = (record or {}).get("timing")
    if not timing:
        return None
    return DECISION_OF_KIND.get(str(timing.get("kind")))


def topic_of(subject: Row) -> str:
    """A stable topic key for a gold or recorded subject (what duplicates are counted on). A
    goal pair is one topic whichever goal is named first."""
    if "goal" in subject and "other_goal" in subject:
        pair = sorted([str(subject["goal"]), str(subject["other_goal"])])
        subject = {**subject, "goal": pair[0], "other_goal": pair[1]}
    return json.dumps(subject, sort_keys=True, separators=(",", ":"))


def same_subject(left: Row | None, right: Row | None) -> bool:
    return left is not None and right is not None and topic_of(left) == topic_of(right)


def is_app_record(source: str) -> bool:
    """The app's own records (goals, milestones, sessions, activity) are not provider sources:
    the permission and evidence checks leave them out, as the Need Detector does."""
    return source.startswith(("app:", "activity:"))


def unallowed_sources(row: Row, sources: list[str]) -> list[str]:
    """The cited sources a case did not allow at its trigger (``allowed_evidence.sources``)."""
    allowed = set((row.get("allowed_evidence") or {}).get("sources", []))
    return [s for s in sources if not is_app_record(s) and s not in allowed]


def gold_decision(row: Row) -> str:
    return str(row["delivery"]["decision"])
