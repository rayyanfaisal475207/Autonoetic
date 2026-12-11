"""MVP1 5: corrections, challenges to a correction, facts missing from a new document version,
forgetting a fact, and the retrieval-eligibility entry point."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.service import add_version
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    MIDTERM,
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

pytestmark = pytest.mark.integration


def midterm_fact(client: TestClient) -> dict[str, Any]:
    return next(
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "event_time"
    )


def notice(date: str) -> tuple[str, dict[str, Any]]:
    line = f"Registrar notice: the CS-401 midterm exam is on {date}."
    return line, {
        "document_kind": "official",
        "entities": [entity("e1", "CS-401", "project", line)],
        "claims": [claim("e1", "event_time", line, qualifier="midterm", date_text=date)],
    }


def test_a_correction_becomes_current_and_keeps_the_history(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    outline = upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = midterm_fact(client)
    detail = client.get(f"/api/v1/memory/facts/{fact['id']}")
    etag = detail.headers["ETag"]
    url = f"/api/v1/memory/facts/{fact['id']}/corrections"

    assert client.post(url, json={}).status_code == 422
    stale = client.post(url, json={"value": "x"}, headers={"If-Match": '"999"'})
    assert stale.status_code == 412
    corrected = client.post(
        url,
        json={"value": "Saturday 28 March 2026, 10:00", "note": "moved by email"},
        headers={"If-Match": etag},
    )
    assert corrected.status_code == 200, corrected.text
    body = corrected.json()
    assert corrected.headers["ETag"] != etag
    assert [
        (v["claim_status"], v["selection_reason_code"], v["verification"]) for v in body["versions"]
    ] == [
        ("superseded", "USER_CORRECTION", "unverified"),
        ("current", "USER_CORRECTION", "user_confirmed"),
    ]
    correction = body["versions"][1]
    assert correction["value"]["value"] == "2026-03-28T10:00:00+05:00"
    assert correction["source_authority"] == "user_correction" and correction["evidence"] == []
    assert correction["selection_reason_detail"] == "moved by email"
    assert [v["value_display"] for v in midterm_fact(client)["versions"]] == [
        "Saturday 28 March 2026, 10:00"
    ]
    assert owner_rows(
        pipe.db,
        "SELECT count(*) FROM audit_log WHERE user_id = :u AND action = 'fact.corrected'",
        u=tenant.user_id,
    ) == [(1,)]

    # The user's correction survives deleting the document it corrected.
    request_document_deletion(pipe.db.app, pipe.ctx(tenant), outline, now=pipe.clock.now())
    pipe.drain()
    assert [v["value_display"] for v in midterm_fact(client)["versions"]] == [
        "Saturday 28 March 2026, 10:00"
    ]


@pytest.mark.parametrize("decision", ["confirm", "reject"])
def test_later_authoritative_evidence_reopens_a_correction_instead_of_overriding_it(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient, decision: str
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = midterm_fact(client)
    client.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections",
        json={"value": "Saturday 28 March 2026, 10:00"},
    )
    pipe.clock.advance(timedelta(hours=1))
    line, draft = notice("Saturday 4 April 2026, 09:00")
    script.on("Registrar notice", draft)
    upload(pipe, tenant, line, "notice.txt")

    versions = facts(pipe, tenant)[("event_time", "midterm")]
    assert [(v[0], v[1], v[2]) for v in versions][-2:] == [
        ("Saturday 28 March 2026, 10:00", "current", "USER_CORRECTION"),
        (
            "Saturday 4 April 2026, 09:00",
            "pending_verification",
            "CORRECTION_CHALLENGED_BY_AUTHORITY",
        ),
    ]
    assert versions[-1][4] == "disputed"  # the group is disputed; the correction is still current
    assert [v["value_display"] for v in midterm_fact(client)["versions"]] == [
        "Saturday 28 March 2026, 10:00"
    ]
    [question] = [
        q for q in client.get("/api/v1/memory/confirmations").json() if "4 April" in q["summary"]
    ]

    answer = client.post(f"/api/v1/memory/confirmations/{question['proposal_id']}/{decision}")
    assert answer.status_code == 200
    after = facts(pipe, tenant)[("event_time", "midterm")]
    current = [v for v in after if v[1] == "current"]
    if decision == "confirm":
        assert current == [
            (
                "Saturday 4 April 2026, 09:00",
                "current",
                "USER_CONFIRMED",
                "user_confirmed",
                "resolved",
            )
        ]
        assert ("Saturday 4 April 2026, 09:00", "superseded", "CONFIRMED_AS_NEW_VERSION") in [
            v[:3] for v in after
        ]
    else:
        assert [v[0] for v in current] == ["Saturday 28 March 2026, 10:00"]
        assert ("Saturday 4 April 2026, 09:00", "disputed", "REJECTED_BY_USER") in [
            v[:3] for v in after
        ]
        assert after[-1][4] == "resolved"


def test_hearsay_after_a_correction_is_only_recorded(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    client.post(
        f"/api/v1/memory/facts/{midterm_fact(client)['id']}/corrections",
        json={"value": "Saturday 28 March 2026, 10:00"},
    )
    pipe.clock.advance(timedelta(hours=1))
    line = "Someone said the CS-401 midterm exam is on Monday 30 March 2026, 09:00."
    script.on(
        "Someone said",
        {
            "document_kind": "hearsay",
            "entities": [entity("e1", "CS-401", "project", line)],
            "claims": [
                claim(
                    "e1",
                    "event_time",
                    line,
                    qualifier="midterm",
                    date_text="Monday 30 March 2026, 09:00",
                    hearsay=True,
                )
            ],
        },
    )
    upload(pipe, tenant, line, "rumour.txt")
    last = facts(pipe, tenant)[("event_time", "midterm")][-1]
    assert last[:3] == ("Monday 30 March 2026, 09:00", "disputed", "BELOW_USER_CONFIRMED")
    assert last[4] == "resolved"
    assert not [
        q for q in client.get("/api/v1/memory/confirmations").json() if "30 March" in q["summary"]
    ]


def _without_instructor(body: str) -> str:
    return body.replace("Instructor: Dr. Ayesha Malik.\n\n", "")


def test_facts_missing_from_a_new_version_stop_being_current(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    supervisor = next(
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "supervised_by"
    )
    current_version = supervisor["versions"][0]["id"]

    v2 = _without_instructor(OUTLINE)
    draft = outline_draft()
    draft["entities"] = [e for e in draft["entities"] if e["ref"] != "e2"]
    draft["claims"] = [c for c in draft["claims"] if c["predicate"] != "supervised_by"]
    script.on("Revised outline", draft)
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item_id,
        (v2 + "\n\nRevised outline.").encode(),
        "outline.txt",
        now=pipe.clock.now(),
    )

    # Excluded from current retrieval at once, before the new version is even extracted.
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        eligible = session.execute(
            text(
                "SELECT retrieval_eligible('fact_version', :v, 'chat', false, now()),"
                " retrieval_eligible('fact_version', :v, 'chat', true, now())"
            ),
            {"v": current_version},
        ).one()
    assert tuple(eligible) == (False, True)

    pipe.drain()
    versions = facts(pipe, tenant)[("supervised_by", None)]
    assert versions == [
        ("Dr. Ayesha Malik", "superseded", "MISSING_FROM_NEW_VERSION", "unverified", "unresolved")
    ]
    assert not [
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "supervised_by"
    ]
    history = client.get(f"/api/v1/memory/facts/{supervisor['id']}").json()
    assert [v["claim_status"] for v in history["versions"]] == ["superseded"]
    # Restated facts keep going: the midterm is still current, supported by version 2.
    midterm = midterm_fact(client)
    assert midterm["versions"][0]["evidence"][-1]["version_no"] == 2


def test_an_incomplete_extraction_retires_nothing(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    script.on("Broken version", {"document_kind": "nonsense"})  # invalid twice: the batch fails
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item_id,
        (_without_instructor(OUTLINE) + "\n\nBroken version.").encode(),
        "outline.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    runs = owner_rows(
        pipe.db,
        "SELECT status, error_code FROM extraction_runs WHERE user_id = :u ORDER BY started_at",
        u=tenant.user_id,
    )
    assert runs[-1] == ("failed", "schema_invalid")
    # Still current in the fact table; only the eligibility rule hides it from current answers
    # until a complete extraction of version 2 decides.
    assert facts(pipe, tenant)[("supervised_by", None)][0][1] == "current"


def test_a_deleted_fact_is_forgotten_and_not_learned_again(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    fact = midterm_fact(client)
    assert client.delete(f"/api/v1/memory/facts/{fact['id']}").status_code == 204
    assert client.get(f"/api/v1/memory/facts/{fact['id']}").status_code == 404
    assert (
        client.post(
            f"/api/v1/memory/facts/{fact['id']}/corrections", json={"value": "x"}
        ).status_code
        == 409
    )
    rows = owner_rows(
        pipe.db,
        "SELECT claim_status, value, value_display FROM fact_versions WHERE fact_id = :f",
        f=fact["id"],
    )
    assert rows == [("deleted", None, None)]
    assert owner_rows(
        pipe.db,
        "SELECT count(*) FROM tombstones WHERE user_id = :u AND kind = 'claim_key'",
        u=tenant.user_id,
    ) == [(1,)]

    line, draft = notice("Saturday 14 March 2026, 09:00")
    script.on("Registrar notice", draft)
    upload(pipe, tenant, line, "notice.txt")
    assert owner_rows(
        pipe.db, "SELECT claim_status FROM fact_versions WHERE fact_id = :f", f=fact["id"]
    ) == [("deleted",)]
    assert ("rejected", "previously_deleted") in owner_rows(
        pipe.db,
        "SELECT status, reject_reason FROM extraction_proposals WHERE user_id = :u",
        u=tenant.user_id,
    )


def test_retrieval_eligible_dispatches_and_fails_closed(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    chunk = owner_rows(pipe.db, "SELECT id FROM chunks WHERE user_id = :u", u=tenant.user_id)[0][0]
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        result = session.execute(
            text(
                "SELECT retrieval_eligible('chunk', :c, 'chat', false, now()),"
                " retrieval_eligible('something_else', :c, 'chat', true, now()),"
                " retrieval_eligible('chunk', :c, 'research_export', false, now())"
            ),
            {"c": chunk},
        ).one()
    assert tuple(result) == (True, False, False)  # research export is off by default
    assert MIDTERM  # the shared fixture text is the outline used above


def test_retiring_a_value_after_it_superseded_another_keeps_outbox_keys_unique(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """Notice Y supersedes notice X's midterm date (a ``fact.superseded`` event at the fact's
    row version). Y's next version no longer states it, so X's date is current again and Y's
    is retired. The retiring event takes the fact's new row version (the outbox key is type,
    fact and row version): at the old one it repeated the first event's key, and the whole
    extraction of Y's new version rolled back and was retried for ever."""
    x_line, x_draft = notice("Saturday 14 March 2026, 09:00")
    script.on(x_line, x_draft)
    upload(pipe, tenant, x_line, "notice-x.txt")
    y_line, y_draft = notice("Monday 16 March 2026, 09:00")
    script.on(y_line, y_draft)
    pipe.clock.advance(timedelta(days=1))
    y_item = upload(pipe, tenant, y_line, "notice-y.txt")
    before = facts(pipe, tenant)[("event_time", "midterm")]
    assert sorted(v[1] for v in before) == ["current", "superseded"]

    revised = "Registrar notice, revised: the CS-401 midterm date will be announced."
    script.on(
        revised,
        {
            "document_kind": "official",
            "entities": [entity("e1", "CS-401", "project", revised)],
            "claims": [],
        },
    )
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        y_item,
        revised.encode(),
        "notice-y.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    after = dict((v[0], v[1:3]) for v in facts(pipe, tenant)[("event_time", "midterm")])
    assert after["Saturday 14 March 2026, 09:00"][0] == "current"
    assert after["Monday 16 March 2026, 09:00"] == ("superseded", "MISSING_FROM_NEW_VERSION")
    keys = owner_rows(
        pipe.db,
        "SELECT o.aggregate_version FROM outbox_events o"
        " WHERE o.user_id = :u AND o.event_type = 'fact.superseded' ORDER BY 1",
        u=tenant.user_id,
    )
    assert len(keys) == 2 and keys[0] != keys[1]
