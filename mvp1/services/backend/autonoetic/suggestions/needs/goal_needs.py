"""The goal need types' rules (MVP3 M3-09; REQ-4.15-01, REQ-4.15-11): ``goal_stalled``,
``missing_milestone``, ``schedule_conflict`` and the goal-slack ``deadline_at_risk``.

Each rule asks ``planning.drift`` about the state ``goals.drift`` reads (once per pass, shared
through ``RuleContext.cache``) and turns the answer into findings:

* ``goal_stalled`` (topic ``goal_stalled:<goal>``): drift, that is 10 days without linked
  activity, a milestone date passed, or 3 plan suggestions put off in 14 days, with an open
  milestone; a changed goal awaiting confirmation; an active goal past its own date.
* ``missing_milestone`` (``missing_milestone:<goal>``): a target date and no milestone due
  before it, or an open milestone without an estimate.
* ``schedule_conflict``: two goals' next milestones need more than the free time before the
  earlier deadline (``schedule_conflict:goals:<a>:<b>``), or a scheduled session overlaps an
  event or another session (``schedule_conflict:session:<s>:<x>``).
* ``deadline_at_risk`` (``deadline_at_risk:milestone:<m>``): goal slack below zero at a
  milestone's deadline.

An overlap's subjects are its goal, the event or the other session's goal, then the sessions
(``plan``: a plan session's ID). The evidence is the user's own goal records (``app_record``:
the history record of the goal's confirmation, the accepted session) and, for an overlap, the
calendar event. A goal is the user's own record, so its entity confidence is 1.

REQ-4.15-11: a changed or abandoned goal, or an active goal past its own date, is measured like
any other but its findings carry ``check_in_only``: the engine records a deadline risk for it as
``no_need`` (``CHECK_IN_ONLY``) and lets only the ``goal_stalled`` check-in through.
"""

from datetime import timedelta
from typing import Any
from uuid import UUID

from autonoetic_contracts.goals import GoalStatus
from autonoetic_contracts.proactive import NeedType, SubjectKind
from sqlalchemy import text

from autonoetic.goals import drift as reader
from autonoetic.goals.rules import day_start
from autonoetic.planning import drift as rules
from autonoetic.planning.config import default_config as planning_config
from autonoetic.planning.model import PlanningRequest
from autonoetic.suggestions.needs.base import Finding, RuleContext, register, subject
from autonoetic.suggestions.needs.confidence import Signal
from autonoetic.suggestions.needs.evidence import event_signal
from autonoetic.suggestions.needs.goals import GoalLink, register_goal_links

STALLED, MISSING = NeedType.GOAL_STALLED, NeedType.MISSING_MILESTONE
CONFLICT, AT_RISK = NeedType.SCHEDULE_CONFLICT, NeedType.DEADLINE_AT_RISK
GOAL_ENTITY = 1.0  # the goal is the user's own record
_VIEW, _REQUEST = "goal_drift.view", "goal_drift.request"


def _view(ctx: RuleContext) -> reader.DriftView:
    if _VIEW not in ctx.cache:
        ctx.cache[_VIEW] = reader.read_view(ctx.session, now=ctx.now)
    view: reader.DriftView = ctx.cache[_VIEW]
    return view


def _window(ctx: RuleContext) -> timedelta:
    """How far ahead conflicts and slack are measured in this pass: the longest window of the
    two types that look ahead."""
    return max(ctx.until(CONFLICT), ctx.until(AT_RISK)) - ctx.now


def _request(ctx: RuleContext) -> PlanningRequest:
    if _REQUEST not in ctx.cache:
        ctx.cache[_REQUEST] = reader.planning_request(
            ctx.session,
            user_id=ctx.user_id,
            now=ctx.now,
            timezone=ctx.timezone,
            horizon_end=ctx.now + _window(ctx),
        )
    request: PlanningRequest = ctx.cache[_REQUEST]
    return request


def record_signal(goal_id: UUID, record_id: UUID) -> Signal:
    """A goal record the user confirmed: authoritative for what they said they would do."""
    return Signal(
        kind="app_record",
        ref=record_id,
        origins=frozenset({f"goal:{goal_id}"}),
        authority="user_confirmed",
        reliability=1.0,
    )


def _goal_signal(view: reader.DriftView, goal_id: UUID) -> list[Signal]:
    found = view.records.get(goal_id)
    return [record_signal(goal_id, found.record_id)] if found else []


def _confirmations(ctx: RuleContext, goal_ids: set[UUID]) -> dict[UUID, UUID]:
    """The latest confirmation (or status) record of goals the drift view does not hold (an
    abandoned goal, for the deadline-risk record)."""
    if not goal_ids:
        return {}
    rows = ctx.session.execute(
        text(
            "SELECT DISTINCT ON (goal_id) goal_id, id FROM goal_events WHERE goal_id = ANY(:g)"
            " AND event IN ('condition_confirmed', 'status_changed') ORDER BY goal_id, seq DESC"
        ),
        {"g": list(goal_ids)},
    ).all()
    return {goal_id: ref for goal_id, ref in rows}


# --- goal_stalled ---------------------------------------------------------------------------


def goal_stalled(ctx: RuleContext) -> list[Finding]:
    view = _view(ctx)
    found = reader.drifts(view, now=ctx.now, timezone=ctx.timezone)
    out = []
    for state in view.states:
        d = found.get(state.goal_id)
        if d is None:
            continue
        subjects = [subject(SubjectKind.GOAL, state.goal_id)]
        subjects += [subject(SubjectKind.MILESTONE, m) for m in d.passed[:19]]
        margin = d.idle_days if d.signals == (rules.INACTIVE,) else None
        out.append(
            Finding(
                need_type=STALLED,
                topic_key=f"{STALLED.value}:{state.goal_id}",
                state={
                    "status": state.status.value,
                    "reasons": list(d.reasons),
                    "passed": sorted(map(str, d.passed)),
                    "options": [o.value for o in reader.options_for(state)],
                },
                subjects=subjects,
                signals=_goal_signal(view, state.goal_id),
                entity_confidence=GOAL_ENTITY,
                reasons=list(d.reasons),
                valid_until=ctx.now + ctx.valid(STALLED),
                margin=margin,
                check_in_only=d.check_in_only,
            )
        )
    return out


# --- missing_milestone -----------------------------------------------------------------------


def missing_milestone(ctx: RuleContext) -> list[Finding]:
    view = _view(ctx)
    out = []
    for state in view.states:
        gap = rules.missing_milestone(state, now=ctx.now, timezone=ctx.timezone)
        if gap is None:
            continue
        subjects = [subject(SubjectKind.GOAL, state.goal_id)]
        if gap.milestone_id is not None:
            subjects.append(subject(SubjectKind.MILESTONE, gap.milestone_id))
        out.append(
            Finding(
                need_type=MISSING,
                topic_key=f"{MISSING.value}:{state.goal_id}",
                state={"reason": gap.reason, "milestone": str(gap.milestone_id)},
                subjects=subjects,
                signals=_goal_signal(view, state.goal_id),
                entity_confidence=GOAL_ENTITY,
                reasons=[gap.reason],
                valid_until=gap.valid_until or ctx.now + ctx.valid(MISSING),
            )
        )
    return out


# --- schedule_conflict ------------------------------------------------------------------------


def _session_signal(session_id: UUID, goal_id: UUID) -> Signal:
    return Signal(
        kind="app_record",
        ref=session_id,
        origins=frozenset({f"plan_session:{session_id}"}),
        authority="user_confirmed",  # the user accepted the session
        reliability=1.0,
    )


def _events(ctx: RuleContext, ids: set[UUID]) -> dict[UUID, tuple[UUID, str]]:
    if not ids:
        return {}
    rows = ctx.session.execute(
        text(
            "SELECT e.id, e.source_item_id, i.origin_fingerprint FROM calendar_events e"
            " JOIN source_items i ON i.id = e.source_item_id AND i.status = 'active'"
            " WHERE e.id = ANY(:ids)"
        ),
        {"ids": list(ids)},
    ).all()
    return {ref: (item, origin) for ref, item, origin in rows}


def schedule_conflict(ctx: RuleContext) -> list[Finding]:
    view = _view(ctx)
    request = _request(ctx)
    lead = ctx.spec(CONFLICT).lead
    until = ctx.until(CONFLICT)
    out = []
    planning = planning_config()
    for c in rules.competitions(request, planning, until=until, config=view.config):
        a, b = c.goal_ids
        records = _confirmations(ctx, {a, b} - set(view.records))
        signals = []
        for goal_id in (a, b):
            got = view.records.get(goal_id)
            ref = got.record_id if got else records.get(goal_id)
            if ref is not None:
                signals.append(record_signal(goal_id, ref))
        out.append(
            Finding(
                need_type=CONFLICT,
                topic_key=f"{CONFLICT.value}:goals:{a}:{b}",
                state={
                    "milestones": [str(m) for m in c.milestone_ids],
                    "deadline": c.deadline.isoformat(),
                    "resolution": c.resolution.value,
                    "deferred": str(c.deferred_goal_id),
                },
                subjects=[
                    subject(SubjectKind.GOAL, a),
                    subject(SubjectKind.GOAL, b),
                    *(subject(SubjectKind.MILESTONE, m) for m in c.milestone_ids),
                ],
                signals=signals,
                entity_confidence=GOAL_ENTITY,
                reasons=[*c.reasons, f"RESOLUTION_{c.resolution.value.upper()}"],
                valid_until=c.deadline,
                beyond_lead=lead is not None and c.deadline > ctx.now + lead,
            )
        )
    sessions = reader.scheduled_sessions(ctx.session, ctx.now, until)
    if not sessions:
        return out
    end = max(s.end for s in sessions)
    busy = reader.calendar_busy(ctx.session, user_id=ctx.user_id, start=ctx.now, end=end)
    events = _events(ctx, {b.event_id for b in busy if b.event_id is not None})
    for o in rules.overlaps(sessions, busy, now=ctx.now, until=until):
        signals = [_session_signal(o.session_id, o.goal_id)]
        subjects = [subject(SubjectKind.GOAL, o.goal_id)]
        other: Any = o.event_id or o.other_session_id
        if o.event_id is not None:
            if o.event_id not in events:
                continue  # its calendar item is gone or not readable
            item, origin = events[o.event_id]
            signals.append(event_signal(o.event_id, item, origin))
            subjects.append(subject(SubjectKind.CALENDAR_EVENT, o.event_id))
        elif o.other_session_id is not None and o.other_goal_id is not None:
            signals.append(_session_signal(o.other_session_id, o.other_goal_id))
            if o.other_goal_id != o.goal_id:
                subjects.append(subject(SubjectKind.GOAL, o.other_goal_id))
        # The sessions themselves, after the goal (a card's target stays the goal): what the
        # conflict is about, so a resolution can name the session to move.
        subjects.append(subject(SubjectKind.PLAN, o.session_id))
        if o.event_id is None and o.other_session_id is not None:
            subjects.append(subject(SubjectKind.PLAN, o.other_session_id))
        out.append(
            Finding(
                need_type=CONFLICT,
                topic_key=f"{CONFLICT.value}:session:{o.session_id}:{other}",
                state={"starts": o.starts.isoformat(), "resolution": o.resolution.value},
                subjects=subjects,
                signals=signals,
                entity_confidence=GOAL_ENTITY,
                reasons=[*o.reasons, f"RESOLUTION_{o.resolution.value.upper()}"],
                valid_until=o.starts,
                beyond_lead=lead is not None and o.starts > ctx.now + lead,
            )
        )
    return out


# --- deadline_at_risk from goal slack ----------------------------------------------------------


def goal_slack(ctx: RuleContext) -> list[Finding]:
    view = _view(ctx)
    request = _request(ctx)
    lead = ctx.spec(AT_RISK).lead
    risks = rules.slack_risks(request, planning_config(), until=ctx.until(AT_RISK))
    records = _confirmations(ctx, {r.goal_id for r in risks} - set(view.records))
    out = []
    for r in risks:
        got = view.records.get(r.goal_id)
        ref = got.record_id if got else records.get(r.goal_id)
        reasons = [rules.SLACK_NEGATIVE]
        if r.goal_status is not GoalStatus.ACTIVE:
            reasons.append(f"GOAL_{r.goal_status.value.upper()}")
        out.append(
            Finding(
                need_type=AT_RISK,
                topic_key=f"{AT_RISK.value}:milestone:{r.milestone_id}",
                state={"goal_status": r.goal_status.value, "deadline": r.deadline.isoformat()},
                subjects=[
                    subject(SubjectKind.MILESTONE, r.milestone_id),
                    subject(SubjectKind.GOAL, r.goal_id),
                ],
                signals=[record_signal(r.goal_id, ref)] if ref else [],
                entity_confidence=GOAL_ENTITY,
                reasons=reasons,
                valid_until=r.deadline,
                margin=round(-r.slack_hours / 24, 4),
                check_in_only=r.check_in_only,
                beyond_lead=lead is not None and r.deadline > ctx.now + lead,
            )
        )
    return out


# --- what active goals depend on (contradiction_detected) -------------------------------------


def active_goal_links(ctx: RuleContext) -> list[GoalLink]:
    """An active goal depends on what is known about its project: a contradiction about the
    project matters until the goal's date (or the contradiction rule's own window)."""
    rows = ctx.session.execute(
        text(
            "SELECT id, entity_canonical_id(project_entity_id), target_date FROM goals"
            " WHERE status = 'active' AND project_entity_id IS NOT NULL ORDER BY id"
        )
    ).all()
    window = ctx.until(NeedType.CONTRADICTION_DETECTED)
    out = []
    for goal_id, entity_id, target in rows:
        until = day_start(target + timedelta(days=1), ctx.timezone) if target else window
        if until > ctx.now:
            out.append(GoalLink(entity_id, goal_id, GOAL_ENTITY, until))
    return out


register_goal_links(active_goal_links)
register(STALLED, "drift", goal_stalled)
register(MISSING, "goal_milestones", missing_milestone)
register(CONFLICT, "goal_conflicts", schedule_conflict)
register(AT_RISK, "goal_slack", goal_slack)
