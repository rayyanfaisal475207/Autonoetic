"""MVP1 6: grounded answers end to end (upload → extraction → retrieval → answer with citations).

The model is the gateway's stub with scripted responders: one for extraction (as in the memory
tests) and one that answers by citing the evidence label whose text contains a given value.
"""

import dataclasses
import json
import re
from collections.abc import Iterator, Sequence
from typing import Any

import pytest
from autonoetic_contracts.enums import DataClass
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.answers.service import (
    AnswerDeps,
    AnswerOptions,
    Condition,
    answer_question,
    answer_run,
)
from autonoetic.api.app import create_app
from autonoetic.config import Settings
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.service import add_version
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message, ModelRoute, ProviderError
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from tests.integration.helpers import PASSWORD, Tenant, owner_rows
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
LABEL = re.compile(r"^\[(E\d+)\] (.*)$", re.M)


class Answers:
    """Answers questions by citing the evidence that contains the scripted value."""

    def __init__(self) -> None:
        self.rules: list[tuple[str, list[dict[str, Any]]]] = []
        self.calls: list[list[Message]] = []

    def on(self, question_part: str, *drafts: dict[str, Any]) -> None:
        self.rules.insert(0, (question_part, list(drafts)))

    @staticmethod
    def question_message(messages: Sequence[Message]) -> str:
        return next(m.content for m in messages if m.role == "user")

    def evidence(self, messages: Sequence[Message]) -> dict[str, str]:
        body = self.question_message(messages)
        blocks = re.split(
            r"\n\n(?=\[E\d+\])", body.split("<evidence>\n", 1)[1].rsplit("\n</evidence>", 1)[0]
        )
        out = {}
        for block in blocks:
            match = re.match(r"\[(E\d+)\]", block)
            if match:
                out[match.group(1)] = block
        return out

    def __call__(self, model: str, messages: Sequence[Message], schema: Any) -> str | None:
        self.calls.append(list(messages))
        question = self.question_message(messages).split("\n", 1)[0]
        for part, drafts in self.rules:
            if part in question:
                asked = [self.question_message(m).split("\n", 1)[0] for m in self.calls]
                attempt = asked.count(question) - 1
                draft = drafts[min(attempt, len(drafts) - 1)]
                items = self.evidence(messages)
                claims = []
                for claim in draft.get("claims", []):
                    labels = [lab for lab, body in items.items() if claim["cite"] in body][:1]
                    claims.append({"text": claim["text"], "evidence": labels or ["E99"]})
                return json.dumps({"abstain": draft.get("abstain", False), "claims": claims})
        return json.dumps({"abstain": True, "abstain_reason": "not_stated"})


def both(extraction: Script, answers: Answers) -> Any:
    def respond(model: str, messages: Sequence[Message], schema: Any) -> str | None:
        if any(m.content.startswith("You answer a user's question") for m in messages):
            return answers(model, messages, schema)
        return extraction(model, messages, schema)

    return respond


@pytest.fixture
def answers() -> Answers:
    return Answers()


@pytest.fixture
def chat(pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers) -> Iterator[TestClient]:
    gateway = LlmGateway(
        adapters={"stub": StubAdapter(responder=both(script, answers))},
        routes=DEFAULT_ROUTES,
        clock=pipe.clock,
    )
    pipe.deps = dataclasses.replace(pipe.deps, gateway=gateway)
    deps = AnswerDeps(
        engine=pipe.db.app, gateway=gateway, vectors=pipe.vectors, embedder=pipe.embedder
    )
    app = create_app(
        settings=Settings(environment="test"),
        engine=pipe.db.app,
        clock=pipe.clock,
        object_store=pipe.objects,
        answers=deps,
    )
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
            ).status_code
            == 204
        )
        yield client


def ask(
    client: TestClient, question: str, condition: str | None = None
) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, Any]]:
    session = client.post("/api/v1/chat/sessions", json={}).json()["id"]
    body: dict[str, Any] = {"content": question}
    if condition:
        body["condition"] = condition
    response = client.post(f"/api/v1/chat/sessions/{session}/messages", json=body)
    assert response.status_code == 200, response.text
    events = [
        (block.split("\n")[0].removeprefix("event: "), json.loads(block.split("\ndata: ", 1)[1]))
        for block in response.text.strip().split("\n\n")
    ]
    messages = client.get(f"/api/v1/chat/sessions/{session}/messages").json()
    answer = client.get(f"/api/v1/chat/messages/{messages[-1]['id']}").json()
    return events, answer


def test_a_question_is_answered_from_cited_evidence(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "When is the CS-401 midterm",
        {
            "claims": [
                {
                    "text": "The CS-401 midterm is on Saturday 14 March 2026 at 09:00.",
                    "cite": "14 March",
                },
                {"text": "It is in Hall B.", "cite": "Hall B"},
            ]
        },
    )
    events, answer = ask(chat, "When is the CS-401 midterm exam?")
    names = [e[0] for e in events]
    assert names[0] == "run.started" and names[-1] == "answer.completed"
    assert [e[1]["stage"] for e in events if e[0] == "run.status"] == [
        "retrieving",
        "checking_evidence",
        "generating",
        "verifying",
    ]
    assert names.count("answer.delta") == 2 and names.count("answer.citation") >= 2
    assert events[-1][1]["grounding"] == "pass"

    assert answer["status"] == "answered" and answer["condition"] == "C"
    assert (
        answer["content"]
        == "The CS-401 midterm is on Saturday 14 March 2026 at 09:00. It is in Hall B."
    )
    kinds = {c["evidence_kind"] for c in answer["citations"]}
    assert kinds <= {"chunk", "fact_version"} and kinds
    # Each citation says what kind of information it is (REQ-4.10-03).
    assert {c["info_type"] for c in answer["citations"]} == {"asserted_fact"}
    assert all(c["markers"] == [] for c in answer["citations"])
    retrieved = answer["trace"]["retrieved"]
    assert {r["kind"] for r in retrieved} >= {"chunk", "fact_version"}
    assert {r["retriever"] for r in retrieved} <= {"keyword", "semantic", "structured"}
    assert answer["trace"]["plan"]["include_history"] is False


CANARY = "CANARY-7f3a9c"


def test_each_answer_records_its_run_and_configuration_version(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """REQ-4.22-13, REQ-4.9-14, QUAL-06 (TC-QUAL-05, TC-4.9-07 for asking): every answer
    has a run with its configuration version, steps, model calls and limits; its trace holds
    IDs and reason codes only, never the question or evidence text (a canary is planted in
    the evidence); two identical runs record the same configuration version."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE + f"\n\nRoom code {CANARY} for the midterm.", "outline.txt")
    answers.on(
        "midterm exam",
        {
            "claims": [
                {"text": "The CS-401 midterm is on Saturday 14 March 2026.", "cite": "14 March"}
            ]
        },
    )
    events, first = ask(chat, "When is the CS-401 midterm exam?")
    _, second = ask(chat, "When is the CS-401 midterm exam?")
    run_started = next(e[1] for e in events if e[0] == "run.started")

    run = first["run"]
    assert first["run_id"] == run["id"] == run_started["run_id"]
    assert (run["workflow"], run["trigger"], run["condition"], run["status"]) == (
        "cross_source_qa",
        "user",
        "C",
        "succeeded",
    )
    assert run["config_version"].startswith("cross_source_qa-")
    assert second["run"]["config_version"] == run["config_version"]
    assert second["run_id"] != first["run_id"]
    assert [s["name"] for s in run["steps"]] == [
        "retrieve",
        "check_evidence",
        "generate",
        "verify",
    ]
    assert run["model_calls"] == 1  # the stub answers; the judges are skipped for the stub
    assert run["limits"] == {"package_limit": 10, "grounding_retries": 1, "judge_second_look": 5}
    # PERF-02 and PERF-03 apart from the whole answer (MC6): retrieval is the first step, and
    # the first answer content is sent after the verified answer is stored.
    assert run["retrieval_ms"] == run["steps"][0]["ms"]
    assert 0 <= run["retrieval_ms"] <= run["latency_ms"] <= run["first_token_ms"]

    dumped = json.dumps(first["trace"])
    assert CANARY not in dumped and "midterm" not in dumped.lower()
    assert first["trace"]["plan"]["term_count"] > 0 and first["trace"]["retrieved"]

    stored = owner_rows(
        pipe.db,
        "SELECT m.run_id = a.id, a.config_version, c.content->'prompts', c.content->'models',"
        " d.trace::text LIKE :canary"
        " FROM chat_messages m JOIN agent_runs a ON a.id = m.run_id"
        " JOIN decision_traces d ON d.run_id = a.id"
        " JOIN config_versions c ON c.id = a.config_version"
        " WHERE m.id = :m",
        m=first["id"],
        canary=f"%{CANARY}%",
    )
    assert len(stored) == 1
    linked, version, prompts, models, leaked = stored[0]
    assert linked and version == run["config_version"] and leaked is False
    assert prompts == {
        "grounded-answer": "2",
        "evidence-sufficiency": "3",
        "grounding-entailment": "5",
    }
    assert models == {"answer": "stub/stub-v1", "judge": "stub/stub-v1"}
    # The message no longer keeps its own copy of the trace.
    copy = owner_rows(pipe.db, "SELECT trace FROM chat_messages WHERE id = :m", m=first["id"])
    assert copy == [({},)]


def test_an_unsupported_claim_is_regenerated_then_dropped_or_abstained(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    wrong = {"claims": [{"text": "The midterm is on 21 March.", "cite": "14 March"}]}
    right = {"claims": [{"text": "The midterm is on Saturday 14 March 2026.", "cite": "14 March"}]}
    answers.on("midterm date", wrong, right)
    events, answer = ask(chat, "What is the CS-401 midterm date?")
    assert answer["status"] == "answered" and "14 March" in answer["content"]
    assert answer["trace"]["grounding_first"] == ["number_not_in_evidence"]
    assert answer["trace"]["grounding_retry"] == ["supported"]

    answers.on("midterm day", wrong, wrong)
    events, answer = ask(chat, "Which CS-401 midterm day?")
    assert answer["status"] == "abstained" and answer["reason_code"] == "unsupported"
    assert events[-1] == (
        "answer.abstained",
        {"event": "answer.abstained", "reason_code": "unsupported", "missing_slots": []},
    )


def test_an_exam_question_abstains_rather_than_give_the_class_room(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """DEV-01 c022: only the weekly class room is known, so the exam room question abstains."""
    upload(
        pipe,
        tenant,
        "Spring Timetable\n\nCourse | Time | Room\n\nHU-210 | Thursday 08:30-10:00 | Room 1.02",
        "timetable.txt",
    )
    room = {"claims": [{"text": "The HU-210 final exam is in Room 1.02.", "cite": "Room 1.02"}]}
    answers.on("HU-210 final exam", room, room)
    events, answer = ask(chat, "Which room is the HU-210 final exam in?")
    assert answer["status"] == "abstained" and answer["reason_code"] == "unsupported"
    assert "Room 1.02" not in answer["content"]
    assert answer["trace"]["grounding_first"] == ["event_not_in_evidence"]
    assert answer["trace"]["grounding_retry"] == ["event_not_in_evidence"]
    # The class room question itself is still answered from the same row.
    answers.on("HU-210 class", {"claims": [{"text": "It is in Room 1.02.", "cite": "Room 1.02"}]})
    events, answer = ask(chat, "Which room is the HU-210 class in?")
    assert answer["status"] == "answered" and "Room 1.02" in answer["content"]


def test_unanswerable_questions_abstain_without_calling_the_model(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    before = len(answers.calls)
    events, answer = ask(chat, "What is the weather forecast?")
    assert answer["status"] == "abstained"
    assert answer["reason_code"] in ("no_evidence", "no_relevant_evidence")
    assert len(answers.calls) == before  # nothing reaches the model without evidence


def test_tc_4_22_06_an_answer_abstains_when_every_model_step_fails(
    pipe: Pipeline,
    tenant: Tenant,
    script: Script,
    answers: Answers,
    chat: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    tries: list[str] = []

    def down(self: Answers, model: str, messages: Sequence[Message], schema: Any) -> str:
        tries.append(model)
        raise ProviderError("stub: ConnectError", retryable=True)

    monkeypatch.setattr(Answers, "__call__", down)
    events, answer = ask(chat, "When is the CS-401 midterm?")
    assert (answer["status"], answer["reason_code"]) == ("abstained", "model_unavailable")
    assert ("answer.abstained", {"reason_code": "model_unavailable", "missing_slots": []}) in [
        (name, {k: v for k, v in data.items() if k in ("reason_code", "missing_slots")})
        for name, data in events
    ]
    assert len(tries) == 2  # the request and its one retry; this route has no fallback


def test_current_and_historical_questions_after_a_new_version(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    script.on(
        "21 March",
        outline_draft(MIDTERM.replace("14 March", "21 March"), "Saturday 21 March 2026, 09:00"),
    )
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item_id,
        OUTLINE_V2.encode(),
        "outline.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()

    _, current = ask(chat, "When is the CS-401 midterm exam?")
    plans = current["trace"]["retrieved"]
    facts = [r for r in plans if r["kind"] == "fact_version"]
    status = owner_rows(
        pipe.db,
        "SELECT claim_status FROM fact_versions WHERE id::text = ANY(:i)",
        i=[f["id"] for f in facts],
    )
    assert {s[0] for s in status} <= {"current"}  # no superseded fact for a current question

    _, past = ask(chat, "When was the CS-401 midterm originally?")
    assert past["trace"]["plan"]["include_history"] is True
    history = owner_rows(
        pipe.db,
        "SELECT claim_status FROM fact_versions WHERE id::text = ANY(:i)",
        i=[r["id"] for r in past["trace"]["retrieved"] if r["kind"] == "fact_version"],
    )
    assert "superseded" in {s[0] for s in history}

    # Conventional RAG (B) has no currency filter: it can see the replaced version's chunks.
    _, rag = ask(chat, "When is the CS-401 midterm exam?", condition="B")
    chunk_versions = owner_rows(
        pipe.db,
        "SELECT DISTINCT v.version_no FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
        " WHERE c.id::text = ANY(:i)",
        i=[r["id"] for r in rag["trace"]["retrieved"]],
    )
    assert {r["retriever"] for r in rag["trace"]["retrieved"]} == {"semantic"}
    assert {v[0] for v in chunk_versions} == {1, 2}


def test_conditions_and_their_guard(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "instructor", {"claims": [{"text": "Dr. Ayesha Malik teaches it.", "cite": "Ayesha"}]}
    )
    _, stateless = ask(chat, "Who is the CS-401 instructor?", condition="A")
    assert stateless["trace"]["retrieved"] == [] and stateless["grounding"] == "not_checked"
    _, recent = ask(chat, "Who is the CS-401 instructor?", condition="B_prime")
    assert {r["retriever"] for r in recent["trace"]["retrieved"]} == {"recency"}

    pilot = create_app(
        settings=Settings(environment="pilot", cookie_secure=False),
        engine=pipe.db.app,
        clock=pipe.clock,
        object_store=pipe.objects,
    )
    with TestClient(pilot) as client:
        client.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
        session = client.post("/api/v1/chat/sessions", json={}).json()["id"]
        refused = client.post(
            f"/api/v1/chat/sessions/{session}/messages",
            json={"content": "Who is the instructor?", "condition": "A"},
        )
        assert refused.status_code == 422


def test_a_denied_source_is_never_used(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    sources = owner_rows(
        pipe.db,
        "SELECT DISTINCT i.source_id FROM source_items i WHERE i.user_id = :u",
        u=tenant.user_id,
    )
    for (source_id,) in sources:
        assert chat.post(f"/api/v1/sources/{source_id}/permissions/chat/deny").status_code == 200
    for condition in ("B", "B_prime", "C"):
        _, answer = ask(chat, "When is the CS-401 midterm exam?", condition=condition)
        assert answer["trace"]["retrieved"] == [], condition  # E13: nothing from a denied source
        assert answer["status"] == "abstained"


def test_answers_citing_a_deleted_document_are_redacted(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "When is the CS-401 midterm",
        {"claims": [{"text": "It is on Saturday 14 March 2026.", "cite": "14 March"}]},
    )
    _, answer = ask(chat, "When is the CS-401 midterm exam?")
    assert answer["status"] == "answered"

    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item_id, now=pipe.clock.now())
    pipe.drain()
    after = chat.get(f"/api/v1/chat/messages/{answer['id']}").json()
    assert (
        after["status"] == "redacted"
        and after["citations"] == []
        and "14 March" not in after["content"]
    )
    report = owner_rows(
        pipe.db, "SELECT status, report FROM deletion_requests WHERE target = :t", t=str(item_id)
    )[0]
    assert report[0] == "completed" and report[1]["residue"]["postgres"] == 0
    with pipe.db.owner.connect() as conn:
        left = conn.execute(
            text("SELECT count(*) FROM message_citations WHERE source_item_id = :i"), {"i": item_id}
        ).scalar_one()
    assert left == 0


def test_a_conversation_lists_in_the_order_it_was_written(
    pipe: Pipeline, tenant: Tenant, chat: TestClient
) -> None:
    """Turns at one instant (a simulated clock) keep their order even after an earlier answer
    is updated in place, as redaction does; physical row order must never decide it."""
    session = chat.post("/api/v1/chat/sessions", json={}).json()["id"]
    for question in ("First question?", "Second question?", "Third question?"):
        response = chat.post(
            f"/api/v1/chat/sessions/{session}/messages", json={"content": question}
        )
        assert response.status_code == 200, response.text
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text(
                "UPDATE chat_messages SET content = content || '' "
                "WHERE session_id = :s AND role = 'user'"
            ),
            {"s": session},
        )
    listed = chat.get(f"/api/v1/chat/sessions/{session}/messages").json()
    assert [(m["role"], m["content"]) for m in listed if m["role"] == "user"] == [
        ("user", "First question?"),
        ("user", "Second question?"),
        ("user", "Third question?"),
    ]
    assert [m["role"] for m in listed] == ["user", "assistant"] * 3


def test_a_retried_question_replays_the_streamed_answer(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """MC1 (SRS SEC-09): the same Idempotency-Key replays the stream instead of asking again."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "Where is the CS-401 midterm",
        {"claims": [{"text": "It is in Hall B.", "cite": "Hall B"}]},
    )
    session = chat.post("/api/v1/chat/sessions", json={}).json()["id"]
    url = f"/api/v1/chat/sessions/{session}/messages"
    body = {"content": "Where is the CS-401 midterm?"}
    key = {"Idempotency-Key": "ask-once"}
    first = chat.post(url, json=body, headers=key)
    again = chat.post(url, json=body, headers=key)
    assert first.status_code == again.status_code == 200
    assert "answer.completed" in first.text
    assert again.text == first.text
    assert again.headers["idempotent-replayed"] == "true"
    assert again.headers["content-type"].startswith("text/event-stream")
    messages = chat.get(f"/api/v1/chat/sessions/{session}/messages").json()
    assert len(messages) == 2  # one question, one answer: the retry stored nothing


def events_of(response: Any) -> list[tuple[str, dict[str, Any]]]:
    return [
        (block.split("\n")[0].removeprefix("event: "), json.loads(block.split("\ndata: ", 1)[1]))
        for block in response.text.strip().split("\n\n")
    ]


def test_a_conversation_is_created_renamed_and_deleted_with_nothing_left(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """TC-4.9-01 (REQ-4.9-01): a conversation streams its answer in order, can be renamed,
    and once deleted leaves no messages, citations, runs, traces or feedback; the deletion is
    a verified deletion request."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "Where is the CS-401 midterm",
        {"claims": [{"text": "It is in Hall B.", "cite": "Hall B"}]},
    )
    created = chat.post("/api/v1/chat/sessions", json={"title": "Exams"})
    assert created.status_code == 201
    session = created.json()["id"]
    response = chat.post(
        f"/api/v1/chat/sessions/{session}/messages",
        json={"content": "Where is the CS-401 midterm?"},
    )
    names = [name for name, _ in events_of(response)]
    assert names[0] == "run.started" and names[-1] == "answer.completed"
    assert names.index("answer.delta") > max(i for i, n in enumerate(names) if n == "run.status")

    renamed = chat.patch(f"/api/v1/chat/sessions/{session}", json={"title": "CS-401 exams"})
    assert renamed.status_code == 200 and renamed.json()["title"] == "CS-401 exams"
    assert [s["title"] for s in chat.get("/api/v1/chat/sessions").json()] == ["CS-401 exams"]
    assert chat.patch(f"/api/v1/chat/sessions/{session}", json={}).status_code == 422
    assert chat.patch(f"/api/v1/chat/sessions/{session}", json={"title": ""}).status_code == 422

    answer = chat.get(f"/api/v1/chat/sessions/{session}/messages").json()[-1]
    rated = chat.post(
        "/api/v1/feedback",
        json={"target_type": "message", "target_id": answer["id"], "feedback_type": "relevant"},
        headers={"Idempotency-Key": "rate-before-delete"},
    )
    assert rated.status_code < 300, rated.text

    deleted = chat.delete(f"/api/v1/chat/sessions/{session}")
    assert deleted.status_code == 204
    assert chat.get(f"/api/v1/chat/sessions/{session}/messages").status_code == 404
    assert chat.get(f"/api/v1/chat/messages/{answer['id']}").status_code == 404
    assert chat.get("/api/v1/chat/sessions").json() == []
    assert chat.delete(f"/api/v1/chat/sessions/{session}").status_code == 404

    left = owner_rows(
        pipe.db,
        "SELECT (SELECT count(*) FROM chat_sessions WHERE id = :s),"
        " (SELECT count(*) FROM chat_messages WHERE session_id = :s),"
        " (SELECT count(*) FROM message_citations WHERE message_id = :m),"
        " (SELECT count(*) FROM agent_runs WHERE id = :r),"
        " (SELECT count(*) FROM decision_traces WHERE run_id = :r),"
        " (SELECT count(*) FROM feedback_events WHERE target_id = :m)",
        s=session,
        m=answer["id"],
        r=answer["run_id"],
    )
    assert left == [(0, 0, 0, 0, 0, 0)]
    request = owner_rows(
        pipe.db,
        "SELECT status, verified_at IS NOT NULL, report->>'residue', report->>'messages'"
        " FROM deletion_requests WHERE scope = 'chat_session' AND target = :s",
        s=session,
    )
    assert request == [("completed", True, "0", "2")]
    audit = owner_rows(
        pipe.db,
        "SELECT count(*) FROM audit_log WHERE action = 'chat_session.deleted' AND target_id = :s",
        s=session,
    )
    assert audit == [(1,)]


def test_an_answer_is_regenerated_as_a_new_answer_without_repeating_the_question(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """TC-4.9-07 (REQ-4.9-13, REQ-4.22-13): regenerating answers the same question again under
    the same condition as a new answer pointing at the first, which stays; the new run is a
    ``regenerate`` run under the same configuration version, and its trace holds no text."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE + f"\n\nRoom code {CANARY} for the midterm.", "outline.txt")
    answers.on(
        "midterm exam",
        {
            "claims": [
                {"text": "The CS-401 midterm is on Saturday 14 March 2026.", "cite": "14 March"}
            ]
        },
    )
    _, first = ask(chat, "When is the CS-401 midterm exam?")
    session = owner_rows(
        pipe.db, "SELECT session_id FROM chat_messages WHERE id = :m", m=first["id"]
    )[0][0]

    response = chat.post(f"/api/v1/chat/messages/{first['id']}/regenerate", json={})
    assert response.status_code == 200, response.text
    events = events_of(response)
    assert events[0][0] == "run.started" and events[-1][0] == "answer.completed"
    second_id = events[-1][1]["message_id"]
    assert second_id != first["id"]

    second = chat.get(f"/api/v1/chat/messages/{second_id}").json()
    assert second["regenerated_from"] == first["id"]
    assert second["content"] == first["content"] and second["condition"] == first["condition"]
    assert second["run"]["trigger"] == "regenerate"
    assert second["run"]["config_version"] == first["run"]["config_version"]
    assert second["run_id"] == events[0][1]["run_id"] != first["run_id"]
    assert CANARY not in json.dumps(second["trace"])

    listed = chat.get(f"/api/v1/chat/sessions/{session}/messages").json()
    assert [m["role"] for m in listed] == ["user", "assistant", "assistant"]
    assert [m["id"] for m in listed[1:]] == [first["id"], second_id]
    assert listed[1]["regenerated_from"] is None

    question = listed[0]["id"]
    assert chat.post(f"/api/v1/chat/messages/{question}/regenerate", json={}).status_code == 404


def test_the_first_grounded_claim_is_released_before_the_rest_are_judged(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers
) -> None:
    """PERF-03 (``release`` "first_claim"): the first claim is judged alone and released once
    grounded; the others are judged after it, against the same evidence block. The released
    claim is the first claim of the stored answer."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "When is the CS-401 midterm",
        {
            "claims": [
                {"text": "The CS-401 midterm is on Saturday 14 March 2026.", "cite": "14 March"},
                {"text": "It is in Hall B.", "cite": "Hall B"},
            ]
        },
    )
    judged: list[int] = []
    blocks: list[str] = []

    def judge(model: str, messages: Sequence[Message], schema: Any) -> str:
        if any(m.content.startswith("You check whether evidence") for m in messages):
            return json.dumps({"answering": ["E1"], "sufficient": True, "missing": []})
        body = messages[-1].content
        judged.append(body.count("\nCites: "))
        blocks.append(body.split("<evidence>", 1)[1].split("</evidence>", 1)[0])
        return json.dumps({"supported": [True] * judged[-1]})

    gateway = LlmGateway(
        adapters={
            "stub": StubAdapter(responder=both(script, answers)),
            "local": StubAdapter("local", responder=judge),
        },
        routes={**DEFAULT_ROUTES, "judge": ModelRoute("local", "judge-model")},
        clock=pipe.clock,
    )
    question = "When is the CS-401 midterm exam?"

    def run(release: str) -> Iterator[Any]:
        deps = AnswerDeps(
            engine=pipe.db.app,
            gateway=gateway,
            vectors=pipe.vectors,
            embedder=pipe.embedder,
            options=AnswerOptions(release=release),
        )
        return answer_run(
            deps,
            user_id=tenant.user_id,
            data_class=DataClass.SYNTHETIC,
            timezone="Asia/Karachi",
            question=question,
            condition=Condition.C,
            now=pipe.clock.now(),
        )

    batch = run("batch")
    with pytest.raises(StopIteration) as stop:
        next(batch)
    assert judged == [2] and stop.value.value.grounding == "pass"

    judged.clear()
    blocks.clear()
    early = run("first_claim")
    first = next(early)
    assert judged == [1] and first.index == 0 and "14 March" in first.claim.text
    assert first.stages == ("retrieving", "checking_evidence", "generating", "verifying")
    assert first.citations and all(c.claim_index == 0 for c in first.citations)
    second = next(early)
    assert judged == [1, 1] and second.index == 1 and second.claim.text == "It is in Hall B."
    with pytest.raises(StopIteration) as stop:
        next(early)
    result = stop.value.value
    assert result.claims == [first.claim, second.claim] and result.grounding == "pass"
    assert blocks[0] == blocks[1]  # the second judge call sees the same evidence block
    steps = result.steps.items
    assert [s["name"] for s in steps] == [
        "retrieve",
        "check_evidence",
        "generate",
        "verify_first",
        "verify_rest",
    ]
    assert [len(s["calls"]) for s in steps[1:]] == [1, 1, 1, 1] and "calls" not in steps[0]


def test_a_released_claim_streams_first_and_the_stored_answer_matches(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    """``release`` "first_claim" through the API: the grounded claim is streamed, the
    unsupported one is dropped, and the stored answer is exactly what was streamed; an
    abstention is still the last event."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    state = chat.app.state  # type: ignore[attr-defined]
    early = dataclasses.replace(state.answers(), options=AnswerOptions(release="first_claim"))
    state.answers = lambda: early
    answers.on(
        "When is the CS-401 midterm",
        {
            "claims": [
                {"text": "The CS-401 midterm is on Saturday 14 March 2026.", "cite": "14 March"},
                {"text": "It is worth 35%.", "cite": "Hall B"},
            ]
        },
    )
    events, answer = ask(chat, "When is the CS-401 midterm exam?")
    names = [e[0] for e in events]
    assert names[:5] == ["run.started"] + ["run.status"] * 4
    assert names.count("answer.delta") == 1 and names[-1] == "answer.completed"
    assert events[-1][1]["grounding"] == "partial"
    streamed = "".join(e[1]["text"] for e in events if e[0] == "answer.delta").strip()
    assert answer["content"] == streamed == "The CS-401 midterm is on Saturday 14 March 2026."
    assert [s["name"] for s in answer["run"]["steps"]][-1] == "verify_first"
    assert answer["run"]["first_token_ms"] > 0

    events, answer = ask(chat, "Who won the 1998 chess olympiad?")
    assert answer["status"] == "abstained" and events[-1][0] == "answer.abstained"
    assert answer["run"]["first_token_ms"] > 0


def test_without_the_sufficiency_judge_the_rules_decide_and_the_answer_is_still_checked(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers
) -> None:
    """``sufficiency_judge`` "off" (PERF-03 option): no sufficiency call; the rules still
    abstain without relevant evidence, and every claim is still judged before it is shown."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "When is the CS-401 midterm",
        {
            "claims": [
                {"text": "The CS-401 midterm is on Saturday 14 March 2026.", "cite": "14 March"}
            ]
        },
    )
    asked: list[str] = []

    def judge(model: str, messages: Sequence[Message], schema: Any) -> str:
        if any(m.content.startswith("You check whether evidence") for m in messages):
            asked.append("sufficiency")
            # The judge's own words: the trace keeps only how many (REQ-4.9-14).
            return json.dumps(
                {"answering": [], "sufficient": False, "missing": ["the midterm exam date"]}
            )
        asked.append("entailment")
        return json.dumps({"supported": [True]})

    gateway = LlmGateway(
        adapters={
            "stub": StubAdapter(responder=both(script, answers)),
            "local": StubAdapter("local", responder=judge),
        },
        routes={**DEFAULT_ROUTES, "judge": ModelRoute("local", "judge-model")},
        clock=pipe.clock,
    )

    def answer(question: str, sufficiency: str) -> Any:
        deps = AnswerDeps(
            engine=pipe.db.app,
            gateway=gateway,
            vectors=pipe.vectors,
            embedder=pipe.embedder,
            options=AnswerOptions(sufficiency_judge=sufficiency),
        )
        return answer_question(
            deps,
            user_id=tenant.user_id,
            data_class=DataClass.SYNTHETIC,
            timezone="Asia/Karachi",
            question=question,
            condition=Condition.C,
            now=pipe.clock.now(),
        )

    judged = answer("When is the CS-401 midterm exam?", "on")
    assert judged.status == "abstained" and judged.reason_code == "judge_insufficient"
    assert asked == ["sufficiency"]
    sufficiency = judged.trace["sufficiency"]
    assert (sufficiency["judge_answering"], sufficiency["judge_missing"]) == ([], 1)

    asked.clear()
    ruled = answer("When is the CS-401 midterm exam?", "off")
    assert ruled.status == "answered" and asked == ["entailment"]
    assert "calls" not in next(s for s in ruled.steps.items if s["name"] == "check_evidence")
    assert answer("Who won the 1998 chess olympiad?", "off").reason_code == ("no_relevant_evidence")


def test_an_abstention_the_judge_contradicts_is_asked_again(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers
) -> None:
    """``abstain_retry`` "judged" (R8): an answer model that abstains by itself although the
    sufficiency judge named an answering item is asked once more, told which item; the new
    claims are grounded as any others. "off": the abstention stands."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "When is the CS-401 midterm",
        {"abstain": True},
        {
            "claims": [
                {"text": "The CS-401 midterm is on Saturday 14 March 2026.", "cite": "14 March"}
            ]
        },
    )

    def judge(model: str, messages: Sequence[Message], schema: Any) -> str:
        if any(m.content.startswith("You check whether evidence") for m in messages):
            return json.dumps({"answering": ["E1"], "sufficient": True, "missing": []})
        return json.dumps({"supported": [True]})

    gateway = LlmGateway(
        adapters={
            "stub": StubAdapter(responder=both(script, answers)),
            "local": StubAdapter("local", responder=judge),
        },
        routes={**DEFAULT_ROUTES, "judge": ModelRoute("local", "judge-model")},
        clock=pipe.clock,
    )

    def answer(retry: str) -> Any:
        answers.calls.clear()
        deps = AnswerDeps(
            engine=pipe.db.app,
            gateway=gateway,
            vectors=pipe.vectors,
            embedder=pipe.embedder,
            options=AnswerOptions(abstain_retry=retry),
        )
        return answer_question(
            deps,
            user_id=tenant.user_id,
            data_class=DataClass.SYNTHETIC,
            timezone="Asia/Karachi",
            question="When is the CS-401 midterm exam?",
            condition=Condition.C,
            now=pipe.clock.now(),
        )

    stood = answer("off")
    assert stood.status == "abstained" and stood.reason_code == "not_stated"
    assert len(answers.calls) == 1 and "abstain_retry" not in stood.trace
    asked = answer("judged")
    assert asked.status == "answered" and "14 March" in asked.text
    assert asked.trace["abstain_retry"] == "not_stated" and len(answers.calls) == 2
    assert "found that E1 state the answer" in answers.calls[1][-1].content
    assert "generate_again" in [s["name"] for s in asked.steps.items]


def test_event_binding_drops_a_date_stated_for_a_related_event(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers
) -> None:
    """``event_binding`` "dates" (C1, M9): a "when" answer that adds a related event's date,
    stated in the same document, loses that claim; off (the default) it is kept, as in MVP 1.
    Made-up text; the failure class is DEV-02 c022's (a value from a related context)."""
    upload(
        pipe,
        tenant,
        "Harbor booking app: Plan\n\n"
        "The beta opens at two branches on Tuesday 3 March 2026, 10:00.\n\n"
        "Scope change: push notifications move to release two, after the beta.",
        "Harbor_Plan.txt",
    )
    answers.on(
        "push notifications",
        {
            "claims": [
                {"text": "Push notifications come in release two, after the beta.", "cite": "two"},
                {"text": "The beta opens on Tuesday 3 March 2026, 10:00.", "cite": "3 March"},
            ]
        },
    )
    gateway = LlmGateway(
        adapters={"stub": StubAdapter(responder=both(script, answers))},
        routes=DEFAULT_ROUTES,
        clock=pipe.clock,
    )

    def answer(binding: str) -> Any:
        deps = AnswerDeps(
            engine=pipe.db.app,
            gateway=gateway,
            vectors=pipe.vectors,
            embedder=pipe.embedder,
            options=AnswerOptions(event_binding=binding),
        )
        return answer_question(
            deps,
            user_id=tenant.user_id,
            data_class=DataClass.SYNTHETIC,
            timezone="Asia/Karachi",
            question="When do the Harbor push notifications launch?",
            condition=Condition.C,
            now=pipe.clock.now(),
        )

    kept = answer("off")
    assert kept.status == "answered" and "3 March" in kept.text
    bound = answer("dates")
    assert bound.status == "answered" and bound.grounding == "partial"
    assert bound.trace["grounding_first"] == ["supported", "date_for_other_event"]
    assert "3 March" not in bound.text and "release two" in bound.text
