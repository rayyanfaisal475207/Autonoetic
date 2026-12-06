"""MVP1 10 done-when: silence cases produce no card, the gate tests pass, the budget is
enforced, and deleted evidence withdraws the card.

Times: the tenant is in Asia/Karachi (UTC+5) and the clock starts on Monday 5 January 2026,
09:00 UTC (14:00 local).
"""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.connectors import ItemKind, Provider, SourceItemEnvelope
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.calendar.sink import CalendarSink
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from tests.integration.helpers import PASSWORD, START, Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    claim,
    entity,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

PROPOSAL = (
    "FYP Proposal\n\n"
    "The proposal submission deadline is Thursday 8 January 2026, 17:00.\n\n"
    "Bilal will share the lab notes by Wednesday 7 January 2026."
)
DEADLINE_QUOTE = "The proposal submission deadline is Thursday 8 January 2026, 17:00."
NOTES_QUOTE = "Bilal will share the lab notes by Wednesday 7 January 2026."


def proposal_draft() -> dict[str, Any]:
    return {
        "document_kind": "official",
        "entities": [
            entity("e1", "FYP Proposal", "project", "FYP Proposal"),
            entity("e2", "Bilal", "person", NOTES_QUOTE),
        ],
        "claims": [
            claim(
                "e1",
                "has_deadline",
                DEADLINE_QUOTE,
                qualifier="proposal submission",
                date_text="Thursday 8 January 2026, 17:00",
                date_iso="2026-01-08T17:00",
            )
        ],
        "commitments": [
            {
                "description": "Share the lab notes",
                "owner": "e2",
                "due_text": "Wednesday 7 January 2026",
                "chunk": "C1",
                "quote": NOTES_QUOTE,
                "confidence": 0.8,
                "owner_confidence": 0.9,
            }
        ],
        "goals": [],
    }


def sign_in(pipe: Pipeline, tenant: Tenant) -> TestClient:
    """A new signed-in session (each has its own one-card budget)."""
    app = create_app(
        settings=Settings(environment="test"),
        engine=pipe.db.app,
        clock=pipe.clock,
        object_store=pipe.objects,
    )
    client = TestClient(app)
    response = client.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
    assert response.status_code == 204
    return client


@pytest.fixture
def client(pipe: Pipeline, tenant: Tenant) -> Iterator[TestClient]:
    with sign_in(pipe, tenant) as c:
        yield c


def with_proposal(pipe: Pipeline, tenant: Tenant, script: Script) -> UUID:
    script.on("FYP Proposal", proposal_draft())
    return upload(pipe, tenant, PROPOSAL, "FYP proposal.txt")


def add_event(pipe: Pipeline, tenant: Tenant, title: str, start_utc: str, end_utc: str) -> UUID:
    """A Calendar event through the real sink, as a sync would write it."""
    now = pipe.clock.now()
    sink = CalendarSink(
        user_id=tenant.user_id,
        source_id=tenant.source_id,
        data_class="synthetic",
        sensitivity="normal",
        default_tz="Asia/Karachi",
        window_start=now - timedelta(days=30),
        now=now,
    )
    event_id = f"ev-{uuid7(now).hex[:12]}"
    envelope = SourceItemEnvelope(
        provider=Provider.GOOGLE_CALENDAR,
        provider_item_id=event_id,
        item_kind=ItemKind.CALENDAR_EVENT,
        provider_version="1",
        structured={
            "id": event_id,
            "status": "confirmed",
            "summary": title,
            "start": {"dateTime": start_utc},
            "end": {"dateTime": end_utc},
            "updated": now.isoformat(),
        },
        origin_fingerprint=f"gcal:{event_id}",
    )
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        assert sink(session, envelope)
    return UUID(
        str(
            owner_rows(
                pipe.db,
                "SELECT id FROM calendar_events WHERE provider_event_id = :p",
                p=event_id,
            )[0][0]
        )
    )


def current(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/v1/suggestions/current")
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def suggest_now(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/v1/suggestions/suggest-now")
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def feedback(client: TestClient, suggestion_id: str, kind: str, **extra: Any) -> Any:
    return client.post(
        "/api/v1/feedback",
        json={
            "target_type": "suggestion",
            "target_id": suggestion_id,
            "feedback_type": kind,
            **extra,
        },
        headers={"Idempotency-Key": f"{kind}-{suggestion_id}-{sorted(extra.items())}"},
    )


def stages(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    """Each need's stage records (REQ-4.15-17), oldest pass first: need type, candidate
    status, first gate failed, timing decision, its reason, and whether all three records
    and the delivered suggestion share the pass's run."""
    return owner_rows(
        pipe.db,
        "SELECT n.need_type, c.status, c.gate, t.decision, t.reason,"
        " n.run_id = c.run_id AND c.run_id = t.run_id"
        " AND (t.suggestion_id IS NULL OR (SELECT s.run_id FROM suggestions s"
        " WHERE s.id = t.suggestion_id) = n.run_id)"
        " FROM need_predictions n JOIN suggestion_candidates c ON c.need_id = n.id"
        " JOIN timing_decisions t ON t.candidate_id = c.id"
        " WHERE n.user_id = :u ORDER BY n.created_at, n.id",
        u=tenant.user_id,
    )


def upload_source(pipe: Pipeline, tenant: Tenant) -> UUID:
    return UUID(
        str(
            owner_rows(
                pipe.db,
                "SELECT s.id FROM sources s WHERE s.user_id = :u AND s.source_type = 'upload'",
                u=tenant.user_id,
            )[0][0]
        )
    )


# --- delivery, timing and the budget ---------------------------------------------------------


def test_a_meeting_with_a_linked_document_gets_one_cited_card(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_proposal(pipe, tenant, script)
    pipe.clock.advance(timedelta(minutes=1))
    # Tomorrow 14:00 local, 24 h ahead: inside the 24 h lead window.
    add_event(pipe, tenant, "FYP proposal review", "2026-01-06T09:00:00Z", "2026-01-06T10:00:00Z")
    got = current(client)
    card = got["suggestion"]
    assert got["reason"] == "shown" and card["rule"] == "meeting_prep_due"
    assert card["title"].startswith("Prepare for “FYP proposal review” (tomorrow 14:00)")
    assert card["why_now"] == "Why now: it starts in 24 h."
    assert [c["evidence_kind"] for c in card["citations"]] == ["calendar_event", "chunk"]
    assert card["citations"][1]["label"] == "FYP proposal.txt"
    assert 0.5 <= card["score"] <= 1 and not card["requested"]
    # Each citation opens in the evidence inspector.
    for citation in card["citations"]:
        evidence = client.get(
            f"/api/v1/evidence/{citation['evidence_kind']}/{citation['evidence_ref']}"
        )
        assert evidence.status_code == 200, evidence.text

    # Reading again shows the same card (revalidated), never a second one.
    assert current(client)["suggestion"]["id"] == card["id"]
    # A new session the same day: the same topic is not repeated within 24 h.
    with sign_in(pipe, tenant) as other:
        assert current(other) == {"suggestion": None, "reason": "duplicate"}


def test_timing_suggest_now_and_the_session_budget(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_proposal(pipe, tenant, script)
    # The deadline is 75 h away: outside the 72 h lead window, so nothing is shown yet.
    assert current(client) == {"suggestion": None, "reason": "nothing_due"}
    # "Suggest now" looks further ahead (timing bypassed), but every gate still applies.
    card = suggest_now(client)["suggestion"]
    assert card["rule"] == "deadline_at_risk" and card["requested"]
    assert card["title"] == "FYP Proposal proposal submission is due Thursday 8 January 17:00"
    assert [c["evidence_kind"] for c in card["citations"]] == ["fact_version"]
    assert card["action_href"].startswith("/memory/")
    assert suggest_now(client)["suggestion"]["id"] == card["id"]

    # Each detection pass is a run (REQ-4.22-13, MC3): the silent one and the one that
    # delivered, which the card links to. A card already shown is reused without a new pass.
    runs = owner_rows(
        pipe.db,
        "SELECT a.trigger, a.termination_reason, a.status, a.config_version,"
        " d.trace->>'suggestion_id', d.trace->'needs', (SELECT s.run_id FROM suggestions s"
        " WHERE s.id::text = d.trace->>'suggestion_id') = a.id"
        " FROM agent_runs a JOIN decision_traces d ON d.run_id = a.id"
        " WHERE a.user_id = :u AND a.workflow = 'suggestion' ORDER BY a.trigger",
        u=tenant.user_id,
    )
    assert [(r[0], r[1], r[2]) for r in runs] == [
        ("system", "nothing_due", "succeeded"),
        ("user", "shown", "succeeded"),
    ]
    assert runs[0][3] == runs[1][3] and runs[0][3].startswith("suggestion-")
    assert runs[1][4] == card["id"] and runs[1][6] is True
    assert runs[1][5] == {"deadline_at_risk": 1}
    # Stage records (REQ-4.15-17): the silent pass detected nothing; the delivering pass
    # recorded the need, its eligible candidate and the decision to deliver it now.
    assert stages(pipe, tenant) == [
        ("deadline_at_risk", "eligible", None, "deliver_now", "shown", True)
    ]

    # "Not now" for 2 h: the session's one card is used, so nothing else appears.
    snoozed = feedback(client, card["id"], "snooze", snooze_hours=2)
    assert snoozed.status_code == 200 and snoozed.json()["handler_status"] == "applied"
    assert current(client) == {"suggestion": None, "reason": "budget"}
    assert suggest_now(client) == {"suggestion": None, "reason": "budget"}

    with sign_in(pipe, tenant) as second:
        assert suggest_now(second)["reason"] == "duplicate"  # still snoozed
        pipe.clock.advance(timedelta(hours=3))
        # Snooze over: the highest-scoring need comes back in this session.
        again = suggest_now(second)["suggestion"]
        assert again is not None and again["id"] != card["id"]

    history = client.get("/api/v1/suggestions").json()
    assert [h["status"] for h in history] == ["shown", "snoozed"]


def test_the_daily_budget_caps_cards_across_sessions(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    with_proposal(pipe, tenant, script)
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        for i in range(10):
            session.execute(
                text(
                    "INSERT INTO suggestions (id, user_id, auth_session_id, rule, topic_key,"
                    " state_hash, title, body, why_now, score, components, status, due_at,"
                    " delivered_at, updated_at) VALUES (gen_random_uuid(), :u, gen_random_uuid(),"
                    " 'deadline_at_risk', :t, 'sha256:x', 'Earlier', 'Earlier', 'Earlier', 0.7,"
                    " '{}'::jsonb, 'accepted', :d, :n, :n)"
                ),
                {
                    "u": tenant.user_id,
                    "t": f"other:{i}",
                    "d": pipe.clock.now() + timedelta(days=1),
                    "n": pipe.clock.now() - timedelta(hours=1),
                },  # fmt: skip
            )
    with sign_in(pipe, tenant) as client:
        assert suggest_now(client) == {"suggestion": None, "reason": "budget"}


# --- silence cases: every gate --------------------------------------------------------------


def test_silence_when_suggestions_are_off_or_nothing_is_linked(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    # No data at all.
    assert suggest_now(client) == {"suggestion": None, "reason": "nothing_due"}
    # An event that no document is about.
    add_event(pipe, tenant, "Dentist appointment", "2026-01-06T09:00:00Z", "2026-01-06T10:00:00Z")
    assert current(client) == {"suggestion": None, "reason": "nothing_due"}
    # Off: nothing, whatever is due.
    with_proposal(pipe, tenant, script)
    assert client.patch("/api/v1/profile", json={"notification_mode": "off"}).status_code == 200
    assert suggest_now(client) == {"suggestion": None, "reason": "off"}
    assert client.get("/api/v1/suggestions").json() == []


def test_silence_when_the_source_may_not_be_used_for_suggestions(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_proposal(pipe, tenant, script)
    source = upload_source(pipe, tenant)
    denied = client.post(f"/api/v1/sources/{source}/permissions/proactive/deny")
    assert denied.status_code in (200, 204), denied.text
    assert suggest_now(client) == {"suggestion": None, "reason": "authorization"}
    # TC-4.15-02: the candidate is suppressed with the gate that failed, and so is timing.
    assert stages(pipe, tenant) == [
        ("deadline_at_risk", "suppressed", "authorization", "suppress", "authorization", True)
    ]


def test_silence_when_sources_disagree(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_proposal(pipe, tenant, script)
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text("UPDATE facts SET group_status = 'disputed' WHERE user_id = :u"),
            {"u": tenant.user_id},
        )
    assert suggest_now(client) == {"suggestion": None, "reason": "conflict"}
    assert stages(pipe, tenant) == [
        ("deadline_at_risk", "suppressed", "conflict", "suppress", "conflict", True)
    ]


def test_silence_for_unconfirmed_uncertain_or_finished_commitments(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    draft = proposal_draft()
    draft["claims"] = []  # only the commitment
    script.on("FYP Proposal", draft)
    upload(pipe, tenant, PROPOSAL, "FYP proposal.txt")
    # Proposed, not confirmed: not a need.
    assert suggest_now(client) == {"suggestion": None, "reason": "nothing_due"}
    queue = client.get("/api/v1/memory/confirmations").json()
    proposal = next(q for q in queue if q["kind"] == "commitment")
    assert (
        client.post(f"/api/v1/memory/confirmations/{proposal['proposal_id']}/confirm").status_code
        == 200
    )

    def set_status(status: str) -> None:
        with pipe.db.owner.begin() as conn:
            conn.execute(
                text("UPDATE commitments SET status = :s WHERE user_id = :u"),
                {"s": status, "u": tenant.user_id},
            )

    set_status("uncertain")  # the owner could not be checked
    assert suggest_now(client) == {"suggestion": None, "reason": "freshness"}
    set_status("done")
    assert suggest_now(client) == {"suggestion": None, "reason": "unresolved"}
    set_status("open")
    card = suggest_now(client)["suggestion"]
    assert card["rule"] == "commitment_due"
    assert card["title"] == "Share the lab notes — due Wednesday 7 January"
    assert card["body"] == "Bilal agreed to this. You confirmed it as a commitment."


def test_minimal_mode_only_shows_what_is_due_within_a_day(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_proposal(pipe, tenant, script)
    assert client.post("/api/v1/suggestions/fewer").json() == {"notification_mode": "minimal"}
    assert suggest_now(client) == {"suggestion": None, "reason": "budget"}
    pipe.clock.advance(timedelta(hours=60))  # deadline 15 h away
    card = suggest_now(client)["suggestion"]
    assert card is not None and card["rule"] == "deadline_at_risk"


def test_dont_suggest_this_blocks_the_topic_and_too_many_means_minimal(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_proposal(pipe, tenant, script)
    pipe.clock.advance(timedelta(hours=40))  # inside both lead windows
    card = current(client)["suggestion"]
    assert card is not None
    convincing = feedback(client, card["id"], "convincing")
    assert convincing.json()["handler_status"] == "pending"
    dismissed = feedback(client, card["id"], "dismiss", reason="too_many")
    assert dismissed.status_code == 200
    assert dismissed.json()["result"] == {"notification_mode": "minimal", "status": "dismissed"}
    assert client.get("/api/v1/profile").json()["notification_mode"] == "minimal"
    # Idempotent: the same request replays its first response.
    again = feedback(client, card["id"], "dismiss", reason="too_many")
    assert again.headers["idempotent-replayed"] == "true"
    assert again.json() == dismissed.json()
    with sign_in(pipe, tenant) as other:
        pipe.clock.advance(timedelta(hours=25))
        assert suggest_now(other) == {"suggestion": None, "reason": "duplicate"}  # blocked


# --- revalidation and withdrawal ------------------------------------------------------------


def test_deleting_the_cited_document_withdraws_the_card(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    item_id = with_proposal(pipe, tenant, script)
    card = suggest_now(client)["suggestion"]
    assert card is not None

    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item_id, now=pipe.clock.now())
    pipe.drain()
    assert current(client)["suggestion"] is None
    [withdrawn] = client.get("/api/v1/suggestions").json()
    assert withdrawn["status"] == "withdrawn" and withdrawn["status_reason"] == "evidence_deleted"
    assert withdrawn["citations"] == []
    text_left = " ".join([withdrawn["title"], withdrawn["body"], withdrawn["why_now"]])
    assert "proposal" not in text_left.lower() and "January" not in text_left
    report = owner_rows(
        pipe.db, "SELECT status, report FROM deletion_requests WHERE target = :t", t=str(item_id)
    )[0]
    assert report[0] == "completed" and report[1]["residue"]["postgres"] == 0
    # The need record keeps no reference to the deleted item.
    assert owner_rows(
        pipe.db,
        "SELECT status, evidence FROM need_predictions WHERE user_id = :u",
        u=tenant.user_id,
    ) == [("withdrawn", [])]
    # A withdrawn card can't be acted on.
    assert feedback(client, card["id"], "accept").status_code == 409


def test_a_shown_card_is_withdrawn_when_its_source_is_no_longer_allowed(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_proposal(pipe, tenant, script)
    card = suggest_now(client)["suggestion"]
    assert card is not None
    client.post(f"/api/v1/sources/{upload_source(pipe, tenant)}/permissions/proactive/deny")
    assert current(client) == {"suggestion": None, "reason": "budget"}
    [withdrawn] = client.get("/api/v1/suggestions").json()
    assert withdrawn["status_reason"] == "evidence_unavailable" and withdrawn["citations"] == []


def test_a_card_whose_need_changed_or_passed_is_not_shown(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    with_proposal(pipe, tenant, script)
    card = suggest_now(client)["suggestion"]
    assert card is not None and card["rule"] == "deadline_at_risk"
    pipe.clock.advance(timedelta(hours=80))  # the deadline has passed
    assert current(client)["suggestion"] is None
    assert client.get("/api/v1/suggestions").json()[0]["status"] == "expired"


def test_feedback_on_a_missing_suggestion_is_404(client: TestClient) -> None:
    assert feedback(client, str(uuid7(START)), "accept").status_code == 404
