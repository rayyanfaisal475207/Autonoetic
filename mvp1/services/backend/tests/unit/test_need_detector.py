"""Need Detector v1, pure parts: confidence, independence and thresholds (TC-4.15-05, need part;
REQ-4.15-03, REQ-4.15-04), the configuration, and the engine with rules like M3-09's."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest
import yaml
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.proactive import NeedStatus, NeedType, SubjectKind, SubjectRef

from autonoetic.suggestions.needs import base, engine
from autonoetic.suggestions.needs.confidence import (
    Signal,
    classify,
    rule_strength,
    score,
    support,
    unique,
)
from autonoetic.suggestions.needs.config import (
    DEFAULT_PATH,
    NeedsConfigError,
    load_config,
    parse_config,
)
from autonoetic.suggestions.needs.deadlines import day_of
from autonoetic.suggestions.needs.triggers import TYPES_BY_EVENT, types_for
from autonoetic.workers.dispatch import NEED_EVENTS, WorkerDeps, consumers_for

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
CONFIG = load_config()


def signal(n: int, *origins: str, authority: str = "direct_participant", **extra: Any) -> Signal:
    return Signal(
        **{
            "kind": "chunk",
            "ref": UUID(int=n),
            "origins": frozenset(origins),
            "authority": authority,
            "reliability": 0.8,
            **extra,
        }
    )


# --- Independence (REQ-4.15-04) ----------------------------------------------------------------


def test_two_summaries_of_one_source_are_not_independent() -> None:
    """TC-4.15-05: the same two statements are enough only when their sources differ."""
    one_source = support([signal(1, "mail-1"), signal(2, "mail-1")], CONFIG)
    assert (one_source.origins, one_source.sufficient) == (1, False)
    assert score(0.9, one_source, 1.0, CONFIG).status is NeedStatus.NO_NEED

    two_sources = support([signal(1, "mail-1"), signal(2, "mail-2")], CONFIG)
    assert (two_sources.origins, two_sources.sufficient) == (2, True)
    assert two_sources.confidence == pytest.approx(0.8)
    assert score(0.9, two_sources, 1.0, CONFIG).status is NeedStatus.DETECTED


def test_more_copies_of_one_source_never_add_up() -> None:
    copies = [signal(n, "mail-1") for n in range(1, 11)]
    assert support(copies, CONFIG) == support(copies[:1], CONFIG)


@pytest.mark.parametrize(
    ("signals", "sufficient", "confidence"),
    [
        ([], False, 0.0),
        # One authoritative, actionable signal is enough; weaker company takes nothing away.
        ([signal(1, "a", authority="system_of_record", reliability=0.95)], True, 0.95),
        (
            [
                signal(1, "a", authority="system_of_record", reliability=0.95),
                signal(2, "b", reliability=0.5),
            ],
            True,
            0.95,
        ),
        # Authoritative, but only related material: it calls for nothing itself.
        ([signal(1, "a", authority="system_of_record", actionable=False)], False, 0.4),
        # One ordinary signal: half of what two would carry.
        ([signal(1, "a")], False, 0.4),
        # One fact that two unrelated sources state.
        ([signal(1, "a", "b")], True, 0.8),
        # The best signal of each origin counts, then their mean.
        ([signal(1, "a", reliability=0.5), signal(2, "a"), signal(3, "b")], True, 0.8),
        ([signal(1, "a", reliability=0.6), signal(2, "b")], True, 0.7),
        # Independent, but nothing in them calls for action.
        ([signal(1, "a", actionable=False), signal(2, "b", actionable=False)], False, 0.8),
        # No recorded origin: they cannot be shown to be independent.
        ([signal(1), signal(2)], False, 0.4),
        # Past its stale_after.
        ([signal(1, "a", authority="official", reliability=0.9, stale=True)], True, 0.45),
    ],
)
def test_support(signals: list[Signal], sufficient: bool, confidence: float) -> None:
    got = support(signals, CONFIG)
    assert got.sufficient is sufficient
    assert got.confidence == pytest.approx(confidence)


def test_a_reference_counts_once() -> None:
    assert [s.ref.int for s in unique([signal(2, "a"), signal(1, "b"), signal(2, "a")])] == [2, 1]


# --- Confidence and its thresholds (REQ-4.15-03) -----------------------------------------------


@pytest.mark.parametrize(
    ("confidence", "status"),
    [
        (1.0, NeedStatus.DETECTED),
        (0.6, NeedStatus.DETECTED),
        (0.599999, NeedStatus.UNCERTAIN),
        (0.4, NeedStatus.UNCERTAIN),
        (0.399999, NeedStatus.NO_NEED),
        (0.0, NeedStatus.NO_NEED),
    ],
)
def test_the_thresholds(confidence: float, status: NeedStatus) -> None:
    assert classify(confidence, CONFIG) is status


def test_confidence_is_the_product_of_its_stored_parts() -> None:
    found = support([signal(1, "a", authority="official", reliability=0.95)], CONFIG)
    got = score(0.9, found, 0.75, CONFIG)
    assert (got.rule_strength, got.evidence_confidence, got.entity_confidence) == (0.9, 0.95, 0.75)
    assert got.need_confidence == pytest.approx(0.9 * 0.95 * 0.75)
    assert got.status is NeedStatus.DETECTED


@pytest.mark.parametrize(
    ("need_type", "margin", "strength"),
    [
        # Rules whose condition is yes or no have their base strength.
        (NeedType.MEETING_PREP_DUE, None, 0.9),
        (NeedType.DEADLINE_AT_RISK, None, 0.8),
        (NeedType.COMMITMENT_DUE, None, 0.9),
        (NeedType.CONTRADICTION_DETECTED, None, 0.9),
        (NeedType.MISSING_MILESTONE, None, 0.7),
        (NeedType.SCHEDULE_CONFLICT, None, 0.8),
        # A margin scales it up to the reference, in either direction.
        (NeedType.DEADLINE_CHANGED, 1.0, 0.9),
        (NeedType.DEADLINE_CHANGED, -3.0, 0.9),
        (NeedType.CATCHUP_DUE, 1.5, 0.4),
        (NeedType.CATCHUP_DUE, 3.0, 0.8),
        (NeedType.GOAL_STALLED, 5.0, 0.4),
        (NeedType.GOAL_STALLED, 30.0, 0.8),
    ],
)
def test_rule_strength(need_type: NeedType, margin: float | None, strength: float) -> None:
    assert rule_strength(CONFIG.spec(need_type), margin) == pytest.approx(strength)


# --- Configuration -----------------------------------------------------------------------------


def test_the_file_is_yaml_and_covers_exactly_the_allow_list() -> None:
    raw = Path(DEFAULT_PATH).read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    config = parse_config(raw)
    assert config.name == data["config_version"] == "needs-v1"
    assert set(config.needs) == set(NeedType)
    assert (config.detected, config.uncertain) == (0.6, 0.4)
    assert config.spec(NeedType.MEETING_PREP_DUE).lead == timedelta(hours=24)
    assert config.spec(NeedType.COMMITMENT_DUE).lead == timedelta(hours=48)
    # The recorded version follows the values, not the comments.
    assert parse_config(raw.replace("# Every value", "# Each value")).version == config.version
    assert parse_config(raw.replace('"detected": 0.6', '"detected": 0.7')).version != config.version


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (('"detected": 0.6', '"detected": 1.6'), "detected"),
        (('"uncertain": 0.4', '"uncertain": 0.8'), "uncertain"),
        (('"min_independent": 2', '"min_independent": 1'), "min_independent"),
        (('"base": 0.9', '"base": 0.95'), "base"),
        (('"horizon_h": 168', '"horizon_h": 12'), "horizon_h"),
        (('"goal_stalled": {', '"goal_paused": {'), "needs"),
        (('"margin_ref": 3', '"margin_ref": 0'), "margin_ref"),
    ],
)
def test_a_bad_value_is_refused(change: tuple[str, str], message: str) -> None:
    raw = Path(DEFAULT_PATH).read_text(encoding="utf-8")
    assert change[0] in raw
    with pytest.raises(NeedsConfigError, match=message):
        parse_config(raw.replace(*change, 1))


# --- The engine with a rule registered like M3-09's ----------------------------------------------


class NoRows:
    """A session for rules that read nothing: no topic is blocked."""

    def scalars(self, *_: Any) -> list[str]:
        return []


def finding(need_type: NeedType, **extra: Any) -> base.Finding:
    goal = UUID(int=7)
    own = Signal(
        kind="app_session",  # stands for a record of the app's own, like a goal
        ref=UUID(int=8),
        origins=frozenset({"goal"}),
        authority="user_explicit",
        reliability=1.0,
    )
    values: dict[str, Any] = {
        "need_type": need_type,
        "topic_key": f"{need_type.value}:{goal}",
        "state": {"goal": str(goal)},
        "subjects": [SubjectRef(kind=SubjectKind.GOAL, id=goal)],
        "signals": [own],
        "entity_confidence": 1.0,
        "reasons": ["SLACK_NEGATIVE"],
        "valid_until": NOW + timedelta(days=7),
    }
    return base.Finding(**{**values, **extra})


def run(findings: list[base.Finding], monkeypatch: pytest.MonkeyPatch) -> list[engine.Evaluated]:
    rules: dict[NeedType, dict[str, base.Rule]] = {}
    monkeypatch.setattr(base, "_registry", rules)
    for need_type in {f.need_type for f in findings}:
        mine = [f for f in findings if f.need_type is need_type]
        base.register(need_type, "test", lambda _ctx, mine=mine: mine)  # type: ignore[misc]
    ctx = engine.context(
        NoRows(),  # type: ignore[arg-type]
        user_id=UUID(int=1),
        now=NOW,
        timezone="UTC",
        config=CONFIG,
    )
    return engine.evaluate(ctx)


@pytest.mark.parametrize(
    ("need_type", "extra", "status", "reason"),
    [
        (NeedType.GOAL_STALLED, {"margin": 10.0}, NeedStatus.DETECTED, "AUTHORITATIVE_SIGNAL"),
        (NeedType.GOAL_STALLED, {"margin": 7.0}, NeedStatus.UNCERTAIN, "AUTHORITATIVE_SIGNAL"),
        (NeedType.GOAL_STALLED, {"margin": 4.0}, NeedStatus.NO_NEED, "AUTHORITATIVE_SIGNAL"),
        # REQ-4.15-11: a goal awaiting a decision gives a check-in, never a deadline nudge.
        (
            NeedType.GOAL_STALLED,
            {"margin": 10.0, "check_in_only": True},
            NeedStatus.DETECTED,
            "SLACK_NEGATIVE",
        ),
        (NeedType.DEADLINE_AT_RISK, {"check_in_only": True}, NeedStatus.NO_NEED, "CHECK_IN_ONLY"),
        # REQ-4.15-02.
        (
            NeedType.DEADLINE_AT_RISK,
            {"target_current": False},
            NeedStatus.NO_NEED,
            "TARGET_NOT_CURRENT",
        ),
        (NeedType.DEADLINE_AT_RISK, {"disputed": True}, NeedStatus.NO_NEED, "TARGET_DISPUTED"),
        (NeedType.SCHEDULE_CONFLICT, {"signals": []}, NeedStatus.NO_NEED, "NOT_INDEPENDENT"),
    ],
)
def test_a_registered_rule_is_prefiltered_and_scored(
    need_type: NeedType,
    extra: dict[str, Any],
    status: NeedStatus,
    reason: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [got] = run([finding(need_type, **extra)], monkeypatch)
    assert got.status is status
    assert reason in got.reasons


def test_one_need_per_topic_the_surest(monkeypatch: pytest.MonkeyPatch) -> None:
    weak = finding(NeedType.GOAL_STALLED, margin=5.0)
    sure = finding(NeedType.GOAL_STALLED, margin=10.0)
    [got] = run([weak, sure], monkeypatch)
    assert got.finding is sure


# --- Triggers and dates ------------------------------------------------------------------------


def event(event_type: EventType, **payload: Any) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=UUID(int=3),
        event_type=event_type,
        user_id=UUID(int=1),
        aggregate_type="x",
        aggregate_id=UUID(int=2),
        aggregate_version=1,
        occurred_at=NOW,
        payload=payload,
    )


def test_an_event_runs_only_the_rules_it_can_affect() -> None:
    assert set(TYPES_BY_EVENT) == NEED_EVENTS  # the worker's list, kept apart to import nothing
    assert types_for(event(EventType.FACT_VERSION_CREATED)) == {
        NeedType.DEADLINE_AT_RISK,
        NeedType.DEADLINE_CHANGED,
        NeedType.CONTRADICTION_DETECTED,
    }
    calendar = event(EventType.SOURCE_ITEM_CHANGED, item_kind="calendar_event")
    assert types_for(calendar) == {
        NeedType.MEETING_PREP_DUE,
        NeedType.CONTRADICTION_DETECTED,
        NeedType.SCHEDULE_CONFLICT,  # M3-09: a session that now overlaps an event
    }
    assert types_for(event(EventType.SOURCE_ITEM_CHANGED, item_kind="document")) == set()
    assert types_for(event(EventType.CHUNKS_CREATED)) == set()


@pytest.mark.parametrize(
    ("value", "day"),
    [
        ({"type": "temporal", "precision": "date", "value": "2026-01-09"}, "2026-01-09"),
        ({"type": "temporal", "value": "2026-01-09T17:00:00+05:00"}, "2026-01-09"),
        ({"type": "temporal", "value": "2026-01-09T20:00:00+00:00"}, "2026-01-10"),  # 01:00 local
        ({"type": "temporal", "value": "soon"}, None),
        ({"type": "text", "text": "2026-01-09"}, None),
        (None, None),
    ],
)
def test_a_deadline_is_compared_by_the_users_day(value: Any, day: str | None) -> None:
    got = day_of(value, "Asia/Karachi")
    assert (got.isoformat() if got else None) == day


# --- which queue detects ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("version", "graph_on", "event_type", "main", "graph"),
    [
        ("v0", True, EventType.SOURCE_ITEM_CHANGED, False, False),
        ("v1", False, EventType.SOURCE_ITEM_CHANGED, True, False),
        # The graph must hold the change before the detector reads it.
        ("v1", True, EventType.SOURCE_ITEM_CHANGED, False, True),
        ("v1", True, EventType.FACT_VERSION_CREATED, False, True),
        # Conflicts are not in the graph, so nothing is projected for them.
        ("v1", True, EventType.CONFLICT_OPENED, True, False),
        ("v1", True, EventType.CHUNKS_CREATED, False, False),
    ],
)
def test_a_change_is_detected_once_after_its_projection(
    version: str, graph_on: bool, event_type: EventType, main: bool, graph: bool
) -> None:
    deps = cast(
        WorkerDeps,
        SimpleNamespace(need_detector=version, graph=SimpleNamespace(enabled=graph_on)),
    )
    on_main = [name for name, _ in consumers_for(deps, event_type)]
    on_graph = [name for name, _ in consumers_for(deps, event_type, graph_queue=True)]
    assert ("need_detector" in on_main, "need_detector" in on_graph) == (main, graph)
    if graph:
        assert on_graph == ["graph_projector", "need_detector"]
