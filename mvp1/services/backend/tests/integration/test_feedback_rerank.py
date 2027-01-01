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
* Suggestion outcomes (accept or reject) count in the acceptance statistics per rule, which the
  nightly rebuild recomputes and compares like the weights and trust, and repairs (TC-4.17-05).
* Deleting the conversation rebuilds the rest: no example question or rating of it is left.
* A relevance or convincing rating can be undone within ten minutes: the superseded rating (or
  none) counts again, the weights or trust move back, a repeat is idempotent, and the rebuild
  from the log agrees; later, or for a rating already replaced, undo is refused.
* The reranker adds well under 300 ms with the stub embedder and a large feedback history.
"""

import statistics
import time
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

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
    acceptance_summary,
    embedder_questions,
    load_state,
    rebuild_and_compare,
    save,
    trust_summary,
)
from autonoetic.ingestion.service import add_version
from autonoetic.retrieval.retrievers import Candidate
from tests.integration.helpers import PASSWORD, Tenant, owner_rows
from tests.integration.test_answers import (  # noqa: F401 - fixtures
    Answers,
    answers,
    ask,
    chat,
)
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    MIDTERM,
    OUTLINE,
    OUTLINE_V2,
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


def test_a_rating_of_an_earlier_version_does_not_demote_the_new_version(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """G6 (E15): "not relevant" on version 1 of the outline stays with version 1. Version 2,
    which holds the changed date, is not demoted for a similar question."""
    setup(pipe, tenant, script, answers)
    asked = [ask(chat, QUESTION)[1] for _ in range(3)]
    ref = asked[0]["citations"][0]["evidence_ref"]
    marked = item_of(pipe, asked[0]["citations"][0]["evidence_kind"], ref)
    assert marked is not None
    for i, answer in enumerate(asked):
        rate(chat, f"k-old-{i}", answer, ref, "not_relevant")
    script.on(
        "21 March",
        outline_draft(MIDTERM.replace("14 March", "21 March"), "Saturday 21 March 2026, 09:00"),
    )
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        marked,
        OUTLINE_V2.encode(),
        "outline.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()

    rows = owner_rows(
        pipe.db,
        "SELECT c.id, v.version_no FROM chunks c JOIN document_versions v"
        " ON v.id = c.document_version_id WHERE v.source_item_id = :i ORDER BY v.version_no",
        i=marked,
    )
    by_version: dict[int, list[UUID]] = {}
    for chunk, version_no in rows:
        by_version.setdefault(version_no, []).append(chunk)
    assert by_version.get(2)
    candidates = [
        Candidate("chunk", chunk, "keyword", n + 1, 0.1, source_item_id=marked)
        for n, chunk in enumerate([*by_version.get(1, []), *by_version[2]])
    ]
    vector = pipe.embedder.embed([SIMILAR])[0]
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        out, _ = rerank(session, tenant.user_id, candidates, vector, pipe.embedder.model_version)
    demoted = {c.id for c in out if "feedback" in c.meta}
    assert not demoted & set(by_version[2])  # the new version keeps its fused score
    assert {ref_id for ref_id in demoted} <= set(by_version.get(1, []))
    # The weight rows name the rated version, never the item as a whole.
    assert all("@" in r[2] for r in weights(pipe, tenant) if r[2].startswith(f"item:{marked}"))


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
    # Ratings are kept per version (``item:<id>@<version>``), so match the item's every key.
    assert not any(r[2].startswith(f"item:{strong}") for r in weights(pipe, tenant))
    for other in cited_items - {strong}:
        assert any(r[2].startswith(f"item:{other}") for r in weights(pipe, tenant))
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
        len(live.signatures)
        + len(live.examples)
        + len(live.weights)
        + len(live.trust)
        + len(live.acceptance)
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
    dimensions and 6000 weight rows; p95 of the reranker alone (wall clock, as TC-PERF-07 has
    it) over 100 packages of 10 items, after 10 untimed ones warm the connection and caches.

    The wall clock depends on what else the machine runs. CI runs the integration suite
    serially on its own runner. M3-26 measured 344 ms locally with other heavy suites running
    in parallel on the same machine, and 81 ms alone. The reranker's reads are also counted:
    at most three statements a package, whatever the load (``rerank``'s docstring)."""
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
    statements: list[str] = []

    def counted(*args: Any) -> None:
        statements.append(args[2])

    warm_up = 10
    for k in range(warm_up + 100):
        query = embedder.embed([questions[(k * 7) % 300].replace("When is", "What is")])[0]
        with tenant_transaction(pipe.db.app, tenant.user_id) as session:
            connection = session.connection()
            event.listen(connection, "before_cursor_execute", counted)
            statements.clear()
            started = time.perf_counter()
            out, info = rerank(session, tenant.user_id, candidates, query, embedder.model_version)
            timings.append((time.perf_counter() - started) * 1000)
            event.remove(connection, "before_cursor_execute", counted)
        assert len(out) == 10 and info.signatures >= 1
        assert len(statements) <= 3, statements
    timings = timings[warm_up:]
    p95 = statistics.quantiles(timings, n=20)[-1]
    print(f"PERF-11 reranker: p95 {p95:.1f} ms, median {statistics.median(timings):.1f} ms")
    assert p95 <= 300


# --- undo within ten minutes (MVP2 10 build list) -----------------------------------------------


def undo(client: TestClient, event_id: str, key: str | None = None) -> Any:
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(f"/api/v1/feedback/{event_id}/undo", headers=headers)


def rebuilt_clean(pipe: Pipeline, tenant: Tenant) -> None:
    """The stored rows equal a replay of the feedback log (TC-4.17-05)."""
    embed = embedder_questions(pipe.embedder)
    with tenant_transaction(pipe.db.sync, tenant.user_id) as session:
        diff = rebuild_and_compare(session, tenant.user_id, embed, pipe.clock.now(), repair=False)
    assert diff.mismatches == 0, diff


def test_undo_restores_the_superseded_rating_and_its_weights(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    setup(pipe, tenant, script, answers)
    _, answer = ask(chat, QUESTION)
    ref = answer["citations"][0]["evidence_ref"]
    first = rate(chat, "u-1", answer, ref, "not_relevant")
    assert first["undo_until"] is not None
    stored = weights(pipe, tenant)
    flipped = rate(chat, "u-2", answer, ref, "relevant")
    assert [(r[3], r[4]) for r in weights(pipe, tenant)] == [(1, 0)]

    undone = undo(chat, flipped["id"], "undo-1")
    assert undone.status_code == 200, undone.text
    body = undone.json()
    assert body["feedback_type"] == "undo" and body["handler_status"] == "applied"
    assert body["target_id"] == answer["id"] and body["undo_until"] is None
    result = body["result"]
    assert result["undone_id"] == flipped["id"] and result["restored"] == "not_relevant"
    assert result["weights_changed"] is True and result["item_weight"] == pytest.approx(-1 / 3)
    assert weights(pipe, tenant) == stored  # the weights recomputed from the restored rating
    rebuilt_clean(pipe, tenant)

    # Idempotent: the same request is replayed; another key gets the first undo back.
    replayed = undo(chat, flipped["id"], "undo-1")
    assert replayed.headers["idempotent-replayed"] == "true" and replayed.json() == body
    again = undo(chat, flipped["id"], "undo-2")
    assert again.status_code == 200 and again.json() == {**body, "replayed": True}
    assert weights(pipe, tenant) == stored

    # The superseded rating is current again, so it can be undone too: no rating is left.
    second = undo(chat, first["id"], "undo-3").json()
    assert second["result"]["restored"] is None and second["result"]["item_weight"] == 0
    assert weights(pipe, tenant) == []
    rebuilt_clean(pipe, tenant)
    # A new rating counts as usual afterwards.
    rate(chat, "u-3", answer, ref, "not_relevant")
    assert [(r[3], r[4]) for r in weights(pipe, tenant)] == [(0, 1)]
    rebuilt_clean(pipe, tenant)
    # The undone ratings are kept unchanged (events are immutable); each undo is an event.
    rows = owner_rows(
        pipe.db,
        "SELECT feedback_type, count(*) FROM feedback_events WHERE user_id = :u"
        " GROUP BY feedback_type ORDER BY feedback_type",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in rows] == [("not_relevant", 2), ("relevant", 1), ("undo", 2)]


def test_undo_is_refused_after_ten_minutes_and_for_a_replaced_rating(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    setup(pipe, tenant, script, answers)
    _, answer = ask(chat, QUESTION)
    ref = answer["citations"][0]["evidence_ref"]
    replaced = rate(chat, "r-1", answer, ref, "not_relevant")
    current = rate(chat, "r-2", answer, ref, "relevant")

    superseded = undo(chat, replaced["id"])
    assert superseded.status_code == 409 and superseded.json()["code"] == "conflict"
    assert "later rating" in superseded.json()["detail"]

    pipe.clock.advance(timedelta(minutes=10))
    within = rate(chat, "r-3", answer, ref, "not_relevant")
    pipe.clock.advance(timedelta(minutes=10))
    assert undo(chat, within["id"]).status_code == 200  # exactly ten minutes: still allowed
    late = undo(chat, current["id"])  # given twenty minutes ago
    assert late.status_code == 409 and late.json()["code"] == "conflict"
    assert "no longer be undone" in late.json()["detail"]
    assert [(r[3], r[4]) for r in weights(pipe, tenant)] == [(1, 0)]
    rebuilt_clean(pipe, tenant)

    # Only relevance and convincing ratings: not an undo itself, nor an unknown ID.
    whole = feedback(
        chat, "w-1", target_type="message", target_id=answer["id"], feedback_type="relevant"
    ).json()
    undone = undo(chat, whole["id"]).json()
    assert undone["result"] == {"undone_id": whole["id"], "restored": None}  # stored only
    refused = undo(chat, undone["id"])
    assert refused.status_code == 422 and refused.json()["code"] == "validation_failed"
    assert undo(chat, str(uuid4())).status_code == 404


def test_undo_of_a_convincing_rating_restores_trust_and_the_rebuild_agrees(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    setup(pipe, tenant, script, answers)
    _, answer = ask(chat, QUESTION)

    def trust(key: str, label: str) -> dict[str, Any]:
        response = feedback(
            chat, key, target_type="message", target_id=answer["id"], feedback_type=label
        )
        assert response.status_code == 200, response.text
        out: dict[str, Any] = response.json()
        return out

    def rows() -> list[tuple[Any, ...]]:
        return [
            tuple(r)
            for r in owner_rows(
                pipe.db,
                "SELECT week, yes, partial, no FROM explanation_trust WHERE user_id = :u"
                " ORDER BY week",
                u=tenant.user_id,
            )
        ]

    first = trust("t-1", "convincing")
    second = trust("t-2", "not_convincing")
    week = rows()[0][0]
    assert rows() == [(week, 0, 0, 1)]
    restored = undo(chat, second["id"]).json()["result"]
    assert restored["restored"] == "convincing" and restored["trust_changed"] is True
    assert restored["trust"] == pytest.approx(2 / 3)
    assert rows() == [(week, 1, 0, 0)]
    rebuilt_clean(pipe, tenant)
    cleared = undo(chat, first["id"]).json()["result"]
    assert cleared["restored"] is None and cleared["trust"] == pytest.approx(0.5)
    assert rows() == []
    rebuilt_clean(pipe, tenant)

    # A repeat in a later week leaves the count where it was, so a change of mind after it
    # moves the count from the first week: the live rows equal the rebuild.
    def next_week() -> None:
        pipe.clock.advance(timedelta(days=7))
        login = chat.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
        assert login.status_code == 204

    trust("t-3", "convincing")
    next_week()
    assert trust("t-4", "convincing")["result"]["trust_changed"] is False
    next_week()
    trust("t-5", "not_convincing")
    assert [r[1:] for r in rows()] == [(0, 0, 1)] and rows()[0][0] > week
    rebuilt_clean(pipe, tenant)


# --- acceptance statistics (TC-4.17-05) ---------------------------------------------------------


def card(pipe: Pipeline, tenant: Tenant, rule: str) -> str:
    """A shown suggestion of the tenant's, written directly."""
    with pipe.db.owner.begin() as conn:
        suggestion = conn.execute(
            text(
                "INSERT INTO suggestions (id, user_id, auth_session_id, rule, topic_key,"
                " state_hash, title, body, why_now, score, components, status, due_at,"
                " delivered_at, updated_at) VALUES (gen_random_uuid(), :u, gen_random_uuid(),"
                " :r, gen_random_uuid()::text, 'sha256:x', 'A card', 'A card', 'Why now: soon.',"
                " 0.7, '{}'::jsonb, 'shown', :n, :n, :n) RETURNING id"
            ),
            {"u": tenant.user_id, "r": rule, "n": pipe.clock.now()},
        ).scalar_one()
    return str(suggestion)


def acceptance(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in owner_rows(
            pipe.db,
            "SELECT rule, accepted, rejected, dismissed FROM suggestion_acceptance"
            " WHERE user_id = :u ORDER BY rule, week",
            u=tenant.user_id,
        )
    ]


def test_acceptance_statistics_are_counted_and_rebuilt_nightly(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """REQ-4.17-06 / TC-4.17-05: acceptance statistics are rebuilt from the feedback events
    nightly and compared with the live rows, like the weights and trust; drift is repaired.
    Outcomes never move a weight or trust, and a snooze is timing feedback, never an outcome
    of acceptance (REQ-4.17-03, MVP3 M3-15)."""
    prep = [card(pipe, tenant, "meeting_prep_due") for _ in range(3)]
    due = card(pipe, tenant, "deadline_at_risk")

    def outcome(key: str, suggestion: str, kind: str, **extra: Any) -> None:
        response = feedback(
            chat, key, target_type="suggestion", target_id=suggestion, feedback_type=kind, **extra
        )
        assert response.status_code == 200, response.text

    outcome("o-1", prep[0], "accept")
    outcome("o-2", prep[1], "snooze")
    outcome("o-3", prep[1], "accept")  # a change of mind: the latest outcome counts
    outcome("o-4", prep[2], "dismiss", reason="not_relevant")
    outcome("o-5", due, "reject", reason="not_relevant")
    outcome("o-6", due, "reject")  # a repeat changes nothing
    assert acceptance(pipe, tenant) == [
        ("deadline_at_risk", 0, 1, 0),
        ("meeting_prep_due", 2, 0, 1),
    ]
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        summary = acceptance_summary(session, tenant.user_id)
    assert summary["meeting_prep_due"]["rate"] == pytest.approx((2 + 1) / (3 + 2))
    assert summary["deadline_at_risk"]["rate"] == pytest.approx(1 / 3)
    timing = owner_rows(
        pipe.db,
        "SELECT rule, snoozed FROM timing_feedback_stats WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in timing] == [("meeting_prep_due", 1)]  # o-2, in timing only
    assert weights(pipe, tenant) == []
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM explanation_trust WHERE user_id = :u", u=tenant.user_id
    ) == [(0,)]

    embed = embedder_questions(pipe.embedder)
    with tenant_transaction(pipe.db.sync, tenant.user_id) as session:
        diff = rebuild_and_compare(session, tenant.user_id, embed, pipe.clock.now(), repair=False)
    assert diff.mismatches == 0 and diff.checked == 3  # two acceptance rows, one timing row

    reconciler = FeedbackReconciler(pipe.db.sync, pipe.embedder)
    clean = reconciler.reconcile(tenant.user_id, pipe.clock.now())
    assert clean.drift == 0.0 and clean.checked == 3
    with pipe.db.owner.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE suggestion_acceptance SET accepted = accepted + 3 WHERE user_id = %(u)s"
            " AND rule = 'meeting_prep_due'",
            {"u": tenant.user_id},
        )
        conn.exec_driver_sql(
            "INSERT INTO suggestion_acceptance (user_id, rule, week, accepted, rejected,"
            " dismissed, updated_at) VALUES (%(u)s, 'commitment_due', DATE '2026-11-30', 1, 0,"
            " 0, now())",
            {"u": tenant.user_id},
        )
    found = reconciler.reconcile(tenant.user_id, pipe.clock.now() + timedelta(days=1))
    assert (found.stale, found.missing, found.orphaned, found.repaired) == (1, 0, 1, 2)
    assert found.drift > 0
    assert acceptance(pipe, tenant) == [
        ("deadline_at_risk", 0, 1, 0),
        ("meeting_prep_due", 2, 0, 1),
    ]


def test_the_trust_endpoint_reads_the_users_own_aggregates_in_words_and_numbers(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """REQ-4.17-09: GET /feedback/trust gives the trust per explanation type with its counts
    and weekly trend, read-only (reading changes nothing)."""
    setup(pipe, tenant, script, answers)
    empty = chat.get("/api/v1/feedback/trust")
    assert empty.status_code == 200, empty.text
    assert [
        (t["explanation_type"], t["trust"], t["ratings"], t["weeks"])
        for t in empty.json()["explanation_types"]
    ] == [("answer", 0.5, 0, []), ("suggestion", 0.5, 0, [])]

    asked = [ask(chat, QUESTION)[1] for _ in range(3)]
    for i, (answer, label) in enumerate(
        zip(asked, ("convincing", "partial", "not_convincing"), strict=True)
    ):
        feedback(chat, f"t-{i}", target_type="message", target_id=answer["id"], feedback_type=label)
    prep = card(pipe, tenant, "meeting_prep_due")
    feedback(chat, "t-s", target_type="suggestion", target_id=prep, feedback_type="convincing")
    stored = owner_rows(
        pipe.db,
        "SELECT * FROM explanation_trust WHERE user_id = :u ORDER BY explanation_type",
        u=tenant.user_id,
    )

    body = chat.get("/api/v1/feedback/trust").json()
    answer, suggestion = body["explanation_types"]
    assert answer["explanation_type"] == "answer"
    assert answer["trust"] == pytest.approx((1 + 0.5 + 1) / (3 + 2))
    assert (
        answer["ratings"],
        answer["convincing"],
        answer["partial"],
        answer["not_convincing"],
    ) == (
        3,
        1,
        1,
        1,
    )
    [week] = answer["weeks"]
    assert week["ratings"] == 3 and week["trust"] == answer["trust"]
    assert suggestion["trust"] == pytest.approx(2 / 3) and suggestion["ratings"] == 1
    assert (
        owner_rows(
            pipe.db,
            "SELECT * FROM explanation_trust WHERE user_id = :u ORDER BY explanation_type",
            u=tenant.user_id,
        )
        == stored
    )
