"""Current state only, and remaining effort (REQ-4.13-06, -07; REQ-4.14-05).

* Only ``active`` goals are planned (``PLANNABLE_GOAL_STATUSES``): completed, changed and
  abandoned goals are left out, as are drafts and paused goals.
* Only confirmed open milestones (``planned``, ``in_progress``) are planned. Done, skipped and
  obsolete ones satisfy a dependency; a proposed one is not confirmed and blocks what depends
  on it, as does any milestone that cannot be planned.
* A superseded deadline is never read. Of the current deadlines the latest recorded wins.
* Remaining effort is the open estimate × the ratio of an active session-duration
  observation (the most specific one: the goal's, then its project's, then the user's), minus
  the hours already done, rounded up to the slot.
* Only active observations are read, whatever the caller passes in.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.behaviour import BehaviourSubjectKind, Observation, ObservationType
from autonoetic_contracts.goals import PLANNABLE_GOAL_STATUSES, MilestoneStatus

from autonoetic.planning.availability import midnight
from autonoetic.planning.config import PlanningConfig
from autonoetic.planning.model import Deadline, Excluded, GoalInput, MilestoneInput

OPEN = frozenset({MilestoneStatus.PLANNED, MilestoneStatus.IN_PROGRESS})
CLOSED = frozenset({MilestoneStatus.DONE, MilestoneStatus.SKIPPED, MilestoneStatus.OBSOLETE})
MAX_EVIDENCE = 50


@dataclass(frozen=True)
class Calibration:
    ratio: float
    observation_id: UUID


@dataclass(frozen=True)
class OpenMilestone:
    milestone_id: UUID
    goal_id: UUID
    order_index: int
    limit: datetime | None  # the current deadline: the milestone's, capped by the goal's
    remaining: timedelta  # rounded up to the slot
    remaining_hours: float  # unrounded, for reporting
    depends_on: tuple[UUID, ...]  # open dependencies only
    evidence_ids: tuple[UUID, ...]
    calibration: Calibration | None


@dataclass(frozen=True)
class CurrentState:
    milestones: tuple[OpenMilestone, ...]
    excluded: tuple[Excluded, ...]
    goals: tuple[GoalInput, ...]  # the active goals, in a fixed order


def deadline_instant(due: datetime | date, zone: ZoneInfo) -> datetime:
    """A date-only deadline ends at the end of that local day."""
    if isinstance(due, datetime):
        return due
    return midnight(due + timedelta(days=1), zone)


def current_deadline(deadlines: Sequence[Deadline]) -> Deadline | None:
    live = [d for d in deadlines if not d.superseded]
    if not live:
        return None
    return max(live, key=lambda d: (d.recorded_at, d.due.isoformat()))


def active_observations(observations: Sequence[Observation]) -> list[Observation]:
    """REQ-4.14-05: only active observations are used for scheduling."""
    return sorted(
        (o for o in observations if o.usable_for_scheduling()), key=lambda o: o.observation_id
    )


def _subject_rank(observation: Observation, goal: GoalInput) -> int | None:
    """0 for the goal's own, 1 for its project's, 2 for the user's; None for another subject."""
    subject = observation.subject
    if subject is None:
        return 2
    if subject.kind is BehaviourSubjectKind.GOAL and subject.id == goal.goal_id:
        return 0
    if subject.kind is BehaviourSubjectKind.PROJECT and subject.id == goal.project_entity_id:
        return 1
    return None


def calibration_for(
    goal: GoalInput, observations: Sequence[Observation], config: PlanningConfig
) -> Calibration | None:
    found = []
    for obs in observations:
        if obs.observation_type is not ObservationType.SESSION_DURATION_CALIBRATION:
            continue
        rank = _subject_rank(obs, goal)
        raw = obs.parameters.get(config.calibration_parameter)
        if rank is None or isinstance(raw, bool) or not isinstance(raw, int | float):
            continue
        if not math.isfinite(raw) or raw <= 0:
            continue
        found.append((rank, -obs.confidence, str(obs.observation_id), obs, float(raw)))
    if not found:
        return None
    _, _, _, obs, raw = min(found, key=lambda f: f[:3])
    ratio = min(config.ratio_max, max(config.ratio_min, raw))
    return Calibration(ratio, obs.observation_id)


def _remaining(
    milestone: MilestoneInput, calibration: Calibration | None, slot: timedelta
) -> tuple[float, timedelta]:
    estimate = milestone.estimate_hours or 0.0
    ratio = calibration.ratio if calibration else 1.0
    left_hours = max(0.0, estimate * ratio - max(0.0, milestone.done_hours))
    slots = math.ceil(round(left_hours * 3600 / slot.total_seconds(), 6))
    return left_hours, slot * slots


def _evidence(*groups: Sequence[UUID]) -> tuple[UUID, ...]:
    return tuple(sorted({e for group in groups for e in group}, key=str)[:MAX_EVIDENCE])


def current_state(
    goals: Sequence[GoalInput],
    observations: Sequence[Observation],
    zone: ZoneInfo,
    config: PlanningConfig,
) -> CurrentState:
    excluded: list[Excluded] = []
    active: list[GoalInput] = []
    for goal in sorted(goals, key=lambda g: g.goal_id):
        if goal.status in PLANNABLE_GOAL_STATUSES:
            active.append(goal)
        else:
            excluded.append(Excluded(goal.goal_id, None, f"GOAL_{goal.status.value.upper()}"))
    usable = active_observations(observations)

    met: set[UUID] = set()  # closed, or open with no effort left: a dependency that is met
    candidates: dict[UUID, OpenMilestone] = {}
    for goal in active:
        goal_deadline = current_deadline(goal.deadlines)
        goal_limit = deadline_instant(goal_deadline.due, zone) if goal_deadline else None
        calibration = calibration_for(goal, usable, config)
        for m in sorted(goal.milestones, key=lambda m: (m.order_index, m.milestone_id)):
            if m.status in CLOSED:
                met.add(m.milestone_id)
            if m.status not in OPEN:
                if m.status not in CLOSED:
                    excluded.append(Excluded(goal.goal_id, m.milestone_id, "NOT_CONFIRMED"))
                continue
            if m.estimate_hours is None or m.estimate_hours <= 0:
                excluded.append(Excluded(goal.goal_id, m.milestone_id, "NO_ESTIMATE"))
                continue
            own = current_deadline(m.deadlines)
            limits = [deadline_instant(own.due, zone)] if own else []
            limits += [goal_limit] if goal_limit else []
            evidence = _evidence(
                goal.evidence_ids,
                m.evidence_ids,
                own.evidence_ids if own else (),
                goal_deadline.evidence_ids if goal_deadline else (),
            )
            if not evidence:
                excluded.append(Excluded(goal.goal_id, m.milestone_id, "NO_EVIDENCE"))
                continue
            left_hours, left = _remaining(m, calibration, config.slot)
            if left <= timedelta(0):
                met.add(m.milestone_id)
                excluded.append(Excluded(goal.goal_id, m.milestone_id, "NO_REMAINING_EFFORT"))
                continue
            candidates[m.milestone_id] = OpenMilestone(
                milestone_id=m.milestone_id,
                goal_id=goal.goal_id,
                order_index=m.order_index,
                limit=min(limits) if limits else None,
                remaining=left,
                remaining_hours=left_hours,
                depends_on=tuple(sorted(set(m.depends_on), key=str)),
                evidence_ids=evidence,
                calibration=calibration if calibration and calibration.ratio != 1.0 else None,
            )

    # A dependency that is closed (or has no effort left) is met; one that is open and
    # plannable is waited for; anything else (proposed, unknown, without an estimate, in a
    # cycle, in a goal that is not active) blocks.
    _drop_blocked(candidates, met, excluded)
    for mid in _in_cycles(candidates):
        cyclic = candidates.pop(mid)
        excluded.append(Excluded(cyclic.goal_id, mid, "DEPENDENCY_CYCLE"))
    _drop_blocked(candidates, met, excluded)  # what depended on a milestone in a cycle

    open_milestones = tuple(
        replace(m, depends_on=tuple(d for d in m.depends_on if d in candidates))
        for m in sorted(candidates.values(), key=lambda m: m.milestone_id)
    )
    return CurrentState(
        milestones=open_milestones,
        excluded=tuple(
            sorted(excluded, key=lambda e: (str(e.goal_id), str(e.milestone_id), e.reason))
        ),
        goals=tuple(active),
    )


def _drop_blocked(
    candidates: dict[UUID, OpenMilestone], met: set[UUID], excluded: list[Excluded]
) -> None:
    changed = True
    while changed:
        changed = False
        for mid in sorted(candidates, key=str):
            item = candidates[mid]
            if any(d not in candidates and d not in met for d in item.depends_on):
                del candidates[mid]
                excluded.append(Excluded(item.goal_id, mid, "DEPENDENCY_NOT_PLANNABLE"))
                changed = True


def _in_cycles(candidates: dict[UUID, OpenMilestone]) -> list[UUID]:
    """The milestones on a dependency cycle (M3-05 refuses cycles; this is a safeguard)."""
    out = []
    for start in sorted(candidates, key=str):
        seen: set[UUID] = set()
        stack = [d for d in candidates[start].depends_on if d in candidates]
        while stack:
            node = stack.pop()
            if node == start:
                out.append(start)
                break
            if node in seen:
                continue
            seen.add(node)
            stack.extend(d for d in candidates[node].depends_on if d in candidates)
    return out


def placement_order(milestones: Sequence[OpenMilestone]) -> list[OpenMilestone]:
    """Earliest deadline first, respecting the DAG: of the milestones whose dependencies are
    all placed, the one with the earliest effective deadline goes next. A milestone's effective
    deadline is its own, or the earliest of what depends on it, whichever comes first."""
    by_id = {m.milestone_id: m for m in milestones}
    dependents: dict[UUID, list[UUID]] = {mid: [] for mid in by_id}
    for m in milestones:
        for d in m.depends_on:
            dependents[d].append(m.milestone_id)
    effective: dict[UUID, datetime | None] = {}

    def eff(mid: UUID) -> datetime | None:
        if mid in effective:
            return effective[mid]
        found = [by_id[mid].limit] + [eff(child) for child in dependents[mid]]
        dated = [f for f in found if f is not None]
        effective[mid] = min(dated) if dated else None
        return effective[mid]

    def key(m: OpenMilestone) -> tuple[bool, float, int, str]:
        when = eff(m.milestone_id)
        return (when is None, when.timestamp() if when else 0.0, m.order_index, str(m.milestone_id))

    placed: list[OpenMilestone] = []
    done: set[UUID] = set()
    waiting = sorted(milestones, key=key)
    while waiting:
        ready = next(m for m in waiting if all(d in done for d in m.depends_on))
        waiting.remove(ready)
        placed.append(ready)
        done.add(ready.milestone_id)
    return placed
