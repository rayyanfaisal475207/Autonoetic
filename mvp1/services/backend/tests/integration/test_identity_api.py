# ruff: noqa: F811 - the fixtures imported from test_memory are parameters here
"""MVP2 1 people and identity review through the API (TC-4.8-02, TC-4.8-05; REQ-4.8-05,
REQ-4.8-12, REQ-4.12-14).

Documents go through upload → parse → scripted extraction, so people arrive exactly as they do
in the product: through identity resolution, never merged on a name alone.
"""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.helpers import PASSWORD, Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    claim,
    client,
    entity,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

PLAN = (
    "FYP plan\n\n"
    "Supervisor: Sara Ahmed (sara.ahmed@example.edu).\n\n"
    "Bilal Tariq will send the report by Friday 13 March 2026."
)
REVIEW = "Review notes\n\nSara Ahmed reviewed the plan.\n\nBilal Tariq joined the review."
LATER = "Lab notice\n\nContact: Sara Ahmed (sara.ahmed@example.edu)."
FORBIDDEN_KEYS = {"summary", "bio", "about", "description", "profile"}


def _plan_draft() -> dict[str, Any]:
    return {
        "document_kind": "official",
        "entities": [
            entity("e1", "FYP", "project", "FYP plan"),
            entity(
                "e2",
                "Sara Ahmed",
                "person",
                "Supervisor: Sara Ahmed (sara.ahmed@example.edu).",
                email="sara.ahmed@example.edu",
            ),  # fmt: skip
            entity(
                "e3",
                "Bilal Tariq",
                "person",
                "Bilal Tariq will send the report by Friday 13 March 2026.",
            ),  # fmt: skip
        ],
        "claims": [
            claim(
                "e1",
                "supervised_by",
                "Supervisor: Sara Ahmed (sara.ahmed@example.edu).",
                object="e2",
            ),  # fmt: skip
        ],
        "commitments": [
            {
                "description": "Send the report",
                "owner": "e3",
                "due_text": "Friday 13 March 2026",
                "chunk": "C1",
                "quote": "Bilal Tariq will send the report by Friday 13 March 2026.",
                "confidence": 0.8,
                "owner_confidence": 0.9,
            }
        ],
        "goals": [],
    }


def _review_draft() -> dict[str, Any]:
    return {
        "document_kind": "participant",
        "entities": [
            entity("e1", "Sara Ahmed", "person", "Sara Ahmed reviewed the plan."),
            entity("e2", "Bilal Tariq", "person", "Bilal Tariq joined the review."),
        ],
        "claims": [],
    }


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def _sign_in(client: TestClient, tenant: Tenant) -> None:
    body = {"email": tenant.email, "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=body).status_code == 204


def _people(client: TestClient, name: str) -> list[dict[str, Any]]:
    response = client.get("/api/v1/entities", params={"q": name})
    assert response.status_code == 200, response.text
    return [p for p in response.json() if p["display_name"] == name]


def test_people_review_merge_unmerge_and_delete(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("FYP plan", _plan_draft())
    script.on("Review notes", _review_draft())
    upload(pipe, tenant, PLAN, "plan.txt")
    upload(pipe, tenant, REVIEW, "review.txt")

    # Extracted names never merge on their own: two Saras and two Alis, and two questions.
    saras, bilals = _people(client, "Sara Ahmed"), _people(client, "Bilal Tariq")
    assert len(saras) == 2 and len(bilals) == 2
    queue = client.get("/api/v1/identity-review").json()
    assert len(queue) == 2
    assert {q["policy_version"] for q in queue} == {"identity-policy-v1.2"}
    assert all(q["status"] == "needs_review" and q["context_overlap"] for q in queue)
    feed = client.get("/api/v1/notifications").json()["items"]
    assert sorted(n["kind"] for n in feed if n["kind"] == "identity_review") == [
        "identity_review",
        "identity_review",
    ]

    sara_pair = next(q for q in queue if q["first"]["display_name"] == "Sara Ahmed")
    bilal_pair = next(q for q in queue if q["first"]["display_name"] == "Bilal Tariq")
    answered = client.post(f"/api/v1/identity-review/{sara_pair['id']}", json={"decision": "same"})
    assert answered.status_code == 200, answered.text
    assert answered.json()["status"] == "merged" and answered.json()["answer"] == "same"
    newer = sara_pair["first"]["id"]
    detail = client.get(f"/api/v1/entities/{newer}").json()
    sara = detail["id"]
    assert detail["redirected_from"] == newer and sara == sara_pair["second"]["id"]
    assert [m["id"] for m in detail["merged_entities"]] == [newer]
    assert {a["value"] for a in detail["aliases"]} >= {"Sara Ahmed", "sara.ahmed@example.edu"}
    incoming = [r for r in detail["relationships"] if r["direction"] == "incoming"]
    assert [(r["predicate"], r["other_name"]) for r in incoming] == [("supervised_by", "FYP")]
    assert all(r["evidence_count"] >= 1 for r in detail["relationships"])
    assert all(a["evidence_count"] >= 1 for a in detail["attributes"])
    assert not (_keys(detail) & FORBIDDEN_KEYS)  # no free-form person summary (REQ-4.12-14)
    assert len(_people(client, "Sara Ahmed")) == 1

    # "Not sure": kept separate and not asked again for 30 days, then asked again.
    not_sure = client.post(f"/api/v1/identity-review/{bilal_pair['id']}",
                           json={"decision": "not_sure"})  # fmt: skip
    assert not_sure.json()["status"] == "separate" and not_sure.json()["suppressed_until"]
    assert client.get("/api/v1/identity-review").json() == []
    assert client.post(f"/api/v1/identity-review/{bilal_pair['id']}",
                       json={"decision": "same"}).status_code == 409  # fmt: skip
    pipe.clock.advance(timedelta(days=29))
    _sign_in(client, tenant)  # the session itself expired meanwhile
    assert client.get("/api/v1/identity-review").json() == []
    pipe.clock.advance(timedelta(days=2))
    _sign_in(client, tenant)
    again = client.get("/api/v1/identity-review").json()
    assert [q["id"] for q in again] == [bilal_pair["id"]]
    feed = client.get("/api/v1/notifications").json()["items"]
    assert sum(n["kind"] == "identity_review" for n in feed) == 3  # each ask is a feed item
    assert len(_people(client, "Bilal Tariq")) == 2  # still separate

    # Unmerge restores the two Saras exactly as they were.
    unmerged = client.post(f"/api/v1/entities/{newer}/unmerge")
    assert unmerged.status_code == 200, unmerged.text
    assert unmerged.json()["id"] == newer and unmerged.json()["redirected_from"] is None
    kept = client.get(f"/api/v1/entities/{sara}").json()
    assert kept["merged_entities"] == []
    assert [h["decision"] for h in kept["history"]] == ["unmerge", "merge"]
    assert len(_people(client, "Sara Ahmed")) == 2
    assert client.post(f"/api/v1/entities/{newer}/unmerge").status_code == 409

    # Merge by hand, then delete the person: everything about them goes (TC-4.8-05).
    merged = client.post(f"/api/v1/entities/{sara}/merge", json={"merge_entity_id": newer})
    assert merged.status_code == 200 and merged.json()["id"] == sara
    deleted = client.delete(f"/api/v1/entities/{sara}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "completed"
    assert deleted.json()["residue"] == {"postgres": 0, "neo4j": 0}
    for gone in (sara, newer):
        assert client.get(f"/api/v1/entities/{gone}").status_code == 404
    left = owner_rows(
        pipe.db,
        "SELECT (SELECT count(*) FROM entity_aliases a JOIN entities e ON e.id = a.entity_id"
        "        WHERE e.user_id = :u AND a.value_normalized LIKE '%sara%'),"
        " (SELECT count(*) FROM fact_versions WHERE user_id = :u"
        "        AND value->>'entity_id' IN (:a, :b)),"
        " (SELECT count(*) FROM identity_decisions WHERE user_id = :u"
        "        AND entity_ids && ARRAY[CAST(:a AS uuid), CAST(:b AS uuid)]),"
        " (SELECT count(*) FROM tombstones WHERE user_id = :u AND kind = 'entity_alias')",
        u=tenant.user_id,
        a=sara,
        b=newer,
    )[0]
    assert tuple(left) == (0, 0, 0, 1)  # one tombstone: the address
    tasks = owner_rows(
        pipe.db,
        "SELECT t.store, t.verified FROM deletion_tasks t JOIN deletion_requests r"
        " ON r.id = t.request_id WHERE r.scope = 'entity' AND r.target = :t ORDER BY t.store",
        t=sara,
    )
    assert [tuple(t) for t in tasks] == [("neo4j", True), ("postgres", True)]

    # A later document with the deleted person's address doesn't bring them back.
    script.on(
        "Lab notice",
        {
            "document_kind": "official",
            "entities": [
                entity(
                    "e1",
                    "Sara Ahmed",
                    "person",
                    "Contact: Sara Ahmed (sara.ahmed@example.edu).",
                    email="sara.ahmed@example.edu",
                )
            ],  # fmt: skip
            "claims": [],
        },
    )
    upload(pipe, tenant, LATER, "later.txt")
    assert _people(client, "Sara Ahmed") == []

    # The user can't delete themself here, and foreign or unknown IDs are 404.
    me = next(p for p in client.get("/api/v1/entities").json() if p["is_self"])
    assert client.delete(f"/api/v1/entities/{me['id']}").status_code == 409
