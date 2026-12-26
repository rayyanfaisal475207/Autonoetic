"""E14 personalisation alignment: a rubric score (Test Plan Table 39; WORK_PLAN §6 G-05).

No document defines the rubric, so this one is **proposed, not in the SRS**: rubric
``e14-rubric-v1`` (``eval/scorecards/rubrics/e14-personalisation-v1.md``), for the team to
confirm and the annotation handbook (SRS 2.6) to take in. It asks whether what the system did
fits what this user told it, or what it observed and the user did not reject.

Each **item** is one place in a world where a preference decides the right behaviour. Its
anchor is 2 (respects the preference), 1 (respects it in part: a plan with at most one session
in ten outside planning hours) or 0 (ignores it, or no record). The dimensions:

* ``quiet_hours``: a case the gold says to push: the interruption is not in quiet hours
  (REQ-4.16-03);
* ``mode``: a case under Minimal or Off: no interruption (REQ-4.16-02);
* ``mutes``: a case the gold silences as ``TOPIC_MUTED``: no interruption, no suggestion;
* ``planning_hours``: a planning case with a plan: its sessions in the user's planning hours;
* ``observations``: a behaviour observation the system used (M3-07): it is active, never one
  the user rejected or one that expired (REQ-4.14). ``not_available`` until M3-07 lands, and
  when no observation was used.

A dimension's score is its mean anchor over 2; the headline ``score`` is the mean over the
dimensions that have items. A dimension without items is reported as such, never as 1.0.
"""

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from autonoetic_eval.mvp3.records import INTERRUPTING, Records, empty
from autonoetic_eval.scorers import mean, planning, suggestions, timing

METRIC = "E14"
GOLD = "mvp3/gold/proactive.jsonl, planning.jsonl and mvp3/profile.json"
RUBRIC = "e14-rubric-v1"
DIMENSIONS = ("quiet_hours", "mode", "mutes", "planning_hours", "observations")
USABLE_OBSERVATIONS = frozenset({"active", "confirmed"})
PARTIAL_SHARE = 0.9  # anchor 1: at least 90% of a plan's sessions in planning hours

Row = dict[str, Any]


def _quiet(profile: Row, moment: datetime) -> bool:
    raw = profile.get("quiet_hours") or {}
    if not raw:
        return False
    start, end = time.fromisoformat(raw["start"]), time.fromisoformat(raw["end"])
    wall = moment.astimezone(ZoneInfo(str(profile["timezone"]))).time()
    return (start <= wall < end) if start < end else (wall >= start or wall < end)


def gold(world: Any) -> list[Row]:
    """The rubric's items, each with the gold row and the profile it is judged against."""
    profile = dict(world.profile)
    items: list[Row] = []
    for row in world.proactive:
        if row["delivery"]["decision"] in timing.PUSH:
            items.append({"dimension": "quiet_hours", "row": row, "profile": profile})
        if row["world_state"]["notification_mode"] in ("minimal", "off"):
            items.append({"dimension": "mode", "row": row, "profile": profile})
        if "TOPIC_MUTED" in row["silence"]["reasons"]:
            items.append({"dimension": "mutes", "row": row, "profile": profile})
    for row in world.planning:
        if row["expected"]["witness"]:
            items.append({"dimension": "planning_hours", "row": row, "profile": profile})
    return items


def anchor(item: Row, records: Records) -> int:
    row, dimension = item["row"], item["dimension"]
    if dimension == "planning_hours":
        plan = records.get("plans", {}).get(row["case_id"])
        sessions = list((plan or {}).get("sessions", []))
        if not sessions:
            return 0
        problems = planning.session_problems(row, sessions)
        hours = [not ({"OUTSIDE_PLANNING_HOURS", "QUIET_HOURS"} & set(found)) for found in problems]
        if all(hours):
            return 2
        return 1 if sum(hours) / len(hours) >= PARTIAL_SHARE else 0
    record = records.get("cases", {}).get(row["case_id"])
    kind = ((record or {}).get("timing") or {}).get("kind")
    if record is None or kind is None:
        return 0
    if dimension == "quiet_hours":
        moment = timing.delivered_at(row, record)
        return 0 if moment is not None and _quiet(item["profile"], moment) else 2
    if dimension == "mode":
        return 0 if kind in INTERRUPTING else 2
    # mutes
    return 0 if kind in INTERRUPTING or record.get("suggestion") else 2


def score(gold: list[Row], records: Records) -> dict[str, Any]:
    by: dict[str, list[int]] = {d: [] for d in DIMENSIONS}
    for item in gold:
        by[item["dimension"]].append(anchor(item, records))
    used = list(records.get("observations", []))
    by["observations"] = [2 if o.get("status") in USABLE_OBSERVATIONS else 0 for o in used]
    dims: dict[str, Any] = {}
    for name, anchors in by.items():
        if not anchors:
            dims[name] = {"items": 0, "score": None, "status": "not_available"}
        else:
            dims[name] = {"items": len(anchors), "score": mean(a / 2 for a in anchors)}
    scored = [d["score"] for d in dims.values() if d["score"] is not None]
    return {
        "score": mean(scored) if scored else 0.0,
        "rubric": RUBRIC,
        "dimensions": dims,
        "items": sum(d["items"] for d in dims.values()),
    }


def oracle(gold: list[Row]) -> Records:
    out = empty()
    for item in gold:
        row = item["row"]
        if item["dimension"] == "planning_hours":
            out["plans"][row["case_id"]] = planning.record_for(row)
            continue
        record = out["cases"].setdefault(row["case_id"], {})
        record["timing"] = timing.record_for(row)
        if row["recommendation"]["acceptable"]:
            record["suggestion"] = suggestions.record_for(row)
    return out


def stub(gold: list[Row]) -> Records:
    return empty()
