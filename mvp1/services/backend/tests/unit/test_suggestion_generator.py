"""MVP3 M3-11, the pure parts: generator v1 (typed templates filled only from the evidence
package), the ranker (intervention score, components, runner-up, bands) and the v1 gates.

* TC-4.15-05 (scoring and bands): P matches the formula, every component is stored, and each
  band boundary 0.49, 0.50, 0.64, 0.65, 0.79 and 0.80 maps to the right band.
* TC-4.15-02 on v1: each gate fails in turn, in order, REVALIDATE_AT_DELIVERY included; no
  score overrides a gate.
* TC-4.15-03's first part: insufficient evidence gives an insight phrased as a question.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from autonoetic_contracts.notifications import (
    GATE_ORDER,
    DeliveryGate,
    DeliveryLevel,
    NotificationMode,
)
from autonoetic_contracts.proactive import (
    ActionAffordance,
    CandidateType,
    EvidencePackageStatus,
    NeedType,
)

from autonoetic.behaviour.template_lint import load_labels
from autonoetic.suggestions import generator, ranker
from autonoetic.suggestions.gates import (
    REASON_OF_GATE,
    UNSCHEDULED_GATES,
    V1_GATES,
    WEIGHTS,
    GateFacts,
    first_failure_v1,
)
from autonoetic.suggestions.generator import (
    EvidencePackage,
    GeneratorConfigError,
    Slot,
    generate,
    parse_config,
)
from autonoetic.suggestions.ranker import Bands, NeedScore, band, candidate_set, p_score, rank
from autonoetic.timing.config import default_config as timing_config
from autonoetic.timing.engine import TimingContext, TimingItem, level_of

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
FACT, CHUNK, EVENT, OTHER = (UUID(int=i) for i in (1, 2, 3, 4))
CONFIG = generator.default_config()
BOUNDARIES = [
    (0.49, DeliveryLevel.SILENT),
    (0.50, DeliveryLevel.INSIGHT),
    (0.64, DeliveryLevel.INSIGHT),
    (0.65, DeliveryLevel.NORMAL),
    (0.79, DeliveryLevel.NORMAL),
    (0.80, DeliveryLevel.HIGH),
]


def deadline_package(*, uncertain: bool = False, need_uncertain: bool = False) -> EvidencePackage:
    cited = (FACT,)
    return EvidencePackage(
        need_type="deadline_at_risk",
        slots={
            "subject": Slot("FYP Proposal proposal submission", cited),
            "when": Slot("Thursday 8 January 17:00", cited),
            "until": Slot("in 3 days", cited),
            "value": Slot("Thursday 8 January 2026, 17:00", cited, uncertain=uncertain),
        },
        need_uncertain=need_uncertain,
    )


def meeting_package() -> EvidencePackage:
    return EvidencePackage(
        need_type="meeting_prep_due",
        slots={
            "subject": Slot("FYP proposal review", (EVENT,)),
            "when": Slot("tomorrow 14:00", (EVENT,)),
            "until": Slot("in 24 h", (EVENT,)),
            "documents": Slot("“FYP proposal.txt”", (CHUNK,)),
        },
    )


def need(value: float = 0.8, **overrides: float) -> NeedScore:
    components = dict.fromkeys(WEIGHTS, value)
    components.update(overrides)
    return NeedScore(components=components, need_confidence=0.9)


# --- TC-4.15-05: the intervention score and the bands ----------------------------------------


def test_tc_4_15_05_p_matches_the_formula_and_every_component_is_stored() -> None:
    components = {
        "evidence": 0.9,
        "context": 0.8,
        "relevance": 0.7,
        "usefulness": 0.6,
        "actionability": 0.5,
        "urgency": 0.4,
        "impact": 0.3,
    }
    expected = 0.25 * 0.9 + 0.15 * 0.8 + 0.20 * 0.7 + 0.15 * 0.6 + 0.10 * 0.5 + 0.075 * 0.4
    expected += 0.075 * 0.3
    assert p_score(components) == pytest.approx(expected, abs=1e-4)
    [top, second] = rank(
        generate(deadline_package()),
        deadline_package(),
        NeedScore(components=components, need_confidence=0.72),
        duplicate=0.5,
        config=CONFIG,
    )
    # The template MVP 1 had keeps MVP 1's score: its fit is 1.
    assert top.p_score == pytest.approx(expected, abs=1e-4)
    assert top.components == components
    assert set(top.components) == set(WEIGHTS)
    # Stored beside P: need confidence, duplicate risk and action-safety confidence.
    assert (top.need_confidence, top.duplicate_risk) == (0.72, 0.5)
    assert top.action_safety == CONFIG.action_safety[ActionAffordance.DRAFT_CALENDAR_EVENT]
    # The runner-up's usefulness and actionability are the template's fit of the need's.
    assert second.components["usefulness"] == pytest.approx(0.6 * 0.9)
    assert second.components["actionability"] == pytest.approx(0.5 * 0.9)


@pytest.mark.parametrize(("p", "expected"), BOUNDARIES)
def test_tc_4_15_05_each_boundary_maps_to_its_band(p: float, expected: DeliveryLevel) -> None:
    bands = Bands.of(timing_config())
    assert band(p, bands=bands) is expected
    # A candidate whose seven components all equal p has the score p, and its band.
    [top, *_] = rank(
        generate(deadline_package()), deadline_package(), need(p), duplicate=0, config=CONFIG
    )
    assert top.p_score == pytest.approx(p)
    assert band(top.p_score, bands=bands) is expected
    # The timing stage reads the same bands.
    ctx = TimingContext(now=NOW, timezone="UTC", mode=NotificationMode.BALANCED)
    item = TimingItem(candidate_id=FACT, need_type="deadline_at_risk", due_at=NOW, p_score=p)
    assert level_of(item, ctx, timing_config()) is expected


def test_critical_needs_urgency_impact_opt_in_and_every_gate() -> None:
    bands = Bands()
    assert band(0.9, urgency=0.85, impact=0.75, opt_in=True) is DeliveryLevel.CRITICAL
    assert band(0.9, urgency=0.84, impact=0.75, opt_in=True) is DeliveryLevel.HIGH
    assert band(0.9, urgency=0.85, impact=0.74, opt_in=True) is DeliveryLevel.HIGH
    assert band(0.9, urgency=0.95, impact=0.95, opt_in=False, bands=bands) is DeliveryLevel.HIGH
    # No score overrides a gate.
    assert band(1.0, urgency=1, impact=1, opt_in=True, gates_passed=False) is DeliveryLevel.SILENT


# --- generator v1 ----------------------------------------------------------------------------


def test_one_to_three_typed_candidates_per_need_each_field_citing_its_evidence() -> None:
    drafts = generate(meeting_package())
    assert [d.candidate_type for d in drafts] == [
        CandidateType.REVIEW_DOCUMENTS,
        CandidateType.SCHEDULE_SESSION,
    ]  # prepare_brief needs a brief the package does not have
    package = meeting_package()
    allowed = set(package.evidence_ids())
    for d in drafts:
        assert [f.name for f in d.fields] == ["title", "body", "why_now"]
        for f in d.fields:
            assert f.evidence_ids and set(f.evidence_ids) <= allowed
    review = drafts[0]
    assert review.text("body") == "“FYP proposal.txt” look related to FYP proposal review."
    assert set(review.evidence_of("body")) == {CHUNK, EVENT}
    assert review.evidence_of("why_now") == [EVENT]
    for need_type, templates in CONFIG.templates.items():
        assert 1 <= len(templates) <= 3, need_type


def test_fields_state_only_the_packages_slots() -> None:
    """Nothing in a field comes from anywhere but the template's words and the slots."""
    package = deadline_package()
    for d in generate(package):
        for f in d.fields:
            template = (d.template.question if d.as_question else d.template.fields)[f.name]
            pattern = re.escape(template)
            for name in generator.placeholders(template):
                pattern = pattern.replace(
                    re.escape("{" + name + "}"), re.escape(package.slots[name].text)
                )
            assert re.fullmatch(pattern, f.text), f.text


def test_action_affordances_and_drafts() -> None:
    affordances = {t.action for ts in CONFIG.templates.values() for t in ts}
    assert affordances <= set(ActionAffordance)
    assert {ActionAffordance.DRAFT_TASK, ActionAffordance.DRAFT_CALENDAR_EVENT} <= affordances
    for templates in CONFIG.templates.values():
        for t in templates:
            if t.action in (ActionAffordance.DRAFT_TASK, ActionAffordance.DRAFT_CALENDAR_EVENT):
                # A draft says that nothing changes until the user confirms it.
                assert "until you confirm" in t.fields["body"], t


def test_recorded_only_types_and_unfillable_packages_get_no_candidate() -> None:
    assert NeedType.CATCHUP_DUE in CONFIG.recorded_only
    catchup = EvidencePackage("catchup_due", {"subject": Slot("x", (FACT,))})
    assert generate(catchup) == []
    no_evidence = EvidencePackage("deadline_at_risk", {"subject": Slot("x", ())})
    assert generate(no_evidence) == []


def test_tc_4_15_03_insufficient_evidence_is_an_insight_phrased_as_a_question() -> None:
    for package in (deadline_package(uncertain=True), deadline_package(need_uncertain=True)):
        ranked = rank(generate(package), package, need(0.9), duplicate=0, config=CONFIG)
        top = ranked[0]
        assert top.draft.package_status is EvidencePackageStatus.INSUFFICIENT
        assert top.draft.as_question and top.draft.text("title").endswith("?")
        assert (
            top.draft.text("title")
            == "Is FYP Proposal proposal submission due Thursday 8 January 17:00?"
        )
        # P stays the formula's; the band is an in-app insight at most, never a notification.
        assert top.p_score == pytest.approx(0.9)
        assert band(top.p_score, sufficient=top.sufficient) is DeliveryLevel.INSIGHT
    sure = rank(
        generate(deadline_package()), deadline_package(), need(0.9), duplicate=0, config=CONFIG
    )
    assert not sure[0].draft.as_question and sure[0].sufficient


def test_a_disagreement_is_always_a_question() -> None:
    package = EvidencePackage(
        "contradiction_detected",
        {
            "subject": Slot("FYP co-supervisor", (FACT,)),
            "values": Slot("Dr. Kamran Aslam and Dr. Nadia Rauf", (FACT, OTHER)),
            "until": Slot("in 3 days", (FACT, OTHER)),
        },
    )
    [top, _] = generate(package)
    assert top.candidate_type is CandidateType.RESOLVE_CONFLICT and top.as_question
    assert top.package_status is EvidencePackageStatus.SUFFICIENT
    assert "Dr. Kamran Aslam and Dr. Nadia Rauf" in top.text("body")


# --- the runner-up (Why-not) -----------------------------------------------------------------


def test_the_runner_up_keeps_its_losing_factors_and_the_contract_holds() -> None:
    package = deadline_package()
    ranked = rank(generate(package), package, need(0.8), duplicate=0, config=CONFIG)
    winner, runner = ranked
    assert (winner.rank, runner.rank) == (1, 2) and winner.p_score > runner.p_score
    assert winner.losing_factors == {}
    assert set(runner.losing_factors) == {"usefulness", "actionability"}
    assert all(v > 0 for v in runner.losing_factors.values())
    # The losing factors are the recorded component differences: they add up to the gap.
    assert sum(runner.losing_factors.values()) == pytest.approx(
        winner.p_score - runner.p_score, abs=2e-4
    )
    ids = [UUID(int=10), UUID(int=11)]
    contract = candidate_set(
        ranked, need_id=UUID(int=9), candidate_ids=ids, created_at=NOW, config_version="v"
    )
    assert contract.winner.candidate_id == ids[0]
    assert contract.candidates[1].runner_up_of == ids[0]
    assert contract.candidates[1].losing_factors == runner.losing_factors


def test_a_tie_is_broken_by_the_safer_action_then_the_template_order() -> None:
    package = deadline_package()
    flat = NeedScore(
        components={**dict.fromkeys(WEIGHTS, 0.8), "usefulness": 0.0, "actionability": 0.0},
        need_confidence=1.0,
    )
    winner, runner = rank(generate(package), package, flat, duplicate=0, config=CONFIG)
    assert winner.p_score == runner.p_score
    assert winner.draft.template.order == 0
    assert runner.losing_factors == {ranker.TEMPLATE_ORDER: 1.0}


def test_duplicate_risk_compares_with_what_was_shown() -> None:
    shown = [("t", "s1", "deadline_at_risk", NOW - timedelta(hours=2))]

    def risk(topic: str, state: str, kind: str = "commitment_due") -> float:
        return ranker.duplicate_risk(
            shown, topic_key=topic, state_hash=state, need_type=kind, now=NOW, config=CONFIG
        )

    assert risk("t", "s1") == CONFIG.duplicate_same_state
    assert risk("t", "s2") == CONFIG.duplicate_same_topic
    assert risk("u", "s3", "deadline_at_risk") == CONFIG.duplicate_same_type_today
    assert risk("u", "s3") == 0.0


# --- TC-4.15-02 on v1: the gates, in order -----------------------------------------------------

FAILING: list[tuple[DeliveryGate, GateFacts]] = [
    (DeliveryGate.AUTH, GateFacts(evidence_eligible=False)),
    (DeliveryGate.FRESH, GateFacts(stale=True)),
    (DeliveryGate.CONFLICT, GateFacts(conflict=True)),
    (DeliveryGate.UNRESOLVED, GateFacts(open=False)),
    (DeliveryGate.NOT_DUPLICATE, GateFacts(shown_same_state=True)),
    (DeliveryGate.NOT_BLOCKED, GateFacts(blocked=True)),
    (DeliveryGate.BUDGET, GateFacts(budget_left=False)),
    (DeliveryGate.REVALIDATE_AT_DELIVERY, GateFacts(scheduled=True, as_scheduled=False)),
]


@pytest.mark.parametrize(("gate", "facts"), FAILING, ids=[g.value for g, _ in FAILING])
def test_tc_4_15_02_each_gate_fails_in_turn(gate: DeliveryGate, facts: GateFacts) -> None:
    assert first_failure_v1(facts) is gate
    assert REASON_OF_GATE[gate]  # the API names every gate


def test_tc_4_15_02_gates_apply_in_order_and_the_first_failure_is_recorded() -> None:
    assert [g for g, _ in FAILING] == list(GATE_ORDER) == list(V1_GATES)
    everything = GateFacts(
        evidence_eligible=False,
        stale=True,
        conflict=True,
        open=False,
        shown_same_state=True,
        blocked=True,
        budget_left=False,
        scheduled=True,
        as_scheduled=False,
    )
    seen = []
    gates = list(V1_GATES)
    while gates:
        found = first_failure_v1(everything, tuple(gates))
        assert found is not None
        seen.append(found)
        gates.remove(found)
    assert seen == list(GATE_ORDER)
    assert first_failure_v1(GateFacts()) is None


def test_more_auth_and_fresh_failures_and_snoozes() -> None:
    assert first_failure_v1(GateFacts(mode_off=True)) is DeliveryGate.AUTH
    assert first_failure_v1(GateFacts(consent=False)) is DeliveryGate.AUTH
    assert first_failure_v1(GateFacts(entity_resolved=False)) is DeliveryGate.FRESH
    assert first_failure_v1(GateFacts(due_passed=True)) is DeliveryGate.FRESH
    assert first_failure_v1(GateFacts(snoozed=True)) is DeliveryGate.NOT_BLOCKED


def test_revalidate_at_delivery_is_for_scheduled_items_only() -> None:
    assert first_failure_v1(GateFacts(scheduled=False, as_scheduled=False)) is None
    assert DeliveryGate.REVALIDATE_AT_DELIVERY not in UNSCHEDULED_GATES
    facts = GateFacts(scheduled=True, as_scheduled=False)
    assert first_failure_v1(facts, UNSCHEDULED_GATES) is None


# --- the configuration -------------------------------------------------------------------------


def _config_text() -> str:
    return generator.DEFAULT_PATH.read_text(encoding="utf-8")


def _data() -> dict[str, object]:
    lines = _config_text().splitlines()
    raw = "\n".join(line for line in lines if not line.lstrip().startswith("#"))
    return json.loads(raw)  # type: ignore[no-any-return]


def test_the_configuration_refuses_a_field_that_cites_nothing_or_an_unknown_slot() -> None:
    data = _data()
    templates = data["templates"]
    assert isinstance(templates, dict)
    templates["deadline_at_risk"][0]["fields"]["body"] = "Plan ahead."
    with pytest.raises(GeneratorConfigError, match="names no slot"):
        parse_config(json.dumps(data))
    data = _data()
    data["templates"]["deadline_at_risk"][0]["fields"]["body"] = "{owner} said so."  # type: ignore[index]
    with pytest.raises(GeneratorConfigError, match="not required"):
        parse_config(json.dumps(data))
    data = _data()
    data["templates"]["deadline_at_risk"] = data["templates"]["deadline_at_risk"] * 2  # type: ignore[index]
    with pytest.raises(GeneratorConfigError, match="1 to 3"):
        parse_config(json.dumps(data))
    data = _data()
    del data["templates"]["goal_stalled"]  # type: ignore[attr-defined]
    with pytest.raises(GeneratorConfigError, match="no template for"):
        parse_config(json.dumps(data))


def test_no_template_uses_a_forbidden_label() -> None:
    """M3-07's labels (TC-4.14-03) hold for suggestion wording too."""
    labels = load_labels()
    texts = [
        text
        for ts in CONFIG.templates.values()
        for t in ts
        for part in (t.fields, t.question)
        for text in part.values()
    ]
    found = [(label.term, text) for text in texts for label in labels if label.pattern.search(text)]
    assert found == []


def test_the_configuration_is_versioned_by_content() -> None:
    assert CONFIG.version.startswith("suggestion-generator-")
    assert parse_config(_config_text()).version == CONFIG.version
    assert Path(generator.DEFAULT_PATH).name == "suggestions-v1.yaml"
