"""Behaviour, proactive stage records and scheduled notifications (contracts 1.7.0, M3-00)."""

import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonoetic_contracts.behaviour import (
    ActivityEvent,
    ActivitySource,
    ActivityType,
    BehaviourFeature,
    Observation,
    ObservationStatus,
    activity_type_allowed,
)
from autonoetic_contracts.ids import AUTONOETIC_NAMESPACE
from autonoetic_contracts.notifications import (
    GATE_ORDER,
    NOTIFICATION_NAMESPACE,
    DeliveryGate,
    NotificationChannel,
    NotificationSchedule,
    notification_id_for,
)
from autonoetic_contracts.proactive import (
    CandidateSet,
    NeedPrediction,
    NeedType,
    SuggestionCandidate,
    TimingDecision,
    TimingKind,
)


def _id(n: int) -> UUID:
    return UUID(f"0190f5c9-0000-7000-8000-{n:012d}")


AT = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
EV = _id(10)


# --- activity events ---------------------------------------------------------------------------


def _activity(**overrides: Any) -> ActivityEvent:
    data: dict[str, Any] = {
        "activity_event_id": _id(1),
        "source_type": "tasks",
        "event_type": "task.completed",
        "occurred_at": AT,
        "observed_at": AT,
        "user_tz": "Asia/Karachi",
        "privacy_level": "metadata_only",
        "evidence_id": EV,
        "dedup_key": "tasks:abc:task.completed:2026-12-20T18",
        "config_version": "cfg-1",
    }
    return ActivityEvent.model_validate(data | overrides)


def test_an_activity_type_belongs_to_its_source() -> None:
    assert _activity().event_type is ActivityType.TASK_COMPLETED
    with pytest.raises(ValidationError, match="not an allowed"):
        _activity(source_type="github")
    assert activity_type_allowed(ActivitySource.GITHUB, ActivityType.CODE_PR_MERGED)
    assert not activity_type_allowed(ActivitySource.JIRA, ActivityType.TASK_COMPLETED)
    with pytest.raises(ValidationError):
        _activity(event_type="keystrokes.counted")  # not on the allow-list


def test_an_activity_event_carries_no_content_text_and_is_never_private() -> None:
    with pytest.raises(ValidationError):
        _activity(attributes={"body": "x" * 129})
    with pytest.raises(ValidationError):
        _activity(attributes={"Body Text": "short"})
    with pytest.raises(ValidationError):
        _activity(privacy_level="private")
    assert _activity(attributes={"list_id_hash": "ab12", "late": True}).attributes["late"]


def test_duration_kind_and_duration_agree() -> None:
    with pytest.raises(ValidationError, match="duration_s"):
        _activity(duration_s=3600)
    with pytest.raises(ValidationError, match="duration_s"):
        _activity(duration_kind="scheduled")
    assert _activity(duration_kind="user_reported", duration_s=3600).duration_s == 3600


def test_the_time_zone_is_an_iana_name() -> None:
    assert _activity(user_tz="UTC").user_tz == "UTC"
    with pytest.raises(ValidationError):
        _activity(user_tz="+05:00")


# --- features and observations -----------------------------------------------------------------


def test_a_feature_is_about_the_user_or_their_goal_or_project() -> None:
    feature = BehaviourFeature.model_validate(
        {
            "feature_id": _id(2),
            "feature_key": "work_window_hist",
            "window_start": AT - timedelta(days=28),
            "window_end": AT,
            "value": {"bins": [0.0] * 168},
            "support_count": 24,
            "duration_kind": "measured_active",
            "computed_at": AT,
            "config_version": "cfg-1",
        }
    )
    assert feature.subject is None
    with pytest.raises(ValidationError):
        BehaviourFeature.model_validate(
            feature.model_dump() | {"subject": {"kind": "person", "id": _id(3)}}
        )
    with pytest.raises(ValidationError, match="duration kind"):
        BehaviourFeature.model_validate(feature.model_dump() | {"duration_kind": "none"})


def _observation(**overrides: Any) -> Observation:
    data: dict[str, Any] = {
        "observation_id": _id(4),
        "observation_type": "preferred_work_window",
        "statement_template_id": "preferred_work_window/v1",
        "parameters": {"days": "weekdays", "start": "20:00", "end": "23:00"},
        "display_text": "Recent work activity is concentrated on weekdays between 20:00 and 23:00.",
        "support_count": 12,
        "distinct_periods": 4,
        "window_start": AT - timedelta(days=28),
        "window_end": AT,
        "confidence": 0.8 * 0.75 * 0.9,
        "confidence_components": {"support": 0.8, "consistency": 0.75, "recency": 0.9},
        "first_observed_at": AT - timedelta(days=20),
        "last_reinforced_at": AT,
        "status": "active",
        "config_version": "cfg-1",
    }
    return Observation.model_validate(data | overrides)


def test_observation_confidence_is_the_product_of_its_components() -> None:
    assert _observation().usable_for_scheduling()
    with pytest.raises(ValidationError, match="product"):
        _observation(confidence=0.9)


def test_observations_are_allow_listed_behavioural_claims() -> None:
    with pytest.raises(ValidationError):
        _observation(observation_type="stress_level")
    with pytest.raises(ValidationError):
        _observation(claim_stability="stable")
    with pytest.raises(ValidationError):
        _observation(verification="source_verified")


def test_only_active_observations_schedule() -> None:
    assert not _observation(status="weakening").usable_for_scheduling()


def test_a_corrected_observation_blocks_reactivation() -> None:
    with pytest.raises(ValidationError, match="reactivation"):
        _observation(status="user_corrected")
    until = AT + timedelta(days=30)
    corrected = _observation(status="user_corrected", reactivation_blocked_until=until)
    assert corrected.status is ObservationStatus.USER_CORRECTED
    assert corrected.reactivation_blocked(AT)
    assert not corrected.reactivation_blocked(until)


# --- NeedPrediction v1 -------------------------------------------------------------------------


def _need(**overrides: Any) -> NeedPrediction:
    data: dict[str, Any] = {
        "need_id": _id(5),
        "need_type": "deadline_at_risk",
        "subject_refs": [{"kind": "goal", "id": _id(6)}],
        "need_confidence": 0.9 * 0.8 * 0.95,
        "components": {
            "rule_strength": 0.9,
            "evidence_confidence": 0.8,
            "entity_confidence": 0.95,
        },
        "reason_codes": ["SLACK_NEGATIVE"],
        "evidence_ids": [EV],
        "status": "detected",
        "detected_at": AT,
        "valid_until": AT + timedelta(days=3),
        "config_version": "cfg-1",
    }
    return NeedPrediction.model_validate(data | overrides)


def test_a_need_prediction_v1() -> None:
    need = _need()
    assert need.schema_version == "1.0"
    assert len(NeedType) == 9
    with pytest.raises(ValidationError, match="product"):
        _need(need_confidence=0.95)
    with pytest.raises(ValidationError):
        _need(need_type="mood_low")
    with pytest.raises(ValidationError, match="cites its evidence"):
        _need(evidence_ids=[])
    assert _need(status="no_need", evidence_ids=[]).evidence_ids == []
    with pytest.raises(ValidationError, match="valid_until"):
        _need(valid_until=AT - timedelta(seconds=1))


# --- SuggestionCandidate v1 --------------------------------------------------------------------

P_COMPONENTS = {
    "evidence": 0.8,
    "context": 0.9,
    "relevance": 1.0,
    "usefulness": 0.5,
    "actionability": 1.0,
    "urgency": 0.6,
    "impact": 1.0,
}


def _candidate(cid: int, rank: int, **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "candidate_id": str(_id(cid)),
        "need_id": str(_id(5)),
        "candidate_type": "schedule_session",
        "fields": [
            {"name": "title", "text": "Plan two sessions for chapter 3", "evidence_ids": [str(EV)]}
        ],
        "action_affordance": "accept_plan",
        "action_target": {"kind": "plan", "id": str(_id(40))},
        "rank": rank,
        "p_score": 0.82,
        "p_components": P_COMPONENTS,
        "need_confidence": 0.68,
        "duplicate_risk": 0.1,
        "action_safety_confidence": 1.0,
        "package_status": "sufficient",
        "created_at": AT.isoformat(),
        "config_version": "cfg-1",
    }
    if rank > 1:
        data |= {"runner_up_of": str(_id(20)), "losing_factors": {"urgency": -0.2}}
    return data | overrides


def test_every_candidate_field_cites_evidence() -> None:
    candidate = SuggestionCandidate.model_validate(_candidate(20, 1))
    assert candidate.evidence_ids() == {EV}
    with pytest.raises(ValidationError):
        SuggestionCandidate.model_validate(
            _candidate(20, 1, fields=[{"name": "title", "text": "x", "evidence_ids": []}])
        )


def test_a_runner_up_names_the_winner_and_its_losing_factors() -> None:
    with pytest.raises(ValidationError, match="runner-up"):
        SuggestionCandidate.model_validate(_candidate(21, 2, losing_factors={}))
    with pytest.raises(ValidationError, match="nobody's runner-up"):
        SuggestionCandidate.model_validate(_candidate(20, 1, runner_up_of=str(_id(21))))


def test_a_need_has_one_to_three_ranked_candidates() -> None:
    cs = CandidateSet.model_validate(
        {"need_id": str(_id(5)), "candidates": [_candidate(20, 1), _candidate(21, 2)]}
    )
    assert cs.winner.candidate_id == _id(20)
    with pytest.raises(ValidationError):
        CandidateSet.model_validate({"need_id": str(_id(5)), "candidates": []})
    with pytest.raises(ValidationError, match="ranks"):
        CandidateSet.model_validate(
            {"need_id": str(_id(5)), "candidates": [_candidate(20, 1), _candidate(21, 3)]}
        )
    with pytest.raises(ValidationError, match="rank-1"):
        CandidateSet.model_validate(
            {
                "need_id": str(_id(5)),
                "candidates": [
                    _candidate(20, 1),
                    _candidate(21, 2, runner_up_of=str(_id(99))),
                ],
            }
        )


def test_an_affordance_is_one_of_five() -> None:
    with pytest.raises(ValidationError):
        SuggestionCandidate.model_validate(_candidate(20, 1, action_affordance="send_email"))


# --- TimingDecision v1 -------------------------------------------------------------------------


def _timing(**overrides: Any) -> TimingDecision:
    data: dict[str, Any] = {
        "decision_id": _id(30),
        "candidate_id": _id(20),
        "kind": "deliver_now",
        "timing_confidence": 1.0 * 0.5 * (1 - 0.5),
        "components": {"window_fit": 1.0, "receptiveness_prior": 0.5, "conflict_penalty": 0.5},
        "reason_codes": ["PREFERRED_WINDOW"],
        "decided_at": AT,
        "config_version": "cfg-1",
    }
    return TimingDecision.model_validate(data | overrides)


def test_timing_kinds_carry_exactly_their_field() -> None:
    assert len(TimingKind) == 5
    assert not _timing().receptiveness_applied
    with pytest.raises(ValidationError, match="scheduled_for"):
        _timing(kind="schedule_at")
    later = AT + timedelta(hours=2)
    assert _timing(kind="schedule_at", scheduled_for=later).scheduled_for == later
    with pytest.raises(ValidationError, match="digest_id"):
        _timing(kind="bundle_into")
    with pytest.raises(ValidationError, match="suppress_reason"):
        _timing(kind="suppress")
    assert _timing(kind="suppress", suppress_reason="EXPIRED").suppress_reason == "EXPIRED"
    with pytest.raises(ValidationError, match="suppress_reason"):
        _timing(suppress_reason="EXPIRED")


def test_timing_confidence_and_window() -> None:
    with pytest.raises(ValidationError, match="product"):
        _timing(timing_confidence=0.9)
    with pytest.raises(ValidationError, match="latest useful"):
        _timing(
            kind="schedule_at",
            scheduled_for=AT + timedelta(hours=3),
            latest_useful_at=AT + timedelta(hours=1),
        )
    with pytest.raises(ValidationError, match="before decided_at"):
        _timing(kind="schedule_at", scheduled_for=AT - timedelta(minutes=1))


# --- NotificationSchedule ----------------------------------------------------------------------


def test_the_notification_namespace_is_pinned() -> None:
    # Never change it: stored notification IDs are derived from it (REQ-4.16-08).
    assert uuid.uuid5(AUTONOETIC_NAMESPACE, "notification") == NOTIFICATION_NAMESPACE
    assert UUID("ecd08664-3e18-52c3-abea-502029d31697") == NOTIFICATION_NAMESPACE


def test_notification_ids_are_deterministic() -> None:
    first = notification_id_for(_id(1), NotificationChannel.IN_APP, AT)
    assert first == notification_id_for(_id(1), NotificationChannel.IN_APP, AT)
    pkt = AT.astimezone(timezone(timedelta(hours=5)))  # the same instant in PKT
    assert first == notification_id_for(_id(1), NotificationChannel.IN_APP, pkt)
    assert first != notification_id_for(_id(1), NotificationChannel.EMAIL, AT)
    assert first != notification_id_for(_id(1), NotificationChannel.IN_APP, AT + timedelta(1))
    with pytest.raises(ValueError, match="timezone-aware"):
        notification_id_for(_id(1), NotificationChannel.IN_APP, AT.replace(tzinfo=None))


def _schedule() -> NotificationSchedule:
    return NotificationSchedule.create(
        suggestion_id=_id(1),
        timing_decision_id=_id(30),
        channel=NotificationChannel.IN_APP,
        scheduled_for=AT + timedelta(hours=2),
        created_at=AT,
    )


def test_a_schedule_row_checks_its_id_and_state() -> None:
    row = _schedule()
    data = row.model_dump()
    with pytest.raises(ValidationError, match="derived"):
        NotificationSchedule.model_validate(data | {"notification_id": _id(2)})
    with pytest.raises(ValidationError, match="cancel_reason"):
        NotificationSchedule.model_validate(data | {"status": "cancelled"})
    cancelled = NotificationSchedule.model_validate(
        data | {"status": "cancelled", "cancel_reason": "STATE_CHANGED", "failed_gate": "AUTH"}
    )
    assert cancelled.failed_gate is DeliveryGate.AUTH
    with pytest.raises(ValidationError, match="sent_at"):
        NotificationSchedule.model_validate(data | {"status": "sent"})


def test_the_gates_are_in_srs_order() -> None:
    assert [g.value for g in GATE_ORDER] == [
        "AUTH",
        "FRESH",
        "CONFLICT",
        "UNRESOLVED",
        "NOT_DUPLICATE",
        "NOT_BLOCKED",
        "BUDGET",
        "REVALIDATE_AT_DELIVERY",
    ]
