"""MVP2 10 feedback rules without a database: Beta-smoothed weights, idempotent ratings, query
signatures, one-hop generalization, the reranker's reorder, the rebuild comparison, the
explanation trust aggregates and undo."""

import random
import time
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest

from autonoetic.feedback.model import (
    ALPHA,
    HOP_COSINE,
    MATCH_COSINE,
    SOURCE_SHARE,
    CitedItem,
    Embed,
    FeedbackState,
    Signature,
    acceptance_rate,
    acceptance_rates,
    apply_outcome,
    apply_relevance,
    apply_trust,
    assign_signature,
    beta,
    compare,
    effective,
    hops,
    item_key,
    multiplier,
    nearest,
    set_relevance,
    set_trust,
    signature_id,
    standing,
    trust_score,
    trust_scores,
    unit,
    week_of,
)
from autonoetic.feedback.rerank import EligibilityChangedError, reorder
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.retrieval.retrievers import Candidate

USER = UUID(int=1)
DOC = CitedItem("item:00000000-0000-0000-0000-00000000000d", "source:upload")


def fixed(vector: list[float], model: str = "m") -> Embed:
    return lambda: (vector, model)


def test_weights_are_beta_smoothed_and_bounded() -> None:
    assert beta(0, 0) == 0.0
    assert beta(0, 3) == pytest.approx(-0.6) and beta(3, 0) == pytest.approx(0.6)
    assert beta(2, 2) == 0.0
    assert -1 < beta(0, 10_000) < 0 and 0 < beta(10_000, 0) < 1
    assert multiplier(beta(0, 3)) == pytest.approx(1 - ALPHA * 0.6)


def test_a_repeated_rating_is_idempotent_and_the_latest_rating_wins() -> None:
    state = FeedbackState()
    sid = assign_signature(state, USER, UUID(int=10), fixed([1.0, 0.0]))
    ref = UUID(int=20)
    assert apply_relevance(state, sid, UUID(int=10), ref, "not_relevant", DOC)
    once = state.copy()
    assert not apply_relevance(state, sid, UUID(int=10), ref, "not_relevant", DOC)
    assert compare(once, state).mismatches == 0 and state.weights == once.weights
    assert state.weights[(sid, "item", DOC.item_key)] == (0, 1)
    assert state.weights[(sid, "source", "source:upload")] == (0, 1)
    # Changing the rating moves its count; changing it back restores the first state.
    assert apply_relevance(state, sid, UUID(int=10), ref, "relevant", DOC)
    assert state.weights[(sid, "item", DOC.item_key)] == (1, 0)
    assert apply_relevance(state, sid, UUID(int=10), ref, "not_relevant", DOC)
    assert state.weights == once.weights
    with pytest.raises(ValueError, match="relevance"):
        apply_relevance(state, sid, UUID(int=10), ref, "not_convincing", DOC)


def test_similar_questions_share_a_signature_and_others_found_one() -> None:
    embedder = HashingEmbedder()
    state = FeedbackState()

    def embed(question: str) -> Embed:
        return lambda: (embedder.embed([question])[0], embedder.model_version)

    first = assign_signature(state, USER, UUID(int=1), embed("When is the CS-401 midterm exam?"))
    again = assign_signature(state, USER, UUID(int=2), embed("When is the CS-401 midterm exam"))
    other = assign_signature(state, USER, UUID(int=3), embed("Who supervises the FYP project?"))
    assert first == again == signature_id(USER, UUID(int=1), embedder.model_version)
    assert other != first and state.signatures[first].examples == 2
    # An answer keeps its signature: it is never embedded again.
    assert assign_signature(state, USER, UUID(int=3), lambda: pytest.fail("embedded")) == other
    # Another model's signatures never match.
    moved = assign_signature(state, USER, UUID(int=4), embed("When is the CS-401 midterm exam?"))
    assert moved == first
    elsewhere = assign_signature(
        state,
        USER,
        UUID(int=5),
        fixed(embedder.embed(["When is the CS-401 midterm exam?"])[0], "x"),
    )
    assert elsewhere not in (first, other)


def test_the_centroid_is_the_mean_of_its_questions() -> None:
    state = FeedbackState()
    a, b = unit([1.0, 0.1]), unit([1.0, -0.1])
    sid = assign_signature(state, USER, UUID(int=1), fixed(a))
    assert assign_signature(state, USER, UUID(int=2), fixed(b)) == sid
    assert state.signatures[sid].centroid == pytest.approx(
        [(x + y) / 2 for x, y in zip(a, b, strict=True)]
    )


def test_generalization_is_one_hop_and_scaled_by_similarity() -> None:
    """Q is 0.8 from A, A is 0.8 from B, Q is below the hop threshold from B: only A lends."""
    q = [1.0, 0.0, 0.0]
    a = unit([0.8, 0.6, 0.0])  # cos(q, a) = 0.8
    b = unit([0.28, 0.96, 0.0])  # cos(a, b) = 0.8, cos(q, b) = 0.28
    sigs = {UUID(int=1): Signature("m", a, 1), UUID(int=2): Signature("m", b, 1)}
    near = hops(nearest(sigs, q, "m"))
    assert [sid for _, sid in near] == [UUID(int=1)] and HOP_COSINE <= near[0][0] < MATCH_COSINE
    other = CitedItem("item:b-only", None)
    weights = {
        (UUID(int=1), "item", DOC.item_key): (0, 3),
        (UUID(int=2), "item", other.item_key): (5, 0),
    }
    found = effective(near, weights, [DOC, other])
    assert set(found) == {DOC.item_key}  # B's weight never reaches Q (no second hop)
    assert found[DOC.item_key].s == pytest.approx(0.8 * beta(0, 3))
    assert hops(nearest(sigs, q, "another-model")) == []


def test_an_item_without_its_own_weight_takes_part_of_its_sources() -> None:
    sid = UUID(int=1)
    sibling = CitedItem("item:sibling", DOC.source_key)
    weights = {(sid, "item", DOC.item_key): (0, 2), (sid, "source", "source:upload"): (0, 2)}
    found = effective([(1.0, sid)], weights, [DOC, sibling])
    assert found[DOC.item_key].scope == "item" and found[DOC.item_key].s == beta(0, 2)
    assert found[sibling.item_key].scope == "source"
    assert found[sibling.item_key].s == pytest.approx(SOURCE_SHARE * beta(0, 2))
    assert effective([(1.0, sid)], weights, [CitedItem("item:x", "source:other")]) == {}


def _candidates(n: int) -> list[Candidate]:
    return [
        Candidate("chunk", UUID(int=100 + i), "keyword", i + 1, round(1 / (60 + i + 1), 6))
        for i in range(n)
    ]


def test_reorder_demotes_and_promotes_but_keeps_the_same_items() -> None:
    candidates = _candidates(6)
    items = [CitedItem(item_key(c.kind, c.id, None)) for c in candidates]
    sid = UUID(int=1)
    near = [(1.0, sid)]
    weights = {
        (sid, "item", items[0].item_key): (0, 3),  # the top item: marked not relevant 3 times
        (sid, "item", items[5].item_key): (3, 0),  # the last: relevant 3 times
    }
    out = reorder(candidates, items, effective(near, weights, items))
    assert {c.id for c in out} == {c.id for c in candidates}
    assert [c.rank for c in out] == list(range(1, 7))
    ids = [c.id for c in out]
    assert ids.index(candidates[0].id) >= 5  # QA case 2: below the top 5
    assert ids.index(candidates[5].id) < 5
    demoted = next(c for c in out if c.id == candidates[0].id)
    assert demoted.meta["feedback"]["weight"] == pytest.approx(-0.6)
    assert demoted.meta["feedback"]["fused_score"] == candidates[0].score
    # Without weights the order, ranks and scores are untouched.
    assert reorder(candidates, items, {}) == candidates


def test_reorder_refuses_to_change_the_set() -> None:
    candidates = _candidates(2)
    items = [CitedItem("item:same"), CitedItem("item:same")]
    with pytest.raises(ValueError, match="zip"):
        reorder(candidates, items[:1], {})
    duplicated = [candidates[0], candidates[0]]
    out = reorder(duplicated, items, {})
    assert len(out) == 2
    assert issubclass(EligibilityChangedError, RuntimeError)


def test_the_rebuild_from_the_log_equals_the_state_built_event_by_event() -> None:
    """TC-4.17-05 at the rule level: random ratings (repeats and toggles included), applied one
    at a time with copies as the API does, equal a replay of the same log."""
    rng = random.Random(7)  # noqa: S311 - a fixed test sequence
    embedder = HashingEmbedder()
    questions = [
        "When is the CS-401 midterm exam?",
        "When is the midterm exam for CS-401?",
        "Who is the FYP supervisor?",
        "Where is the CS-401 midterm?",
    ]
    answers = {UUID(int=500 + i): questions[i % len(questions)] for i in range(8)}
    items = [CitedItem(f"item:{i}", f"source:{i % 2}") for i in range(5)]
    log = [
        (
            rng.choice(list(answers)),
            UUID(int=900 + rng.randrange(5)),
            rng.choice(["relevant", "not_relevant"]),
        )
        for _ in range(60)
    ]

    def embed(answer: UUID) -> Embed:
        return lambda: (embedder.embed([answers[answer]])[0], embedder.model_version)

    live = FeedbackState()
    for answer, ref, label in log:
        before = live.copy()
        sid = assign_signature(before, USER, answer, embed(answer))
        apply_relevance(before, sid, answer, ref, label, items[ref.int - 900])
        live = before
    rebuilt = FeedbackState()
    for answer, ref, label in log:
        sid = assign_signature(rebuilt, USER, answer, embed(answer))
        apply_relevance(rebuilt, sid, answer, ref, label, items[ref.int - 900])
    diff = compare(live, rebuilt)
    assert diff.mismatches == 0 and diff.checked == (
        len(rebuilt.signatures) + len(rebuilt.examples) + len(rebuilt.weights)
    )
    tampered = live.copy()
    key = next(iter(tampered.weights))
    tampered.weights[key] = (99, 0)
    tampered.weights[(key[0], "item", "item:orphan")] = (1, 0)
    del tampered.weights[next(k for k in tampered.weights if k != key and k[2] != "item:orphan")]
    diff = compare(tampered, rebuilt)
    assert (diff.missing, diff.stale, diff.orphaned) == (1, 1, 1)
    assert diff.tables == {"retrieval_feedback_weights": 3}


def test_effective_weights_for_a_package_are_fast() -> None:
    """The rule part of PERF-11: 500 signatures of 256 dimensions and a 10-item package."""
    rng = random.Random(3)  # noqa: S311 - a fixed test sequence
    sigs = {
        UUID(int=i): Signature("m", unit([rng.gauss(0, 1) for _ in range(256)]), 1)
        for i in range(500)
    }
    q = list(next(iter(sigs.values())).centroid)
    candidates = _candidates(10)
    items = [CitedItem(item_key(c.kind, c.id, None), "source:s") for c in candidates]
    weights = {(sid, "item", i.item_key): (1, 2) for sid in sigs for i in items}
    started = time.perf_counter()
    near = hops(nearest(sigs, q, "m"))
    out = reorder(candidates, items, effective(near, weights, items))
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert len(out) == 10 and elapsed_ms < 300


# --- explanation trust (MVP2 10, REQ-4.17-09) ----------------------------------------------------


def test_trust_is_smoothed_per_explanation_type_and_the_latest_rating_wins() -> None:
    state = FeedbackState()
    monday = week_of(datetime(2026, 12, 9, 15, tzinfo=UTC))  # a Wednesday
    assert monday == date(2026, 12, 7)
    answer, card = UUID(int=1), UUID(int=2)
    assert apply_trust(state, "message", answer, "convincing", monday)
    assert not apply_trust(state, "message", answer, "convincing", monday + timedelta(days=7))
    assert apply_trust(state, "message", UUID(int=3), "partial", monday)
    assert apply_trust(state, "suggestion", card, "not_convincing", monday)
    assert state.trust == {("answer", monday): (1, 1, 0), ("suggestion", monday): (0, 0, 1)}
    assert trust_scores(state.trust) == {
        "answer": pytest.approx((1 + 0.5 + 1) / (2 + 2)),
        "suggestion": pytest.approx(1 / 3),
    }
    assert trust_score(0, 0, 0) == 0.5
    # Changing a rating a week later moves its count to that week.
    later = monday + timedelta(days=7)
    assert apply_trust(state, "message", answer, "not_convincing", later)
    assert state.trust[("answer", monday)] == (0, 1, 0)
    assert state.trust[("answer", later)] == (0, 0, 1)
    with pytest.raises(ValueError, match="convincing"):
        apply_trust(state, "message", answer, "relevant", later)


def test_a_convincing_rating_never_touches_signatures_or_weights() -> None:
    state = FeedbackState()
    sid = assign_signature(state, USER, UUID(int=10), fixed([1.0, 0.0]))
    apply_relevance(state, sid, UUID(int=10), UUID(int=20), "relevant", DOC)
    before = state.copy()
    for label in ("not_convincing", "partial", "convincing", "not_convincing"):
        apply_trust(state, "message", UUID(int=10), label, date(2026, 12, 7))
    assert state.signatures == before.signatures and state.weights == before.weights
    assert state.examples == before.examples
    assert compare(before, state).tables == {"explanation_trust": 1}


# --- undo (MVP2 10 build list) -------------------------------------------------------------------


def test_setting_a_rating_back_restores_the_counts() -> None:
    state = FeedbackState()
    answer, ref = UUID(int=10), UUID(int=20)
    sid = assign_signature(state, USER, answer, fixed([1.0, 0.0]))
    apply_relevance(state, sid, answer, ref, "not_relevant", DOC)
    before = state.copy()
    apply_relevance(state, sid, answer, ref, "relevant", DOC)
    assert set_relevance(state, sid, answer, ref, "not_relevant", DOC)  # undo of "relevant"
    assert state.weights == before.weights and state.relevance == before.relevance
    assert not set_relevance(state, sid, answer, ref, "not_relevant", DOC)  # nothing to move
    assert set_relevance(state, sid, answer, ref, None, DOC)  # undo of the first rating
    assert state.weights == {} and state.relevance == {}
    assert state.signatures == before.signatures  # the question keeps its signature


def test_standing_keeps_a_repeated_rating_in_its_first_week() -> None:
    w1, w2, w3 = date(2026, 11, 30), date(2026, 12, 7), date(2026, 12, 14)
    assert standing([]) is None
    assert standing([("convincing", w1), ("convincing", w2)]) == ("convincing", w1)
    assert standing([("convincing", w1), ("partial", w2), ("partial", w3)]) == ("partial", w2)
    # The live path and a replay agree: the third rating moves the count from week 1.
    state = FeedbackState()
    for label, week in (("convincing", w1), ("convincing", w2)):
        apply_trust(state, "message", UUID(int=1), label, week)
    assert state.ratings[("message", UUID(int=1))] == standing(
        [("convincing", w1), ("convincing", w2)]
    )
    apply_trust(state, "message", UUID(int=1), "not_convincing", w3)
    assert state.trust == {("answer", w3): (0, 0, 1)}


def test_undoing_a_trust_rating_restores_the_rating_it_replaced() -> None:
    w1, w2 = date(2026, 12, 7), date(2026, 12, 14)
    state = FeedbackState()
    apply_trust(state, "suggestion", UUID(int=2), "partial", w1)
    before = state.copy()
    apply_trust(state, "suggestion", UUID(int=2), "not_convincing", w2)
    assert set_trust(state, "suggestion", UUID(int=2), ("partial", w1))
    assert state.trust == before.trust and state.ratings == before.ratings
    assert set_trust(state, "suggestion", UUID(int=2), None)
    assert state.trust == {} and state.ratings == {}


def test_a_log_with_undos_rebuilds_to_the_state_built_event_by_event() -> None:
    """TC-4.17-05 with undo: undoing the current rating of a target (as the API allows) and
    replaying the log without the undone ratings give the same state."""
    rng = random.Random(11)  # noqa: S311 - a fixed test sequence
    answers = [UUID(int=600 + i) for i in range(4)]
    refs = [UUID(int=700 + i) for i in range(3)]
    items = {ref: CitedItem(f"item:{ref.int % 2}", "source:s") for ref in refs}
    vectors = {a: [1.0, 0.1 * i] for i, a in enumerate(answers)}
    log: list[tuple[int, UUID, UUID, str]] = []  # (event, answer, ref, label)
    undone: set[int] = set()
    live = FeedbackState()
    for event in range(80):
        answer, ref = rng.choice(answers), rng.choice(refs)
        current = [e for e in log if e[1:3] == (answer, ref) and e[0] not in undone]
        sid = assign_signature(live, USER, answer, fixed(vectors[answer]))
        if current and rng.random() < 0.3:  # undo the target's current rating
            undone.add(current[-1][0])
            restored = current[-2][3] if len(current) > 1 else None
            set_relevance(live, sid, answer, ref, restored, items[ref])
            continue
        label = rng.choice(["relevant", "not_relevant"])
        log.append((event, answer, ref, label))
        apply_relevance(live, sid, answer, ref, label, items[ref])
    rebuilt = FeedbackState()
    for event, answer, ref, label in log:
        sid = assign_signature(rebuilt, USER, answer, fixed(vectors[answer]))
        if event not in undone:
            apply_relevance(rebuilt, sid, answer, ref, label, items[ref])
    assert undone and compare(live, rebuilt).mismatches == 0


# --- suggestion acceptance statistics (REQ-4.17-06) ----------------------------------------------


def test_acceptance_counts_the_latest_outcome_per_suggestion_by_rule_and_week() -> None:
    w1, w2 = date(2026, 12, 7), date(2026, 12, 14)
    state = FeedbackState()
    a, b, c = UUID(int=1), UUID(int=2), UUID(int=3)
    assert apply_outcome(state, a, "meeting_prep_due", "accept", w1)
    assert apply_outcome(state, b, "meeting_prep_due", "snooze", w1)
    assert not apply_outcome(state, b, "meeting_prep_due", "snooze", w2)  # a repeat
    assert apply_outcome(state, b, "meeting_prep_due", "accept", w2)  # a change of mind
    assert apply_outcome(state, c, "deadline_at_risk", "dismiss", w2)
    assert state.acceptance == {
        ("meeting_prep_due", w1): (1, 0, 0),
        ("meeting_prep_due", w2): (1, 0, 0),
        ("deadline_at_risk", w2): (0, 0, 1),
    }
    assert acceptance_rate(0, 0, 0) == 0.5
    assert acceptance_rates(state.acceptance) == {
        "deadline_at_risk": pytest.approx(1 / 3),
        "meeting_prep_due": pytest.approx(3 / 4),
    }
    with pytest.raises(ValueError, match="outcome"):
        apply_outcome(state, a, "meeting_prep_due", "convincing", w2)


def test_acceptance_is_compared_and_never_touches_weights_or_trust() -> None:
    state = FeedbackState()
    sid = assign_signature(state, USER, UUID(int=10), fixed([1.0, 0.0]))
    apply_relevance(state, sid, UUID(int=10), UUID(int=20), "relevant", DOC)
    apply_trust(state, "suggestion", UUID(int=5), "convincing", date(2026, 12, 7))
    before = state.copy()
    apply_outcome(state, UUID(int=5), "commitment_due", "dismiss", date(2026, 12, 7))
    assert state.weights == before.weights and state.trust == before.trust
    assert state.signatures == before.signatures
    diff = compare(before, state)
    assert diff.tables == {"suggestion_acceptance": 1} and diff.missing == 1


def test_a_rating_stays_with_the_version_rated() -> None:
    """G6 (E15): two versions of one document are two items; an event has no version."""
    doc, v1, v2, chunk = UUID(int=1), UUID(int=11), UUID(int=12), UUID(int=21)
    assert item_key("chunk", chunk, doc, v1) == f"item:{doc}@{v1}"
    assert item_key("chunk", chunk, doc, v1) != item_key("chunk", chunk, doc, v2)
    assert item_key("fact_version", UUID(int=31), doc, v1) == item_key("chunk", chunk, doc, v1)
    assert item_key("calendar_event", UUID(int=41), doc) == f"item:{doc}"
    assert item_key("chunk", chunk, None) == f"chunk:{chunk}"
