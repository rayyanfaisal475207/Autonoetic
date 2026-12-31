# ruff: noqa: F811 - the fixtures imported from test_memory are parameters here
"""MVP3 M3-11 done-when, on generator v1 (``AUTONOETIC_SUGGESTION_GENERATOR=v1``):

* TC-4.15-02 on v1: each gate fails in turn and the candidate is suppressed with that gate's
  reason, REVALIDATE_AT_DELIVERY included (a scheduled item coming due, a snoozed card
  re-entering timing);
* TC-4.15-03 on v1: insufficient evidence gives an in-app insight phrased as a question only;
  excluding the source cancels the candidate; deleting the evidence of a delivered suggestion
  withdraws it and redacts it, its candidates included;
* every shown suggestion has a Why built from its stored components, and the runner-up its
  Why-not;
* the records: 1 to 3 candidates per need with all their components (REQ-4.15-06, -17).

Times: the tenant is in Asia/Karachi (UTC+5) and the clock starts on Monday 5 January 2026,
09:00 UTC (14:00 local). The proposal's deadline is Thursday 8 January, 17:00 local.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.suggestions.gates import WEIGHTS
from autonoetic.suggestions.service import reenter
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_briefs import add_meeting
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    pipe,
    script,
    tenant,
)
from tests.integration.test_pipeline import Pipeline
from tests.integration.test_suggestions import (
    current,
    feedback,
    sign_in,
    suggest_now,
    upload_source,
    with_proposal,
)

pytestmark = pytest.mark.integration

GEN = {"suggestion_generator": "v1"}
FULL = {"suggestion_generator": "v1", "need_detector": "v1", "timing_engine": "v1"}


def candidates(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    """Every v1 candidate, oldest pass first, winner first: rank, type, affordance, status,
    gate, reason codes, delivery band and whether it names its winner."""
    return owner_rows(
        pipe.db,
        "SELECT rank, candidate_type, action_affordance, status, gate, reason_codes,"
        " delivery_band, runner_up_of IS NOT NULL FROM suggestion_candidates"
        " WHERE user_id = :u AND generator = 'v1' ORDER BY created_at, run_id, rank, id",
        u=tenant.user_id,
    )


def winners(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    return [c for c in candidates(pipe, tenant) if c[0] == 1]


def set_sql(pipe: Pipeline, tenant: Tenant, statement: str) -> None:
    with pipe.db.owner.begin() as conn:
        conn.execute(text(statement), {"u": tenant.user_id})


def rewrite_versions(pipe: Pipeline, tenant: Tenant, assignments: str) -> None:
    """Changes a stored fact version in place, as a test fixture only: fact versions are
    append-only, so the trigger is bypassed for this one statement."""
    with pipe.db.owner.begin() as conn:
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(
            text(f"UPDATE fact_versions SET {assignments} WHERE user_id = :u"),
            {"u": tenant.user_id},
        )


def allowed(definition: str) -> set[str]:
    """The values a list CHECK constraint allows."""
    return set(definition.split("'{", 1)[1].split("}'", 1)[0].split(","))


# --- the card, its records, its Why and Why-not --------------------------------------------


def test_a_v1_card_is_the_top_candidate_with_its_components_why_and_why_not(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    with_proposal(pipe, tenant, script)
    with sign_in(pipe, tenant, **GEN) as client:
        got = suggest_now(client)
        card = got["suggestion"]
    assert got["reason"] == "shown" and card["rule"] == "deadline_at_risk"
    assert card["title"] == "FYP Proposal proposal submission is due Thursday 8 January 17:00"
    assert card["body"].startswith("Your sources state the deadline as")
    assert "nothing is added until you confirm it" in card["body"]
    assert card["action_affordance"] == "draft_calendar_event"
    assert card["action_label"] == "Draft a calendar event"
    assert card["delivery_band"] in ("normal", "high") and not card["as_question"]
    # 1 to 3 typed candidates; the runner-up names its winner (REQ-4.15-05).
    assert candidates(pipe, tenant) == [
        (1, "schedule_session", "draft_calendar_event", "eligible", None, ["GATES_PASSED"],
         card["delivery_band"], False),
        (2, "confirm_deadline", "draft_task", "runner_up", None, ["RUNNER_UP"],
         owner_rows(pipe.db, "SELECT delivery_band FROM suggestion_candidates"
                    " WHERE user_id = :u AND rank = 2", u=tenant.user_id)[0][0], True),
    ]  # fmt: skip
    [(cid, components, fields, need_conf, dup, safety, package, version, items)] = owner_rows(
        pipe.db,
        "SELECT c.id, c.components, c.fields, c.need_confidence, c.duplicate_risk,"
        " c.action_safety_confidence, c.package_status, c.config_version, c.source_item_ids"
        " FROM suggestion_candidates c JOIN suggestions s ON s.candidate_id = c.id"
        " WHERE s.id = :s",
        s=card["id"],
    )
    # Every component of P is stored, and P is their weighted sum (REQ-4.15-06).
    assert set(components) == set(WEIGHTS)
    assert card["score"] == pytest.approx(
        sum(WEIGHTS[k] * components[k] for k in WEIGHTS), abs=1e-4
    )
    assert (need_conf, dup, safety, package) == (1.0, 0.0, 0.9, "sufficient")
    assert version.startswith("suggestion-generator-") and len(items) == 1
    assert owner_rows(pipe.db, "SELECT 1 FROM config_versions WHERE id = :v", v=version)
    # Each field lists the evidence it was filled from, and that is the card's evidence.
    cited = {c["evidence_ref"] for c in card["citations"]}
    assert [f["name"] for f in fields] == ["title", "body", "why_now"]
    assert all(f["evidence_ids"] and set(f["evidence_ids"]) <= cited for f in fields)
    assert fields[0]["text"] == card["title"]

    # Why: the stored components, most contributing first, each with its top evidence.
    why = card["why"]
    assert why["score"] == card["score"] and why["delivery_band"] == card["delivery_band"]
    assert [c["contribution"] for c in why["components"]] == sorted(
        (c["contribution"] for c in why["components"]), reverse=True
    )
    for c in why["components"]:
        assert c["value"] == pytest.approx(components[c["name"]])
        assert c["weight"] == WEIGHTS[c["name"]]
        [top] = c["evidence"]
        assert top["evidence_kind"] == "fact_version" and top["info_type"] is not None
    assert why["need_confidence"] == 1.0 and why["action_safety_confidence"] == 0.9
    # Why-not: the runner-up and the recorded differences, never generated text.
    why_not = card["why_not"]
    assert why_not["candidate_type"] == "confirm_deadline"
    assert why_not["title"] == card["title"]  # the same package, another template
    assert {f["factor"] for f in why_not["losing_factors"]} == {"usefulness", "actionability"}
    assert why_not["score"] < card["score"]


def test_a_card_from_a_need_cites_the_needs_evidence_in_its_citations_and_why(
    pipe: Pipeline, tenant: Tenant
) -> None:
    """A meeting Need Detector v1 found from its participants alone (no document links it, so
    it has no MVP 1 card): the card cites the meeting, and its Why shows it (MVP 3 M3-26)."""
    event = add_meeting(pipe, tenant, title="Weekly catch-up")
    v1 = {"need_detector": "v1", "suggestion_generator": "v1"}
    with sign_in(pipe, tenant, **v1) as client:
        card = suggest_now(client)["suggestion"]
    assert card is not None and card["rule"] == "meeting_prep_due"
    assert [(c["evidence_kind"], c["evidence_ref"]) for c in card["citations"]] == [
        ("calendar_event", str(event))
    ]
    assert card["citations"][0]["label"] == "Weekly catch-up"
    shown = {
        (e["evidence_kind"], e["evidence_ref"])
        for c in card["why"]["components"] for e in c["evidence"]
    }  # fmt: skip
    assert shown == {("calendar_event", str(event))}
    # The candidate lists the meeting's source item, as cards with MVP 1 evidence do.
    [(items,)] = owner_rows(
        pipe.db,
        "SELECT c.source_item_ids FROM suggestion_candidates c"
        " JOIN suggestions s ON s.candidate_id = c.id WHERE s.id = :s",
        s=card["id"],
    )
    assert len(items) == 1


def test_every_shown_suggestion_has_a_why_also_on_v0(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    with_proposal(pipe, tenant, script)
    with sign_in(pipe, tenant) as client:
        card = suggest_now(client)["suggestion"]
        history = client.get("/api/v1/suggestions").json()
    assert card["why"]["components"] and card["why_not"] is None
    assert {c["name"] for c in card["why"]["components"]} == set(WEIGHTS)
    for c in card["why"]["components"]:
        assert c["value"] == pytest.approx(card["components"].get(c["name"], 0.0))
    assert history[0]["why"] == card["why"]


def test_the_full_pipeline_records_timing_confidence_with_the_candidate(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    with_proposal(pipe, tenant, script)
    with sign_in(pipe, tenant, **FULL) as client:
        card = suggest_now(client)["suggestion"]
    assert card is not None and card["why"]["timing_confidence"] is not None
    [(confidence, decision)] = owner_rows(
        pipe.db,
        "SELECT c.timing_confidence, t.decision FROM suggestion_candidates c"
        " JOIN timing_decisions t ON t.candidate_id = c.id WHERE c.user_id = :u AND c.rank = 1",
        u=tenant.user_id,
    )
    assert decision == "in_app_only" and confidence == card["why"]["timing_confidence"]
    # Need Detector v1's record is the one the candidates point at.
    [(detector,)] = owner_rows(
        pipe.db,
        "SELECT DISTINCT n.detector FROM need_predictions n"
        " JOIN suggestion_candidates c ON c.need_id = n.id WHERE n.user_id = :u",
        u=tenant.user_id,
    )
    assert detector == "v1"


# --- TC-4.15-02 on v1: each gate fails in turn ------------------------------------------------


def _auth(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    client.post(f"/api/v1/sources/{upload_source(pipe, tenant)}/permissions/proactive/deny")


def _fresh(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    set_sql(pipe, tenant, "UPDATE fact_versions SET stale_after = '2026-01-01' WHERE user_id = :u")


def _conflict(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    set_sql(pipe, tenant, "UPDATE facts SET group_status = 'disputed' WHERE user_id = :u")


def _unresolved(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    set_sql(pipe, tenant, "UPDATE facts SET group_status = 'unresolved' WHERE user_id = :u")


def _duplicate(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    with sign_in(pipe, tenant, **GEN) as first:
        card = suggest_now(first)["suggestion"]
        assert feedback(first, card["id"], "accept").status_code == 200


def _blocked(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    with sign_in(pipe, tenant, **GEN) as first:
        card = suggest_now(first)["suggestion"]
        assert feedback(first, card["id"], "dismiss").status_code == 200


def _budget(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    assert client.post("/api/v1/suggestions/fewer").json() == {"notification_mode": "minimal"}


GATE_CASES: list[tuple[str, str, Callable[[Pipeline, Tenant, TestClient], None]]] = [
    ("AUTH", "authorization", _auth),
    ("FRESH", "freshness", _fresh),
    ("CONFLICT", "conflict", _conflict),
    ("UNRESOLVED", "unresolved", _unresolved),
    ("NOT_DUPLICATE", "duplicate", _duplicate),
    ("NOT_BLOCKED", "blocked", _blocked),
    ("BUDGET", "budget", _budget),
]


@pytest.mark.parametrize(("gate", "reason", "make"), GATE_CASES, ids=[c[0] for c in GATE_CASES])
def test_tc_4_15_02_each_v1_gate_fails_in_turn_with_its_reason_recorded(
    pipe: Pipeline,
    tenant: Tenant,
    script: Script,
    gate: str,
    reason: str,
    make: Callable[[Pipeline, Tenant, TestClient], None],
) -> None:
    with_proposal(pipe, tenant, script)
    with sign_in(pipe, tenant, **GEN) as client:
        make(pipe, tenant, client)
        assert suggest_now(client) == {"suggestion": None, "reason": reason}
    [last] = [w for w in winners(pipe, tenant) if w[3] == "suppressed"]
    assert (last[3], last[4], last[5][0], last[6]) == ("suppressed", gate, f"GATE_{gate}", "silent")
    # The gated winner's timing record says so too (and the runner-up was never gated).
    [(decision, why)] = owner_rows(
        pipe.db,
        "SELECT t.decision, t.reason FROM timing_decisions t"
        " JOIN suggestion_candidates c ON c.id = t.candidate_id"
        " WHERE c.user_id = :u AND c.gate = :g",
        u=tenant.user_id,
        g=gate,
    )
    assert (decision, why) == ("suppress", gate)
    assert all(c[4] is None for c in candidates(pipe, tenant) if c[0] > 1)


# --- REVALIDATE_AT_DELIVERY --------------------------------------------------------------------


def _scheduled(pipe: Pipeline, tenant: Tenant, script: Script) -> datetime:
    """The deadline, at Tuesday 00:00 local inside quiet hours: scheduled for 07:00 local."""
    with_proposal(pipe, tenant, script)
    pipe.clock.advance(timedelta(hours=10))
    with sign_in(pipe, tenant, **FULL) as client:
        profile = {"quiet_hours": {"start": "22:00", "end": "07:00"}}
        assert client.patch("/api/v1/profile", json=profile).status_code == 200
        assert current(client) == {"suggestion": None, "reason": "timing"}
    [(at,)] = owner_rows(
        pipe.db,
        "SELECT scheduled_for FROM timing_decisions WHERE user_id = :u AND decision = 'schedule_at'",
        u=tenant.user_id,
    )
    assert at == datetime(2026, 1, 6, 2, 0, tzinfo=UTC)
    return at  # type: ignore[no-any-return]


def _delivery_checks(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    return owner_rows(
        pipe.db,
        "SELECT c.status, c.gate, c.reason_codes, t.decision, t.reason"
        " FROM suggestion_candidates c JOIN timing_decisions t ON t.candidate_id = c.id"
        " WHERE c.user_id = :u AND c.delivery_of IS NOT NULL ORDER BY c.created_at, c.id",
        u=tenant.user_id,
    )


def test_a_scheduled_item_that_still_holds_is_revalidated_and_delivered_at_its_time(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    at = _scheduled(pipe, tenant, script)
    pipe.clock.set(at)
    with sign_in(pipe, tenant, **FULL) as client:
        got = current(client)
    assert got["reason"] == "shown" and got["suggestion"]["rule"] == "deadline_at_risk"
    [(status, gate, codes, decision, _)] = _delivery_checks(pipe, tenant)
    assert (status, gate, decision) == ("eligible", None, "deliver_now")
    assert "REVALIDATED_AT_DELIVERY" in codes


def test_a_scheduled_item_whose_state_changed_fails_revalidate_at_delivery(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    at = _scheduled(pipe, tenant, script)
    # The deadline moves two hours later before the slot: the scheduled item no longer holds.
    rewrite_versions(pipe, tenant, "valid_until = valid_until + interval '2 hours'")
    pipe.clock.set(at)
    with sign_in(pipe, tenant, **FULL) as client:
        got = current(client)
    [(status, gate, codes, decision, why)] = _delivery_checks(pipe, tenant)
    assert (status, gate, decision, why) == (
        "suppressed",
        "REVALIDATE_AT_DELIVERY",
        "suppress",
        "GATE_REVALIDATE_AT_DELIVERY",
    )
    assert codes == ["GATE_REVALIDATE_AT_DELIVERY", "STATE_CHANGED"]
    # The changed need is a new item: it goes through the pipeline on its own.
    assert got["reason"] == "shown" and "Thursday 8 January 19:00" in got["suggestion"]["title"]
    # Each pass decides once: the cancelled item does not come due again.
    with sign_in(pipe, tenant, **FULL) as again:
        current(again)
    assert len(_delivery_checks(pipe, tenant)) == 1


def test_a_scheduled_item_whose_need_is_gone_is_cancelled_at_delivery(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    at = _scheduled(pipe, tenant, script)
    rewrite_versions(pipe, tenant, "valid_until = '2026-01-05'")
    pipe.clock.set(at)
    with sign_in(pipe, tenant, **FULL) as client:
        assert current(client) == {"suggestion": None, "reason": "nothing_due"}
    [(status, gate, codes, decision, _)] = _delivery_checks(pipe, tenant)
    assert (status, gate, codes[1], decision) == (
        "suppressed",
        "REVALIDATE_AT_DELIVERY",
        "NEED_GONE",
        "suppress",
    )


@pytest.mark.parametrize("changed", [False, True], ids=["holds", "changed"])
def test_a_snoozed_card_re_entering_timing_is_revalidated_at_delivery(
    pipe: Pipeline, tenant: Tenant, script: Script, changed: bool
) -> None:
    with_proposal(pipe, tenant, script)
    with sign_in(pipe, tenant, **FULL) as client:
        card = suggest_now(client)["suggestion"]
        assert feedback(client, card["id"], "snooze", snooze_hours=2).status_code == 200
    if changed:
        rewrite_versions(pipe, tenant, "valid_until = valid_until - interval '1 hour'")
    pipe.clock.advance(timedelta(hours=2, minutes=1))
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        outcome = reenter(session, user_id=tenant.user_id, now=pipe.clock.now(), generator="v1")
    assert outcome == "reentered:1"
    [(gate, codes, key)] = owner_rows(
        pipe.db,
        "SELECT c.gate, c.reason_codes, t.reentry_key FROM suggestion_candidates c"
        " JOIN timing_decisions t ON t.candidate_id = c.id"
        " WHERE c.user_id = :u AND t.reentry_key IS NOT NULL",
        u=tenant.user_id,
    )
    assert key == f"suggestion:{card['id']}"
    if changed:
        assert gate == "REVALIDATE_AT_DELIVERY" and codes[0] == "GATE_REVALIDATE_AT_DELIVERY"
    else:
        assert gate is None and "REVALIDATED_AT_DELIVERY" in codes


# --- TC-4.15-03 on v1 --------------------------------------------------------------------------


def test_tc_4_15_03_insufficient_evidence_is_an_in_app_question_only(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    with_proposal(pipe, tenant, script)
    rewrite_versions(pipe, tenant, "confidence = 0.5")  # an unconfirmed, unsure deadline
    pipe.clock.advance(timedelta(hours=4))  # inside the deadline's lead window
    with sign_in(pipe, tenant, **FULL) as client:
        got = current(client)
    card = got["suggestion"]
    assert got["reason"] == "shown" and card["as_question"]
    assert card["title"] == "Is FYP Proposal proposal submission due Thursday 8 January 17:00?"
    assert card["delivery_band"] == "insight"
    [(package, band)] = owner_rows(
        pipe.db,
        "SELECT package_status, delivery_band FROM suggestion_candidates"
        " WHERE user_id = :u AND rank = 1",
        u=tenant.user_id,
    )
    assert (package, band) == ("insufficient", "insight")
    # Never a notification: the Timing Engine keeps it in the app.
    [(decision, codes)] = owner_rows(
        pipe.db,
        "SELECT decision, reason_codes FROM timing_decisions WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert decision == "in_app_only" and "INSUFFICIENT_EVIDENCE" in codes


def test_tc_4_15_03_excluding_the_source_cancels_the_candidate(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    with_proposal(pipe, tenant, script)
    with sign_in(pipe, tenant, **FULL) as client:
        _auth(pipe, tenant, client)
        assert suggest_now(client) == {"suggestion": None, "reason": "authorization"}
    assert [w[3:5] for w in winners(pipe, tenant)] == [("suppressed", "AUTH")]


def test_tc_4_15_03_deleting_the_evidence_withdraws_and_redacts_the_v1_card(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    item_id = with_proposal(pipe, tenant, script)
    with sign_in(pipe, tenant, **FULL) as client:
        card = suggest_now(client)["suggestion"]
        assert card is not None and card["why_not"] is not None
        request_document_deletion(pipe.db.app, pipe.ctx(tenant), item_id, now=pipe.clock.now())
        pipe.drain()
        [withdrawn] = client.get("/api/v1/suggestions").json()
    assert withdrawn["status"] == "withdrawn" and withdrawn["status_reason"] == "evidence_deleted"
    text_left = " ".join([withdrawn["title"], withdrawn["body"], withdrawn["why_now"]])
    assert "proposal" not in text_left.lower() and "January" not in text_left
    assert withdrawn["why_not"] is None
    assert all(c["evidence"] == [] for c in withdrawn["why"]["components"])
    # No candidate keeps the text or a reference to the deleted item.
    rows = owner_rows(
        pipe.db,
        "SELECT fields, component_evidence, source_item_ids, redacted_at IS NOT NULL"
        " FROM suggestion_candidates WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert rows and all(r == ([], {}, [], True) for r in rows)
    report = owner_rows(
        pipe.db, "SELECT report FROM deletion_requests WHERE target = :t", t=str(item_id)
    )[0][0]
    assert report["residue"]["postgres"] == 0


def test_the_migration_keeps_mvp1_rows_and_refuses_an_incomplete_v1_row(pipe: Pipeline) -> None:
    names = {
        r[0]
        for r in owner_rows(
            pipe.db,
            "SELECT conname FROM pg_constraint WHERE conrelid = 'suggestion_candidates'::regclass",
        )
    }
    assert {
        "suggestion_candidates_v1_check",
        "suggestion_candidates_gate_check",
        "suggestion_candidates_status_check",
        "suggestion_candidates_runner_up_fk",
    } <= names
    [(definition,)] = owner_rows(
        pipe.db,
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE conname = 'suggestion_candidates_gate_check'",
    )
    assert {"authorization", "budget", "AUTH", "NOT_BLOCKED", "REVALIDATE_AT_DELIVERY"} <= (
        allowed(definition)
    )
    [(rules,)] = owner_rows(
        pipe.db,
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'suggestions_rule_check'",
    )
    assert {"deadline_changed", "contradiction_detected"} <= allowed(rules)
    [(types,)] = owner_rows(
        pipe.db,
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE conname = 'notifications_need_type_check'",
    )
    assert "schedule_conflict" in allowed(types)
    with pytest.raises(Exception, match="suggestion_candidates_v1_check"):
        with pipe.db.owner.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO suggestion_candidates (id, user_id, run_id, need_id, score,"
                    " components, status, created_at, generator) VALUES (:i, :i, :i, :i, 0.5,"
                    " '{}', 'eligible', now(), 'v1')"
                ),
                {"i": UUID(int=7)},
            )
