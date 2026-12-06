"""MC4: confirm and pin a memory, and label evidence (SRS REQ-4.11-04, REQ-4.11-08,
REQ-4.10-03; test plan TC-4.11-03, TC-4.10-02).

A confirmed fact is not demoted by passive evidence; a pinned fact stays durable until it is
unpinned or deleted, and pinning never changes what is current or eligible.
"""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from autonoetic.answers.labels import UNCERTAIN_BELOW, Label, labels
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.service import add_version
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    MIDTERM,
    OUTLINE,
    OUTLINE_V2,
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
from tests.integration.test_temporal import midterm_fact, notice

pytestmark = pytest.mark.integration


def _count(pipe: Pipeline, tenant: Tenant, sql: str) -> int:
    return int(owner_rows(pipe.db, sql, u=tenant.user_id)[0][0])


def _eligible(pipe: Pipeline, tenant: Tenant, fact_id: str) -> list[tuple[Any, ...]]:
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        rows = session.execute(
            text(
                "SELECT v.id, v.claim_status,"
                " retrieval_eligible('fact_version', v.id, 'chat', false, now()),"
                " retrieval_eligible('fact_version', v.id, 'chat', true, now())"
                " FROM fact_versions v WHERE v.fact_id = :f ORDER BY v.created_at"
            ),
            {"f": fact_id},
        ).all()
    return [tuple(r) for r in rows]


@pytest.mark.parametrize("confirmed", [True, False])
def test_a_confirmed_fact_is_not_demoted_by_passive_evidence(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient, confirmed: bool
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    outline = upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = midterm_fact(client)
    url = f"/api/v1/memory/facts/{fact['id']}/confirm"
    etag = client.get(f"/api/v1/memory/facts/{fact['id']}").headers["ETag"]

    if confirmed:
        assert client.post(url, headers={"If-Match": '"999"'}).status_code == 412
        response = client.post(url, headers={"If-Match": etag, "Idempotency-Key": "confirm-1"})
        assert response.status_code == 200, response.text
        assert response.headers["ETag"] != etag
        body = response.json()
        assert [
            (v["claim_status"], v["selection_reason_code"], v["verification"])
            for v in body["versions"]
        ] == [
            ("superseded", "RESTATED_AS_CONFIRMED", "unverified"),
            ("current", "USER_CONFIRMED", "user_confirmed"),
        ]
        current = body["versions"][1]
        # The same value with the same evidence: the user vouched for it, they did not restate it.
        assert current["value_display"] == "Saturday 14 March 2026, 09:00"
        assert current["info_type"] == "asserted_fact" and current["retention_tier"] == "durable"
        assert [e["quote"] for e in current["evidence"]] == [MIDTERM]
        # The same request again is replayed; confirming a confirmed version changes nothing.
        replay = client.post(url, headers={"If-Match": etag, "Idempotency-Key": "confirm-1"})
        assert replay.headers.get("Idempotent-Replayed") == "true"
        again = client.post(url)
        assert again.status_code == 200 and len(again.json()["versions"]) == 2
        audit = "SELECT count(*) FROM audit_log WHERE user_id = :u AND action = 'fact.confirmed'"
        assert _count(pipe, tenant, audit) == 1
        feedback = (
            "SELECT count(*) FROM feedback_events WHERE user_id = :u AND feedback_type = 'confirm'"
        )
        assert _count(pipe, tenant, feedback) == 2  # every confirmation is typed feedback

    # Passive evidence: a newer notice from an equally authoritative source, then hearsay.
    pipe.clock.advance(timedelta(hours=1))
    line, draft = notice("Saturday 4 April 2026, 09:00")
    script.on("Registrar notice", draft)
    upload(pipe, tenant, line, "notice.txt")
    pipe.clock.advance(timedelta(hours=1))
    rumour = "Someone said the CS-401 midterm exam is on Monday 30 March 2026, 09:00."
    script.on(
        "Someone said",
        {
            "document_kind": "hearsay",
            "entities": [entity("e1", "CS-401", "project", rumour)],
            "claims": [
                claim(
                    "e1",
                    "event_time",
                    rumour,
                    qualifier="midterm",
                    date_text="Monday 30 March 2026, 09:00",
                    hearsay=True,
                )
            ],
        },
    )
    upload(pipe, tenant, rumour, "rumour.txt")

    current = [v["value_display"] for v in midterm_fact(client)["versions"]]
    versions = facts(pipe, tenant)[("event_time", "midterm")]
    if confirmed:
        assert current == ["Saturday 14 March 2026, 09:00"]
        assert [v[1:3] for v in versions[2:]] == [
            ("pending_verification", "CORRECTION_CHALLENGED_BY_AUTHORITY"),  # the user is asked
            ("disputed", "BELOW_USER_CONFIRMED"),
        ]
    else:  # without the confirmation the newer notice replaces the outline's date
        assert current == ["Saturday 4 April 2026, 09:00"]

    # The confirmed version came from the outline: deleting the outline removes it (E12).
    request_document_deletion(pipe.db.app, pipe.ctx(tenant), outline, now=pipe.clock.now())
    pipe.drain()
    left = owner_rows(
        pipe.db,
        "SELECT count(*) FROM fact_versions WHERE user_id = :u AND value_display = :d",
        u=tenant.user_id,
        d="Saturday 14 March 2026, 09:00",
    )
    assert left == [(0,)]


def test_confirming_a_disputed_version_settles_the_conflict(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    other = "CS-401 staff list. Instructor: Dr. Omar Khan."
    script.on(
        "CS-401 staff list",
        {
            "document_kind": "official",
            "entities": [
                entity("e1", "CS-401", "project", other),
                entity("e2", "Dr. Omar Khan", "person", other),
            ],
            "claims": [claim("e1", "supervised_by", other, object="e2")],
        },
    )
    upload(pipe, tenant, other, "staff.txt")
    [fact] = [
        f
        for f in client.get("/api/v1/memory/facts", params={"include_history": True}).json()
        if f["predicate"] == "supervised_by"
    ]
    assert fact["group_status"] == "disputed"
    url = f"/api/v1/memory/facts/{fact['id']}/confirm"
    assert client.post(url).status_code == 409  # no current version: say which one
    chosen = next(v for v in fact["versions"] if v["value_display"] == "Dr. Omar Khan")

    response = client.post(url, json={"version_id": chosen["id"]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["group_status"] == "resolved"
    assert [
        (v["value_display"], v["claim_status"], v["verification"]) for v in body["versions"]
    ] == [
        ("Dr. Ayesha Malik", "superseded", "unverified"),
        ("Dr. Omar Khan", "superseded", "unverified"),
        ("Dr. Omar Khan", "current", "user_confirmed"),
    ]
    feedback = client.post(
        "/api/v1/feedback",
        json={"target_type": "fact", "target_id": fact["id"], "feedback_type": "confirm"},
        headers={"Idempotency-Key": "feedback-confirm"},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["handler_status"] == "applied"
    assert feedback.json()["result"]["fact_version_id"] == body["versions"][2]["id"]


def test_a_pinned_fact_stays_durable_and_pins_never_change_eligibility(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = midterm_fact(client)
    assert fact["pinned"] is False and fact["pinned_at"] is None
    url = f"/api/v1/memory/facts/{fact['id']}"
    etag = client.get(url).headers["ETag"]
    before = _eligible(pipe, tenant, fact["id"])

    assert client.post(f"{url}/pin", headers={"If-Match": '"999"'}).status_code == 412
    pinned = client.post(f"{url}/pin", headers={"If-Match": etag})
    assert pinned.status_code == 200, pinned.text
    assert pinned.json()["pinned"] is True and pinned.json()["pinned_at"] is not None
    assert pinned.headers["ETag"] != etag
    assert _eligible(pipe, tenant, fact["id"]) == before  # a pin is not a retrieval decision
    row_version = pinned.json()["row_version"]
    assert client.post(f"{url}/pin").json()["row_version"] == row_version  # already pinned

    # Passive evidence against the pinned fact: it is decided as usual, and stays durable.
    pipe.clock.advance(timedelta(hours=1))
    line, draft = notice("Saturday 4 April 2026, 09:00")
    script.on("Registrar notice", draft)
    upload(pipe, tenant, line, "notice.txt")
    detail = client.get(url).json()
    assert detail["pinned"] is True
    assert [(v["claim_status"], v["retention_tier"]) for v in detail["versions"]] == [
        ("superseded", "durable"),
        ("current", "durable"),
    ]
    # The database refuses a non-durable version for a pinned fact.
    with pytest.raises(DBAPIError, match="pinned fact keeps durable versions"):
        with pipe.db.owner.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO fact_versions (id, user_id, fact_id, value, value_display,"
                    " value_hash, info_type, evidence_time, claim_status, claim_stability,"
                    " verification, retention_tier, source_authority, source_reliability,"
                    " confidence, selection_reason_code, created_by, created_at)"
                    ' VALUES (gen_random_uuid(), :u, :f, \'{"type": "text", "text": "x"}\','
                    " 'x', 'sha256:x', 'observation', now(), 'disputed', 'time_sensitive',"
                    " 'unverified', 'temporary', 'unknown', 0.5, 0.5, 'TEST', 'system', now())"
                ),
                {"u": tenant.user_id, "f": fact["id"]},
            )

    unpinned = client.post(f"{url}/unpin")
    assert unpinned.status_code == 200 and unpinned.json()["pinned"] is False
    actions = owner_rows(
        pipe.db,
        "SELECT action FROM audit_log WHERE user_id = :u AND action LIKE 'fact.%pinned'"
        " ORDER BY seq",
        u=tenant.user_id,
    )
    assert actions == [("fact.pinned",), ("fact.unpinned",)]

    # Pinned until deleted: deleting the memory removes the pin, and a deleted fact can't be pinned.
    client.post(f"{url}/pin")
    assert client.delete(url).status_code == 204
    assert owner_rows(pipe.db, "SELECT pinned_at FROM facts WHERE id = :f", f=fact["id"]) == [
        (None,)
    ]
    assert client.post(f"{url}/pin").status_code == 409
    assert client.post(f"{url}/confirm").status_code == 409


def test_correcting_a_fact_with_several_disputed_values(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """Superseding several versions in one change writes one outbox event per kind."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    other = "CS-401 staff list. Instructor: Dr. Omar Khan."
    script.on(
        "CS-401 staff list",
        {
            "document_kind": "official",
            "entities": [
                entity("e1", "CS-401", "project", other),
                entity("e2", "Dr. Omar Khan", "person", other),
            ],
            "claims": [claim("e1", "supervised_by", other, object="e2")],
        },
    )
    upload(pipe, tenant, other, "staff.txt")
    [fact] = [
        f
        for f in client.get("/api/v1/memory/facts", params={"include_history": True}).json()
        if f["predicate"] == "supervised_by"
    ]
    response = client.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections", json={"value": "Dr. Sara Iqbal"}
    )
    assert response.status_code == 200, response.text
    assert [v["claim_status"] for v in response.json()["versions"]] == [
        "superseded",
        "superseded",
        "current",
    ]


def test_citations_carry_information_type_and_markers(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """REQ-4.10-03 (TC-4.10-02, API part): the label of each kind of evidence, from its state."""
    draft = outline_draft()
    for c in draft["claims"]:
        if c["predicate"] == "event_location":
            c["confidence"] = 0.65  # accepted, but not certain
    script.on("CS-401 Machine Learning", draft)
    item = upload(pipe, tenant, OUTLINE, "outline.txt")
    script.on(
        "21 March",
        outline_draft(MIDTERM.replace("14 March", "21 March"), "Saturday 21 March 2026, 09:00"),
    )
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item,
        OUTLINE_V2.encode(),
        "outline.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    rows = owner_rows(
        pipe.db,
        "SELECT v.id, f.predicate, v.claim_status, v.confidence, v.info_type FROM fact_versions v"
        " JOIN facts f ON f.id = v.fact_id WHERE v.user_id = :u",
        u=tenant.user_id,
    )
    old_chunk, new_chunk = (
        owner_rows(
            pipe.db,
            "SELECT c.id FROM chunks c JOIN document_versions d ON d.id = c.document_version_id"
            " WHERE c.user_id = :u AND d.version_no = :n LIMIT 1",
            u=tenant.user_id,
            n=n,
        )[0][0]
        for n in (1, 2)
    )
    items = [("fact_version", r[0]) for r in rows] + [("chunk", old_chunk), ("chunk", new_chunk)]
    now = pipe.clock.now()
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        found = labels(session, items, now)
        later = labels(session, items, now + timedelta(days=400))
    midterm = [r for r in rows if r[1] == "event_time"]
    assert {r[2] for r in midterm} == {"current", "superseded"}
    for version_id, _predicate, status, confidence, info_type in rows:
        label = found[("fact_version", version_id)]
        assert label.info_type == info_type == "asserted_fact"
        assert ("superseded" in label.markers) == (status == "superseded")
        assert ("uncertain" in label.markers) == (confidence < UNCERTAIN_BELOW)
    location = next(r for r in rows if r[1] == "event_location" and r[2] == "current")
    assert "uncertain" in found[("fact_version", location[0])].markers
    supervisor = next(r for r in rows if r[1] == "supervised_by" and r[2] == "current")
    assert "stale" not in found[("fact_version", supervisor[0])].markers
    assert "stale" in later[("fact_version", supervisor[0])].markers  # role: check after 180 days
    assert found[("chunk", old_chunk)].markers == ("superseded",)  # an older document version
    assert found[("chunk", new_chunk)] == Label("asserted_fact", ())

    # Chat citations and the evidence inspector carry the same label.
    current = next(r for r in midterm if r[2] == "current")
    inspected = client.get(f"/api/v1/evidence/fact_version/{current[0]}").json()
    assert inspected["info_type"] == "asserted_fact" and inspected["markers"] == []
