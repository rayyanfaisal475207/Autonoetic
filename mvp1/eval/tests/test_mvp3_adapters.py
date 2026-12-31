"""M3-20: the scorer adapters read the M3-00 contracts. Hand-made contract records go through
the adapters into the scorers, so a stage that lands later only has to store its contract."""

import uuid
from datetime import UTC, datetime, timedelta

from autonoetic_contracts.goals import Checkpoint, CheckpointTrigger
from autonoetic_contracts.notifications import (
    DeliveryLevel,
    NotificationChannel,
    NotificationSchedule,
    ScheduleStatus,
)
from autonoetic_contracts.planning import (
    InfeasibleMilestone,
    PlanConflict,
    PlanConflictKind,
    PlanProposal,
    PlanSession,
    PlanTrigger,
    ResolutionOption,
)
from autonoetic_contracts.proactive import (
    ActionAffordance,
    CandidateField,
    CandidateSet,
    CandidateType,
    EvidencePackageStatus,
    InterventionComponents,
    NeedComponents,
    NeedPrediction,
    NeedStatus,
    NeedType,
    SubjectKind,
    SubjectRef,
    SuggestionCandidate,
    TimingComponents,
    TimingDecision,
    TimingKind,
)
from mvp3_cases import ACCEPTABLE, case, plan_case

from autonoetic_eval.mvp3 import adapters
from autonoetic_eval.mvp3.records import empty, topic_of
from autonoetic_eval.scorers import needs, planning, suggestions, timing

NOW = datetime(2026, 3, 10, 5, 0, tzinfo=UTC)
FACT, GOAL, OTHER, MS = (uuid.uuid4() for _ in range(4))
EV1, EV2 = uuid.uuid4(), uuid.uuid4()
REFS = adapters.MapRefs(
    names={
        (SubjectKind.FACT, FACT): "midterm",
        (SubjectKind.GOAL, GOAL): "cgpa",
        (SubjectKind.GOAL, OTHER): "fyp",
        (SubjectKind.MILESTONE, MS): "ms-1",
    },
    sources={EV1: "doc@1", EV2: "calendar:standup"},
)


def prediction(status: NeedStatus, refs: list[SubjectRef], kind: NeedType) -> NeedPrediction:
    return NeedPrediction(
        need_id=uuid.uuid4(),
        need_type=kind,
        subject_refs=refs,
        need_confidence=0.9 * 1.0 * 1.0,
        components=NeedComponents(rule_strength=0.9, evidence_confidence=1.0,
                                  entity_confidence=1.0),
        reason_codes=["DATE_MOVED"],
        evidence_ids=[EV1],
        status=status,
        detected_at=NOW,
        valid_until=NOW + timedelta(days=3),
        config_version="needs-v1",
    )  # fmt: skip


def test_need_predictions_become_need_records_for_e17() -> None:
    fact = [SubjectRef(kind=SubjectKind.FACT, id=FACT)]
    pair = [SubjectRef(kind=SubjectKind.GOAL, id=GOAL), SubjectRef(kind=SubjectKind.GOAL, id=OTHER)]
    found = [
        prediction(NeedStatus.DETECTED, fact, NeedType.DEADLINE_CHANGED),
        prediction(NeedStatus.UNCERTAIN, pair, NeedType.SCHEDULE_CONFLICT),
    ]
    record = adapters.need_records(found, REFS, {"fact": "midterm"}, "deadline_changed")
    assert record["need"]["subject"] == {"fact": "midterm"}
    assert record["need"]["sources"] == ["doc@1"]
    assert record["others"][0]["subject"] == {"goal": "cgpa", "other_goal": "fyp"}
    gold = [case("p1", need_type="deadline_changed", subject={"fact": "midterm"})]
    out = empty()
    out["cases"]["p1"] = record
    assert needs.score(gold, out)["decision_f1"] == 1.0
    stranger = adapters.subject(REFS, [SubjectRef(kind=SubjectKind.FACT, id=uuid.uuid4())])
    assert stranger["fact"].startswith("unknown:")


EVENT, SESSION, PROJECT, SOURCE = (uuid.uuid4() for _ in range(4))
NAMED = adapters.MapRefs(
    names={
        **REFS.names,
        (SubjectKind.CALENDAR_EVENT, EVENT): "standup",
        (SubjectKind.PLAN, SESSION): "ps-1",
        (SubjectKind.PROJECT, PROJECT): "fyp",
    }
)


def ref(kind: SubjectKind, ident: uuid.UUID) -> SubjectRef:
    return SubjectRef(kind=kind, id=ident)


def test_a_need_is_about_its_identifying_subject_not_its_context() -> None:
    """The product lists context beside what a need is about (a meeting's projects, a stalled
    goal's passed milestones, the goal a session serves); the world's subject is the latter."""
    cases = [
        (NeedType.MEETING_PREP_DUE, [ref(SubjectKind.CALENDAR_EVENT, EVENT),
                                     ref(SubjectKind.PROJECT, PROJECT)], {"event": "standup"}),
        (NeedType.GOAL_STALLED, [ref(SubjectKind.GOAL, GOAL), ref(SubjectKind.MILESTONE, MS)],
         {"goal": "cgpa"}),
        (NeedType.MISSING_MILESTONE, [ref(SubjectKind.GOAL, GOAL)], {"goal": "cgpa"}),
        (NeedType.DEADLINE_AT_RISK, [ref(SubjectKind.MILESTONE, MS), ref(SubjectKind.GOAL, GOAL)],
         {"milestone": "ms-1"}),
        (NeedType.DEADLINE_AT_RISK, [ref(SubjectKind.FACT, FACT)], {"fact": "midterm"}),
        (NeedType.SCHEDULE_CONFLICT, [ref(SubjectKind.GOAL, GOAL), ref(SubjectKind.GOAL, OTHER),
                                      ref(SubjectKind.MILESTONE, MS)],
         {"goal": "cgpa", "other_goal": "fyp"}),
        (NeedType.SCHEDULE_CONFLICT, [ref(SubjectKind.GOAL, GOAL),
                                      ref(SubjectKind.CALENDAR_EVENT, EVENT),
                                      ref(SubjectKind.PLAN, SESSION)],
         {"session": "ps-1", "event": "standup"}),
        (NeedType.CATCHUP_DUE, [ref(SubjectKind.SOURCE, SOURCE)], {"app": True}),
    ]  # fmt: skip
    for kind, refs, expected in cases:
        found = prediction(NeedStatus.DETECTED, refs, kind)
        assert adapters.need_subject(NAMED, found) == expected, kind


def test_a_goal_pair_is_one_topic_whichever_goal_comes_first() -> None:
    pair = {"goal": "cgpa", "other_goal": "fyp"}
    assert topic_of(pair) == topic_of({"goal": "fyp", "other_goal": "cgpa"})
    assert topic_of({"goal": "cgpa"}) != topic_of(pair)
    reversed_pair = [ref(SubjectKind.GOAL, OTHER), ref(SubjectKind.GOAL, GOAL)]
    found = [prediction(NeedStatus.DETECTED, reversed_pair, NeedType.SCHEDULE_CONFLICT)]
    record = adapters.need_records(found, NAMED, pair, "schedule_conflict")
    assert record["need"] is not None and record["others"] == []


def candidate(rank: int, winner: uuid.UUID | None, kind: CandidateType) -> SuggestionCandidate:
    ident = winner if rank == 1 and winner else uuid.uuid4()
    return SuggestionCandidate(
        candidate_id=ident,
        need_id=NEED,
        candidate_type=kind,
        fields=[
            CandidateField(name="title", text="The review moved", evidence_ids=[EV1]),
            CandidateField(name="body", text="It is now on 20 April.", evidence_ids=[EV2]),
        ],
        action_affordance=ActionAffordance.DRAFT_TASK,
        rank=rank,
        p_score=0.7,
        p_components=InterventionComponents(evidence=1, context=1, relevance=1, usefulness=1,
                                            actionability=1, urgency=0.5, impact=0.5),
        need_confidence=0.9,
        duplicate_risk=0.0,
        action_safety_confidence=1.0,
        package_status=EvidencePackageStatus.SUFFICIENT,
        runner_up_of=None if rank == 1 else WINNER,
        losing_factors={} if rank == 1 else {"relevance": -0.2},
        created_at=NOW,
        config_version="generator-v1",
    )  # fmt: skip


NEED, WINNER = uuid.uuid4(), uuid.uuid4()


def test_a_candidate_set_becomes_its_winners_suggestion_for_e19() -> None:
    chosen = CandidateSet(
        need_id=NEED,
        candidates=[
            candidate(1, WINNER, CandidateType.CONFIRM_DEADLINE),
            candidate(2, None, CandidateType.SCHEDULE_SESSION),
        ],
    )
    record = adapters.suggestion_record(chosen, REFS)
    assert record["candidate_type"] == "confirm_deadline" and record["runner_up"]
    assert record["text"] == "The review moved It is now on 20 April."
    assert sorted(record["sources"]) == ["calendar:standup", "doc@1"]
    gold = [case("p1", acceptable=ACCEPTABLE, mention=["20 April"])]
    out = empty()
    out["cases"]["p1"] = {"suggestion": record}
    assert suggestions.score(gold, out)["useful_rate"] == 1.0


def decision(kind: TimingKind, **extra: object) -> TimingDecision:
    return TimingDecision(
        decision_id=uuid.uuid4(),
        candidate_id=WINNER,
        kind=kind,
        timing_confidence=0.6 * 0.5 * 1.0,
        components=TimingComponents(window_fit=0.6, receptiveness_prior=0.5, conflict_penalty=0),
        reason_codes=["ALLOWED_NOW"],
        decided_at=NOW,
        config_version="timing-v1",
        **extra,  # type: ignore[arg-type]
    )


def test_timing_decisions_become_timing_records_for_e18() -> None:
    later = NOW + timedelta(hours=2)
    scheduled = adapters.timing_record(
        decision(TimingKind.SCHEDULE_AT, scheduled_for=later), DeliveryLevel.NORMAL
    )
    now = adapters.timing_record(decision(TimingKind.DELIVER_NOW), DeliveryLevel.NORMAL)
    feed = adapters.timing_record(decision(TimingKind.IN_APP_ONLY))
    assert scheduled["at"] == later.isoformat() and now["at"] == NOW.isoformat()
    assert feed["at"] is None and feed["level"] is None
    windows = [{"from": "2026-03-10T06:00:00+00:00", "until": "2026-03-10T08:00:00+00:00"}]
    gold = [case("a", decision="later", windows=windows), case("b"), case("c", decision="in_app")]
    out = empty()
    out["cases"] = {"a": {"timing": scheduled}, "b": {"timing": now}, "c": {"timing": feed}}
    result = timing.score(gold, out)
    assert result["delivery_f1"] == 1.0 and result["window_share"] == 1.0


def test_a_plan_proposal_with_its_checkpoints_becomes_a_plan_record_for_e22() -> None:
    row = plan_case()
    start = datetime(2026, 3, 8, 5, 0, tzinfo=UTC)
    first, second = uuid.uuid4(), uuid.uuid4()

    def session(ident: uuid.UUID, begin: datetime, hours: float) -> PlanSession:
        return PlanSession(session_id=ident, goal_id=GOAL, milestone_id=MS, start=begin,
                           end=begin + timedelta(hours=hours), reason_codes=["DEADLINE_RISK"],
                           evidence_ids=[EV1])  # fmt: skip

    proposal = PlanProposal(
        proposal_id=uuid.uuid4(),
        trigger=PlanTrigger.WEEKLY_WINDOW,
        horizon=(start - timedelta(hours=1), start + timedelta(days=6)),
        goals_considered=[GOAL, OTHER],
        sessions=[session(first, start, 2), session(second, start + timedelta(hours=2.25), 1)],
        conflicts=[PlanConflict(kind=PlanConflictKind.GOAL_COMPETITION, goal_ids=[GOAL, OTHER],
                                suggested_resolution=ResolutionOption.DEFER_OTHER,
                                evidence_ids=[EV1])],
        infeasible=[InfeasibleMilestone(milestone_id=MS, goal_id=GOAL, shortfall_hours=2.0,
                                        options=[ResolutionOption.EXTEND])],
        generated_at=start,
        config_version="planner-v1",
    )  # fmt: skip
    asks = [
        Checkpoint(checkpoint_id=uuid.uuid4(), goal_id=GOAL, milestone_id=MS, session_id=sid,
                   trigger=CheckpointTrigger.SESSION_END, planned_for=start)
        for sid in (first, second)
    ]  # fmt: skip
    record = adapters.plan_record(proposal, REFS, asks)
    assert [s["checkpoint"] for s in record["sessions"]] == ["ms-1", "ms-1"]
    assert record["conflicts"][0] == {"kind": "goal_competition", "goals": ["cgpa", "fyp"],
                                      "resolution": "defer_other"}  # fmt: skip
    assert record["infeasible"][0]["options"] == ["extend"]
    assert record["sources"] == ["doc@1"]
    sessions_only = {**record, "conflicts": [], "infeasible": []}
    out = empty()
    out["plans"][row["case_id"]] = sessions_only
    assert planning.score([row], out)["score"] == 1.0
    unlinked = adapters.plan_record(proposal, REFS, asks[:1])
    assert unlinked["sessions"][1]["checkpoint"] is None


def test_only_a_sent_notification_is_an_interruption() -> None:
    made = NotificationSchedule.create(
        suggestion_id=uuid.uuid4(),
        timing_decision_id=uuid.uuid4(),
        channel=NotificationChannel.IN_APP,
        scheduled_for=NOW,
        created_at=NOW,
    )
    assert adapters.interruption(made, {"fact": "midterm"}, "deadline_changed") is None
    sent = made.model_copy(update={"status": ScheduleStatus.SENT, "sent_at": NOW})
    row = adapters.interruption(sent, {"fact": "midterm"}, "deadline_changed", "p1")
    assert row == {"case_id": "p1", "topic": '{"fact":"midterm"}',
                   "need_type": "deadline_changed", "at": NOW.isoformat()}  # fmt: skip
    assert adapters.check_in("cgpa", ["archive"]) == {"goal": "cgpa", "options": ["archive"]}
