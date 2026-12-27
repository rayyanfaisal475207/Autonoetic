"""The session scheduler (REQ-4.13-07 to -10; SDS 4.3.6): pure, deterministic, no model.

1. **Current state** (``planning.state``): active goals, confirmed open milestones, current
   deadlines, remaining effort.
2. **Available time**: planning hours (or the whole day) minus quiet hours, split at local
   midnight, minus busy blocks. Sessions keep the buffer from every busy block and every other
   session, so busy blocks are taken out widened by it.
3. **Placement**, once per strategy: milestones earliest-deadline-first in DAG order
   (``state.placement_order``); each milestone's sessions go into the free time after its
   dependencies' last session and before its deadline, 45–120 minutes long, at most two per
   goal per local day, on the slot grid. The strategies differ only in which free time is
   tried first (the preferred work window, any time, one session a day).
4. **Ranking**: fewest unscheduled hours before deadlines first, then the weighted factors;
   the best plan and the next distinct one, the runner-up, are returned with the factors the
   runner-up loses on.
5. **Infeasible milestones**: whatever cannot be placed before its deadline, with the
   shortfall in hours and the options extend, reduce scope and defer other.

The scheduler works to the latest deadline (at most ``lookahead.max_days`` ahead) so it can
judge feasibility, but only the sessions inside the request's horizon are proposed.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.behaviour import BehaviourSubjectKind, ObservationType
from autonoetic_contracts.planning import ResolutionOption

from autonoetic.planning import availability as av
from autonoetic.planning.config import FACTORS, REASON_CODES, PlanningConfig, default_config
from autonoetic.planning.model import (
    GoalInput,
    GoalSlack,
    InfeasibleItem,
    Interval,
    Plan,
    PlannedSession,
    PlanningRequest,
    PlanResult,
    Unscheduled,
)
from autonoetic.planning.state import (
    CurrentState,
    OpenMilestone,
    active_observations,
    current_deadline,
    current_state,
    deadline_instant,
    placement_order,
)

SESSION_NAMESPACE = uuid.UUID("3c8f0a52-6d1e-5b7a-9e24-7f1d2c6b8a90")
OPTIONS = (ResolutionOption.EXTEND, ResolutionOption.REDUCE_SCOPE, ResolutionOption.DEFER_OTHER)
HOUR = timedelta(hours=1)


class PlanningRequestError(ValueError):
    """The request cannot be planned (naive times, a horizon that ends before it starts)."""


@dataclass(frozen=True)
class Preference:
    """Where a goal's sessions are preferred, and on what grounds."""

    code: str  # PREFERRED_WINDOW (observations) or STATED_WORK_TIME (the user's own)
    parts: tuple[tuple[UUID | None, list[Interval]], ...]  # (observation, its intervals)

    def mask(self) -> list[Interval]:
        return av.normalize(i for _, ivs in self.parts for i in ivs)

    def inside(self, start: datetime, end: datetime) -> tuple[UUID, ...] | None:
        """The observations whose window holds the whole session; None when none does."""
        found = [obs for obs, ivs in self.parts if any(s <= start and end <= e for s, e in ivs)]
        if not found:
            return None
        return tuple(sorted({o for o in found if o is not None}, key=str))


@dataclass
class _Placed:
    milestone: OpenMilestone
    start: datetime
    end: datetime


@dataclass
class _Run:
    strategy: str
    placed: list[_Placed] = field(default_factory=list)
    unplaced: dict[UUID, timedelta] = field(default_factory=dict)
    blocked: set[UUID] = field(default_factory=set)  # short because a dependency was short


def _check(request: PlanningRequest) -> ZoneInfo:
    for name, value in (("now", request.now), ("horizon_end", request.horizon_end)):
        if value.tzinfo is None or value.utcoffset() is None:
            raise PlanningRequestError(f"{name} must be timezone-aware")
    if request.horizon_end <= request.now:
        raise PlanningRequestError("the horizon must end after now")
    for block in request.busy:
        if block.start.tzinfo is None or block.end.tzinfo is None:
            raise PlanningRequestError("busy blocks must be timezone-aware")
    try:
        return ZoneInfo(request.timezone)
    except (KeyError, ValueError) as exc:
        raise PlanningRequestError(f"unknown time zone {request.timezone!r}") from exc


def _align(moment: datetime, zone: ZoneInfo, config: PlanningConfig) -> datetime:
    """The first instant at or after ``moment`` on the local wall-clock slot grid."""
    local = moment.astimezone(zone)
    exact = moment.astimezone(UTC).replace(second=0, microsecond=0)
    if exact < moment:
        exact += timedelta(minutes=1)
        local = exact.astimezone(zone)
    return exact + timedelta(minutes=(-local.minute) % config.slot_minutes)


def _floor(span: timedelta, config: PlanningConfig) -> timedelta:
    return config.slot * int(span // config.slot) if span > timedelta(0) else timedelta(0)


def _length(left: timedelta, room: timedelta, config: PlanningConfig) -> timedelta | None:
    """How long the next session is: as long as allowed, never leaving a remainder shorter
    than a session; a short remainder still gets a minimum-length session."""
    low, high = config.min_session, config.max_session
    length = min(high, room, left)
    if length < low:
        return low if left < low <= room else None
    rest = left - length
    if timedelta(0) < rest < low and left - low >= low:
        length = min(length, left - low)
    return length


def _preferences(
    request: PlanningRequest, goal: GoalInput, zone: ZoneInfo, start: datetime, end: datetime
) -> Preference | None:
    """The user's stated work times win over observations (M3-07 ``preferences``); otherwise
    active preferred-work-window observations about the user, the goal or its project."""
    parts = request.parts_of_day
    if request.stated_work_times:
        ivs = av.part_of_day_intervals(request.stated_work_times, parts, zone, start, end)
        return Preference("STATED_WORK_TIME", ((None, ivs),)) if ivs else None
    found: list[tuple[UUID | None, list[Interval]]] = []
    for obs in active_observations(request.observations):
        if obs.observation_type is not ObservationType.PREFERRED_WORK_WINDOW:
            continue
        subject = obs.subject
        if subject is not None and not (
            (subject.kind is BehaviourSubjectKind.GOAL and subject.id == goal.goal_id)
            or (
                subject.kind is BehaviourSubjectKind.PROJECT
                and subject.id == goal.project_entity_id
            )
        ):
            continue
        part = obs.parameters.get("part_of_day")
        if not isinstance(part, str):
            continue
        ivs = av.part_of_day_intervals([part], parts, zone, start, end)
        if ivs:
            found.append((obs.observation_id, ivs))
    return Preference("PREFERRED_WINDOW", tuple(found)) if found else None


@dataclass
class _Context:
    request: PlanningRequest
    config: PlanningConfig
    zone: ZoneInfo
    end: datetime  # the lookahead end
    free: list[Interval]  # allowed time minus busy blocks widened by the buffer
    preferences: dict[UUID, Preference | None]


def _passes(
    strategy: str, m: OpenMilestone, ctx: _Context
) -> list[tuple[list[Interval] | None, int]]:
    cap = ctx.config.max_per_goal_per_day
    if strategy == "preferred_first":
        preference = ctx.preferences.get(m.goal_id)
        return [(preference.mask(), cap), (None, cap)] if preference else [(None, cap)]
    if strategy == "spread":
        return [(None, 1), (None, cap)]
    return [(None, cap)]


def _run(strategy: str, order: list[OpenMilestone], ctx: _Context) -> _Run:
    config, zone, now = ctx.config, ctx.zone, ctx.request.now
    run = _Run(strategy)
    free = list(ctx.free)
    per_day: dict[tuple[UUID, date], int] = defaultdict(int)
    finished: dict[UUID, datetime] = {}
    short: set[UUID] = set()
    for m in order:
        if any(d in short for d in m.depends_on):
            run.unplaced[m.milestone_id] = m.remaining
            run.blocked.add(m.milestone_id)
            short.add(m.milestone_id)
            continue
        earliest = max([now, *(finished[d] for d in m.depends_on)])
        limit = min(m.limit, ctx.end) if m.limit else ctx.end
        left = m.remaining
        for mask, cap in _passes(strategy, m, ctx):
            while left > timedelta(0):
                candidates = av.clip(free, earliest, limit)
                if mask is not None:
                    candidates = av.intersect(candidates, mask)
                slot = _next_slot(candidates, m, left, cap, per_day, ctx)
                if slot is None:
                    break
                start, end = slot
                run.placed.append(_Placed(m, start, end))
                per_day[(m.goal_id, av.day_of(start, zone))] += 1
                left -= end - start
                free = av.subtract(free, [(start - config.buffer, end + config.buffer)])
            if left <= timedelta(0):
                break
        mine = [p.end for p in run.placed if p.milestone.milestone_id == m.milestone_id]
        finished[m.milestone_id] = max(mine) if mine else earliest
        if left > timedelta(0):
            run.unplaced[m.milestone_id] = left
            short.add(m.milestone_id)
    run.placed.sort(key=lambda p: (p.start, str(p.milestone.milestone_id)))
    return run


def _next_slot(
    candidates: list[Interval],
    m: OpenMilestone,
    left: timedelta,
    cap: int,
    per_day: dict[tuple[UUID, date], int],
    ctx: _Context,
) -> Interval | None:
    config = ctx.config
    for start, end in candidates:
        begin = _align(start, ctx.zone, config)
        used = per_day[(m.goal_id, av.day_of(begin, ctx.zone))]
        if begin >= end or used >= cap:
            continue
        room = _floor(end - begin, config)
        length = _length(left, room, config)
        if length is None:
            continue
        # A long session can leave too little of the free time for another one: when two
        # sessions (and the buffer between them) fit more of the remaining work, the first
        # is shortened so the second fits.
        two = min(room - config.buffer, left, 2 * config.max_session)
        wasted = room - length - config.buffer < config.min_session
        if left > length and wasted and used + 1 < cap and two > length:
            first = min(config.max_session, two - config.min_session)
            if first >= config.min_session:
                length = first
        return begin, begin + length
    return None


def _goal_limit(
    goal: GoalInput, milestones: list[OpenMilestone], zone: ZoneInfo
) -> datetime | None:
    own = current_deadline(goal.deadlines)
    if own is not None:
        return deadline_instant(own.due, zone)
    limits = [m.limit for m in milestones if m.limit is not None]
    return max(limits) if limits else None


def _available(
    ctx: _Context, allowed: list[Interval], busy: list[Interval], until: datetime
) -> float:
    return av.hours(av.subtract(av.clip(allowed, ctx.request.now, until), busy))


def _slack(
    state: CurrentState, ctx: _Context, allowed: list[Interval], busy: list[Interval]
) -> tuple[GoalSlack, ...]:
    out = []
    for goal in state.goals:
        mine = [m for m in state.milestones if m.goal_id == goal.goal_id]
        limit = _goal_limit(goal, mine, ctx.zone)
        until = min(limit, ctx.end) if limit else ctx.end
        remaining = round(sum(m.remaining_hours for m in mine), 4)
        available = round(_available(ctx, allowed, busy, until), 4)
        calibrated = sorted({m.calibration.observation_id for m in mine if m.calibration}, key=str)
        out.append(
            GoalSlack(
                goal_id=goal.goal_id,
                deadline=limit,
                remaining_hours=remaining,
                available_hours=available,
                slack_hours=round(available - remaining, 4),
                observation_ids=tuple(calibrated),
            )
        )
    return tuple(out)


def _session(p: _Placed, ctx: _Context, at_risk: set[UUID]) -> PlannedSession:
    m = p.milestone
    codes = {"EARLIEST_DEADLINE", "FREE_TIME"}
    observations: set[UUID] = set()
    if m.goal_id in at_risk:
        codes.add("DEADLINE_RISK")
    preference = ctx.preferences.get(m.goal_id)
    inside = preference.inside(p.start, p.end) if preference else None
    if preference and inside is not None:
        codes.add(preference.code)
        observations.update(inside)
    if m.calibration is not None:
        codes.add("EFFORT_CALIBRATED")
        observations.add(m.calibration.observation_id)
    if m.depends_on:
        codes.add("AFTER_DEPENDENCY")
    start, end = p.start.astimezone(UTC), p.end.astimezone(UTC)
    key = f"{m.milestone_id}|{start.isoformat()}|{end.isoformat()}"
    return PlannedSession(
        session_id=uuid.uuid5(SESSION_NAMESPACE, key),
        goal_id=m.goal_id,
        milestone_id=m.milestone_id,
        start=start,
        end=end,
        reason_codes=tuple(c for c in REASON_CODES if c in codes),
        evidence_ids=m.evidence_ids,
        observation_ids=tuple(sorted(observations, key=str)),
    )


def _factors(run: _Run, order: list[OpenMilestone], ctx: _Context) -> dict[str, float]:
    total = sum(((p.end - p.start) for p in run.placed), timedelta(0))
    preferred = timedelta(0)
    for p in run.placed:
        preference = ctx.preferences.get(p.milestone.goal_id)
        if preference and preference.inside(p.start, p.end) is not None:
            preferred += p.end - p.start
    margins = []
    for m in order:
        if m.limit is None or m.milestone_id in run.unplaced:
            continue
        ends = [p.end for p in run.placed if p.milestone.milestone_id == m.milestone_id]
        if ends:
            margins.append(min(1.0, max(0.0, (m.limit - max(ends)) / ctx.config.margin_cap)))
    goal_days = {(p.milestone.goal_id, av.day_of(p.start, ctx.zone)) for p in run.placed}
    return {
        "preferred_share": round(preferred / total, 6) if total else 0.0,
        "deadline_margin": round(sum(margins) / len(margins), 6) if margins else 0.0,
        "spread": round(len(goal_days) / len(run.placed), 6) if run.placed else 0.0,
    }


def _shortfall(run: _Run, order: list[OpenMilestone], ctx: _Context) -> float:
    return sum(
        (run.unplaced[m.milestone_id] for m in order
         if m.milestone_id in run.unplaced and m.limit is not None and m.limit <= ctx.end),
        timedelta(0),
    ) / HOUR  # fmt: skip


def _plan(
    run: _Run,
    order: list[OpenMilestone],
    ctx: _Context,
    allowed: list[Interval],
    busy: list[Interval],
    at_risk: set[UUID],
) -> Plan:
    config, request = ctx.config, ctx.request
    inside = [p for p in run.placed if request.now <= p.start and p.end <= request.horizon_end]
    infeasible, unscheduled = [], []
    for m in order:
        left = run.unplaced.get(m.milestone_id)
        if left is None:
            continue
        hours_left = round(left / HOUR, 2)
        if m.limit is None or m.limit > ctx.end:
            reason = "NO_DEADLINE" if m.limit is None else "BEYOND_LOOKAHEAD"
            unscheduled.append(Unscheduled(m.milestone_id, m.goal_id, hours_left, reason))
            continue
        placed = sum(
            ((p.end - p.start) for p in run.placed if p.milestone.milestone_id == m.milestone_id),
            timedelta(0),
        )
        if m.milestone_id in run.blocked:
            reason = "DEPENDENCY_SHORTFALL"
        elif m.limit <= request.now:
            reason = "OVERDUE"
        else:
            reason = "NOT_ENOUGH_TIME"
        infeasible.append(
            InfeasibleItem(
                milestone_id=m.milestone_id,
                goal_id=m.goal_id,
                deadline=m.limit,
                remaining_hours=round(m.remaining / HOUR, 2),
                placed_hours=round(placed / HOUR, 2),
                available_hours=round(_available(ctx, allowed, busy, m.limit), 2),
                shortfall_hours=max(0.01, hours_left),
                reason=reason,
                options=OPTIONS,
                evidence_ids=m.evidence_ids,
            )
        )
    factors = _factors(run, order, ctx)
    score = round(sum(config.weights[f] * factors[f] for f in FACTORS), 6)
    return Plan(
        strategy=run.strategy,
        summary=config.summaries[run.strategy],
        sessions=tuple(_session(p, ctx, at_risk) for p in inside),
        infeasible=tuple(infeasible),
        unscheduled=tuple(unscheduled),
        factors={**factors, "shortfall_hours": round(_shortfall(run, order, ctx), 4)},
        score=score,
        lookahead_sessions=len(run.placed) - len(inside),
    )


def _signature(plan: Plan) -> tuple[object, ...]:
    return (
        tuple((s.milestone_id, s.start, s.end) for s in plan.sessions),
        tuple((i.milestone_id, i.shortfall_hours) for i in plan.infeasible),
    )


def plan(request: PlanningRequest, config: PlanningConfig | None = None) -> PlanResult:
    """The best plan and one runner-up for ``request`` (REQ-4.13-08)."""
    config = config or default_config()
    zone = _check(request)
    now = request.now
    state = current_state(request.goals, request.observations, zone, config)
    order = placement_order(state.milestones)
    limits = [m.limit for m in order if m.limit is not None]
    end = min(now + config.max_lookahead, max([request.horizon_end, *limits]))
    allowed = av.allowed(
        zone=zone, start=now, end=end, quiet=request.quiet, work_windows=request.work_windows
    )
    busy = av.normalize((b.start, b.end) for b in request.busy)
    free = av.subtract(allowed, [(s - config.buffer, e + config.buffer) for s, e in busy])
    ctx = _Context(
        request=request,
        config=config,
        zone=zone,
        end=end,
        free=free,
        preferences={g.goal_id: _preferences(request, g, zone, now, end) for g in state.goals},
    )
    slack = _slack(state, ctx, allowed, busy)
    at_risk = {
        s.goal_id
        for s in slack
        if s.remaining_hours > 0
        and s.slack_hours < config.deadline_risk_slack_ratio * s.remaining_hours
    }
    plans = [
        _plan(_run(strategy, order, ctx), order, ctx, allowed, busy, at_risk)
        for strategy in config.strategies
    ]
    ranked = sorted(
        enumerate(plans),
        key=lambda ip: (round(ip[1].factors["shortfall_hours"], 6), -ip[1].score, ip[0]),
    )
    best = ranked[0][1]
    runner_up = next((p for _, p in ranked[1:] if _signature(p) != _signature(best)), None)
    losing: dict[str, float] = {}
    if runner_up is not None:
        losing = {
            name: round(runner_up.factors[name] - best.factors[name], 6)
            for name in (*FACTORS, "shortfall_hours")
        }
        losing["score"] = round(runner_up.score - best.score, 6)
    return PlanResult(
        best=best,
        runner_up=runner_up,
        losing_factors=losing,
        slack=slack,
        excluded=state.excluded,
        horizon=(now, request.horizon_end),
        config_version=config.version,
        placement_order=tuple(m.milestone_id for m in order),
    )
