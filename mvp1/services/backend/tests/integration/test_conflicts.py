"""MVP2 2: the global conflict hierarchy end to end (SRS REQ-4.7-09, REQ-4.7-11, REQ-4.7-16,
REQ-4.7-17, REQ-4.3-17; test plan TC-4.3-07, TC-4.7-07).

The model is the scripted stub of ``test_memory``: every test knows what each document "said".
"""

from datetime import timedelta
from email.message import EmailMessage
from typing import Any
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Suggestion, SuggestionEvidence
from autonoetic.ingestion.service import add_version, upload_document
from autonoetic.world_state import dependents
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    OUTLINE,
    Script,
    claim,
    client,
    entity,
    facts,
    outline_draft,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline
from tests.integration.test_temporal import midterm_fact

pytestmark = pytest.mark.integration


def topic_note(marker: str, kind: str, topic: str) -> tuple[str, dict[str, Any]]:
    """A stable claim with a text value (a person's name would go through identity review)."""
    line = f"{marker}: the CS-401 project topic is {topic}."
    return line, {
        "document_kind": kind,
        "entities": [entity("e1", "CS-401", "project", line)],
        "claims": [claim("e1", "topic_of", line, qualifier="project", value=topic)],
    }


def upload_tagged(pipe: Pipeline, tenant: Tenant, body: str, name: str, tag: str) -> UUID:
    result = upload_document(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        body.encode(),
        name,
        now=pipe.clock.now(),
        authority_tag=tag,
    )
    pipe.drain()
    return result.item_id


def say(pipe: Pipeline, tenant: Tenant, script: Script, marker: str, kind: str, topic: str) -> UUID:
    line, draft = topic_note(marker, kind, topic)
    script.on(marker, draft)
    return upload(pipe, tenant, line, f"{marker}.txt")


def topics(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    return [row[:3] for row in facts(pipe, tenant)[("topic_of", "project")]]


def groups(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in owner_rows(
            pipe.db,
            "SELECT kind, status, needs_review, opened_reason, resolution, resolved_reason"
            " FROM conflict_groups WHERE user_id = :u ORDER BY opened_at, id",
            u=tenant.user_id,
        )
    ]


def conflict_events(pipe: Pipeline, tenant: Tenant) -> list[tuple[Any, ...]]:
    """The tenant's conflict events in outbox order: type, group, version and the payload's
    codes (contracts 1.6.0)."""
    rows = owner_rows(
        pipe.db,
        "SELECT event_type, aggregate_type, aggregate_id, aggregate_version, payload"
        " FROM outbox_events WHERE user_id = :u AND event_type LIKE 'conflict.%' ORDER BY seq",
        u=tenant.user_id,
    )
    events = []
    for event_type, aggregate_type, aggregate_id, version, payload in rows:
        assert aggregate_type == "conflict_group"
        assert payload["group_id"] == str(aggregate_id)
        codes = (
            (payload["reason_code"], payload["needs_review"])
            if event_type == "conflict.opened"
            else (payload["resolution"], payload["reason_code"])
        )
        events.append((event_type, aggregate_id, version, *codes))
    return events


def conflict_payloads(pipe: Pipeline, tenant: Tenant) -> list[dict[str, Any]]:
    return [
        r[0]
        for r in owner_rows(
            pipe.db,
            "SELECT payload FROM outbox_events WHERE user_id = :u"
            " AND event_type LIKE 'conflict.%' ORDER BY seq",
            u=tenant.user_id,
        )
    ]


def test_an_authoritative_upload_wins_an_equal_rank_conflict(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """TC-4.3-07: two documents of equal authority disagree on a stable claim; the one the user
    tagged authoritative wins, with a recorded reason, and nothing is overwritten silently."""
    say(pipe, tenant, script, "Lab handbook", "official", "Federated Learning")
    line, draft = topic_note("Department memo", "official", "Graph Learning")
    script.on("Department memo", draft)
    memo = upload_tagged(pipe, tenant, line, "memo.txt", "authoritative")
    assert topics(pipe, tenant) == [
        ("Federated Learning", "superseded", "FIRST_EVIDENCE"),
        ("Graph Learning", "current", "AUTHORITATIVE_TAG"),
    ]
    assert groups(pipe, tenant) == [
        ("value_conflict", "resolved", False, "AUTHORITATIVE_TAG", "authority", "AUTHORITATIVE_TAG")
    ]
    # Decided at once: the group opened and closed in one transaction, one event each.
    decided = conflict_events(pipe, tenant)
    group = decided[0][1]
    assert decided == [
        ("conflict.opened", group, 1, "AUTHORITATIVE_TAG", False),
        ("conflict.resolved", group, 1, "authority", "AUTHORITATIVE_TAG"),
    ]
    document = client.get(f"/api/v1/documents/{memo}").json()
    assert document["authority_tag"] == "authoritative"
    # Without the tag the same two documents are disputed, and the user is asked.
    other = client.put(f"/api/v1/documents/{memo}/authority", json={"authority_tag": None})
    assert other.status_code == 200 and other.json()["authority_tag"] is None
    assert [r[1:] for r in topics(pipe, tenant)] == [
        ("disputed", "UNRESOLVED_CONFLICT"),
        ("disputed", "UNRESOLVED_CONFLICT"),
    ]
    assert groups(pipe, tenant)[-1][:2] == ("value_conflict", "open")
    reopened = conflict_events(pipe, tenant)[2:]
    assert [e[0] for e in reopened] == ["conflict.opened"]
    assert reopened[0][1] != group and reopened[0][3:] == ("UNRESOLVED_CONFLICT", True)


def test_a_new_document_version_beats_the_value_repeated_from_its_old_version(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """An email repeated what version 1 of the handbook said. Version 2 changes the stable
    value: the old version no longer speaks for it, so the handbook wins by authority over the
    repeated copy instead of the two being disputed."""
    handbook = say(pipe, tenant, script, "Lab handbook", "official", "Federated Learning")
    say(pipe, tenant, script, "Group chat", "participant", "Federated Learning")
    line, draft = topic_note("Lab handbook v2", "official", "Graph Learning")
    script.on("Lab handbook v2", draft)
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        handbook,
        line.encode(),
        "Lab handbook.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    assert topics(pipe, tenant) == [
        ("Federated Learning", "superseded", "FIRST_EVIDENCE"),
        ("Graph Learning", "current", "HIGHER_AUTHORITY"),
    ]
    assert groups(pipe, tenant) == [
        ("value_conflict", "resolved", False, "HIGHER_AUTHORITY", "authority", "HIGHER_AUTHORITY")
    ]


def test_tagging_a_document_settles_a_dispute(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    handbook = say(pipe, tenant, script, "Lab handbook", "official", "Federated Learning")
    say(pipe, tenant, script, "Department memo", "official", "Graph Learning")
    assert [r[1:] for r in topics(pipe, tenant)] == [
        ("disputed", "UNRESOLVED_CONFLICT"),
        ("disputed", "UNRESOLVED_CONFLICT"),
    ]
    assert groups(pipe, tenant) == [
        ("value_conflict", "open", True, "UNRESOLVED_CONFLICT", None, None)
    ]
    opened = conflict_events(pipe, tenant)
    group = opened[0][1]
    assert opened == [("conflict.opened", group, 1, "UNRESOLVED_CONFLICT", True)]
    payload = conflict_payloads(pipe, tenant)[0]
    versions = owner_rows(
        pipe.db,
        "SELECT v.id, f.id, f.claim_key FROM fact_versions v JOIN facts f ON f.id = v.fact_id"
        " WHERE f.user_id = :u AND f.predicate = 'topic_of' ORDER BY v.created_at",
        u=tenant.user_id,
    )
    assert payload == {
        "group_id": str(group),
        "fact_id": str(versions[0][1]),
        "claim_key": versions[0][2],
        "predicate": "topic_of",
        "kind": "value_conflict",
        "version_ids": [str(v[0]) for v in versions],
        "reason_code": "UNRESOLVED_CONFLICT",
        "needs_review": True,
    }
    # IDs and codes only: neither value's text is in the event.
    assert "Learning" not in str(payload)

    # No transition, no event: a rejected request.
    bad = client.put(f"/api/v1/documents/{handbook}/authority", json={"authority_tag": "maybe"})
    assert bad.status_code == 422
    assert len(conflict_events(pipe, tenant)) == 1
    tagged = client.put(
        f"/api/v1/documents/{handbook}/authority", json={"authority_tag": "authoritative"}
    )
    assert tagged.status_code == 200, tagged.text
    assert topics(pipe, tenant) == [
        ("Federated Learning", "current", "AUTHORITATIVE_TAG"),
        ("Graph Learning", "disputed", "UNRESOLVED_CONFLICT"),
    ]
    assert groups(pipe, tenant) == [
        (
            "value_conflict",
            "resolved",
            True,
            "UNRESOLVED_CONFLICT",
            "authority",
            "AUTHORITATIVE_TAG",
        )
    ]
    assert conflict_events(pipe, tenant)[1:] == [
        ("conflict.resolved", group, 2, "authority", "AUTHORITATIVE_TAG")
    ]
    resolved = conflict_payloads(pipe, tenant)[1]
    assert resolved["selected_version_id"] == str(versions[0][0])
    assert resolved["opened_reason"] == "UNRESOLVED_CONFLICT"
    # Tagging it again changes nothing: no event.
    again = client.put(
        f"/api/v1/documents/{handbook}/authority", json={"authority_tag": "authoritative"}
    )
    assert again.status_code == 200
    assert len(conflict_events(pipe, tenant)) == 2
    audit = owner_rows(
        pipe.db,
        "SELECT details FROM audit_log WHERE user_id = :u AND action = 'document.authority_tagged'",
        u=tenant.user_id,
    )
    assert audit[0][0] == {"authority_tag": "authoritative", "facts_changed": 1}
    # The form field on upload is checked too.
    response = client.post(
        "/api/v1/documents",
        files={"file": ("x.txt", b"Some notes.", "text/plain")},
        data={"authority_tag": "very"},
    )
    assert response.status_code == 422


def test_independent_corroboration_settles_an_equal_rank_dispute(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    say(pipe, tenant, script, "Meeting notes", "participant", "Federated Learning")
    say(pipe, tenant, script, "Chat summary", "participant", "Graph Learning")
    assert {s for _, s, _ in topics(pipe, tenant)} == {"disputed"}
    # A second, independent origin states the first value: it now has two origins to one.
    say(pipe, tenant, script, "Review minutes", "participant", "Federated Learning")
    assert topics(pipe, tenant) == [
        ("Federated Learning", "current", "INDEPENDENT_CORROBORATION"),
        ("Graph Learning", "disputed", "LESS_CORROBORATED"),
    ]
    support = owner_rows(
        pipe.db,
        "SELECT v.independent_support_count FROM fact_versions v JOIN facts f ON f.id = v.fact_id"
        " WHERE f.user_id = :u AND f.predicate = 'topic_of' ORDER BY v.created_at",
        u=tenant.user_id,
    )
    assert [r[0] for r in support] == [2, 1]
    assert groups(pipe, tenant)[-1][1:] == (
        "resolved",
        True,
        "UNRESOLVED_CONFLICT",
        "corroboration",
        "INDEPENDENT_CORROBORATION",
    )


def test_no_silent_overwrite_and_a_correction_is_never_demoted(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """Every replaced current value keeps a reason code and stays queryable; passive evidence
    never replaces the user's correction: lower evidence is kept below it, minor or material."""
    say(pipe, tenant, script, "Meeting notes", "participant", "Federated Learning")
    fact = next(
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "topic_of"
    )
    corrected = client.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections", json={"value": "Causal Inference"}
    )
    assert corrected.status_code == 200, corrected.text
    pipe.clock.advance(timedelta(hours=1))
    say(pipe, tenant, script, "Chat summary", "participant", "Graph Learning")
    pipe.clock.advance(timedelta(hours=1))
    say(pipe, tenant, script, "Department memo", "official", "Robot Learning")
    rows = topics(pipe, tenant)
    assert rows[1] == ("Causal Inference", "current", "USER_CORRECTION")
    # A role nobody relies on (not pinned, no date, no suggestion): kept below, not asked.
    assert rows[2] == ("Graph Learning", "disputed", "BELOW_USER_CONFIRMED_MINOR")
    # The memo is newer and from an issuer: the user is asked, the correction stays current.
    assert rows[3] == (
        "Robot Learning",
        "pending_verification",
        "CORRECTION_CHALLENGED_BY_AUTHORITY",
    )
    history = client.get(f"/api/v1/memory/facts/{fact['id']}?include_history=true").json()
    replaced = [v for v in history["versions"] if v["claim_status"] == "superseded"]
    assert replaced and all(v["selection_reason_code"] for v in replaced)
    assert groups(pipe, tenant)[-1][:4] == (
        "correction_challenged",
        "open",
        True,
        "CORRECTION_CHALLENGED_BY_AUTHORITY",
    )


def _suggestion(pipe: Pipeline, tenant: Tenant, version_id: UUID) -> UUID:
    """A shown card built on a fact version, written directly (the detector is not under test)."""
    session_id = owner_rows(
        pipe.db, "SELECT id FROM sessions WHERE user_id = :u LIMIT 1", u=tenant.user_id
    )[0][0]
    now = pipe.clock.now()
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        card = Suggestion(
            id=uuid7(now),
            user_id=tenant.user_id,
            auth_session_id=session_id,
            rule="meeting_prep_due",
            topic_key="midterm",
            state_hash="sha256:x",
            title="Prepare for the midterm",
            body="Your midterm is coming up.",
            why_now="It is soon.",
            action_label=None,
            action_href=None,
            score=0.9,
            components={},
            status="shown",
            status_reason=None,
            due_at=now + timedelta(days=30),
            snoozed_until=None,
            delivered_at=now,
            updated_at=now,
        )
        session.add(card)
        session.flush()
        session.add(
            SuggestionEvidence(
                suggestion_id=card.id,
                ordinal=0,
                evidence_kind="fact_version",
                evidence_ref=version_id,
                source_item_id=None,
                label="midterm",
                user_id=tenant.user_id,
            )
        )
        return card.id


def test_undo_a_correction_within_ten_minutes(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """TC-4.7-07: undo restores the previous value; dependents are re-evaluated on the
    correction and on the undo (a pending suggestion is withdrawn); after ten minutes, or a
    second time, undo is refused."""
    seen: list[dependents.FactChange] = []
    dependents.register("test-fake", lambda _session, change: seen.append(change) or 1)
    try:
        script.on("CS-401 Machine Learning", outline_draft())
        upload(pipe, tenant, OUTLINE, "outline.txt")
        fact = midterm_fact(client)
        original = fact["versions"][0]
        assert fact["undo_correction_id"] is None
        card = _suggestion(pipe, tenant, UUID(original["id"]))
        url = f"/api/v1/memory/facts/{fact['id']}/corrections"
        corrected = client.post(url, json={"value": "Saturday 28 March 2026, 10:00"}).json()
        correction_id = corrected["undo_correction_id"]
        assert correction_id is not None
        assert seen[-1].kind is dependents.ChangeKind.CORRECTED
        assert seen[-1].previous_version_id == UUID(original["id"])
        status = owner_rows(
            pipe.db, "SELECT status, status_reason FROM suggestions WHERE id = :s", s=card
        )
        assert tuple(status[0]) == ("withdrawn", "changed")

        assert client.post(f"/api/v1/memory/corrections/{uuid4()}/undo").status_code == 404
        pipe.clock.advance(timedelta(minutes=9))
        undone = client.post(f"/api/v1/memory/corrections/{correction_id}/undo")
        assert undone.status_code == 200, undone.text
        body = undone.json()
        assert [(v["claim_status"], v["selection_reason_code"]) for v in body["versions"]] == [
            ("current", "FIRST_EVIDENCE"),
            ("superseded", "CORRECTION_UNDONE"),
        ]
        assert body["undo_correction_id"] is None
        assert seen[-1].kind is dependents.ChangeKind.UNDONE
        assert seen[-1].current_version_id == UUID(original["id"])
        again = client.post(f"/api/v1/memory/corrections/{correction_id}/undo")
        assert again.status_code == 409

        later = client.post(url, json={"value": "Sunday 29 March 2026, 10:00"}).json()
        pipe.clock.advance(timedelta(minutes=10, seconds=1))
        assert client.get(f"/api/v1/memory/facts/{fact['id']}").json()["undo_until"] is None
        expired = client.post(f"/api/v1/memory/corrections/{later['undo_correction_id']}/undo")
        assert expired.status_code == 409
        audit = owner_rows(
            pipe.db,
            "SELECT count(*) FROM audit_log WHERE user_id = :u"
            " AND action = 'fact.correction_undone'",
            u=tenant.user_id,
        )
        assert audit[0][0] == 1
    finally:
        dependents.unregister("test-fake")


def _eml(body: str, *, subject: str, sender: str, message_id: str) -> str:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "Ayesha Siddiqui <student@example.edu>"
    message["Subject"] = subject
    message["Date"] = "Mon, 05 Jan 2026 11:40:00 +0500"
    message["Message-ID"] = message_id
    message.set_content(body)
    return message.as_string()


def test_a_forwarded_copy_is_not_independent_evidence(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """Forwarded duplicates don't raise ``independent_support_count``; an email that states the
    same thing in its own words does."""
    quote = "CS-401 project topic is Graph Learning"
    script.on(
        quote,
        {
            "document_kind": "participant",
            "entities": [entity("e1", "CS-401", "project", quote)],
            "claims": [claim("e1", "topic_of", quote, qualifier="project", value="Graph Learning")],
        },
    )
    notice = f"Dear all, the {quote}.\n\nRegards"
    upload(
        pipe,
        tenant,
        _eml(
            notice,
            subject="Topic",
            sender="Dr. Sana Javed <sana@example.edu>",
            message_id="<o1@example.edu>",
        ),
        "notice.eml",
    )
    forward = (
        "FYI, from Dr. Javed.\n\n---------- Forwarded message ---------\n"
        "From: Dr. Sana Javed <sana@example.edu>\nDate: Mon, 5 Jan 2026 at 11:40\n"
        "Subject: Topic\nTo: Ayesha Siddiqui <student@example.edu>\n\n" + notice
    )
    upload(
        pipe,
        tenant,
        _eml(
            forward,
            subject="Fwd: Topic",
            sender="Sara Iqbal <sara@example.edu>",
            message_id="<f1@example.edu>",
        ),
        "forward.eml",
    )

    def support() -> list[tuple[Any, ...]]:
        return [
            tuple(r)
            for r in owner_rows(
                pipe.db,
                "SELECT v.independent_support_count, count(DISTINCT e.id),"
                " count(DISTINCT e.origin_fingerprint) FROM fact_versions v"
                " JOIN facts f ON f.id = v.fact_id"
                " JOIN fact_version_evidence fe ON fe.fact_version_id = v.id"
                " JOIN evidence e ON e.id = fe.evidence_id"
                " WHERE f.user_id = :u AND f.predicate = 'topic_of' GROUP BY v.id",
                u=tenant.user_id,
            )
        ]

    origins = owner_rows(
        pipe.db,
        "SELECT e.origin_fingerprint, e.doc_start, c.provenance FROM evidence e"
        " JOIN chunks c ON c.id = e.chunk_id WHERE e.user_id = :u",
        u=tenant.user_id,
    )
    assert support() == [(1, 2, 1)], origins  # two pieces of evidence, one origin
    minutes = f"Minutes from the review: the {quote}, agreed by the panel."
    upload(
        pipe,
        tenant,
        _eml(
            minutes,
            subject="Minutes",
            sender="Bilal <bilal@example.edu>",
            message_id="<m1@example.edu>",
        ),
        "minutes.eml",
    )
    assert support() == [(2, 3, 2)]
