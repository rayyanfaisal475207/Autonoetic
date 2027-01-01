"""R5 of the MVP 1–3 completion plan, end to end on PostgreSQL:

* REQ-4.9-03: commitments and goals are chat candidates, revalidated and cited like facts, and
  a rejected commitment or a draft goal is never one;
* REQ-4.9-02: the question's source filter, and the plan's purpose;
* REQ-4.9-06, -07: an abstention names the missing slots (stream and stored message);
* REQ-4.11-01: every kind of memory in one list, with kind, source and period filters;
* REQ-4.11-03: a correction with a valid time;
* REQ-4.7-03: a version's extraction status on the documents API;
* REQ-4.7-16: a proposed plan citing a corrected fact is planned again;
* REQ-4.8-05: identity-review questions count toward the daily insight budget.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Notification, PlanProposalRow
from autonoetic.suggestions.gates import delivered_today
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_answers import Answers, ask, chat  # noqa: F401 - fixtures
from tests.integration.test_answers import answers as answers  # noqa: F401 - fixture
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


def _events(response: Any) -> list[tuple[str, dict[str, Any]]]:
    return [
        (block.split("\n")[0].removeprefix("event: "), json.loads(block.split("\ndata: ", 1)[1]))
        for block in response.text.strip().split("\n\n")
    ]


def _write(pipe: Pipeline, sql: str, **params: Any) -> None:
    """Change a row as the table owner (committed), as a user's decision elsewhere would."""
    with pipe.db.owner.begin() as conn:
        conn.execute(text(sql), params)


def _retrieved(answer: dict[str, Any], kind: str) -> list[str]:
    return [r["id"] for r in answer["trace"]["retrieved"] if r["kind"] == kind]


def _commitment(pipe: Pipeline, tenant: Tenant) -> str:
    rows = owner_rows(pipe.db, "SELECT id FROM commitments WHERE user_id = :u", u=tenant.user_id)
    assert len(rows) == 1
    return str(rows[0][0])


# --- REQ-4.9-03: commitments and goals are evidence --------------------------------------------


def test_a_commitment_is_retrieved_and_inspected_like_a_fact(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    commitment = _commitment(pipe, tenant)
    _, answer = ask(chat, "Who will share the lab notes?")
    assert commitment in _retrieved(answer, "commitment")

    inspected = chat.get(f"/api/v1/evidence/commitment/{commitment}")
    assert inspected.status_code == 200, inspected.text
    body = inspected.json()
    assert body["kind"] == "commitment" and body["statement"] == "Share the lab notes"
    assert body["status"] == "open" and body["due"] and body["spans"]
    assert body["spans"][0]["text"].count("lab notes")

    # Rejected by the user: no longer a candidate, and the inspector says it is gone.
    _write(
        pipe, "UPDATE commitments SET confirmation = 'rejected' WHERE id = :c", c=UUID(commitment)
    )
    _, again = ask(chat, "Who will share the lab notes?")
    assert commitment not in _retrieved(again, "commitment")
    assert chat.get(f"/api/v1/evidence/commitment/{commitment}").status_code == 404


def test_a_goal_the_user_started_is_a_candidate_and_a_draft_is_not(
    pipe: Pipeline, tenant: Tenant, answers: Answers, chat: TestClient
) -> None:
    made = chat.post("/api/v1/goals", json={"title": "Publish the survey paper"})
    assert made.status_code == 201, made.text
    goal_id = made.json()["goal"]["goal_id"]
    _, draft = ask(chat, "What is my survey paper goal?")
    assert goal_id not in _retrieved(draft, "goal")  # a draft is not the user's goal yet

    chat.put(f"/api/v1/goals/{goal_id}", json={"completion_condition": "It is accepted"})
    chat.post(f"/api/v1/goals/{goal_id}/confirm", json={"confirm_completion_condition": True})
    _, started = ask(chat, "What is my survey paper goal?")
    assert goal_id in _retrieved(started, "goal")
    inspected = chat.get(f"/api/v1/evidence/goal/{goal_id}").json()
    assert inspected["statement"] == "Publish the survey paper"
    assert inspected["status"] == "active" and inspected["info_type"] == "asserted_fact"

    # Abandoned: an answer about the present no longer uses it.
    chat.post(f"/api/v1/goals/{goal_id}/status", json={"status": "abandoned"})
    _, abandoned = ask(chat, "What is my survey paper goal?")
    assert goal_id not in _retrieved(abandoned, "goal")


# --- REQ-4.9-02: the source filter -------------------------------------------------------------


def test_a_question_limited_to_other_sources_finds_nothing_from_this_one(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    uploads = next(s for s in chat.get("/api/v1/sources").json() if s["source_type"] == "upload")
    session = chat.post("/api/v1/chat/sessions", json={}).json()["id"]

    def asked(sources: list[str] | None) -> dict[str, Any]:
        body: dict[str, Any] = {"content": "Where is the CS-401 midterm exam?"}
        if sources is not None:
            body["source_ids"] = sources
        response = chat.post(f"/api/v1/chat/sessions/{session}/messages", json=body)
        assert response.status_code == 200, response.text
        message = chat.get(f"/api/v1/chat/sessions/{session}/messages").json()[-1]
        return chat.get(f"/api/v1/chat/messages/{message['id']}").json()

    everything = asked(None)
    assert everything["trace"]["retrieved"] and everything["trace"]["plan"]["purpose"] == "chat"
    mine = asked([uploads["id"]])
    assert mine["trace"]["retrieved"] and mine["trace"]["plan"]["sources"] == [uploads["id"]]
    elsewhere = asked([str(uuid4())])  # a source that is not this user's answers nothing
    assert elsewhere["trace"]["retrieved"] == [] and elsewhere["status"] == "abstained"
    # What the filter left out is the user's choice, not blocked access.
    assert "missing_access" not in elsewhere["disclosures"]


# --- REQ-4.9-06, -07: an abstention names what is missing --------------------------------------


def test_an_abstention_names_the_missing_slots(
    pipe: Pipeline, tenant: Tenant, answers: Answers, chat: TestClient
) -> None:
    events, answer = ask(chat, "Where is the project review held?")
    abstained = next(data for name, data in events if name == "answer.abstained")
    assert abstained["missing_slots"] == ["place"]
    assert answer["status"] == "abstained" and answer["missing_slots"] == ["place"]
    assert answer["trace"]["sufficiency"]["slots"] == {"place": "missing"}
    assert answer["trace"]["plan"]["slots"] == ["place"]


# --- REQ-4.11-01: everything remembered, filtered ----------------------------------------------


def test_the_memory_list_holds_every_kind_with_source_and_period_filters(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    document = upload(pipe, tenant, OUTLINE, "outline.txt")
    items = chat.get("/api/v1/memory/items").json()
    kinds = {i["kind"] for i in items}
    assert {"fact", "document_summary"} <= kinds
    summary = next(i for i in items if i["kind"] == "document_summary")
    assert summary["document_id"] == str(document) and "outline.txt" in summary["text"]
    assert "1 commitment" in summary["text"]
    facts = [i for i in items if i["kind"] == "fact"]
    assert all(i["fact_id"] and i["sources"] for i in facts)

    only = chat.get("/api/v1/memory/items", params={"kind": "document_summary"}).json()
    assert {i["kind"] for i in only} == {"document_summary"}
    source = facts[0]["sources"][0]["source_id"]
    from_source = chat.get("/api/v1/memory/items", params={"source_id": source}).json()
    assert len(from_source) == len([i for i in items if i["sources"]])
    assert chat.get("/api/v1/memory/items", params={"source_id": str(uuid4())}).json() == []
    later = (pipe.clock.now() + timedelta(days=1)).isoformat()
    assert chat.get("/api/v1/memory/items", params={"since": later}).json() == []
    assert len(chat.get("/api/v1/memory/items", params={"until": later}).json()) == len(items)
    naive = chat.get("/api/v1/memory/items", params={"since": "2026-03-01T00:00:00"})
    assert naive.status_code == 422


# --- REQ-4.11-03: a correction's valid time ----------------------------------------------------


def test_a_correction_can_say_when_it_holds(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = next(
        f for f in chat.get("/api/v1/memory/facts").json() if f["predicate"] == "event_location"
    )
    start, end = "2026-03-01T00:00:00+00:00", "2026-06-30T23:59:59+00:00"
    bad = chat.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections",
        json={"value": "Hall C", "valid_from": end, "valid_until": start},
    )
    assert bad.status_code == 422
    done = chat.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections",
        json={"value": "Hall C", "valid_from": start, "valid_until": end},
    )
    assert done.status_code == 200, done.text
    current = next(v for v in done.json()["versions"] if v["claim_status"] == "current")
    assert current["value_display"] == "Hall C"
    assert datetime.fromisoformat(current["valid_from"]) == datetime.fromisoformat(start)
    assert datetime.fromisoformat(current["valid_until"]) == datetime.fromisoformat(end)
    # Through the feedback pipeline too, as the memory screen sends it.
    sent = chat.post(
        "/api/v1/feedback",
        json={
            "target_type": "fact",
            "target_id": fact["id"],
            "feedback_type": "correct",
            "value": "Hall D",
            "valid_until": end,
        },
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert sent.status_code == 200, sent.text
    again = chat.get(f"/api/v1/memory/facts/{fact['id']}").json()
    latest = next(v for v in again["versions"] if v["claim_status"] == "current")
    assert latest["value_display"] == "Hall D" and latest["valid_until"] is not None


# --- REQ-4.7-03: extraction status on the documents API ---------------------------------------


def test_a_version_shows_its_extraction_status(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    document = upload(pipe, tenant, OUTLINE, "outline.txt")
    listed = next(d for d in chat.get("/api/v1/documents").json() if d["id"] == str(document))
    assert listed["current_version"]["extraction_status"] == "succeeded"
    _write(
        pipe,
        "UPDATE extraction_runs SET status = 'failed', error_code = 'ModelError' WHERE user_id = :u",
        u=tenant.user_id,
    )
    detail = chat.get(f"/api/v1/documents/{document}").json()
    version = detail["versions"][0]
    assert (version["extraction_status"], version["extraction_error"]) == ("failed", "ModelError")


# --- REQ-4.7-16: a plan citing a corrected fact is planned again -------------------------------


def test_a_proposed_plan_citing_a_corrected_fact_is_planned_again(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = next(
        f for f in chat.get("/api/v1/memory/facts").json() if f["predicate"] == "event_location"
    )
    span = UUID(fact["versions"][-1]["evidence"][0]["evidence_id"])
    goal = chat.post("/api/v1/goals", json={"title": "Pass the midterm"}).json()["goal"]["goal_id"]
    now = pipe.clock.now()
    plan_id = uuid4()
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        session.add(
            PlanProposalRow(
                id=plan_id,
                user_id=tenant.user_id,
                agent_run_id=uuid4(),
                trigger="weekly_window",
                status="proposed",
                mode="background",
                horizon_start=now,
                horizon_end=now + timedelta(days=7),
                goal_ids=[UUID(goal)],
                proposal={},
                evidence_ids=[span],
                busy_basis=[],
                config_version="test",
                expires_at=now + timedelta(days=2),
                created_at=now,
                updated_at=now,
            )
        )
    chat.post(f"/api/v1/memory/facts/{fact['id']}/corrections", json={"value": "Hall C"})
    triggers = owner_rows(
        pipe.db,
        "SELECT trigger, subject_id FROM plan_triggers WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert ("evidence_changed", plan_id) in [tuple(t) for t in triggers]


# --- REQ-4.8-05: identity-review questions count toward the insight budget ---------------------


def test_identity_review_questions_count_toward_the_daily_insight_budget(
    pipe: Pipeline, tenant: Tenant
) -> None:
    now = datetime(2026, 3, 2, 12, tzinfo=UTC)
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        assert delivered_today(session, now) == 0
        for n, age in enumerate((1, 5, 30)):  # hours ago; the last is outside the 24 hours
            session.add(
                Notification(
                    id=uuid4(),
                    user_id=tenant.user_id,
                    kind="identity_review",
                    suggestion_id=None,
                    need_type="identity_review",
                    topic_key=f"identity:{n}",
                    title="Are these the same person?",
                    body="Two people in your sources may be one.",
                    channel="in_app",
                    status="unread",
                    created_at=now - timedelta(hours=age),
                )
            )
        session.flush()
        assert delivered_today(session, now) == 2
