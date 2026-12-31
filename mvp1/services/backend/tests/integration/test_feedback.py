"""MVP1 8 backend: typed feedback (idempotent, owner-checked) and the evidence inspector."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from autonoetic.deletion.service import request_document_deletion
from tests.integration.helpers import Database, Tenant, make_tenant, owner_rows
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


def feedback(client: TestClient, key: str, **body: Any) -> Any:
    return client.post("/api/v1/feedback", json=body, headers={"Idempotency-Key": key})


def midterm(client: TestClient) -> dict[str, Any]:
    return next(
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "event_time"
    )


def test_correct_and_delete_apply_at_once_and_replay_idempotently(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = midterm(chat)

    stale = feedback(
        chat,
        "k-stale",
        target_type="fact",
        target_id=fact["id"],
        feedback_type="correct",
        value="Saturday 28 March 2026, 10:00",
        expected_row_version=999,
    )
    assert stale.status_code == 412
    first = feedback(
        chat,
        "k-correct",
        target_type="fact",
        target_id=fact["id"],
        feedback_type="correct",
        value="Saturday 28 March 2026, 10:00",
        note="moved",
        expected_row_version=fact["row_version"],
    )
    assert first.status_code == 200 and first.json()["handler_status"] == "applied"
    again = feedback(
        chat,
        "k-correct",
        target_type="fact",
        target_id=fact["id"],
        feedback_type="correct",
        value="Saturday 28 March 2026, 10:00",
        note="moved",
        expected_row_version=fact["row_version"],
    )
    assert again.headers["idempotent-replayed"] == "true"
    assert again.json() == first.json()
    # the same key for a different request is refused, not replayed
    reused = feedback(
        chat,
        "k-correct",
        target_type="fact",
        target_id=fact["id"],
        feedback_type="correct",
        value="Saturday 28 March 2026, 10:00",
    )
    assert reused.status_code == 422 and reused.json()["code"] == "idempotency_key_reused"
    versions = chat.get(f"/api/v1/memory/facts/{fact['id']}").json()["versions"]
    assert [v["selection_reason_code"] for v in versions] == ["USER_CORRECTION", "USER_CORRECTION"]
    assert len(versions) == 2  # the replay created nothing

    gone = feedback(
        chat, "k-delete", target_type="fact", target_id=fact["id"], feedback_type="delete"
    )
    assert (
        gone.json()["handler_status"] == "applied"
        and gone.json()["result"]["versions_deleted"] == 2
    )
    assert chat.get(f"/api/v1/memory/facts/{fact['id']}").status_code == 404
    rows = owner_rows(
        pipe.db,
        "SELECT feedback_type, handler_status FROM feedback_events WHERE user_id = :u"
        " ORDER BY created_at",
        u=tenant.user_id,
    )
    # The stale correction was stored too, as rejected with its reason (REQ-4.17-04).
    assert rows == [("correct", "rejected"), ("correct", "applied"), ("delete", "applied")]


def test_answer_and_citation_feedback_is_stored_and_checked(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "When is the CS-401 midterm",
        {"claims": [{"text": "It is on Saturday 14 March 2026.", "cite": "14 March"}]},
    )
    _, answer = ask(chat, "When is the CS-401 midterm exam?")
    assert answer["claims"] == ["It is on Saturday 14 March 2026."]
    cited = answer["citations"][0]["evidence_ref"]
    useful = feedback(
        chat, "k-useful", target_type="message", target_id=answer["id"], feedback_type="relevant"
    )
    assert useful.json()["handler_status"] == "applied"  # stored only: storing is its effect
    chip = feedback(
        chat,
        "k-chip",
        target_type="citation",
        target_id=answer["id"],
        citation_ref=cited,
        feedback_type="not_relevant",
    )
    assert chip.status_code == 200
    wrong_chip = feedback(
        chat,
        "k-chip2",
        target_type="citation",
        target_id=answer["id"],
        citation_ref=answer["id"],
        feedback_type="relevant",
    )
    assert wrong_chip.status_code == 404
    assert (
        feedback(
            chat, "k-bad", target_type="message", target_id=answer["id"], feedback_type="delete"
        ).status_code
        == 422
    )
    assert (
        feedback(
            chat, "k-sugg", target_type="suggestion", target_id=answer["id"], feedback_type="accept"
        ).status_code
        == 404
    )
    missing_key = chat.post(
        "/api/v1/feedback",
        json={"target_type": "message", "target_id": answer["id"], "feedback_type": "relevant"},
    )
    assert missing_key.status_code == 428


def test_feedback_on_another_users_target_is_rejected(
    database: Database, pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    other = make_tenant(database.app, pipe.clock.now(), label="other")
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, other, OUTLINE, "outline.txt")
    foreign_fact = owner_rows(
        database, "SELECT id FROM facts WHERE user_id = :u LIMIT 1", u=other.user_id
    )[0][0]
    for feedback_type in ("delete", "correct"):
        response = feedback(
            chat,
            f"k-{feedback_type}",
            target_type="fact",
            target_id=str(foreign_fact),
            feedback_type=feedback_type,
            value="x",
        )
        assert response.status_code == 404, feedback_type
    assert owner_rows(
        database,
        "SELECT count(*) FROM fact_versions WHERE fact_id = :f AND claim_status = 'deleted'",
        f=foreign_fact,
    ) == [(0,)]


def test_the_evidence_inspector_marks_the_exact_span(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    answers.on(
        "When is the CS-401 midterm",
        {"claims": [{"text": "It is on Saturday 14 March 2026.", "cite": "14 March"}]},
    )
    _, answer = ask(chat, "When is the CS-401 midterm exam?")
    citation = answer["citations"][0]
    evidence = chat.get(
        f"/api/v1/evidence/{citation['evidence_kind']}/{citation['evidence_ref']}"
    ).json()
    [span] = evidence["spans"][:1]
    assert span["title"] == "outline.txt" and span["version_no"] == 1 and span["is_current_version"]
    marked = span["text"][span["highlight_start"] : span["highlight_end"]]
    assert "14 March" in marked

    fact = next(r for r in answer["trace"]["retrieved"] if r["kind"] == "fact_version")
    detail = chat.get(f"/api/v1/evidence/fact_version/{fact['id']}").json()
    assert detail["statement"] and detail["spans"]
    quote = detail["spans"][0]
    assert quote["text"][quote["highlight_start"] : quote["highlight_end"]] in OUTLINE

    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item_id, now=pipe.clock.now())
    gone = chat.get(f"/api/v1/evidence/{citation['evidence_kind']}/{citation['evidence_ref']}")
    assert (
        gone.status_code == 404 and gone.json()["detail"] == "This evidence is no longer available."
    )
