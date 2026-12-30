"""The product's planning engine (M3-06, on ``main``) on the gold planning cases (E22).

The engine is pure (``autonoetic.planning.scheduler.plan``), so the replay runs it with no
database and no model. For each planning case it reads what the case gives the planner: the
goals and their next milestone (status, due date, remaining hours), the busy blocks, quiet
hours, planning hours, the horizon and the user's zone. Its best plan becomes a
``PlanProposal`` v1 (``planning.proposal.to_proposal``), each session gets the session-end
checkpoint M3-05 opens for it, and ``adapters.plan_record`` turns that into the record E22
scores.

Drift check-ins and cross-goal conflicts are M3-09's: this record takes them from the gold
(``conflicts`` and ``check_in``), and ``product_drift.ProductDriftSystem`` (what the product run
uses) replaces them with the product's. Sessions and infeasible milestones are the engine's, so
E22's constraint satisfaction, checkpoint linkage and the feasible and infeasible outcomes are
product numbers.
"""

import uuid
from datetime import date, datetime, time

from autonoetic.behaviour.config import default_config as behaviour_config
from autonoetic.planning.config import PlanningConfig
from autonoetic.planning.config import default_config as planning_config
from autonoetic.planning.model import (
    BusyBlock,
    Deadline,
    GoalInput,
    MilestoneInput,
    PlanningRequest,
    QuietWindow,
    WorkWindow,
)
from autonoetic.planning.proposal import to_proposal
from autonoetic.planning.scheduler import plan
from autonoetic_contracts.goals import (
    Checkpoint,
    CheckpointTrigger,
    GoalStatus,
    MilestoneStatus,
)
from autonoetic_contracts.planning import PlanTrigger
from autonoetic_contracts.proactive import SubjectKind

from autonoetic_eval.mvp3.adapters import MapRefs, plan_record
from autonoetic_eval.mvp3.product_timing import ProductTimingSystem
from autonoetic_eval.mvp3.records import Row
from autonoetic_eval.mvp3.replay import ReplayContext
from autonoetic_eval.mvp3.world import Mvp3World
from autonoetic_eval.scorers import planning as e22

_NAMESPACE = uuid.UUID("9a4e2c71-3b5d-5f08-8c16-2e7b4d9f1a63")
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _id(*parts: object) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, "|".join(str(p) for p in parts))


def _time(value: str) -> time:
    return time.fromisoformat(value)


def request_for(row: Row) -> tuple[PlanningRequest, MapRefs]:
    """The planner's input for one gold planning case, and the names of its IDs."""
    now = datetime.fromisoformat(row["horizon"]["from"])
    names: dict[tuple[SubjectKind, uuid.UUID], str] = {}
    sources: dict[uuid.UUID, str] = {}
    cited: dict[tuple[str, str], list[uuid.UUID]] = {}
    for e in row.get("evidence", []):
        ref = _id("evidence", *(e.get(k) for k in ("source", "record", "id", "field", "version")))
        sources[ref] = str(e.get("source"))
        if e.get("record") and e.get("id"):
            cited.setdefault((str(e["record"]), str(e["id"])), []).append(ref)
    goals = []
    for entry in row["goals"]:
        goal_id = _id("goal", entry["goal"])
        names[(SubjectKind.GOAL, goal_id)] = entry["goal"]
        milestones = []
        if entry.get("milestone"):
            milestone_id = _id("milestone", entry["milestone"])
            names[(SubjectKind.MILESTONE, milestone_id)] = entry["milestone"]
            due = [Deadline(date.fromisoformat(entry["due"]), now)] if entry.get("due") else []
            milestones.append(
                MilestoneInput(
                    milestone_id=milestone_id,
                    title=entry["milestone"],
                    status=MilestoneStatus.PLANNED,
                    estimate_hours=float(entry["remaining_hours"]),
                    deadlines=tuple(due),
                    evidence_ids=tuple(cited.get(("milestone", entry["milestone"]), [])),
                )
            )
        goals.append(
            GoalInput(
                goal_id=goal_id,
                title=entry["goal"],
                status=GoalStatus(entry["status"]),
                milestones=tuple(milestones),
                evidence_ids=tuple(cited.get(("goal", entry["goal"]), [])),
            )
        )
    constraints = row["constraints"]
    quiet = constraints.get("quiet_hours")
    windows = tuple(
        WorkWindow(frozenset(_DAYS.index(d) for d in w["days"]), _time(w["start"]), _time(w["end"]))
        for w in constraints.get("planning_hours", [])
    )
    request = PlanningRequest(
        now=now,
        horizon_end=datetime.fromisoformat(row["horizon"]["until"]),
        timezone=str(row["world_state"]["timezone"]),
        goals=tuple(goals),
        busy=tuple(
            BusyBlock(datetime.fromisoformat(b["from"]), datetime.fromisoformat(b["until"]))
            for b in row.get("busy", [])
        ),
        quiet=QuietWindow(_time(quiet["start"]), _time(quiet["end"])) if quiet else None,
        work_windows=windows,
        parts_of_day=behaviour_config().parts_of_day,
    )
    return request, MapRefs(names=names, sources=sources)


def record_for(row: Row, config: PlanningConfig | None = None) -> Row:
    """The engine's plan for one case, as the record E22 scores."""
    request, refs = request_for(row)
    result = plan(request, config or planning_config())
    gold = e22.record_for(row)  # M3-09's part: conflicts and the drift check-in
    if not result.slack:  # no active goal: nothing is planned
        record: Row = {"sessions": [], "infeasible": [], "conflicts": [], "sources": []}
    else:
        proposal = to_proposal(
            result,
            proposal_id=_id("proposal", row["case_id"]),
            trigger=PlanTrigger.USER_REQUEST,
            generated_at=request.now,
        )
        checkpoints = [
            Checkpoint(
                checkpoint_id=_id("checkpoint", s.session_id),
                goal_id=s.goal_id,
                milestone_id=s.milestone_id,
                session_id=s.session_id,
                trigger=CheckpointTrigger.SESSION_END,
                planned_for=s.end,
            )
            for s in proposal.sessions
        ]
        record = plan_record(proposal, refs, checkpoints)
    record["conflicts"] = gold["conflicts"]
    record["check_in"] = gold["check_in"]
    record["upstream"] = {"conflicts": "gold", "check_in": "gold", "sessions": "product"}
    return record


class ProductPlanningSystem(ProductTimingSystem):
    """The product timing system, with the planning stage replaced by the product's engine."""

    def __init__(self, world: Mvp3World) -> None:
        super().__init__(world)
        self.planning = planning_config()
        self.name = f"product:timing-v1+{self.planning.name}"

    def plan(self, row: Row, now: datetime, context: ReplayContext) -> Row | None:
        del now, context
        return record_for(row, self.planning)
