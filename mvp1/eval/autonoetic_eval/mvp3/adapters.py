"""Scorer adapters for MVP 3: the M3-00 contracts as the records the scorers read.

Each proactive stage stores its own record (REQ-4.15-17), in the M3-00 shapes. These functions
map one stored record to the plain JSON of :mod:`autonoetic_eval.mvp3.records`, through a
:class:`Refs` lookup that turns the product's UUIDs into the world's names (an event ID, a fact
ID, a goal or milestone key, a source reference such as ``fyp-schedule@2``):

* :func:`need_record`: ``NeedPrediction`` v1 (M3-10, on ``main``) → ``need``;
* :func:`suggestion_record`: a ``CandidateSet`` (M3-11) → ``suggestion``, the rank-1 candidate;
* :func:`timing_record`: ``TimingDecision`` v1 (M3-12, on ``main``) → ``timing``;
* :func:`plan_record`: ``PlanProposal`` v1 (M3-06, M3-08) with its session-end ``Checkpoint``
  rows (M3-05) → ``plans``;
* :func:`interruption`: a sent ``NotificationSchedule`` (M3-13) → one ``interruptions`` row.

Where a stage's module is not on ``main`` yet, its adapter is written and tested against the
contract on hand-made records, and the run marks the stage ``not_available``
(:mod:`autonoetic_eval.mvp3.stages`) instead of faking an output.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from autonoetic_contracts.goals import Checkpoint, CheckpointTrigger
from autonoetic_contracts.notifications import (
    DeliveryLevel,
    NotificationSchedule,
    ScheduleStatus,
)
from autonoetic_contracts.planning import PlanProposal
from autonoetic_contracts.proactive import (
    CandidateSet,
    NeedPrediction,
    NeedType,
    SubjectKind,
    SubjectRef,
    TimingDecision,
    TimingKind,
)

from autonoetic_eval.mvp3.records import Row, topic_of

# The world subject key of each product subject kind. Two goals make a goal pair.
SUBJECT_KEYS: dict[SubjectKind, str] = {
    SubjectKind.CALENDAR_EVENT: "event",
    SubjectKind.COMMITMENT: "commitment",
    SubjectKind.FACT: "fact",
    SubjectKind.GOAL: "goal",
    SubjectKind.MILESTONE: "milestone",
    SubjectKind.PLAN: "session",
    SubjectKind.PROJECT: "project",
    SubjectKind.TASK: "task",
    SubjectKind.SOURCE: "source",
}


class Refs(Protocol):
    """The product's IDs as the world names them; ``None`` for an ID the world doesn't know."""

    def name(self, kind: SubjectKind, ref: UUID) -> str | None: ...  # pragma: no cover

    def source(self, evidence_id: UUID) -> str | None: ...  # pragma: no cover


@dataclass
class MapRefs:
    """A :class:`Refs` from two dictionaries (hand-made records, tests, a replay's lookup)."""

    names: Mapping[tuple[SubjectKind, UUID], str] = field(default_factory=dict)
    sources: Mapping[UUID, str] = field(default_factory=dict)

    def name(self, kind: SubjectKind, ref: UUID) -> str | None:
        return self.names.get((kind, ref))

    def source(self, evidence_id: UUID) -> str | None:
        return self.sources.get(evidence_id)


def subject(refs: Refs, subject_refs: Iterable[SubjectRef]) -> Row:
    """The world subject of a product's ``subject_refs``. A goal pair (two goals) is
    ``{"goal", "other_goal"}`` in the order the product lists them; an unknown ID keeps the
    UUID, so it never matches a gold subject by accident."""
    out: Row = {}
    for ref in subject_refs:
        key = SUBJECT_KEYS[ref.kind]
        name = refs.name(ref.kind, ref.id) or f"unknown:{ref.id}"
        if key == "goal" and "goal" in out:
            key = "other_goal"
        out.setdefault(key, name)
    return out


def sources(refs: Refs, evidence_ids: Iterable[UUID]) -> list[str]:
    found = [refs.source(e) or f"unknown:{e}" for e in evidence_ids]
    return list(dict.fromkeys(found))


# What a need is about, by type: the subject kinds that name it, in the order the product lists
# them. The other refs are context (a meeting's projects, a stalled goal's passed milestones, the
# goal a session or a contradiction affects) and are not part of the world's subject.
IDENTIFYING: dict[NeedType, tuple[SubjectKind, ...]] = {
    NeedType.MEETING_PREP_DUE: (SubjectKind.CALENDAR_EVENT,),
    NeedType.COMMITMENT_DUE: (SubjectKind.COMMITMENT,),
    NeedType.CONTRADICTION_DETECTED: (SubjectKind.FACT,),
    NeedType.DEADLINE_CHANGED: (SubjectKind.FACT,),
    NeedType.GOAL_STALLED: (SubjectKind.GOAL,),
    NeedType.MISSING_MILESTONE: (SubjectKind.GOAL,),
}
APP = {"app": True}  # catchup_due is about the user's return, whatever sources changed


def need_subject(refs: Refs, prediction: NeedPrediction) -> Row:
    """The world subject a prediction is about (:data:`IDENTIFYING`). ``deadline_at_risk`` is
    about its milestone (a goal's slack) or its fact (a stated deadline); ``schedule_conflict``
    about a session and what it overlaps, or else a goal pair; ``catchup_due`` about the
    app."""
    kind, found = prediction.need_type, list(prediction.subject_refs)
    if kind is NeedType.CATCHUP_DUE:
        return dict(APP)
    if kind is NeedType.DEADLINE_AT_RISK:
        milestones = [r for r in found if r.kind is SubjectKind.MILESTONE]
        return subject(refs, milestones[:1] or [r for r in found if r.kind is SubjectKind.FACT][:1])
    if kind is NeedType.SCHEDULE_CONFLICT:
        sessions = [r for r in found if r.kind is SubjectKind.PLAN]
        if sessions:
            other = [r for r in found if r.kind is SubjectKind.CALENDAR_EVENT]
            return subject(refs, [*sessions, *other][:2])
        return subject(refs, [r for r in found if r.kind is SubjectKind.GOAL][:2])
    wanted = IDENTIFYING.get(kind, ())
    return subject(refs, [r for r in found if r.kind in wanted][:1])


def need_record(prediction: NeedPrediction, refs: Refs) -> Row:
    return {
        "status": prediction.status.value,
        "need_type": prediction.need_type.value,
        "subject": need_subject(refs, prediction),
        "sources": sources(refs, prediction.evidence_ids),
        "confidence": prediction.need_confidence,
    }


def need_records(
    predictions: Iterable[NeedPrediction], refs: Refs, case_subject: Row, case_type: str
) -> Row:
    """One pass's predictions as a case record: the one about the case's subject (or, when
    none is, the first of its type) as ``need``, the rest as ``others``."""
    rows = [need_record(p, refs) for p in predictions]
    mine = [
        r
        for r in rows
        if r["need_type"] == case_type and topic_of(r["subject"]) == topic_of(case_subject)
    ]
    need = mine[0] if mine else None
    return {"need": need, "others": [r for r in rows if r is not need]}


def suggestion_record(candidates: CandidateSet, refs: Refs) -> Row:
    winner = candidates.winner
    return {
        "candidate_type": winner.candidate_type.value,
        "action": winner.action_affordance.value,
        "text": " ".join(f.text for f in winner.fields),
        "sources": sources(refs, sorted(winner.evidence_ids(), key=str)),
        "p_score": winner.p_score,
        "runner_up": len(candidates.candidates) > 1,
    }


def timing_record(decision: TimingDecision, level: DeliveryLevel | None = None) -> Row:
    """``at`` is when it reaches the user: the slot for ``schedule_at``, the decision time for
    ``deliver_now``, none for the kinds that never interrupt."""
    moment = None
    if decision.kind is TimingKind.SCHEDULE_AT and decision.scheduled_for is not None:
        moment = decision.scheduled_for.isoformat()
    elif decision.kind is TimingKind.DELIVER_NOW:
        moment = decision.decided_at.isoformat()
    return {
        "kind": decision.kind.value,
        "at": moment,
        "level": level.value if level is not None else None,
        "reason_codes": list(decision.reason_codes),
        "suppress_reason": decision.suppress_reason,
    }


def plan_record(proposal: PlanProposal, refs: Refs, checkpoints: Iterable[Checkpoint] = ()) -> Row:
    """A plan proposal with the session-end checkpoints that ask about its sessions."""
    asks = {
        c.session_id: c.milestone_id
        for c in checkpoints
        if c.trigger is CheckpointTrigger.SESSION_END and c.session_id is not None
    }

    def goal(ref: UUID) -> str:
        return refs.name(SubjectKind.GOAL, ref) or f"unknown:{ref}"

    def milestone(ref: UUID | None) -> str | None:
        if ref is None:
            return None
        return refs.name(SubjectKind.MILESTONE, ref) or f"unknown:{ref}"

    return {
        "sessions": [
            {
                "goal": goal(s.goal_id),
                "milestone": milestone(s.milestone_id),
                "start": s.start.isoformat(),
                "end": s.end.isoformat(),
                "checkpoint": milestone(asks.get(s.session_id)),
                "sources": sources(refs, s.evidence_ids),
            }
            for s in proposal.sessions
        ],
        "infeasible": [
            {
                "milestone": milestone(i.milestone_id),
                "options": [o.value for o in i.options],
                "shortfall_hours": i.shortfall_hours,
            }
            for i in proposal.infeasible
        ],
        "conflicts": [
            {
                "kind": c.kind.value,
                "goals": [goal(g) for g in c.goal_ids],
                "resolution": c.suggested_resolution.value,
            }
            for c in proposal.conflicts
        ],
        "check_in": None,  # a drift check-in is a goal_stalled need (M3-09), not a plan part
        "sources": sources(refs, sorted(proposal.evidence_ids(), key=str)),
    }


def interruption(
    sent: NotificationSchedule, topic_subject: Row, need_type: str, case_id: str | None = None
) -> Row | None:
    """A sent notification as one interruption; None for one that never reached the user."""
    if sent.status is not ScheduleStatus.SENT or sent.sent_at is None:
        return None
    return {
        "case_id": case_id,
        "topic": topic_of(topic_subject),
        "need_type": need_type,
        "at": sent.sent_at.isoformat(),
    }


def check_in(goal_name: str, options: Iterable[str]) -> Row:
    """A drift check-in (M3-09) for a plan record: the goal and the options offered."""
    return {"goal": goal_name, "options": list(options)}


__all__: list[str] = [
    "MapRefs",
    "Refs",
    "check_in",
    "interruption",
    "need_record",
    "need_subject",
    "need_records",
    "plan_record",
    "sources",
    "subject",
    "suggestion_record",
    "timing_record",
]
