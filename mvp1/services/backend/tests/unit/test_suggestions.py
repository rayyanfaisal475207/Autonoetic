"""Suggestion v0 pure parts: the intervention score (spec §8.3), urgency and the words used."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from autonoetic.suggestions.detector import EvidenceRef, Need, until_text, urgency, when_text
from autonoetic.suggestions.gates import SILENT_BELOW, WEIGHTS, score

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)  # 14:00 in Asia/Karachi


def need(**components: float) -> Need:
    return Need(
        rule="deadline_at_risk",
        topic_key="deadline_at_risk:x",
        state={"due": "2026-01-08"},
        title="t",
        body="b",
        why_now="w",
        due_at=NOW + timedelta(days=1),
        evidence=[EvidenceRef("fact_version", UUID(int=1), None, "label")],
        components=components,
    )


def test_weights_are_the_specs_and_sum_to_one() -> None:
    assert WEIGHTS == {
        "evidence": 0.25,
        "context": 0.15,
        "relevance": 0.20,
        "usefulness": 0.15,
        "actionability": 0.10,
        "urgency": 0.075,
        "impact": 0.075,
    }
    assert sum(WEIGHTS.values()) == pytest.approx(1.0)


def test_score_is_the_weighted_sum_and_low_scores_stay_silent() -> None:
    full = need(**dict.fromkeys(WEIGHTS, 1.0))
    assert score(full) == 1.0
    weak = need(evidence=0.4, context=0.5, relevance=0.3, usefulness=0.4, actionability=0.5)
    assert score(weak) == pytest.approx(0.25 * 0.4 + 0.15 * 0.5 + 0.2 * 0.3 + 0.15 * 0.4 + 0.05)
    assert score(weak) < SILENT_BELOW


def test_state_hash_changes_only_with_the_state() -> None:
    a, b = need(), need()
    assert a.state_hash == b.state_hash
    b.state = {"due": "2026-01-09"}
    assert a.state_hash != b.state_hash


def test_urgency_rises_as_the_due_time_nears() -> None:
    assert urgency(NOW, NOW, "deadline_at_risk") == 1.0
    assert urgency(NOW + timedelta(days=7), NOW, "deadline_at_risk") == 0.5
    assert urgency(NOW + timedelta(days=30), NOW, "deadline_at_risk") == 0.0


def test_times_are_said_in_the_users_zone() -> None:
    zone = "Asia/Karachi"
    assert when_text(NOW + timedelta(hours=1), NOW, zone) == "today, 5 January 15:00"
    assert when_text(NOW + timedelta(days=1), NOW, zone) == "tomorrow, 6 January 14:00"
    assert when_text(NOW + timedelta(days=3), NOW, zone) == "Thursday 8 January 14:00"
    assert when_text(NOW + timedelta(days=3), NOW, zone, has_time=False) == "Thursday 8 January"
    assert until_text(NOW + timedelta(minutes=20), NOW) == "in under an hour"
    assert until_text(NOW + timedelta(hours=22), NOW) == "in 22 h"
    assert until_text(NOW + timedelta(days=3), NOW) == "in 3 days"
