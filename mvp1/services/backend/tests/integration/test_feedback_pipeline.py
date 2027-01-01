"""R2: the feedback pipeline (REQ-4.17-02, -04, -07; TC-4.17-01, TC-4.17-03).

* Invalid feedback is stored as rejected with a reason; a missing target and another user's
  target are both 404, and only the second writes a security audit event (TC-4.17-01).
* A handler that fails after its event is stored leaves it pending; the worker retries it 5
  times and then dead-letters it, nothing changed and the metric counted; the user's retry
  applies it (TC-4.17-03, REQ-4.17-07).
* The handling columns move only along pending → applied, rejected or dead and dead → pending,
  and every other column is immutable (REQ-4.17-05).
* An old event applied after a newer one changes nothing: the latest by creation time wins.
"""

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.events import EventEnvelope
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from autonoetic.db.engine import tenant_transaction
from autonoetic.feedback import handlers
from autonoetic.metrics import FEEDBACK_DEAD_LETTERS
from autonoetic.workers.dispatch import FeedbackHandlerFailedError, dispatch
from tests.integration.helpers import Tenant, make_tenant, owner_rows
from tests.integration.test_answers import (  # noqa: F401 - fixtures
    Answers,
    answers,
    ask,
    chat,
)
from tests.integration.test_feedback_rerank import QUESTION, card, setup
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


def event_row(pipe: Pipeline, feedback_id: str) -> tuple[Any, ...]:
    rows = owner_rows(
        pipe.db,
        "SELECT handler_status, reject_reason, attempts, round, last_error, handled_at IS NOT NULL"
        " FROM feedback_events WHERE id = :i",
        i=feedback_id,
    )
    assert len(rows) == 1
    return tuple(rows[0])


def accepted_events(pipe: Pipeline, feedback_id: str) -> list[EventEnvelope]:
    rows = owner_rows(
        pipe.db,
        "SELECT event_id, event_type, user_id, aggregate_type, aggregate_id, aggregate_version,"
        " schema_version, payload, idempotency_key, occurred_at FROM outbox_events"
        " WHERE event_type = 'feedback.accepted' AND aggregate_id = :i ORDER BY aggregate_version",
        i=feedback_id,
    )
    return [
        EventEnvelope.model_validate(
            {
                "event_id": r[0],
                "event_type": r[1],
                "user_id": r[2],
                "aggregate_type": r[3],
                "aggregate_id": r[4],
                "aggregate_version": r[5],
                "schema_version": r[6],
                "payload": r[7],
                "idempotency_key": r[8],
                "occurred_at": r[9],
            }
        )
        for r in rows
    ]


def dead_letters() -> float:
    """The dead-letter counter's value for corrections."""
    return float(FEEDBACK_DEAD_LETTERS.labels("correct")._value.get())


def fact_of(chat: TestClient) -> dict[str, Any]:
    return next(
        f for f in chat.get("/api/v1/memory/facts").json() if f["predicate"] == "event_time"
    )


def current(pipe: Pipeline, fact_id: str) -> tuple[Any, ...]:
    """The fact's current value and verification, as stored."""
    rows = owner_rows(
        pipe.db,
        "SELECT v.value_display, v.verification FROM facts f"
        " JOIN fact_versions v ON v.id = f.current_version_id WHERE f.id = :f",
        f=fact_id,
    )
    return tuple(rows[0])


@pytest.fixture
def failing(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """Every handler attempt fails until the test clears the switch; counts the attempts."""
    calls: list[int] = []
    real = handlers.apply

    def broken(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        if switch:
            raise RuntimeError("the handler's store is down: never logged as text")
        return real(*args, **kwargs)

    switch = [True]
    monkeypatch.setattr(handlers, "apply", broken)
    yield switch  # type: ignore[misc]


def test_tc_4_17_01_missing_and_foreign_targets_are_stored_as_rejected(
    database: Any, pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    other = make_tenant(database.app, pipe.clock.now(), label="other")
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, other, OUTLINE, "outline.txt")
    foreign = owner_rows(
        database, "SELECT id FROM facts WHERE user_id = :u LIMIT 1", u=other.user_id
    )[0][0]

    missing = feedback(
        chat, "k-missing", target_type="fact", target_id=str(uuid4()), feedback_type="confirm"
    )
    theirs = feedback(
        chat, "k-theirs", target_type="fact", target_id=str(foreign), feedback_type="delete"
    )
    # The caller can't tell them apart: the same 404 and the same detail.
    assert missing.status_code == theirs.status_code == 404
    assert (
        missing.json()["detail"]
        == theirs.json()["detail"]
        == "This fact doesn't exist or was deleted. Reload the page."
    )
    rows = owner_rows(
        database,
        "SELECT client_event_id, handler_status, reject_reason FROM feedback_events"
        " WHERE user_id = :u ORDER BY seq",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in rows] == [
        ("k-missing", "rejected", "target_not_found"),
        ("k-theirs", "rejected", "target_not_found"),
    ]
    # Only the other user's target is a security audit event, naming no content.
    audits = owner_rows(
        database,
        "SELECT target_id, details FROM audit_log WHERE action = 'feedback.foreign_target'"
        " AND user_id = :u",
        u=tenant.user_id,
    )
    assert [(a[0], a[1]["feedback_type"]) for a in audits] == [(str(foreign), "delete")]
    # Their fact is untouched, and a repeat of the key answers the stored rejection again.
    assert owner_rows(
        database,
        "SELECT count(*) FROM fact_versions WHERE fact_id = :f AND claim_status = 'deleted'",
        f=foreign,
    ) == [(0,)]
    again = feedback(
        chat, "k-theirs", target_type="fact", target_id=str(foreign), feedback_type="delete"
    )
    assert again.status_code == 404
    assert owner_rows(
        database, "SELECT count(*) FROM feedback_events WHERE user_id = :u", u=tenant.user_id
    ) == [(2,)]
    # Nothing rejected is queued for the worker.
    assert owner_rows(
        database,
        "SELECT count(*) FROM outbox_events WHERE event_type = 'feedback.accepted'"
        " AND user_id = :u",
        u=tenant.user_id,
    ) == [(0,)]


def test_invalid_feedback_is_stored_as_rejected_with_its_reason(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = fact_of(chat)
    cases: list[tuple[str, dict[str, Any], int, str]] = [
        ("k-type", {"feedback_type": "acted"}, 422, "type_not_allowed"),
        ("k-value", {"feedback_type": "correct"}, 422, "value_required"),
        (
            "k-stale",
            {"feedback_type": "save", "expected_row_version": 999},
            412,
            "target_changed",
        ),
    ]
    for key, extra, status, reason in cases:
        response = feedback(chat, key, target_type="fact", target_id=fact["id"], **extra)
        assert response.status_code == status, (key, response.text)
        stored = owner_rows(
            pipe.db,
            "SELECT id, handler_status, reject_reason FROM feedback_events"
            " WHERE client_event_id = :k AND user_id = :u",
            k=key,
            u=tenant.user_id,
        )
        assert [tuple(r)[1:] for r in stored] == [("rejected", reason)], key
        read = chat.get(f"/api/v1/feedback/{stored[0][0]}").json()
        assert read["handler_status"] == "rejected" and read["reason"] == reason
    # The fact is as it was: nothing rejected changed it.
    assert fact_of(chat)["row_version"] == fact["row_version"]


def test_tc_4_17_03_a_failing_handler_is_retried_5_times_then_dead_lettered(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient, failing: list[bool]
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = fact_of(chat)
    dead_before = dead_letters()

    first = feedback(
        chat,
        "k-fails",
        target_type="fact",
        target_id=fact["id"],
        feedback_type="correct",
        value="Saturday 28 March 2026, 10:00",
    )
    # Stored and accepted, not applied: 202 pending ("Saving…" in the web app).
    assert first.status_code == 202 and first.json()["handler_status"] == "pending"
    feedback_id = first.json()["id"]
    assert event_row(pipe, feedback_id) == ("pending", None, 1, 1, "RuntimeError", False)
    (delivery,) = accepted_events(pipe, feedback_id)

    # The worker's deliveries: the 1st to 4th retries fail and raise, so the task retries.
    for retry in range(1, 5):
        with pytest.raises(FeedbackHandlerFailedError):
            dispatch(pipe.deps, delivery)
        assert event_row(pipe, feedback_id)[:3] == ("pending", None, 1 + retry)
    # The 5th retry fails too: dead-lettered, and the delivery ends (no more retries).
    assert dispatch(pipe.deps, delivery) == ["feedback_handler"]
    assert event_row(pipe, feedback_id) == ("dead", None, 6, 1, "RuntimeError", True)
    assert dispatch(pipe.deps, delivery) == []  # a redelivery is skipped
    assert dead_letters() == dead_before + 1
    # Nothing was half-applied, and the user sees the error with a retry.
    before = current(pipe, fact["id"])
    assert fact_of(chat)["row_version"] == fact["row_version"]
    shown = chat.get(f"/api/v1/feedback/{feedback_id}").json()
    assert shown["handler_status"] == "dead"
    # A repeat of the original request is the stored event, not a second one.
    repeat = feedback(
        chat,
        "k-fails",
        target_type="fact",
        target_id=fact["id"],
        feedback_type="correct",
        value="Saturday 28 March 2026, 10:00",
    )
    # The shared idempotency layer replays the first response (REQ-4.17-01); still one event.
    assert repeat.headers.get("Idempotent-Replayed") == "true"
    assert repeat.json()["id"] == feedback_id
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM feedback_events WHERE user_id = :u", u=tenant.user_id
    ) == [(1,)]

    # The user retries once the store is back: a new round, applied at once.
    failing.clear()
    retried = chat.post(
        f"/api/v1/feedback/{feedback_id}/retry", headers={"Idempotency-Key": "k-retry"}
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["handler_status"] == "applied"
    assert event_row(pipe, feedback_id)[:4] == ("applied", None, 1, 2)
    assert [e.aggregate_version for e in accepted_events(pipe, feedback_id)] == [1, 2]
    assert current(pipe, fact["id"]) == ("Saturday 28 March 2026, 10:00", "user_confirmed")
    assert before != current(pipe, fact["id"])
    # Only a dead event can be retried.
    again = chat.post(
        f"/api/v1/feedback/{feedback_id}/retry", headers={"Idempotency-Key": "k-retry-2"}
    )
    assert again.status_code == 409


def test_a_pending_event_is_applied_by_the_worker(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient, failing: list[bool]
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = fact_of(chat)
    first = feedback(
        chat, "k-later", target_type="fact", target_id=fact["id"], feedback_type="save"
    )
    assert first.status_code == 202
    failing.clear()
    pipe.drain()  # the relay delivers feedback.accepted; the worker's first retry applies it
    assert event_row(pipe, first.json()["id"])[:3] == ("applied", None, 2)
    assert current(pipe, fact["id"])[1] == "user_confirmed"


def test_an_old_event_applied_after_a_newer_one_changes_nothing(
    pipe: Pipeline,
    tenant: Tenant,
    script: Script,
    answers: Answers,
    chat: TestClient,
    failing: list[bool],
) -> None:
    """The latest by creation time wins (REQ-4.17-05), whatever order they were applied in."""
    setup(pipe, tenant, script, answers)
    answer = ask(chat, QUESTION)[1]
    target = {"target_type": "message", "target_id": answer["id"]}
    old = feedback(chat, "k-old", feedback_type="not_convincing", **target)
    assert old.status_code == 202
    failing.clear()
    new = feedback(chat, "k-new", feedback_type="convincing", **target)
    assert new.json()["handler_status"] == "applied"
    trust = chat.get("/api/v1/feedback/trust").json()["explanation_types"]
    (delivery,) = accepted_events(pipe, old.json()["id"])
    dispatch(pipe.deps, delivery)  # the old one, applied late
    assert event_row(pipe, old.json()["id"])[0] == "applied"
    stored = owner_rows(
        pipe.db, "SELECT response FROM feedback_events WHERE id = :i", i=old.json()["id"]
    )[0][0]
    assert stored["result"] == {"superseded_by": new.json()["id"]}
    assert chat.get("/api/v1/feedback/trust").json()["explanation_types"] == trust


def test_ignore_and_action_outcomes_record_engagement_and_a_behaviour_input(
    pipe: Pipeline, tenant: Tenant, chat: TestClient
) -> None:
    suggestion = card(pipe, tenant, "commitment_due")
    for kind in ("acted", "completed"):
        response = feedback(
            chat, f"k-{kind}", target_type="suggestion", target_id=suggestion, feedback_type=kind
        )
        assert response.status_code == 200, response.text
        assert response.json()["result"]["engagement"] == kind
    row = owner_rows(
        pipe.db, "SELECT status, engagement FROM suggestions WHERE id = :s", s=suggestion
    )
    assert [tuple(r) for r in row] == [("shown", "completed")]  # its status is unchanged
    inputs = owner_rows(
        pipe.db,
        "SELECT event_type FROM activity_events WHERE user_id = :u AND evidence_id = :s"
        " ORDER BY event_type",
        u=tenant.user_id,
        s=suggestion,
    )
    assert [r[0] for r in inputs] == ["app.suggestion_acted", "app.suggestion_completed"]
    # A withdrawn suggestion takes no outcome: rejected, 409.
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text("UPDATE suggestions SET status = 'withdrawn' WHERE id = :s"), {"s": suggestion}
        )
    closed = feedback(
        chat, "k-closed", target_type="suggestion", target_id=suggestion, feedback_type="ignore"
    )
    assert closed.status_code == 409
    assert owner_rows(
        pipe.db,
        "SELECT handler_status, reject_reason FROM feedback_events WHERE client_event_id = 'k-closed'",
    ) == [("rejected", "target_closed")]


def test_handler_status_moves_only_along_the_allowed_moves(
    pipe: Pipeline, tenant: Tenant, chat: TestClient
) -> None:
    suggestion = card(pipe, tenant, "commitment_due")
    applied = feedback(
        chat, "k-move", target_type="suggestion", target_id=suggestion, feedback_type="acted"
    ).json()["id"]
    pending = uuid4()
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        session.execute(
            text(
                "INSERT INTO feedback_events (id, user_id, client_event_id, target_type,"
                " target_id, feedback_type, handler_status, response, created_at) VALUES"
                " (:i, :u, 'k-direct', 'suggestion', :s, 'ignore', 'pending', '{}', now())"
            ),
            {"i": pending, "u": tenant.user_id, "s": suggestion},
        )
    refused = [
        (applied, "handler_status = 'pending'"),  # applied is final
        (applied, "handler_status = 'dead'"),
        (pending, "feedback_type = 'acted'"),  # content is immutable (column grant)
        (pending, "handler_status = 'pending', round = 2"),  # a new round only from dead
        (pending, "handler_status = 'rejected'"),  # a rejection needs its reason (check)
    ]
    for event_id, change in refused:
        with pytest.raises(DBAPIError), tenant_transaction(pipe.db.app, tenant.user_id) as session:
            session.execute(
                text(f"UPDATE feedback_events SET {change} WHERE id = :i"), {"i": event_id}
            )
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        session.execute(
            text(
                "UPDATE feedback_events SET attempts = 6, last_error = 'RuntimeError',"
                " handler_status = 'dead', handled_at = now() WHERE id = :i"
            ),
            {"i": pending},
        )
        session.execute(
            text(
                "UPDATE feedback_events SET handler_status = 'pending', round = 2, attempts = 0,"
                " handled_at = NULL WHERE id = :i"
            ),
            {"i": pending},
        )
    assert event_row(pipe, str(pending))[:4] == ("pending", None, 0, 2)
    assert isinstance(UUID(applied), UUID)
