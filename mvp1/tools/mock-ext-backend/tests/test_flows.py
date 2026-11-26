"""End-to-end behaviour of the data endpoints beyond single fixtures."""

import json
from typing import Any
from uuid import uuid4

from autonoetic_contracts.ext.lifecycle import ActivityPage, DeletionStatus, SyncStatus
from autonoetic_contracts.ext.review import IdentityReviewList, MemoryItem, MemoryPage
from autonoetic_contracts.ext.sync import ExtConfig, ScoringContext
from conftest import INSTALL_ID, bearer, load_fixtures, post, sign_in
from fastapi.testclient import TestClient


def fixture(fid: str) -> dict[str, Any]:
    return next(f for f in load_fixtures() if f["id"] == fid)


def test_batches_need_an_idempotency_key_and_replay_the_same_answer(client: TestClient) -> None:
    tokens = sign_in(client)
    body = json.dumps({"events": [fixture("metadata-only-visit")["payload"]]})
    missing = client.post("/ext/v1/events:batch", content=body, headers=bearer(tokens))
    assert (missing.status_code, missing.json()["code"]) == (400, "idempotency_key_required")

    headers = {**bearer(tokens), "Idempotency-Key": "batch-1"}
    first = client.post("/ext/v1/events:batch", content=body, headers=headers)
    again = client.post("/ext/v1/events:batch", content=body, headers=headers)
    assert first.json() == again.json()  # cached: still "accepted", not "duplicate"
    assert first.json()["results"][0]["status"] == "accepted"

    other = json.dumps({"events": [fixture("full-processing-visit")["payload"]]})
    clash = client.post("/ext/v1/events:batch", content=other, headers=headers)
    assert (clash.status_code, clash.json()["code"]) == (409, "conflict")


def test_events_must_come_from_the_signed_in_install(client: TestClient) -> None:
    tokens = sign_in(client, install_id="00000000-0000-4000-8000-0000000000aa")
    response = post(
        client,
        "/ext/v1/events:batch",
        {"events": [fixture("metadata-only-visit")["payload"]]},
        tokens,
    )
    assert response.status_code == 422
    assert "install_id" in response.json()["detail"]


def test_content_flow_updates_activity(client: TestClient) -> None:
    tokens = sign_in(client)
    full = fixture("full-processing-visit")["payload"]
    assert post(client, "/ext/v1/events:batch", {"events": [full]}, tokens).status_code == 200
    content = {
        **fixture("content-for-accepted-visit")["payload"],
        "metadata_event_id": full["event_id"],
    }
    assert post(client, "/ext/v1/content", content, tokens).status_code == 202
    page = ActivityPage.model_validate(
        client.get("/ext/v1/activity", headers=bearer(tokens)).json()
    )
    assert [(i.url_id, i.processing_state.value) for i in page.items] == [
        (full["url_id"], "processed")
    ]
    duplicate = post(client, "/ext/v1/content", content, tokens)
    assert (duplicate.status_code, duplicate.json()["status"]) == (202, "duplicate")


def test_delete_feedback_tombstones_and_blocks_content(client: TestClient) -> None:
    tokens = sign_in(client)
    full = fixture("full-processing-visit")["payload"]
    post(client, "/ext/v1/events:batch", {"events": [full]}, tokens)
    delete = {**fixture("feedback-save")["payload"], "feedback_type": "delete"}
    assert post(client, "/ext/v1/feedback", delete, tokens).status_code == 200
    content = {
        **fixture("content-for-accepted-visit")["payload"],
        "metadata_event_id": full["event_id"],
    }
    blocked = post(client, "/ext/v1/content", content, tokens)
    assert (blocked.status_code, blocked.json()["code"]) == (409, "tombstoned")


def test_deletion_status_moves_to_completed_or_partial_failure(client: TestClient) -> None:
    tokens = sign_in(client)
    created = post(client, "/ext/v1/deletions", fixture("deletion-all")["payload"], tokens)
    status = DeletionStatus.model_validate(created.json())
    assert status.state.value == "in_progress"
    done = client.get(f"/ext/v1/deletions/{status.deletion_id}", headers=bearer(tokens)).json()
    assert done["state"] == "completed" and done["completed_at"]

    client.post("/_/state", json={"deletion_outcome": "partially_failed"})
    site = post(client, "/ext/v1/deletions", fixture("deletion-site")["payload"], tokens).json()
    partial = client.get(f"/ext/v1/deletions/{site['deletion_id']}", headers=bearer(tokens)).json()
    assert (partial["state"], partial["failed_stores"]) == ("partially_failed", ["chroma"])
    # The same request_id is the same deletion.
    again = post(client, "/ext/v1/deletions", fixture("deletion-site")["payload"], tokens).json()
    assert again["deletion_id"] == site["deletion_id"]


def test_disconnect_blocks_further_events_and_old_epochs(client: TestClient) -> None:
    tokens = sign_in(client)
    assert (
        post(
            client, "/ext/v1/disconnect", fixture("disconnect-stop-collection")["payload"], tokens
        ).status_code
        == 200
    )
    blocked = post(
        client,
        "/ext/v1/events:batch",
        {"events": [fixture("metadata-only-visit")["payload"]]},
        tokens,
    )
    assert (blocked.status_code, blocked.json()["code"]) == (403, "consent_withdrawn")
    # Signing in again starts a new period, but events from before the disconnect stay stale.
    tokens = sign_in(client)
    stale = post(
        client,
        "/ext/v1/events:batch",
        {"events": [fixture("metadata-only-visit")["payload"]]},
        tokens,
    )
    assert stale.json()["results"][0]["code"] == "consent_epoch_stale"


def test_scoring_context_supports_etags(client: TestClient) -> None:
    tokens = sign_in(client)
    first = client.get("/ext/v1/scoring-context", headers=bearer(tokens))
    ScoringContext.model_validate(first.json())
    etag = first.headers["etag"]
    cached = client.get(
        "/ext/v1/scoring-context", headers={**bearer(tokens), "If-None-Match": etag}
    )
    assert cached.status_code == 304


def test_config_rules_status_memory_and_identity(client: TestClient) -> None:
    tokens = sign_in(client)
    auth = bearer(tokens)
    config = ExtConfig.model_validate(client.get("/ext/v1/config", headers=auth).json())
    assert config.bands.medium_max == 60

    rules = {"rule_version": 2, "rules": []}
    assert client.put("/ext/v1/privacy-rules", json=rules, headers=auth).status_code == 204
    older = client.put("/ext/v1/privacy-rules", json={"rule_version": 1, "rules": []}, headers=auth)
    assert older.status_code == 409

    SyncStatus.model_validate(client.get("/ext/v1/status", headers=auth).json())

    page = MemoryPage.model_validate(client.get("/ext/v1/memory", headers=auth).json())
    assert {item.tier.value for item in page.items} == {"temporary", "possible_interest", "durable"}
    temporary = MemoryPage.model_validate(
        client.get("/ext/v1/memory", params={"tier": "temporary"}, headers=auth).json()
    ).items[0]
    action = {"request_id": "019ad2c4-6a00-7c3b-8f1e-2b4d6a8c0e11", "action": "save"}
    saved = client.post(f"/ext/v1/memory/{temporary.memory_id}/actions", json=action, headers=auth)
    assert MemoryItem.model_validate(saved.json()).tier.value == "durable"
    repeat = client.post(f"/ext/v1/memory/{temporary.memory_id}/actions", json=action, headers=auth)
    assert repeat.json() == saved.json()

    reviews = IdentityReviewList.model_validate(
        client.get("/ext/v1/identity-reviews", headers=auth).json()
    )
    review_id = reviews.reviews[0].review_id
    decision = {"request_id": "019ad2c4-6a01-7c3b-8f1e-2b4d6a8c0e12", "decision": "not_sure"}
    assert (
        client.post(
            f"/ext/v1/identity-reviews/{review_id}", json=decision, headers=auth
        ).status_code
        == 204
    )
    assert client.get("/ext/v1/identity-reviews", headers=auth).json()["reviews"] == []
    assert client.get("/_/inspect").json()["identity_decisions"] == {
        decision["request_id"]: "not_sure"
    }


def test_unknown_routes_are_problem_json(client: TestClient) -> None:
    tokens = sign_in(client)
    response = client.get(f"/ext/v1/deletions/{uuid4()}", headers=bearer(tokens))
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert INSTALL_ID
