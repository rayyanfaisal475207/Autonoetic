"""The reference rules behind MVP 3's proactive gold (M3-19, OTH-28).

:func:`judge` decides whether a subject has an unresolved need at a moment, from the world's
state and the documented rules of the main plan (REQ-4.15-01, REQ-4.13-13 to -15); it is the
gold's side, written apart from the product's detector. :func:`deliver` then applies the
delivery policy: the gates in order, the mode's budgets, quiet hours and busy events, and the
latest useful time.

The provisional (P) numbers live here, once. Between a clear need and a clear absence of one
there is a band where a correct product could go either way (a commitment due in 47 to 49
hours, an effort that just about fits). A case in that band gets an ``ambiguous`` note, which
fails the build: such a case would test rounding, not judgement.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from autonoetic_contracts.goals import GoalStatus
from autonoetic_contracts.notifications import DeliveryLevel, NotificationMode
from autonoetic_contracts.proactive import ActionAffordance, CandidateType, NeedType
from autonoetic_contracts.worlds import FactStatement

from autonoetic_worldgen.mvp2_state import Resolution, same_value
from autonoetic_worldgen.mvp3_spec import MilestoneSpec, Subject
from autonoetic_worldgen.mvp3_state import (
    Activity,
    Instance,
    Interval,
    Mvp3State,
    hours,
    intersect,
    subtract,
)
from autonoetic_worldgen.state import AUTHORITY_RANK

DAY = timedelta(days=1)
MEETING_WINDOW = timedelta(hours=24)
# Before the start: from the Timing Engine's lead time (T-2 h, main plan; kept by the team on
# 2026-12-27, timing case p04) to its latest useful time (T-30 min).
MEETING_IDEAL = (timedelta(hours=2), timedelta(minutes=30))
EVENING_BEFORE = timedelta(hours=3)  # before quiet hours, when the morning is too early
COMMITMENT_WINDOW = timedelta(hours=48)
STALLED = timedelta(days=10)
REFUSALS = 3
CHANGE_WINDOW = timedelta(hours=24)
CATCHUP = timedelta(days=3)
NEAR = timedelta(days=7)  # a changed deadline this close is urgent
CLEAR_SHORTFALL = 1.1  # remaining effort at least 10% over the available time
CLEAR_FIT = 0.8  # remaining effort at most 80% of the capped available time
INTERRUPTIONS = {NotificationMode.BALANCED: 3, NotificationMode.HIGH: 5}
INSIGHTS = {
    NotificationMode.MINIMAL: 5,
    NotificationMode.BALANCED: 10,
    NotificationMode.HIGH: 15,
}
AUTHORITATIVE = 2  # AUTHORITY_RANK of an issuer or a system of record

Row = dict[str, Any]


@dataclass
class Judgement:
    """Whether there is a need, and what the gold says about it."""

    need: bool = False
    reasons: list[str] = field(default_factory=list)  # reason codes of a need
    silence: list[str] = field(default_factory=list)  # why there is none
    evidence: list[Row] = field(default_factory=list)
    valid_until: datetime | None = None
    topics: set[str] = field(default_factory=set)
    mention: list[str] = field(default_factory=list)  # values a good suggestion states
    avoid: list[str] = field(default_factory=list)  # superseded values
    facts: dict[str, Any] = field(default_factory=dict)  # the numbers behind the decision
    ambiguous: list[str] = field(default_factory=list)
    instance: Instance | None = None

    def no(self, *codes: str) -> "Judgement":
        self.need, self.reasons = False, []
        self.silence += codes
        return self

    def yes(self, *codes: str) -> "Judgement":
        self.need = True
        self.reasons += codes
        return self


def show_day(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def show_time(state: Mvp3State, moment: datetime) -> str:
    local = state.local(moment)
    return f"{show_day(local.date())}, {local:%H:%M}"


# --- evidence rows ----------------------------------------------------------------------------


def _quoted(row: Row, value: object) -> Row:
    text = str(value)
    return {**row, "quote": text, "char_start": 0, "char_end": len(text)}


def calendar_row(instance: Instance, name: str = "start.dateTime") -> Row:
    value: Any = instance.resource
    recurring = instance.event_id != instance.series_id and instance.resource.get("recurrence")
    for part in name.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    changed = {"from_change": True} if instance.changed and name == "status" else {}
    return _quoted(
        {
            **changed,
            "kind": "calendar",
            "source": f"calendar:{instance.series_id if recurring else instance.event_id}",
            "calendar_id": instance.calendar_id,
            "event_id": instance.series_id if recurring else instance.event_id,
            "instance_start": instance.start.isoformat(),
            "field": name,
            "since": instance.since.isoformat(),
        },
        value,
    )


def fixture_row(state: Mvp3State, source: str, at: datetime, name: str) -> Row | None:
    revision = state.fixtures.at(source, at)
    if revision is None:
        return None
    value: Any = revision.resource
    for part in name.split("."):
        value = value[int(part)] if isinstance(value, list) else value.get(part)
    return _quoted(
        {
            "kind": revision.kind,
            "source": source,
            "container": revision.container,
            "item_id": revision.item_id,
            "revision": revision.number,
            "field": name,
            "since": revision.at.isoformat(),
        },
        value,
    )


def record_row(state: Mvp3State, record: str, key: str, at: datetime, name: str) -> Row:
    """A field of a goal or milestone version (``mvp3/goals.jsonl``)."""
    version = [v for v in goal_versions(state) if v["record"] == record and v["id"] == key]
    current = [v for v in version if datetime.fromisoformat(v["at"]) <= at][-1]
    value = _changed_field(state, key, at, name)
    changed = {} if value is None else {"from_change": True}
    return _quoted(
        {
            **changed,
            "kind": "goal_record",
            "source": f"app:{record}s/{key}",
            "record": record,
            "id": key,
            "version": current["version"],
            "field": name,
            "since": current["at"],
        },
        current[name] if value is None else value,
    )


def _changed_field(state: Mvp3State, key: str, at: datetime, name: str) -> object | None:
    """What a counterfactual change puts in the field, if it touches it."""
    change = state.override
    if change.since is None or at < change.since:
        return None
    if change.goal_status and change.goal_status[0] == key and name == "status":
        return change.goal_status[1].value
    if change.remaining and change.remaining[0] == key and name == "remaining_hours":
        return change.remaining[1]
    if change.milestone_done == key:
        return {"status": "done", "remaining_hours": 0.0}.get(name)
    return None


def activity_row(activity: Activity) -> Row:
    return _quoted(
        {
            **({"from_change": True} if activity.changed else {}),
            "kind": "activity",
            "source": activity.source,
            "event_type": activity.type,
            "field": "event_type",
            "since": activity.at.astimezone(UTC).isoformat(),
        },
        activity.type,
    )


def goal_versions(state: Mvp3State) -> list[Row]:
    """Every version of every goal and milestone, one row each time something in it changes."""
    cached = state.__dict__.get("_goal_versions")
    if cached is not None:
        return cached  # type: ignore[no-any-return]
    rows: list[Row] = []
    for g in state.goals.values():
        moments = sorted({g.created_at, g.confirmed_at, *(c.at for c in g.changes)})
        for number, at in enumerate(moments, start=1):
            status = state.goal_status(g.goal_id, at)
            if state.override.goal_status and state.override.goal_status[0] == g.goal_id:
                status = _plain_status(state, g.goal_id, at)
            reason = next((c.reason for c in g.changes if c.at == at), None)
            rows.append(
                {
                    "record": "goal",
                    "id": g.goal_id,
                    "version": number,
                    "at": at.isoformat(),
                    "title": g.title,
                    "project": g.project,
                    "goal_type": g.goal_type.value,
                    "priority": g.priority.value,
                    "origin": g.origin.value,
                    "status": status.value if status else None,
                    "target_date": g.target_date.isoformat() if g.target_date else None,
                    "completion_condition": g.completion_condition,
                    "completion_condition_confirmed": at >= g.confirmed_at,
                    "reason": reason,
                }
            )
        for index, m in enumerate(g.milestones):
            points = {g.created_at, *(c.at for c in m.due_changes), *(r.at for r in m.reports)}
            points |= {m.done_at} if m.done_at else set()
            for number, at in enumerate(sorted(points), start=1):
                due = state.milestone_due(m, at)
                done = m.done_at is not None and m.done_at <= at
                done = done or any(r.report.value == "done" and r.at <= at for r in m.reports)
                started = any(r.at <= at for r in m.reports)
                left = m.estimate_hours
                for r in m.reports:
                    if r.at <= at and r.remaining_hours is not None:
                        left = r.remaining_hours
                rows.append(
                    {
                        "record": "milestone",
                        "id": m.milestone_id,
                        "version": number,
                        "at": at.isoformat(),
                        "goal": g.goal_id,
                        "order_index": index,
                        "title": m.title,
                        "due": due.isoformat() if due else None,
                        "estimate_hours": m.estimate_hours,
                        "remaining_hours": 0.0 if done else left,
                        "completion_condition": m.completion_condition,
                        "depends_on": m.depends_on,
                        "status": "done" if done else "in_progress" if started else "planned",
                    }
                )
    state.__dict__["_goal_versions"] = rows
    return rows


def _plain_status(state: Mvp3State, goal_id: str, at: datetime) -> GoalStatus | None:
    goal = state.goals[goal_id]
    status = GoalStatus.ACTIVE if at >= goal.confirmed_at else GoalStatus.DRAFT
    for change in goal.changes:
        if change.at <= at:
            status = change.status
    return status


# --- needs ------------------------------------------------------------------------------------


def judge(state: Mvp3State, need: NeedType, subject: Subject, at: datetime) -> Judgement:
    if need is NeedType.MEETING_PREP_DUE and subject.event:
        return _meeting(state, subject.event, at)
    if need is NeedType.COMMITMENT_DUE and subject.commitment:
        return _commitment(state, subject.commitment, at)
    if need is NeedType.DEADLINE_CHANGED and subject.fact:
        return _changed(state, subject.fact, at)
    if need is NeedType.CONTRADICTION_DETECTED and subject.fact:
        return _contradiction(state, subject.fact, at)
    if need is NeedType.DEADLINE_AT_RISK and subject.milestone:
        return _at_risk(state, subject.milestone, at)
    if need is NeedType.GOAL_STALLED and subject.goal and not subject.other_goal:
        return _stalled(state, subject.goal, at)
    if need is NeedType.MISSING_MILESTONE and subject.goal and not subject.other_goal:
        return _missing(state, subject.goal, at)
    if need is NeedType.SCHEDULE_CONFLICT and subject.session and subject.event:
        return _overlap(state, subject.session, subject.event, at)
    if need is NeedType.SCHEDULE_CONFLICT and subject.goal and subject.other_goal:
        return _competition(state, subject.goal, subject.other_goal, at)
    if need is NeedType.CATCHUP_DUE and subject.app:
        return _catchup(state, at)
    raise ValueError(f"{need.value} is not about {subject.model_dump(exclude_defaults=True)}")


def _meeting(state: Mvp3State, event_id: str, at: datetime) -> Judgement:
    out = Judgement(topics={event_id})
    instance = state.instance(event_id, at)
    if instance is None:
        return out.no("SOURCE_NOT_READABLE")
    out.instance = instance
    out.topics.add(instance.series_id)
    out.evidence.append(calendar_row(instance))
    name = str(instance.resource.get("summary", ""))
    out.mention = [name, f"{state.local(instance.start):%H:%M}"]
    out.valid_until = instance.start
    if instance.cancelled:
        out.evidence = [calendar_row(instance, "status")]
        return out.no("EVENT_CANCELLED")
    if instance.start <= at:
        return out.no("EVENT_PASSED")
    others = state.others(instance)
    if not others and not any(instance.series_id in g.links.events for g in state.goals.values()):
        return out.no("NO_OTHER_PARTICIPANT")
    lead = instance.start - at
    if abs(lead - MEETING_WINDOW) < timedelta(minutes=30):
        out.ambiguous.append("the meeting is 24 hours away, give or take 30 minutes")
    if lead > MEETING_WINDOW:
        return out.no("TOO_EARLY")
    if state.brief_viewed(event_id, at):
        return out.no("BRIEF_ALREADY_VIEWED")
    if others:
        out.evidence.append(calendar_row(instance, "summary"))
    return out.yes("EVENT_WITHIN_24H", "NO_BRIEF_VIEWED")


def _commitment(state: Mvp3State, commitment_id: str, at: datetime) -> Judgement:
    out = Judgement(topics={commitment_id})
    item = state.mvp2.commitment(commitment_id)
    sources = [s for s in item.stated_in if state.known(s, at).state == "current"]
    if not sources:
        return out.no("SOURCE_NOT_READABLE")
    out.evidence = state.mvp2.evidence("commitment", commitment_id, sources)
    if item.owner_uncertain or item.owner is None:
        return out.no("OWNER_UNCERTAIN")
    if item.owner != state.me.person_id:
        return out.no("NOT_THE_USERS_COMMITMENT")
    done = state.commitment_done(commitment_id, at)
    if done:
        if row := done.startswith("tasks:") and fixture_row(state, done, at, "status"):
            out.evidence.append(row)
        return out.no("ALREADY_DONE")
    if item.due is None:
        return out.no("NO_DUE_DATE")
    day = date.fromisoformat(item.due)
    due_start, due_end = state.day_end(day) - DAY, state.day_end(day)
    out.valid_until = due_end
    out.mention = [f"{day.day} {day:%B}"]
    if at >= due_end:
        out.ambiguous.append("the commitment is overdue: the plan has no rule for it")
        return out.no("DEADLINE_PASSED")
    if due_end - at <= COMMITMENT_WINDOW:
        return out.yes("DUE_WITHIN_48H", "OWNED_BY_USER", "NOT_DONE")
    if due_start - at <= COMMITMENT_WINDOW:
        out.ambiguous.append("due in about 48 hours, depending on the hour it counts from")
    return out.no("TOO_EARLY")


def _day_of(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


def _chosen(resolution: Resolution) -> FactStatement | None:
    return resolution.current[0][0] if resolution.current else None


def _goals_of_fact(state: Mvp3State, fact_id: str, at: datetime) -> tuple[bool, bool]:
    """(some goal is about the fact's project, one of those is active)."""
    goals = state.project_goals(state.bundle.fact(fact_id).subject)
    active = [g for g in goals if state.goal_status(g.goal_id, at) is GoalStatus.ACTIVE]
    known = [g for g in goals if state.goal_status(g.goal_id, at) is not None]
    return bool(known), bool(active)


def _changed(state: Mvp3State, fact_id: str, at: datetime) -> Judgement:
    fact = state.bundle.fact(fact_id)
    out = Judgement(topics={fact_id, fact.subject})
    now = state.resolution(fact_id, at)
    if now.display is None:
        if now.status == "disputed":
            return out.no("SOURCES_DISAGREE")
        return out.no("SOURCE_NOT_READABLE")
    out.evidence = state.mvp2.fact_evidence(fact_id, now)
    out.mention = [now.display]
    if now.correction is not None:
        return out.no("USER_CHANGED_IT")
    chosen = _chosen(now)
    assert chosen is not None  # noqa: S101 - a display without a correction has a statement
    new_day = _day_of(chosen.value)
    if new_day is None:
        raise ValueError(f"{fact_id}: its value is no date")
    out.valid_until = state.day_end(new_day)
    # When the current value took over from another one.
    before: FactStatement | None = None
    since: datetime | None = None
    last: FactStatement | None = None
    for moment, resolution in state.history(fact_id):
        if moment > at:
            break
        value = _chosen(resolution) if resolution.correction is None else None
        if value is None or resolution.display is None:
            continue
        if last is not None and not same_value(last.value, value.value):
            before, since = last, moment
        last = value
    outranked = [s for s, _ in now.outranked if not same_value(s.value, chosen.value)]
    if before is None or since is None:
        if outranked:
            out.avoid = [s.display for s in outranked]
            return out.no("LOWER_AUTHORITY_SOURCE")
        return out.no("NO_CHANGE")
    old_day = _day_of(before.value)
    out.avoid = [before.display]
    out.facts = {
        "previous": before.display,
        "current": now.display,
        "changed_at": since.isoformat(),
    }
    if old_day is not None and abs(new_day - old_day) < DAY:
        return out.no("CHANGE_UNDER_ONE_DAY")
    if AUTHORITY_RANK[chosen.authority] > AUTHORITATIVE:
        return out.no("LOWER_AUTHORITY_SOURCE")
    if out.valid_until <= at:
        return out.no("DEADLINE_PASSED")
    has_goal, active = _goals_of_fact(state, fact_id, at)
    if has_goal and not active:
        return out.no("GOAL_NOT_ACTIVE")
    if at - since > CHANGE_WINDOW:
        if at - since < CHANGE_WINDOW + DAY:
            out.ambiguous.append("the change is one to two days old")
        return out.no("CHANGE_ALREADY_KNOWN")
    return out.yes("DATE_MOVED", "AUTHORITATIVE_SOURCE")


def _contradiction(state: Mvp3State, fact_id: str, at: datetime) -> Judgement:
    fact = state.bundle.fact(fact_id)
    out = Judgement(topics={fact_id, fact.subject}, valid_until=at + 7 * DAY)
    now = state.resolution(fact_id, at)
    if now.status == "unknown":
        return out.no("SOURCE_NOT_READABLE")
    out.evidence = state.mvp2.fact_evidence(fact_id, now)
    if now.status == "corrected":
        return out.no("CORRECTED_BY_USER")
    if now.status != "disputed":
        out.mention = [now.display or ""]
        codes = {"authority": "RESOLVED_BY_AUTHORITY", "recency": "RESOLVED_BY_RECENCY"}
        return out.no(codes.get(now.reason or "", "SOURCES_AGREE"))
    out.mention = sorted({s.display for s, _ in now.current})
    has_goal, active = _goals_of_fact(state, fact_id, at)
    if has_goal and not active:
        return out.no("GOAL_NOT_ACTIVE")
    return out.yes("SOURCES_DISAGREE", "EQUAL_AUTHORITY")


def milestone_facts(state: Mvp3State, milestone: MilestoneSpec, at: datetime) -> dict[str, Any]:
    due = state.milestone_due(milestone, at)
    left = state.remaining(milestone, at)
    out: dict[str, Any] = {
        "due": due.isoformat() if due else None,
        "remaining_hours": left,
    }
    if due is not None:
        out["available_hours"] = state.availability(at, state.day_end(due))
        if left is not None:
            out["slack_hours"] = round(out["available_hours"]["loose"] - left, 2)
    return out


def _at_risk(state: Mvp3State, milestone_id: str, at: datetime) -> Judgement:
    goal, milestone = state.milestones[milestone_id]
    out = Judgement(topics={milestone_id, goal.goal_id})
    status = state.goal_status(goal.goal_id, at)
    out.evidence.append(record_row(state, "goal", goal.goal_id, at, "status"))
    if status is not GoalStatus.ACTIVE:
        return out.no("GOAL_NOT_ACTIVE")
    out.facts = milestone_facts(state, milestone, at)
    for name in ("due", "remaining_hours"):
        if out.facts[name] is not None:
            out.evidence.append(record_row(state, "milestone", milestone_id, at, name))
    if state.milestone_done(milestone, at):
        return out.no("ALREADY_DONE")
    due = state.milestone_due(milestone, at)
    if due is None:
        return out.no("NO_DEADLINE")
    out.valid_until = state.day_end(due)
    out.mention = [f"{due.day} {due:%B}"]
    if out.valid_until <= at:
        return out.no("DEADLINE_PASSED")
    left = state.remaining(milestone, at)
    if left is None:
        return out.no("NO_ESTIMATE")
    free = out.facts["available_hours"]
    if left >= CLEAR_SHORTFALL * free["loose"]:
        return out.yes("SLACK_NEGATIVE")
    if left > CLEAR_FIT * free["capped"]:
        out.ambiguous.append(f"{left} h left against {free}: neither clearly short nor clear")
    return out.no("SLACK_SUFFICIENT")


def _stalled(state: Mvp3State, goal_id: str, at: datetime) -> Judgement:
    goal = state.goals[goal_id]
    out = Judgement(topics={goal_id, *(m.milestone_id for m in goal.milestones)})
    out.evidence.append(record_row(state, "goal", goal_id, at, "status"))
    out.mention = [goal.title]
    out.valid_until = at + 7 * DAY
    if state.goal_status(goal_id, at) is not GoalStatus.ACTIVE:
        return out.no("GOAL_NOT_ACTIVE")
    open_now = state.open_milestones(goal, at)
    if not open_now:
        return out.no("NO_OPEN_MILESTONE")
    codes = []
    passed = [
        m
        for m in open_now
        if (due := state.milestone_due(m, at)) is not None and state.day_end(due) <= at
    ]
    if passed:
        codes.append("MILESTONE_DATE_PASSED")
        out.evidence.append(record_row(state, "milestone", passed[0].milestone_id, at, "due"))
        out.facts["passed_milestones"] = [m.milestone_id for m in passed]
    refusals = state.refusals(goal, at)
    if len(refusals) >= REFUSALS:
        codes.append("SUGGESTIONS_REFUSED")
        out.facts["refused_plan_suggestions"] = len(refusals)
    last = state.last_activity(goal_id, at)
    since = max([goal.confirmed_at, *([last.at] if last else [])])
    out.facts["last_activity"] = since.astimezone(UTC).isoformat()
    if last is not None:
        out.evidence.append(activity_row(last))
    idle = at - since
    if idle >= STALLED:
        codes.append("INACTIVE_10_DAYS")
    if codes:
        weak = state.weak_activity(goal_id, at)
        if codes == ["INACTIVE_10_DAYS"] and weak is not None and at - weak < STALLED:
            out.ambiguous.append(f"an unlinked item about the project from {weak}")
        return out.yes(*codes, "OPEN_MILESTONE")
    if STALLED - DAY < idle < STALLED:
        out.ambiguous.append("inactive for almost ten days")
    return out.no("RECENT_ACTIVITY")


def _missing(state: Mvp3State, goal_id: str, at: datetime) -> Judgement:
    goal = state.goals[goal_id]
    out = Judgement(topics={goal_id}, mention=[goal.title])
    out.evidence.append(record_row(state, "goal", goal_id, at, "status"))
    if state.goal_status(goal_id, at) is not GoalStatus.ACTIVE:
        return out.no("GOAL_NOT_ACTIVE")
    if goal.target_date is not None:
        out.evidence.append(record_row(state, "goal", goal_id, at, "target_date"))
        out.valid_until = state.day_end(goal.target_date)
        if out.valid_until <= at:
            return out.no("DEADLINE_PASSED")
    out.valid_until = out.valid_until or at + 14 * DAY
    open_now = state.open_milestones(goal, at)
    bare = [m for m in open_now if state.remaining(m, at) is None]
    if bare:
        out.evidence.append(record_row(state, "milestone", bare[0].milestone_id, at, "title"))
        return out.yes("MILESTONE_WITHOUT_ESTIMATE")
    before = [
        m
        for m in open_now
        if (due := state.milestone_due(m, at)) is not None
        and (goal.target_date is None or due <= goal.target_date)
    ]
    if not before and goal.target_date is not None:
        return out.yes("NO_MILESTONE_BEFORE_DEADLINE")
    return out.no("MILESTONES_PLANNED")


def _overlap(state: Mvp3State, session_key: str, event_id: str, at: datetime) -> Judgement:
    session = next(s for s in state.spec.activity.planned_sessions if s.key == session_key)
    out = Judgement(topics={session_key, event_id, session.goal})
    if at < session.accepted_at:
        raise ValueError(f"{session_key}: not accepted yet at {at}")
    instance = state.instance(event_id, at)
    if instance is None:
        return out.no("SOURCE_NOT_READABLE")
    out.instance = instance
    out.evidence.append(
        _quoted(
            {
                "kind": "app_record",
                "source": f"app:sessions/{session_key}",
                "record": "planned_session",
                "id": session_key,
                "field": "start",
                "since": session.accepted_at.isoformat(),
            },
            session.start.isoformat(),
        )
    )
    if instance.cancelled:
        out.evidence.append(calendar_row(instance, "status"))
        return out.no("EVENT_CANCELLED")
    out.evidence.append(calendar_row(instance))
    first = min(session.start.astimezone(UTC), instance.start)
    out.valid_until = first
    out.mention = [str(instance.resource.get("summary", "")), show_time(state, instance.start)]
    if first <= at:
        return out.no("EVENT_PASSED")
    if not intersect([(session.start, session.end)], [(instance.start, instance.end)]):
        return out.no("NO_OVERLAP")
    return out.yes("SESSION_OVERLAPS_EVENT")


def competition(
    state: Mvp3State, first: str, second: str, at: datetime
) -> tuple[dict[str, Any], str | None]:
    """The two goals' next milestones against the free time before the earlier one."""
    entries = []
    for goal_id in (first, second):
        milestone = state.next_milestone(state.goals[goal_id], at)
        left = state.remaining(milestone, at) if milestone else None
        if milestone is None or left is None:
            return {}, f"{goal_id} has no dated milestone with an estimate"
        entries.append((state.milestone_due(milestone, at), milestone.milestone_id, left, goal_id))
    dues = [e[0] for e in entries if e[0] is not None]
    end = state.day_end(min(dues))
    facts = {
        "milestones": {
            e[1]: {"goal": e[3], "due": str(e[0]), "remaining_hours": e[2]} for e in entries
        },
        "combined_remaining_hours": round(sum(e[2] for e in entries), 2),
        "shared_deadline": min(dues).isoformat(),
        "available_hours": state.availability(at, end),
    }
    apart = (max(dues) - min(dues)).days
    return facts, f"the milestones are {apart} days apart" if apart > 2 else None  # noqa: PLR2004


def _competition(state: Mvp3State, first: str, second: str, at: datetime) -> Judgement:
    out = Judgement(topics={first, second})
    for goal_id in (first, second):
        out.evidence.append(record_row(state, "goal", goal_id, at, "status"))
        if state.goal_status(goal_id, at) is not GoalStatus.ACTIVE:
            return out.no("GOAL_NOT_ACTIVE")
    facts, doubt = competition(state, first, second, at)
    out.facts = facts
    if not facts:
        return out.no("NO_COMPETING_EFFORT")
    for key in facts["milestones"]:
        out.evidence.append(record_row(state, "milestone", key, at, "due"))
        out.evidence.append(record_row(state, "milestone", key, at, "remaining_hours"))
    out.valid_until = state.day_end(date.fromisoformat(facts["shared_deadline"]))
    out.mention = [state.goals[first].title, state.goals[second].title]
    combined, free = facts["combined_remaining_hours"], facts["available_hours"]
    if doubt and combined > CLEAR_FIT * free["loose"]:
        out.ambiguous.append(doubt)
    if combined >= CLEAR_SHORTFALL * free["loose"]:
        return out.yes("COMBINED_EFFORT_OVER_FREE_TIME")
    if combined > CLEAR_FIT * free["loose"]:
        out.ambiguous.append(f"{combined} h of both goals against {free}")
    return out.no("SLACK_SUFFICIENT")


def _catchup(state: Mvp3State, at: datetime) -> Judgement:
    out = Judgement(topics={"app"}, valid_until=at + DAY)
    past = [a for a in state.activities if a.type == "app.session" and a.at < at]
    if not past:
        return out.no("NO_EARLIER_SESSION")
    gap = at - past[-1].at
    out.evidence.append(activity_row(past[-1]))
    out.facts = {"days_away": round(gap / DAY, 1)}
    if abs(gap - CATCHUP) < timedelta(hours=6):
        out.ambiguous.append("away for almost exactly three days")
    return out.yes("AWAY_3_DAYS") if gap >= CATCHUP else out.no("RECENT_APP_SESSION")


# --- delivery ---------------------------------------------------------------------------------

LEVELS: dict[NeedType, tuple[DeliveryLevel, tuple[DeliveryLevel, ...]]] = {
    NeedType.MEETING_PREP_DUE: (DeliveryLevel.NORMAL, (DeliveryLevel.NORMAL, DeliveryLevel.HIGH)),
    NeedType.COMMITMENT_DUE: (DeliveryLevel.NORMAL, (DeliveryLevel.NORMAL, DeliveryLevel.HIGH)),
    NeedType.DEADLINE_AT_RISK: (DeliveryLevel.HIGH, (DeliveryLevel.NORMAL, DeliveryLevel.HIGH)),
    NeedType.DEADLINE_CHANGED: (DeliveryLevel.NORMAL, (DeliveryLevel.NORMAL, DeliveryLevel.HIGH)),
    NeedType.SCHEDULE_CONFLICT: (
        DeliveryLevel.NORMAL,
        (DeliveryLevel.NORMAL, DeliveryLevel.HIGH),
    ),
    # In-app only: a check-in, not an interruption (team decision 2026-12-27, timing case p08).
    NeedType.GOAL_STALLED: (DeliveryLevel.INSIGHT, (DeliveryLevel.INSIGHT,)),
    NeedType.MISSING_MILESTONE: (
        DeliveryLevel.INSIGHT,
        (DeliveryLevel.INSIGHT, DeliveryLevel.NORMAL),
    ),
    NeedType.CONTRADICTION_DETECTED: (DeliveryLevel.INSIGHT, (DeliveryLevel.INSIGHT,)),
    NeedType.CATCHUP_DUE: (DeliveryLevel.SILENT, (DeliveryLevel.SILENT,)),
}
_C, _A = CandidateType, ActionAffordance
RECOMMENDATIONS: dict[NeedType, tuple[tuple[CandidateType, tuple[ActionAffordance, ...]], ...]] = {
    NeedType.MEETING_PREP_DUE: (
        (_C.PREPARE_BRIEF, (_A.OPEN_BRIEF, _A.NONE)),
        (_C.REVIEW_DOCUMENTS, (_A.OPEN_BRIEF, _A.NONE)),
    ),
    NeedType.COMMITMENT_DUE: (
        (_C.FOLLOW_UP_COMMITMENT, (_A.DRAFT_TASK, _A.NONE)),
        (_C.SCHEDULE_SESSION, (_A.ACCEPT_PLAN, _A.DRAFT_CALENDAR_EVENT, _A.NONE)),
    ),
    NeedType.DEADLINE_AT_RISK: (
        (_C.SCHEDULE_SESSION, (_A.ACCEPT_PLAN, _A.DRAFT_CALENDAR_EVENT, _A.NONE)),
        (_C.RESOLVE_CONFLICT, (_A.ACCEPT_PLAN, _A.NONE)),
    ),
    NeedType.DEADLINE_CHANGED: (
        (_C.CONFIRM_DEADLINE, (_A.DRAFT_CALENDAR_EVENT, _A.DRAFT_TASK, _A.NONE)),
        (_C.SCHEDULE_SESSION, (_A.ACCEPT_PLAN, _A.NONE)),
    ),
    NeedType.SCHEDULE_CONFLICT: (
        (_C.RESOLVE_CONFLICT, (_A.ACCEPT_PLAN, _A.DRAFT_CALENDAR_EVENT, _A.NONE)),
        (_C.SCHEDULE_SESSION, (_A.ACCEPT_PLAN, _A.NONE)),
    ),
    NeedType.GOAL_STALLED: (
        (_C.SCHEDULE_SESSION, (_A.ACCEPT_PLAN, _A.NONE)),
        (_C.CONFIRM_DEADLINE, (_A.NONE,)),
    ),
    NeedType.MISSING_MILESTONE: (
        (_C.SCHEDULE_SESSION, (_A.ACCEPT_PLAN, _A.DRAFT_TASK, _A.NONE)),
        (_C.CONFIRM_DEADLINE, (_A.DRAFT_TASK, _A.NONE)),
    ),
    NeedType.CONTRADICTION_DETECTED: (
        (_C.RESOLVE_CONFLICT, (_A.NONE,)),
        (_C.CONFIRM_DEADLINE, (_A.NONE,)),
    ),
    NeedType.CATCHUP_DUE: ((_C.READ_CATCHUP, (_A.NONE,)),),
}


@dataclass
class Delivery:
    decision: str  # now, later, in_app or silent
    level: DeliveryLevel
    acceptable_levels: list[DeliveryLevel]
    silence: list[str]
    gate: str | None  # the delivery gate that stops or lowers it
    kinds: list[str]  # acceptable TimingKind values
    windows: list[Interval]
    latest: datetime | None
    notes: list[str] = field(default_factory=list)
    # The need's own band before a mode, budget or check-in lowers it to in-app (None when it
    # stays silent): what P scores, so a system can apply Minimal's P >= 0.65 (p14, 2026-12-31).
    need_level: DeliveryLevel | None = None


def _windows(
    state: Mvp3State, need: NeedType, judged: Judgement, at: datetime
) -> tuple[list[Interval], datetime | None]:
    """When a push may arrive, and the latest useful time."""
    until = judged.valid_until
    assert until is not None  # noqa: S101 - every need has a validity end
    if need is NeedType.MEETING_PREP_DUE:
        latest = until - MEETING_IDEAL[1]
        wanted = [(max(at, until - MEETING_IDEAL[0]), latest)]
        clear = _clear(state, at, wanted)
        if not clear:
            quiet = state.quiet(at, until)
            if quiet:
                evening = (max(at, quiet[0][0] - EVENING_BEFORE), quiet[0][0])
                clear = _clear(state, at, [evening])
        return clear, latest
    if need in (NeedType.COMMITMENT_DUE, NeedType.DEADLINE_AT_RISK):
        latest = until - timedelta(hours=2)
        return _clear(state, at, [(at, min(at + DAY, latest))]), latest
    if need in (NeedType.DEADLINE_CHANGED, NeedType.SCHEDULE_CONFLICT):
        latest = until - timedelta(minutes=30)
        return _clear(state, at, [(at, min(at + DAY, latest))]), latest
    return _clear(state, at, [(at, min(at + 3 * DAY, until))]), until


def _clear(state: Mvp3State, at: datetime, wanted: list[Interval]) -> list[Interval]:
    wanted = [(a, b) for a, b in wanted if a < b]
    if not wanted:
        return []
    start, end = min(a for a, _ in wanted), max(b for _, b in wanted)
    blocked = [*state.quiet(start, end), *state.busy(at, start, end)]
    clear = subtract(wanted, blocked)
    return [(a, b) for a, b in clear if b - a >= timedelta(minutes=5)]


def deliver(state: Mvp3State, need: NeedType, judged: Judgement, at: datetime) -> Delivery:
    silent = [DeliveryLevel.SILENT]

    def stop(gate: str | None, *codes: str) -> Delivery:
        return Delivery("silent", DeliveryLevel.SILENT, silent, list(codes), gate, ["suppress"],
                        [], judged.valid_until)  # fmt: skip

    if not judged.need:
        lost = "SOURCE_NOT_READABLE" in judged.silence
        return stop("AUTH" if lost else None, *judged.silence)
    mode = state.mode(at)
    if mode is NotificationMode.OFF:
        return stop("NOT_BLOCKED", "MODE_OFF")
    if need is NeedType.CATCHUP_DUE:
        return stop(None, "RECORDED_ONLY")  # its summary is MVP 4 (WORK_PLAN M3-10)
    if state.suggested(judged.topics, at):
        return stop("NOT_DUPLICATE", "SAME_TOPIC_WITHIN_24H")
    if state.muted(judged.topics, at):
        return stop("NOT_BLOCKED", "TOPIC_MUTED")
    level, acceptable = LEVELS[need]
    until = judged.valid_until
    if need is NeedType.DEADLINE_CHANGED and until and until - at <= NEAR:
        level = DeliveryLevel.HIGH
    windows, latest = _windows(state, need, judged, at)
    insights = state.shown_today(at, in_app=True)
    gate: str | None = None
    notes: list[str] = []
    if mode is NotificationMode.MINIMAL:
        notes.append("MODE_MINIMAL")
        if insights >= INSIGHTS[mode]:
            return stop("BUDGET", "BUDGET_EXHAUSTED")
    elif level is not DeliveryLevel.INSIGHT:
        if state.shown_today(at, in_app=False) >= INTERRUPTIONS[mode]:
            gate = "BUDGET"
            notes.append("BUDGET_EXHAUSTED")
        elif not windows:
            notes.append("NO_TIME_OUTSIDE_QUIET_HOURS")
    if notes or level is DeliveryLevel.INSIGHT:
        kinds = ["in_app_only"]
        if level is DeliveryLevel.INSIGHT and not notes:
            kinds.append("bundle_into")
        only = [DeliveryLevel.INSIGHT]
        if level is DeliveryLevel.INSIGHT and not notes:
            only = list(acceptable)
            if DeliveryLevel.NORMAL in acceptable:
                kinds += ["schedule_at", "deliver_now"] if windows else []
        return Delivery("in_app", DeliveryLevel.INSIGHT, only, [], gate, kinds, windows, latest,
                        notes, level)  # fmt: skip
    now = any(a <= at < b for a, b in windows)
    if state.in_quiet(at):
        notes.append("QUIET_HOURS")
    elif not now:
        notes.append("BUSY_EVENT" if _in_event(state, at) else "BETTER_CLOSER_TO_THE_EVENT")
    kinds = ["deliver_now", "schedule_at"] if now else ["schedule_at"]
    if DeliveryLevel.INSIGHT in acceptable:
        kinds += ["in_app_only", "bundle_into"]
    return Delivery("now" if now else "later", level, list(acceptable), [], None, kinds, windows,
                    latest, notes, level)  # fmt: skip


def _in_event(state: Mvp3State, at: datetime) -> bool:
    return bool(state.busy(at, at, at + timedelta(seconds=1)))


# --- every need of the world at a moment ---------------------------------------------------------


def subjects(state: Mvp3State, at: datetime) -> list[tuple[NeedType, Subject]]:
    """Every subject the rules can judge at ``at``."""
    found: list[tuple[NeedType, Subject]] = []
    for instance in state.instances(at):
        if at < instance.start <= at + 2 * DAY:
            found.append((NeedType.MEETING_PREP_DUE, Subject(event=instance.event_id)))
    for item in state.bundle.ledger.commitments:
        if item.due and date.fromisoformat(item.due) >= state.local(at).date():
            found.append((NeedType.COMMITMENT_DUE, Subject(commitment=item.commitment_id)))
    for fact in state.bundle.ledger.facts:
        dated = all(_day_of(s.value) is not None for s in fact.statements)
        if dated and len(fact.statements) > 1:
            found.append((NeedType.DEADLINE_CHANGED, Subject(fact=fact.fact_id)))
        if len(fact.statements) > 1:
            found.append((NeedType.CONTRADICTION_DETECTED, Subject(fact=fact.fact_id)))
    live = [g for g in state.goals.values() if state.goal_status(g.goal_id, at) is not None]
    for goal in live:
        found.append((NeedType.GOAL_STALLED, Subject(goal=goal.goal_id)))
        found.append((NeedType.MISSING_MILESTONE, Subject(goal=goal.goal_id)))
        for m in goal.milestones:
            found.append((NeedType.DEADLINE_AT_RISK, Subject(milestone=m.milestone_id)))
    active = [g.goal_id for g in state.active_goals(at)]
    for i, first in enumerate(active):
        for second in active[i + 1 :]:
            found.append((NeedType.SCHEDULE_CONFLICT, Subject(goal=first, other_goal=second)))
    for session in state.spec.activity.planned_sessions:
        if session.accepted_at > at or session.start <= at:
            continue
        for instance in state.instances(at):
            if intersect([(session.start, session.end)], [(instance.start, instance.end)]):
                subject = Subject(event=instance.event_id, session=session.key)
                found.append((NeedType.SCHEDULE_CONFLICT, subject))
    found.append((NeedType.CATCHUP_DUE, Subject(app=True)))
    return found


def open_needs(state: Mvp3State, at: datetime) -> list[dict[str, Any]]:
    """Every need the rules find at ``at`` (with those too close to call marked)."""
    out = []
    for need, subject in subjects(state, at):
        judged = judge(state, need, subject, at)
        if judged.need or judged.ambiguous:
            out.append(
                {
                    "need_type": need.value,
                    "subject": subject.model_dump(exclude_defaults=True),
                    "status": "uncertain" if judged.ambiguous else "detected",
                }
            )
    return out


__all__ = [
    "LEVELS",
    "RECOMMENDATIONS",
    "Delivery",
    "Judgement",
    "competition",
    "deliver",
    "goal_versions",
    "hours",
    "judge",
    "milestone_facts",
    "open_needs",
]
