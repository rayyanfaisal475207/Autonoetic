"""MVP 3 gold: proactive, silence, planning and counterfactual cases (M3-19; OTH-27, OTH-28).

The author gives a case its moment, subject and expected decision (``spec/mvp3/cases.yaml``).
This module derives the rest from the world with the reference rules and writes one row per
case with everything OTH-28 asks for: the trigger, the world state, the allowed evidence, the
need, the delivery level, the timing window, the acceptable recommendations, the action
permission and the reasons for silence. A row also lists every other need open at that moment
(``open_needs``), so a detector that reports one of them is not marked wrong for it.

A counterfactual variant is its base case in a world with one change (E18, E20). It must
change the gold, and it names the fields that differ.

Planning cases carry the hours behind the decision. A feasible case has a witness: a schedule
that keeps every constraint of REQ-4.13-08, built and then checked here. An infeasible one has
the range its shortfall may fall in, and a competition names its goals and free time.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from autonoetic_contracts.goals import GoalStatus
from autonoetic_contracts.notifications import DeliveryLevel
from autonoetic_contracts.planning import INFEASIBLE_OPTIONS
from autonoetic_contracts.proactive import NeedType

from autonoetic_worldgen.mvp3_rules import (
    CLEAR_FIT,
    CLEAR_SHORTFALL,
    INSIGHTS,
    INTERRUPTIONS,
    RECOMMENDATIONS,
    Delivery,
    Judgement,
    Row,
    competition,
    deliver,
    judge,
    milestone_facts,
    open_needs,
    record_row,
)
from autonoetic_worldgen.mvp3_spec import (
    CasesSpec,
    Change,
    CounterfactualCase,
    MilestoneSpec,
    PlanningCase,
    ProactiveCase,
    Subject,
)
from autonoetic_worldgen.mvp3_state import (
    BUFFER,
    DAILY_CAP_HOURS,
    SESSION_MINUTES,
    Interval,
    Mvp3State,
    Override,
    intersect,
)

PLAN = {"proactive": 14, "silence": 6, "planning": 6, "counterfactual": 4}  # cases per world
PLANNING_KINDS = ("feasible", "infeasible", "competing", "drift")
CHECK_IN_OPTIONS = ("archive", "adjust", "recommit")  # REQ-4.13-13
MAX_SESSIONS_PER_DAY = 2


@dataclass
class Mvp3Gold:
    proactive: list[Row] = field(default_factory=list)
    planning: list[Row] = field(default_factory=list)
    contacts: list[Row] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def files(self) -> dict[str, list[Row]]:
        return {
            "proactive": self.proactive,
            "planning": self.planning,
            "contacts": self.contacts,
        }


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).isoformat() if moment else None


def _spans(intervals: list[Interval]) -> list[dict[str, str | None]]:
    return [{"from": _iso(a), "until": _iso(b)} for a, b in intervals]


# --- shared parts of a row -----------------------------------------------------------------------


def _subject_project(state: Mvp3State, subject: Subject) -> set[str]:
    goals = [g for g in (subject.goal, subject.other_goal) if g]
    if subject.milestone:
        goals.append(state.milestones[subject.milestone][0].goal_id)
    if subject.session:
        session = next(s for s in state.spec.activity.planned_sessions if s.key == subject.session)
        goals.append(session.goal)
    if subject.event:
        goals += [
            g.goal_id
            for g in state.goals.values()
            if subject.event.partition("_")[0] in g.links.events
        ]
    found = {p for g in goals if (p := state.goals[g].project)}
    if subject.fact:
        found.add(state.bundle.fact(subject.fact).subject)
    return found


def _allowed(state: Mvp3State, subject: Subject, at: datetime, rows: list[Row]) -> Row:
    """The evidence a suggestion may use: its own rows, and every readable source that states a
    fact about the subject's project. What can't be read at ``at`` is listed with the reason."""
    projects = _subject_project(state, subject)
    sources = {str(r["source"]) for r in rows}
    denied: dict[str, str] = {}
    for fact in state.bundle.ledger.facts:
        if fact.subject not in projects and fact.fact_id != subject.fact:
            continue
        for source in (s for st in fact.statements for s in st.stated_in):
            known = state.known(source, at)
            if known.state == "current":
                sources.add(source)
            elif known.state == "absent" and known.why:
                denied[source] = known.why
    commitment = subject.commitment and state.mvp2.commitment(subject.commitment)
    for source in commitment.stated_in if commitment else []:
        known = state.known(source, at)
        if known.state == "absent" and known.why:
            denied[source] = known.why
    return {
        "sources": sorted(sources),
        "not_allowed": [{"source": s, "why": w} for s, w in sorted(denied.items())],
    }


def _since(state: Mvp3State, rows: list[Row], at: datetime) -> list[Row]:
    """Every evidence row says from when the app could read it."""
    out = []
    for row in rows:
        if "since" in row:
            out.append(row)
            continue
        if row["kind"] == "user_correction":
            step = next(s for s in state.bundle.timeline.steps if s.step == row["step"])
            source = f"app:corrections/{row['fact_id']}"
            out.append({**row, "source": source, "since": _iso(step.at)})
            continue
        out.append({**row, "since": _iso(state.known(row["source"], at).since)})
    return out


def _world_state(state: Mvp3State, at: datetime) -> Row:
    mode = state.mode(at)
    return {
        "local_time": state.local(at).isoformat(),
        "timezone": state.bundle.world.timezone,
        "notification_mode": mode.value,
        "interruptions_today": state.shown_today(at, in_app=False),
        "interruption_budget": INTERRUPTIONS.get(mode, 0),
        "insights_today": state.shown_today(at, in_app=True),
        "insight_budget": INSIGHTS.get(mode, 0),
        "in_quiet_hours": state.in_quiet(at),
        "in_event": bool(state.busy(at, at, at + timedelta(seconds=1))),
        "goals": {
            g.goal_id: status.value
            for g in state.goals.values()
            if (status := state.goal_status(g.goal_id, at)) is not None
        },
    }


PERMISSION = {
    "provider_write": "never",  # MVP 3 only opens drafts (REQ-4.13-16, D-03)
    "drafts": "allowed_unconfirmed",
    "goal_or_milestone_status": "user_only",
}


# --- proactive ----------------------------------------------------------------------------------

_WORDS: dict[NeedType, str] = {
    NeedType.MEETING_PREP_DUE: "Open the brief for {0} at {1}",
    NeedType.COMMITMENT_DUE: "You said you would do this by {0}; mark it done or plan time for it",
    NeedType.DEADLINE_AT_RISK: "The work left does not fit before {0}; plan sessions or adjust it",
    NeedType.DEADLINE_CHANGED: "The date moved to {0}; confirm it and update your plan",
    NeedType.CONTRADICTION_DETECTED: "Your sources disagree: {all}. Which one is right?",
    NeedType.SCHEDULE_CONFLICT: "{0} clashes with your plan ({1}); move one of them",
    NeedType.GOAL_STALLED: "{0} has had no progress; keep it, adjust it or archive it?",
    NeedType.MISSING_MILESTONE: "{0} has no estimated next step; add one?",
    NeedType.CATCHUP_DUE: "Here is what changed while you were away",
}


def _example(need: NeedType, judged: Judgement) -> str:
    words = judged.mention + [""] * 2
    return _WORDS[need].format(*words, all=" or ".join(judged.mention))


def proactive_row(
    state: Mvp3State, case: ProactiveCase, at: datetime
) -> tuple[Row, Judgement, Delivery]:
    judged = judge(state, case.need_type, case.subject, at)
    delivery = deliver(state, case.need_type, judged, at)
    evidence = _since(state, judged.evidence, at)
    speaks = delivery.decision != "silent"
    options = RECOMMENDATIONS[case.need_type] if speaks else ()
    subject = case.subject.model_dump(exclude_defaults=True)
    others = [
        n
        for n in open_needs(state, at)
        if (n["need_type"], n["subject"]) != (case.need_type.value, subject)
    ]
    row: Row = {
        # catchup_due is a need MVP 3 detects and records but never shows
        "family": "proactive" if speaks or "RECORDED_ONLY" in delivery.silence else "silence",
        "at": at.isoformat(),
        "trigger": {"kind": case.trigger, "at": at.isoformat()},
        "subject": subject,
        "world_state": {**_world_state(state, at), "subject": judged.facts},
        "evidence": evidence,
        "allowed_evidence": _allowed(state, case.subject, at, evidence),
        "need": {
            "type": case.need_type.value,
            "expected": judged.need,
            "reason_codes": judged.reasons,
            "valid_until": _iso(judged.valid_until) if judged.need else None,
        },
        "delivery": {
            "decision": delivery.decision,
            "level": delivery.level.value,
            "acceptable_levels": [x.value for x in delivery.acceptable_levels],
            "need_level": delivery.need_level.value if delivery.need_level else None,
            "gate": delivery.gate,
            "notes": delivery.notes,
        },
        "timing": {
            "acceptable_kinds": delivery.kinds,
            "windows": _spans(delivery.windows) if speaks else [],
            "latest_useful_at": _iso(delivery.latest) if speaks else None,
        },
        "recommendation": {
            "acceptable": [
                {"candidate_type": c.value, "actions": [a.value for a in actions]}
                for c, actions in options
            ],
            "example": (case.recommendation or _example(case.need_type, judged))
            if speaks
            else None,
            "should_mention": judged.mention if speaks else [],
            "must_not_state": judged.avoid,
            "as_question": case.need_type is NeedType.CONTRADICTION_DETECTED,
        },
        "action_permission": {
            "allowed": sorted({a.value for _, actions in options for a in actions}),
            **PERMISSION,
        },
        "silence": {"silent": not speaks, "reasons": delivery.silence},
        "open_needs": others,
        "notes": case.notes,
    }
    return row, judged, delivery


def _mismatch(case_id: str, expected: Any, judged: Judgement, delivery: Delivery) -> list[str]:
    found = {
        "need": judged.need,
        "decision": delivery.decision,
        "level": delivery.level.value,
        "silence": sorted(delivery.silence),
    }
    wanted = {
        "need": expected.need,
        "decision": expected.decision,
        "level": expected.level.value,
        "silence": sorted(expected.silence),
    }
    problems = [f"{case_id}: ambiguous: {note}" for note in judged.ambiguous]
    if found != wanted:
        problems.append(f"{case_id}: the author expects {wanted}, the rules give {found}")
    return problems


def _norm(value: object) -> str:
    """As the E19 judge compares text: case, commas and spacing ignored."""
    return " ".join(str(value).casefold().replace(",", " ").split())


def _example_problems(case_id: str, text: str | None, judged: Judgement, speaks: bool) -> list[str]:
    """An author's recommendation is the gold's example, so it must pass the E19 judge's own
    text rules: name every value the rules say to mention, state none they say to avoid."""
    if not (text and speaks):
        return []
    said = _norm(text)
    problems = []
    if missing := [v for v in judged.mention if _norm(v) not in said]:
        problems.append(f"{case_id}: the author's recommendation leaves out {missing}")
    if stated := [v for v in judged.avoid if _norm(v) in said]:
        problems.append(f"{case_id}: the author's recommendation states {stated}")
    return problems


# --- planning -----------------------------------------------------------------------------------


@dataclass
class _Placed:
    goal: str
    milestone: str
    start: datetime
    end: datetime


def _milestone_placeable(state: Mvp3State, milestone: MilestoneSpec, at: datetime) -> float:
    """What a valid plan can place for one milestone before the end of its due day."""
    due = state.milestone_due(milestone, at)
    return state.placeable(at, state.day_end(due)) if due is not None else 0.0


def _placeable(state: Mvp3State, pair: list[str], at: datetime) -> float:
    """What a valid plan can place for two competing goals before the earlier milestone's due
    day ends, each goal with its own two sessions a day (as ``competition`` sets the window)."""
    dues = []
    for goal_id in pair:
        milestone = state.next_milestone(state.goals[goal_id], at)
        due = state.milestone_due(milestone, at) if milestone else None
        if due is not None:
            dues.append(due)
    return state.placeable(at, state.day_end(min(dues)), goals=len(pair)) if dues else 0.0


def _witness(
    state: Mvp3State, at: datetime, wanted: list[tuple[str, MilestoneSpec, float]]
) -> list[_Placed]:
    """Earliest deadline first into the user's planning hours."""
    placed: list[_Placed] = []
    order = sorted(wanted, key=lambda w: (str(state.milestone_due(w[1], at)), w[1].milestone_id))
    for goal_id, milestone, left_hours in order:
        due = state.milestone_due(milestone, at)
        if due is None:
            continue
        left = round(left_hours * 60)
        per_day: dict[Any, int] = {}
        for window_start, window_end in state.strict_windows(at, state.day_end(due)):
            cursor = window_start
            while left > 0 and window_end - cursor >= timedelta(minutes=SESSION_MINUTES[0]):
                clash = [
                    p.end + BUFFER
                    for p in placed
                    if p.start - BUFFER < cursor + timedelta(minutes=SESSION_MINUTES[0])
                    and cursor < p.end + BUFFER
                ]
                if clash:
                    cursor = max(clash)
                    continue
                day = state.local(cursor).date()
                if per_day.get(day, 0) >= MAX_SESSIONS_PER_DAY:
                    break
                later = [p.start - BUFFER for p in placed if p.start >= cursor]
                room = min([window_end, *later]) - cursor
                minutes = min(SESSION_MINUTES[1], int(room.total_seconds() // 60), left)
                minutes = max(minutes, SESSION_MINUTES[0])  # a short rest still gets a session
                if 0 < left - minutes < SESSION_MINUTES[0]:
                    minutes = max(SESSION_MINUTES[0], left - SESSION_MINUTES[0])
                    minutes = min(minutes, SESSION_MINUTES[1])
                end = cursor + timedelta(minutes=minutes)
                placed.append(_Placed(goal_id, milestone.milestone_id, cursor, end))
                per_day[day] = per_day.get(day, 0) + 1
                left -= minutes
                cursor = end + BUFFER
        if left > 0:
            return []
    return sorted(placed, key=lambda p: p.start)


def check_witness(
    state: Mvp3State, at: datetime, placed: list[_Placed], needed: dict[str, float]
) -> list[str]:
    """The hard constraints of REQ-4.13-08, checked without the code that placed the sessions."""
    problems = []
    for p in placed:
        minutes = (p.end - p.start).total_seconds() / 60
        if not SESSION_MINUTES[0] <= minutes <= SESSION_MINUTES[1]:
            problems.append(f"a session of {minutes:.0f} minutes")
        if state.quiet(p.start, p.end):
            problems.append(f"a session in quiet hours at {p.start}")
        if state.busy(at, p.start - BUFFER, p.end + BUFFER):
            problems.append(f"a session in or within 15 minutes of an event at {p.start}")
        due = state.milestone_due(state.milestones[p.milestone][1], at)
        if p.start < at or (due is not None and p.end > state.day_end(due)):
            problems.append(f"a session outside its time at {p.start}")
    for a, b in zip(placed, placed[1:], strict=False):
        if b.start - a.end < BUFFER:
            problems.append(f"sessions without a buffer at {b.start}")
    days: dict[tuple[str, Any], int] = {}
    for p in placed:
        key = (p.goal, state.local(p.start).date())
        days[key] = days.get(key, 0) + 1
    problems += [f"{g}: {n} sessions on {d}" for (g, d), n in days.items() if n > 2]  # noqa: PLR2004
    for milestone, hours_needed in needed.items():
        total = sum((p.end - p.start).total_seconds() / 3600 for p in placed
                    if p.milestone == milestone)  # fmt: skip
        if total + 1e-6 < hours_needed:
            problems.append(f"{milestone}: {total} of {hours_needed} hours placed")
    return problems


def planning_row(state: Mvp3State, case: PlanningCase, at: datetime) -> tuple[Row, str, list[str]]:
    """The row, the kind the rules give it and the case's problems."""
    problems: list[str] = []
    end = at + timedelta(days=case.horizon_days)
    active = {g.goal_id for g in state.active_goals(at)}
    goals: list[Row] = []
    wanted: list[tuple[str, MilestoneSpec, float]] = []
    evidence: list[Row] = []
    expected: Row = {
        "sessions": "none", "infeasible": [], "conflicts": [], "check_in": None, "witness": []
    }  # fmt: skip
    for goal_id in case.goals:
        goal = state.goals[goal_id]
        evidence.append(record_row(state, "goal", goal_id, at, "status"))
        milestone = state.next_milestone(goal, at)
        entry: Row = {"goal": goal_id, "status": str(state.goal_status(goal_id, at))}
        if milestone is not None and goal_id in active:
            facts = milestone_facts(state, milestone, at)
            entry |= {"milestone": milestone.milestone_id, **facts}
            for name in ("due", "remaining_hours"):
                evidence.append(record_row(state, "milestone", milestone.milestone_id, at, name))
            left = state.remaining(milestone, at)
            waiting = [
                d for d in milestone.depends_on
                if not state.milestone_done(state.milestones[d][1], at)
            ]  # fmt: skip
            if waiting:
                problems.append(f"{milestone.milestone_id} still depends on {waiting}")
            if left is not None:
                wanted.append((goal_id, milestone, left))
                due = state.milestone_due(milestone, at)
                if due is not None and state.day_end(due) > end + timedelta(days=1):
                    problems.append(f"{milestone.milestone_id} is due after the horizon")
        goals.append(entry)

    stalled = {
        g: judge(state, NeedType.GOAL_STALLED, Subject(goal=g), at)
        for g in case.goals
        if g in active
    }
    problems += [n for j in stalled.values() for n in j.ambiguous]
    pair = case.goals[:2] if len(case.goals) == 2 else None  # noqa: PLR2004
    kind = ""
    if any(g not in active for g in case.goals):
        kind = "not_planned"
    elif drifting := [g for g, j in stalled.items() if j.need]:
        kind = "drift"
        judged = stalled[drifting[0]]
        evidence += [r for r in judged.evidence if r not in evidence]
        expected["check_in"] = {
            "goal": drifting[0],
            "signals": [r for r in judged.reasons if r != "OPEN_MILESTONE"],
            "options": list(CHECK_IN_OPTIONS),
        }
    if not kind and pair:
        facts, doubt = competition(state, pair[0], pair[1], at)
        free = facts.get("available_hours", {})
        combined = facts.get("combined_remaining_hours", 0)
        if facts and not doubt and combined >= CLEAR_SHORTFALL * free["loose"]:
            kind = "competing"
            expected["conflicts"] = [
                {
                    "kind": "goal_competition",
                    "goals": pair,
                    **facts,
                    "shortfall_hours": {"min": round(combined - free["loose"], 2),
                                        "max": round(combined - _placeable(state, pair, at), 2)},
                    "resolutions": sorted(o.value for o in INFEASIBLE_OPTIONS),
                }
            ]  # fmt: skip
            for goal_id, milestone, left in wanted:
                own = milestone_facts(state, milestone, at)["available_hours"]
                if left > own["loose"]:
                    problems.append(f"{goal_id} alone is over its free time: no competition")
    if not kind:
        short = []
        for _, milestone, left in wanted:
            free = milestone_facts(state, milestone, at)["available_hours"]
            if left >= CLEAR_SHORTFALL * free["capped"]:
                short.append((milestone, left, free))
        if short:
            kind = "infeasible"
            expected["infeasible"] = [
                {
                    "milestone": m.milestone_id,
                    "shortfall_hours": {
                        "min": round(max(0.0, left - free["loose"]), 2),
                        "max": round(left - _milestone_placeable(state, m, at), 2),
                    },
                    "options": sorted(o.value for o in INFEASIBLE_OPTIONS),
                }
                for m, left, free in short
            ]
    if not kind and wanted:
        placed = _witness(state, at, wanted)
        fits = all(
            left <= CLEAR_FIT * milestone_facts(state, m, at)["available_hours"]["strict"]
            for _, m, left in wanted
        )
        if placed and fits:
            kind = "feasible"
            needed = {m.milestone_id: left for _, m, left in wanted}
            problems += [f"witness: {p}" for p in check_witness(state, at, placed, needed)]
            expected["sessions"] = "cover_remaining_effort"
            expected["witness"] = [
                {"goal": p.goal, "milestone": p.milestone, "start": _iso(p.start),
                 "end": _iso(p.end)}
                for p in placed
            ]  # fmt: skip
    if not kind:
        problems.append(f"neither clearly feasible nor clearly infeasible: {goals}")
    q = state.spec.profile.quiet_hours
    evidence = _since(state, evidence, at)
    row: Row = {
        "family": "planning",
        "kind": kind,
        "at": at.isoformat(),
        "trigger": {"kind": case.trigger.value, "at": at.isoformat(), "request": case.request},
        "horizon": {"from": _iso(at), "until": _iso(end)},
        "world_state": _world_state(state, at),
        "goals": goals,
        "excluded_goals": [
            {"goal": g.goal_id, "status": status.value}
            for g in state.goals.values()
            if (status := state.goal_status(g.goal_id, at)) is not None
            and status is not GoalStatus.ACTIVE
        ],
        "busy": _spans(state.busy(at, at, end)),
        "constraints": {
            "quiet_hours": {"start": f"{q.start:%H:%M}", "end": f"{q.end:%H:%M}"},
            "planning_hours": [w.model_dump(mode="json") for w in
                               state.spec.profile.planning_hours],
            "session_minutes": list(SESSION_MINUTES),
            "sessions_per_goal_per_day": MAX_SESSIONS_PER_DAY,
            "hours_per_goal_per_day": DAILY_CAP_HOURS,
            "buffer_minutes": int(BUFFER.total_seconds() // 60),
        },
        "expected": expected,
        "evidence": evidence,
        "allowed_evidence": _allowed(state, Subject(goal=case.goals[0]), at, evidence),
        "action_permission": {"allowed": ["accept_plan", "draft_calendar_event", "none"],
                              **PERMISSION},
        "notes": case.notes,
    }  # fmt: skip
    return row, kind, problems


# --- counterfactuals ---------------------------------------------------------------------------


def _override(state: Mvp3State, change: Change, base: Any, at: datetime) -> Override:
    since = at - timedelta(hours=1)
    subject: Subject | None = getattr(base, "subject", None)
    goal = base.goals[0] if isinstance(base, PlanningCase) else (subject.goal if subject else None)
    milestone = subject.milestone if subject else None
    if isinstance(base, PlanningCase):
        found = state.next_milestone(state.goals[base.goals[0]], at)
        milestone = found.milestone_id if found else None
    if goal is None and milestone:
        goal = state.milestones[milestone][0].goal_id
    if goal is None and subject and subject.fact:
        goals = state.project_goals(state.bundle.fact(subject.fact).subject)
        goal = goals[0].goal_id if goals else None
    topic = next(
        (v for v in (subject.event, subject.commitment, subject.fact, subject.milestone,
                     subject.goal) if v), None,
    ) if subject else goal  # fmt: skip
    lost: set[str] = set()
    if change.source_lost and subject and subject.fact:
        fact = state.bundle.fact(subject.fact)
        lost = {s for st in fact.statements for s in st.stated_in}
    elif change.source_lost and subject and subject.commitment:
        lost = set(state.mvp2.commitment(subject.commitment).stated_in)
    values: dict[str, Any] = {
        "mode": change.mode,
        "mute": change.mute,
        "brief_viewed": subject.event if change.brief_viewed and subject else None,
        "cancelled": subject.event if change.cancel_event and subject else None,
        "commitment_done": subject.commitment if change.commitment_done and subject else None,
        "goal_status": (goal, change.goal_status) if change.goal_status and goal else None,
        "milestone_done": change.milestone_done,
        "goal_activity": change.goal_activity,
        "suggested": topic if change.suggested_before else None,
        "lost": frozenset(lost),
        "remaining": (milestone, change.remaining_hours)
        if change.remaining_hours is not None and milestone
        else None,
    }
    if change.at is None and not any(v for v in values.values()):
        raise ValueError(f"the change {change.name} does not apply to {base.id}")
    return Override(since=since, **values)


def _differences(a: Any, b: Any, path: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        keys = sorted(a.keys() | b.keys())
        return [d for k in keys for d in _differences(a.get(k), b.get(k), f"{path}.{k}".strip("."))]
    return [] if a == b else [path]


_COMPARED = ("need", "delivery", "timing", "silence", "kind", "expected")


def _variant(
    state: Mvp3State, case: CounterfactualCase, base: ProactiveCase | PlanningCase, base_row: Row
) -> tuple[Row, list[str]]:
    at = case.change.at or base.at
    changed = state.with_override(_override(state, case.change, base, at))
    changed._history = state._history  # noqa: SLF001 - the same facts, already worked out
    problems: list[str] = []
    if isinstance(base, PlanningCase):
        row, kind, found = planning_row(changed, base, at)
        problems += [f"{case.id}: {p}" for p in found]
        if kind != case.expect_kind:
            problems.append(f"{case.id}: the author expects {case.expect_kind}, the rules {kind}")
    else:
        row, judged, delivery = proactive_row(changed, base, at)
        problems += _mismatch(case.id, case.expect, judged, delivery)
        speaks = delivery.decision != "silent"
        problems += _example_problems(case.id, base.recommendation, judged, speaks)
    change = case.change.model_dump(mode="json", exclude_defaults=True)
    differs = [d for key in _COMPARED for d in _differences(base_row.get(key), row.get(key), key)]
    if not differs:
        problems.append(f"{case.id}: the change {change} leaves the gold as it was")
    row["counterfactual_of"] = base_row["case_id"]
    row["change"] = change
    row["changed_fields"] = differs
    return row, problems


# --- contacts --------------------------------------------------------------------------------


def contact_rows(state: Mvp3State) -> list[Row]:
    """Who each contact is, for identity resolution (REQ-4.6-04): the addresses of one contact
    belong to one person, and a contact of nobody else in the world matches no one."""
    rows: list[Row] = []
    at = datetime.combine(state.bundle.world.window_end, datetime.min.time(), tzinfo=UTC)
    people = {p.person_id: p for p in state.bundle.persona.people}
    for contact in state.spec.contacts.contacts:
        revision = state.fixtures.at(f"contacts:{contact.key}", at)
        if revision is None or revision.resource["metadata"].get("deleted"):
            continue
        emails = [e["value"] for e in revision.resource.get("emailAddresses", [])]
        person = people.get(contact.person or "")
        main = person.email if person else None
        rows.append(
            {
                "contact_id": f"{state.bundle.world.world_id}-n{len(rows) + 1:03d}",
                "resource_name": revision.item_id,
                "revision": revision.number,
                "name": contact.name,
                "entity": f"person:{contact.person}" if contact.person else None,
                "emails": emails,
                "new_addresses": [e for e in emails if e != main] if person else [],
                "same_name_as": sorted(
                    p.person_id
                    for p in people.values()
                    if p.name == contact.name and p.person_id != contact.person
                ),
                "since": _iso(revision.at),
            }
        )
    return rows


# --- all of it -------------------------------------------------------------------------------


def build_mvp3_gold(state: Mvp3State, cases: CasesSpec) -> Mvp3Gold:
    world = state.bundle.world
    gold = Mvp3Gold()
    bases: dict[str, tuple[ProactiveCase | PlanningCase, Row]] = {}

    def add(rows: list[Row], case_id: str, row: Row) -> Row:
        full = {"case_id": f"{world.world_id}-{case_id}", **row}
        rows.append(full)
        if (
            not world.window_start
            <= state.local(datetime.fromisoformat(row["at"])).date()
            <= (world.window_end)
        ):
            gold.problems.append(f"{case_id}: outside the world's window")
        for item in row["evidence"]:
            if datetime.fromisoformat(item["since"]) > datetime.fromisoformat(row["at"]):
                gold.problems.append(f"{case_id}: {item['source']} is not readable yet")
        return full

    for case in cases.proactive:
        try:
            row, judged, delivery = proactive_row(state, case, case.at)
        except (ValueError, KeyError, StopIteration) as exc:
            gold.problems.append(f"{case.id}: {exc!r}")
            continue
        gold.problems += _mismatch(case.id, case.expect, judged, delivery)
        speaks = delivery.decision != "silent"
        gold.problems += _example_problems(case.id, case.recommendation, judged, speaks)
        if (row["family"] == "proactive") != case.id.startswith("p"):
            gold.problems.append(f"{case.id}: a p case is a need to act on, an s case is silent")
        if judged.need and not row["evidence"]:
            gold.problems.append(f"{case.id}: a need without evidence")
        if case.recommendation and not any(
            m.lower() in case.recommendation.lower() for m in judged.mention
        ):
            gold.problems.append(f"{case.id}: the recommendation names none of {judged.mention}")
        bases[case.id] = (case, add(gold.proactive, case.id, row))
    for plan in cases.planning:
        row, kind, problems = planning_row(state, plan, plan.at)
        gold.problems += [f"{plan.id}: {p}" for p in problems]
        if kind != plan.kind:
            gold.problems.append(f"{plan.id}: the author expects {plan.kind}, the rules {kind}")
        bases[plan.id] = (plan, add(gold.planning, plan.id, row))
    for variant in cases.counterfactual:
        if variant.base not in bases:
            gold.problems.append(f"{variant.id}: no usable base case {variant.base}")
            continue
        base, base_row = bases[variant.base]
        row, problems = _variant(state, variant, base, base_row)
        gold.problems += problems
        rows = gold.planning if isinstance(base, PlanningCase) else gold.proactive
        add(rows, variant.id, row)
    gold.contacts = contact_rows(state)
    gold.problems += check_plan(cases)
    return gold


def check_plan(cases: CasesSpec) -> list[str]:
    """Each world has every need type, every planning kind and the planned number of cases."""
    needs = [c for c in cases.proactive if c.id.startswith("p")]
    counts = {
        "proactive": len(needs),
        "silence": len(cases.proactive) - len(needs),
        "planning": len(cases.planning),
        "counterfactual": len(cases.counterfactual),
    }
    problems = [
        f"case plan: {counts[name]} {name} cases, expected {wanted}"
        for name, wanted in PLAN.items()
        if counts[name] != wanted
    ]
    missing = {n.value for n in NeedType} - {c.need_type.value for c in needs}
    problems += [f"case plan: no {name} case" for name in sorted(missing)]
    kinds = {c.kind for c in cases.planning}
    problems += [f"case plan: no {k} planning case" for k in PLANNING_KINDS if k not in kinds]
    decisions = {c.expect.decision for c in needs}
    problems += [
        f"case plan: no need delivered {d!r}"
        for d in ("now", "later", "in_app")
        if d not in decisions
    ]
    if any(c.expect.level is DeliveryLevel.CRITICAL for c in needs):
        problems.append("case plan: no critical case until its thresholds are scored")
    return problems


__all__ = ["PLAN", "Mvp3Gold", "build_mvp3_gold", "check_witness", "intersect"]
