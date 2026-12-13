"""MVP2 10: relevance feedback reranking on PostgreSQL through the API (REQ-4.17-06, REQ-4.17-08,
PERF-11; TC-4.17-04, TC-4.17-05).

* Rating a cited item updates the weights of the question's signature at once; a repeat (the
  same Idempotency-Key, or another key with the same rating) changes nothing; the latest
  rating wins.
* Three "not relevant" ratings of one document demote its items by the bounded factor for a
  similar question, so the other document moves up (QA case 2); the answer run records the
  reranker's time.
* Feedback never changes eligibility: a deleted document with a strong positive weight stays
  out of the package, and the reranker only ever reorders what it is given.
* The nightly rebuild-and-compare finds the stored rows equal to a replay of the feedback log,
  and finds and repairs a tampered row (TC-4.17-05).
* "Not convincing" leaves signatures and weights exactly as they were and counts in the trust
  aggregate per explanation type (QA case 3; REQ-4.17-09).
* Deleting the conversation rebuilds the rest: no example question or rating of it is left.
* The reranker adds well under 300 ms with the stub embedder and a large feedback history.
"""

import statistics
import time
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.feedback.model import (
    HOP_COSINE,
    FeedbackState,
    Signature,
    beta,
    multiplier,
    unit,
)
from autonoetic.feedback.rerank import rerank
from autonoetic.feedback.store import (
    FeedbackReconciler,
    embedder_questions,
    load_state,
    rebuild_and_compare,
    save,
    trust_summary,
)
from autonoetic.retrieval.retrievers import Candidate
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_answers import (  # noqa: F401 - fixtures
    Answers,
    answers,
    ask,
    chat,
)
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    OUTLINE,
    Script,
    outline_draft,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

QUESTION = "When is the CS-401 midterm exam?"
SIMILAR = "When is the CS-401 midterm exam scheduled?"
NOTICE = (
    "Exam office notice\n\n"
    "Reminder: the midterm exam for CS-401 is on Saturday 14 March 2026 at 09:00 in Hall B."
)


def feedback(client: TestClient, key: str, **body: Any) -> Any:
    return client.post("/api/v1/feedback", json=body, headers={"Idempotency-Key": key})


def rate(client: TestClient, key: str, answer: dict[str, Any], ref: str, label: str) -> Any:
    response = feedback(
        client,
        key,
        target_type="citation",
        target_id=answer["id"],
        citation_ref=ref,
        feedback_type=label,
    )
    assert response.status_code == 200, response.text
    return response.json()


def weights(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in owner_rows(
            pipe.db,
            "SELECT signature_id, scope, item_key, pos, neg FROM retrieval_feedback_weights"
            " WHERE user_id = :u ORDER BY signature_id, scope, item_key",
            u=tenant.user_id,
        )
    ]


def setup(pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers) -> tuple[UUID, UUID]:
    script.on("CS-401 Machine Learning", outline_draft())
    outline = upload(pipe, tenant, OUTLINE, "outline.txt")
    notice = upload(pipe, tenant, NOTICE, "notice.txt")
    answers.on(
        "When is the CS-401 midterm",
        {"claims": [{"text": "It is on Saturday 14 March 2026.", "cite": "14 March"}]},
    )
    return outline, notice


def item_of(pipe: Pipeline, kind: str, ref: str) -> UUID | None:
    """The source item a retrieved chunk or fact version came from."""
    sql = (
        "SELECT v.source_item_id FROM chunks c JOIN document_versions v"
        " ON v.id = c.document_version_id WHERE c.id = :r"
        if kind == "chunk"
        else "SELECT e.source_item_id FROM fact_version_evidence fe"
        " JOIN evidence e ON e.id = fe.evidence_id WHERE fe.fact_version_id = :r LIMIT 1"
    )
    rows = owner_rows(pipe.db, sql, r=ref)
    return rows[0][0] if rows else None


def test_citation_feedback_updates_weights_once_and_the_latest_rating_wins(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    setup(pipe, tenant, script, answers)
    _, answer = ask(chat, QUESTION)
    ref = answer["citations"][0]["evidence_ref"]

    first = rate(chat, "k-1", answer, ref, "not_relevant")
    assert first["handler_status"] == "applied"
    assert first["result"]["weights_changed"] is True
    assert first["result"]["item_weight"] == pytest.approx(-1 / 3)
    signature = first["result"]["query_signature_id"]
    stored = weights(pipe, tenant)
    assert [(r[1], r[3], r[4]) for r in stored] == [("item", 0, 1)]  # uploads: no source scope

    # The same request again is replayed; the same rating under another key changes nothing.
    replayed = feedback(
        chat,
        "k-1",
        target_type="citation",
        target_id=answer["id"],
        citation_ref=ref,
        feedback_type="not_relevant",
    )
    assert replayed.headers["idempotent-replayed"] == "true" and replayed.json() == first
    again = rate(chat, "k-2", answer, ref, "not_relevant")
    assert again["result"]["weights_changed"] is False
    assert weights(pipe, tenant) == stored
    # Changing the rating moves the count.
    flipped = rate(chat, "k-3", answer, ref, "relevant")
    assert flipped["result"]["query_signature_id"] == signature
    assert flipped["result"]["item_weight"] == pytest.approx(1 / 3)
    assert [(r[3], r[4]) for r in weights(pipe, tenant)] == [(1, 0)]
    assert owner_rows(
        pipe.db,
        "SELECT example_count FROM query_signatures WHERE user_id = :u",
        u=tenant.user_id,
    ) == [(1,)]
    events = owner_rows(
        pipe.db,
        "SELECT count(*) FROM feedback_events WHERE user_id = :u AND target_type = 'citation'",
        u=tenant.user_id,
    )
    assert events == [(3,)]  # the replay stored nothing


def test_not_relevant_three_times_demotes_a_document_for_a_similar_question(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """QA case 2 / TC-4.17-04: the cited document's items are demoted (bounded, never dropped)
    and the other document moves up; the answer is still the same, cited value."""
    _, notice = setup(pipe, tenant, script, answers)
    asked = [ask(chat, QUESTION)[1] for _ in range(3)]
    ref = asked[0]["citations"][0]["evidence_ref"]
    kind = asked[0]["citations"][0]["evidence_kind"]
    assert all(a["citations"][0]["evidence_ref"] == ref for a in asked)
    marked = item_of(pipe, kind, ref)
    assert marked is not None and marked != notice
    before = [(r["kind"], r["id"]) for r in asked[0]["trace"]["retrieved"]]
    assert "rerank" not in asked[0]["trace"]  # no feedback yet: nothing moved

    for i, answer in enumerate(asked):
        rate(chat, f"k-neg-{i}", answer, ref, "not_relevant")
    _, later = ask(chat, SIMILAR)

    retrieved = later["trace"]["retrieved"]
    assert {(r["kind"], r["id"]) for r in retrieved} == set(before)  # the same items
    info = later["trace"]["rerank"]
    assert info["adjusted"] >= 1 and info["similarity"] >= HOP_COSINE
    sources = [item_of(pipe, r["kind"], r["id"]) for r in retrieved]
    earlier = [item_of(pipe, k, i) for k, i in before]
    # Every item of the marked document is demoted by the same bounded factor (similarity x
    # the weight of 3 "not relevant", at alpha 0.3); the other document's chunk is not.
    factor = multiplier(info["similarity"] * beta(0, 3))
    fused = {r["id"]: r["score"] for r in asked[0]["trace"]["retrieved"]}
    for r, source in zip(retrieved, sources, strict=True):
        expected = fused[r["id"]] * (factor if source == marked else 1.0)
        assert r["score"] == pytest.approx(expected, abs=2e-6)
    assert sources.index(notice) < earlier.index(notice)  # the other document moved up
    marked_facts = [i for i, r in enumerate(retrieved) if r["kind"] == "fact_version"]
    assert marked_facts and min(marked_facts) > sources.index(notice)
    assert later["status"] == "answered"  # correctness unchanged: the same value, cited
    assert "14 March" in later["content"]
    retrieve = later["run"]["steps"][0]
    assert retrieve["name"] == "retrieve" and 0 <= retrieve["rerank_ms"] < 300


def test_feedback_never_makes_an_ineligible_item_eligible(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    outline, notice = setup(pipe, tenant, script, answers)
    asked = [ask(chat, QUESTION)[1] for _ in range(3)]
    for i, answer in enumerate(asked):
        for citation in answer["citations"]:
            rate(
                chat,
                f"k-pos-{i}-{citation['evidence_ref']}",
                answer,
                citation["evidence_ref"],
                "relevant",
            )
    cited_items = {
        item_of(pipe, c["evidence_kind"], c["evidence_ref"]) for a in asked for c in a["citations"]
    }
    strong = next(iter(cited_items))
    assert strong is not None
    request_document_deletion(pipe.db.app, pipe.ctx(tenant), strong, now=pipe.clock.now())
    pipe.drain()

    _, later = ask(chat, QUESTION)
    assert all(item_of(pipe, r["kind"], r["id"]) != strong for r in later["trace"]["retrieved"])
    # Deleting the document also drops the weights keyed by it (E12: no residue), and the
    # other document's weights stay.
    assert not any(r[2] == f"item:{strong}" for r in weights(pipe, tenant))
    for other in cited_items - {strong}:
        assert any(r[2] == f"item:{other}" for r in weights(pipe, tenant))
    assert later["trace"]["retrieved"]  # the other document still answers
    assert {outline, notice} >= cited_items


def test_the_reranker_only_reorders_what_it_is_given(pipe: Pipeline, tenant: Tenant) -> None:
    """A weight for an item that is not a candidate (not eligible) never adds it."""
    sid = UUID(int=7)
    vector = unit([1.0] + [0.0] * (pipe.embedder.dimension - 1))
    outside = UUID(int=99)
    candidates = [
        Candidate("chunk", UUID(int=i), "keyword", i, round(1 / (60 + i), 6)) for i in range(1, 4)
    ]
    state = FeedbackState(
        signatures={sid: Signature(pipe.embedder.model_version, vector, 1)},
        weights={
            (sid, "item", f"chunk:{outside}"): (50, 0),
            (sid, "item", f"chunk:{UUID(int=1)}"): (0, 50),
        },
    )
    now = pipe.clock.now()
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        save(session, tenant.user_id, FeedbackState(), state, now)
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        out, info = rerank(session, tenant.user_id, candidates, vector, pipe.embedder.model_version)
    assert {c.id for c in out} == {c.id for c in candidates} and outside not in {c.id for c in out}
    assert [c.id for c in out][-1] == UUID(int=1) and info.adjusted == 1
    assert info.signature_id == sid and info.similarity == pytest.approx(1.0)


def test_nightly_rebuild_equals_the_stored_weights_and_repairs_drift(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """TC-4.17-05: weights rebuilt from feedback_events match the live ones; a mismatch is
    logged, recorded as drift and repaired."""
    setup(pipe, tenant, script, answers)
    answers.on(
        "Who teaches CS-401",
        {"claims": [{"text": "Dr. Ayesha Malik teaches it.", "cite": "Ayesha"}]},
    )
    one, two = ask(chat, QUESTION)[1], ask(chat, SIMILAR)[1]
    three = ask(chat, "Who teaches CS-401 Machine Learning?")[1]
    for answer, label in ((one, "not_relevant"), (two, "not_relevant"), (three, "relevant")):
        for citation in answer["citations"]:
            rate(
                chat,
                f"{answer['id']}-{citation['evidence_ref']}",
                answer,
                citation["evidence_ref"],
                label,
            )
    # Trust ratings are rebuilt and compared too (a change of mind included).
    for key, label in (("c-1", "convincing"), ("c-2", "partial")):
        feedback(chat, key, target_type="message", target_id=two["id"], feedback_type=label)
    # A toggle, a toggle back and a duplicate under another key.
    ref = one["citations"][0]["evidence_ref"]
    rate(chat, "t-1", one, ref, "relevant")
    rate(chat, "t-2", one, ref, "not_relevant")
    rate(chat, "t-3", one, ref, "not_relevant")
    assert (
        owner_rows(
            pipe.db, "SELECT count(*) FROM query_signatures WHERE user_id = :u", u=tenant.user_id
        )[0][0]
        >= 2
    )

    embed = embedder_questions(pipe.embedder)
    with tenant_transaction(pipe.db.sync, tenant.user_id) as session:
        live = load_state(session, tenant.user_id)
        diff = rebuild_and_compare(session, tenant.user_id, embed, pipe.clock.now(), repair=False)
    assert diff.mismatches == 0
    assert live.trust and diff.checked == (
        len(live.signatures) + len(live.examples) + len(live.weights) + len(live.trust)
    )

    # The nightly job: clean, then a tampered weight is found, logged as drift and repaired.
    reconciler = FeedbackReconciler(pipe.db.sync, pipe.embedder)
    clean = reconciler.reconcile(tenant.user_id, pipe.clock.now())
    assert clean.drift == 0.0 and clean.checked == diff.checked
    with pipe.db.owner.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE retrieval_feedback_weights SET pos = pos + 5 WHERE user_id = %(u)s"
            " AND ctid = (SELECT ctid FROM retrieval_feedback_weights WHERE user_id = %(u)s"
            " LIMIT 1)",
            {"u": tenant.user_id},
        )
    tampered = weights(pipe, tenant)
    found = reconciler.reconcile(tenant.user_id, pipe.clock.now() + timedelta(days=1))
    assert (found.stale, found.missing, found.orphaned, found.repaired) == (1, 0, 0, 1)
    assert found.drift > 0 and weights(pipe, tenant) != tampered
    with tenant_transaction(pipe.db.sync, tenant.user_id) as session:
        assert load_state(session, tenant.user_id).weights == live.weights
    runs = owner_rows(
        pipe.db,
        "SELECT store, stale FROM reconciliation_runs WHERE user_id = :u ORDER BY started_at",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in runs] == [("feedback", 0), ("feedback", 1)]


def test_deleting_the_conversation_leaves_no_example_of_its_question(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    setup(pipe, tenant, script, answers)
    kept, gone = ask(chat, QUESTION)[1], ask(chat, QUESTION)[1]
    for key, answer in (("kept", kept), ("gone", gone)):
        rate(chat, key, answer, answer["citations"][0]["evidence_ref"], "not_relevant")
    trusted = feedback(
        chat, "trust-gone", target_type="message", target_id=gone["id"], feedback_type="convincing"
    )
    assert trusted.json()["result"]["trust_changed"] is True
    assert [r[3:] for r in weights(pipe, tenant)] == [(0, 2)]
    session_id = owner_rows(
        pipe.db, "SELECT session_id FROM chat_messages WHERE id = :m", m=gone["id"]
    )[0][0]

    assert chat.delete(f"/api/v1/chat/sessions/{session_id}").status_code == 204

    examples = owner_rows(
        pipe.db,
        "SELECT message_id FROM query_signature_examples WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert [r[0] for r in examples] == [UUID(kept["id"])]
    assert [r[3:] for r in weights(pipe, tenant)] == [(0, 1)]  # as if it was never rated
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM explanation_trust WHERE user_id = :u", u=tenant.user_id
    ) == [(0,)]
    report = owner_rows(
        pipe.db,
        "SELECT status, report FROM deletion_requests WHERE target = :t",
        t=str(session_id),
    )[0]
    assert report[0] == "completed"
    embed = embedder_questions(pipe.embedder)
    with tenant_transaction(pipe.db.sync, tenant.user_id) as session:
        diff = rebuild_and_compare(session, tenant.user_id, embed, pipe.clock.now(), repair=False)
    assert diff.mismatches == 0


def test_not_convincing_leaves_weights_unchanged_and_counts_in_trust(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """Main plan QA case 3 / TC-4.17-02 for trust: a convincing rating changes only the trust
    aggregate (REQ-4.17-09), never a signature or a weight; a repeat changes nothing."""
    setup(pipe, tenant, script, answers)
    _, answer = ask(chat, QUESTION)
    rate(chat, "rel", answer, answer["citations"][0]["evidence_ref"], "not_relevant")
    snapshot = (
        "SELECT id, model_version, centroid, example_count FROM query_signatures WHERE user_id = :u"
    )
    signatures, stored = owner_rows(pipe.db, snapshot, u=tenant.user_id), weights(pipe, tenant)

    def trust(key: str, label: str) -> dict[str, Any]:
        response = feedback(
            chat, key, target_type="message", target_id=answer["id"], feedback_type=label
        )
        assert response.status_code == 200 and response.json()["handler_status"] == "applied"
        result: dict[str, Any] = response.json()["result"]
        return result

    first = trust("t-1", "not_convincing")
    assert first == {
        "explanation_type": "answer",
        "trust_changed": True,
        "trust": pytest.approx(1 / 3, abs=1e-6),
    }
    assert trust("t-2", "not_convincing")["trust_changed"] is False  # duplicate: idempotent
    assert trust("t-3", "partial")["trust"] == pytest.approx(0.5)
    assert owner_rows(pipe.db, snapshot, u=tenant.user_id) == signatures
    assert weights(pipe, tenant) == stored  # retrieval weights unchanged
    rows = owner_rows(
        pipe.db,
        "SELECT explanation_type, yes, partial, no FROM explanation_trust WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in rows] == [("answer", 0, 1, 0)]
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        summary = trust_summary(session, tenant.user_id)
    assert summary["answer"]["trust"] == pytest.approx(0.5) and summary["answer"]["ratings"] == 1
    assert [w["ratings"] for w in summary["answer"]["weeks"]] == [1]
    # The answer's ranking for the same question is what the relevance rating alone made it.
    _, again = ask(chat, QUESTION)
    assert again["trace"]["rerank"]["adjusted"] >= 1


def test_the_reranker_adds_well_under_300_ms(pipe: Pipeline, tenant: Tenant) -> None:
    """PERF-11 / TC-PERF-07 with the stub embedder: 300 signatures of the stub's 256
    dimensions and 6000 weight rows; p95 of the reranker over 30 packages of 10 items."""
    embedder = pipe.embedder
    questions = [f"When is the deadline for project {i} milestone {i % 7}?" for i in range(300)]
    vectors = embedder.embed(questions)
    candidates = [
        Candidate("chunk", UUID(int=1000 + i), "keyword", i + 1, round(1 / (61 + i), 6))
        for i in range(10)
    ]
    state = FeedbackState()
    for i, vector in enumerate(vectors):
        sid = UUID(int=10_000 + i)
        state.signatures[sid] = Signature(embedder.model_version, unit(vector), 1 + i % 3)
        for j in range(20):
            key = f"chunk:{UUID(int=1000 + j)}" if j < 10 else f"item:{UUID(int=5000 + i * 20 + j)}"
            state.weights[(sid, "item", key)] = (j % 3, (j + i) % 4 or 1)
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        save(session, tenant.user_id, FeedbackState(), state, pipe.clock.now())

    timings = []
    for k in range(30):
        query = embedder.embed([questions[(k * 7) % 300].replace("When is", "What is")])[0]
        with tenant_transaction(pipe.db.app, tenant.user_id) as session:
            started = time.perf_counter()
            out, info = rerank(session, tenant.user_id, candidates, query, embedder.model_version)
            timings.append((time.perf_counter() - started) * 1000)
        assert len(out) == 10 and info.signatures >= 1
    p95 = statistics.quantiles(timings, n=20)[-1]
    print(f"PERF-11 reranker: p95 {p95:.1f} ms, median {statistics.median(timings):.1f} ms")
    assert p95 <= 300
