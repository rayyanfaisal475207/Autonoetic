"""MVP2 7: conflict cards and resolution as a user correction (SRS REQ-4.11-07, REQ-4.19-03;
test plan TC-4.11-05, and TC-4.12-03's budget conflict).

The model is the scripted stub of ``test_memory``: every test knows what each document "said".
"""

from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_conflicts import say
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


def budget(pipe: Pipeline, tenant: Tenant, script: Script, name: str, kind: str, value: str) -> str:
    """A document stating the CS-401 project budget (a stable text claim)."""
    line = f"{name}: the CS-401 project budget is {value}."
    script.on(
        name,
        {
            "document_kind": kind,
            "entities": [entity("e1", "CS-401", "project", line)],
            "claims": [claim("e1", "topic_of", line, qualifier="budget", value=value)],
        },
    )
    upload(pipe, tenant, line, f"{name}.txt")
    return line


def conflicts(client: TestClient, **params: str) -> dict[str, Any]:
    response = client.get("/api/v1/conflicts", params=params)
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def values(card: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {v["value_display"]: v for v in card["versions"]}


def history(pipe: Pipeline, tenant: Tenant, qualifier: str) -> list[tuple[Any, ...]]:
    """Every version of the fact, oldest first: nothing is ever removed by an answer."""
    return [
        tuple(r)
        for r in owner_rows(
            pipe.db,
            "SELECT v.value_display, v.claim_status, v.source_authority, v.selection_reason_code"
            " FROM fact_versions v JOIN facts f ON f.id = v.fact_id"
            " WHERE f.user_id = :u AND f.qualifier_key = :q ORDER BY v.created_at, v.id",
            u=tenant.user_id,
            q=qualifier,
        )
    ]


def test_tc_4_11_05_choose_other_then_mark_both_wrong(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """A planted cross-source conflict: the review notes and the signed SOW give different
    budgets (TC-4.12-03). The card lists each version's value, source, authority, time and
    evidence and the selection reason; choosing the other value, then marking both wrong, each
    become a user correction with no silent overwrite."""
    note = budget(pipe, tenant, script, "Review meeting notes", "participant", "PKR 1.5 M")
    pipe.clock.advance(timedelta(hours=2))  # later evidence, the same day
    sow = budget(pipe, tenant, script, "Signed SOW v2", "official", "PKR 1.2 M")
    listing = conflicts(client)
    assert (listing["open_count"], listing["resolved_count"]) == (0, 1)
    [card] = listing["cards"]
    assert (card["predicate"], card["qualifier"], card["subject"]["name"]) == (
        "topic_of",
        "budget",
        "CS-401",
    )
    # Decided by the hierarchy: the SOW is current, with its reason in words on the screen.
    assert (card["status"], card["resolution"], card["current_reason_code"]) == (
        "resolved",
        "authority",
        "HIGHER_AUTHORITY",
    )
    shown = values(card)
    assert set(shown) == {"PKR 1.5 M", "PKR 1.2 M"}
    current, other = shown["PKR 1.2 M"], shown["PKR 1.5 M"]
    assert current["is_current"] and not other["is_current"]
    assert (current["source_authority"], other["source_authority"]) == (
        "authoritative_issuer",
        "direct_participant",
    )
    assert [s["document_title"] for s in current["sources"]] == ["Signed SOW v2.txt"]
    assert [e["quote"] for s in current["sources"] for e in s["evidence"]] == [sow]
    assert [e["quote"] for s in other["sources"] for e in s["evidence"]] == [note]
    assert current["evidence_time"] and other["evidence_time"]
    assert card["can_keep"] and card["choosable_version_ids"] == [other["id"]]

    # Choose the other value: it becomes the user's correction.
    chose = client.post(
        f"/api/v1/conflicts/{card['id']}/resolve",
        json={"choice": "choose", "version_id": other["id"]},
        headers={"If-Match": f'"{card["row_version"]}"'},
    )
    assert chose.status_code == 200, chose.text
    after = chose.json()
    corrected = next(v for v in after["versions"] if v["is_current"])
    assert (corrected["value_display"], corrected["verification"]) == (
        "PKR 1.5 M",
        "user_confirmed",
    )
    assert (corrected["source_authority"], after["current_reason_code"]) == (
        "user_correction",
        "USER_CORRECTION",
    )
    assert after["undo_correction_id"] is not None and after["undo_until"] is not None
    assert [(r["choice"], r["chosen_version_id"]) for r in after["resolutions"]] == [
        ("choose", other["id"])
    ]
    assert [e["id"] for e in after["history"]] == [card["id"]]  # the earlier episode is kept

    # Repeat with "both are wrong": the typed value, with a note, becomes the correction.
    pipe.clock.advance(timedelta(minutes=1))
    both = client.post(
        f"/api/v1/conflicts/{after['id']}/resolve",
        json={"choice": "both_wrong", "value": "PKR 1.3 M", "note": "per the revised SOW"},
    )
    assert both.status_code == 200, both.text
    final = both.json()
    current_value = next(v for v in final["versions"] if v["is_current"])
    assert current_value["value_display"] == "PKR 1.3 M"
    assert current_value["selection_reason_detail"] == "per the revised SOW"
    assert [r["choice"] for r in final["resolutions"]] == ["choose", "both_wrong"]
    # History kept: every value is still there, superseded, with its authority and reason.
    assert history(pipe, tenant, "budget") == [
        ("PKR 1.5 M", "superseded", "direct_participant", "FIRST_EVIDENCE"),
        ("PKR 1.2 M", "superseded", "authoritative_issuer", "USER_CORRECTION"),
        ("PKR 1.5 M", "superseded", "user_correction", "USER_CORRECTION"),
        ("PKR 1.3 M", "current", "user_correction", "USER_CORRECTION"),
    ]
    rows = owner_rows(
        pipe.db,
        "SELECT r.choice, c.undone_at FROM conflict_resolutions r"
        " JOIN fact_corrections c ON c.id = r.correction_id WHERE r.user_id = :u"
        " ORDER BY r.created_at",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in rows] == [("choose", None), ("both_wrong", None)]
    audits = owner_rows(
        pipe.db,
        "SELECT details->>'choice' FROM audit_log WHERE user_id = :u"
        " AND action = 'conflict.resolved' ORDER BY seq",
        u=tenant.user_id,
    )
    assert [r[0] for r in audits] == ["choose", "both_wrong"]
    # An older card of the same fact is history now: it can't be answered again.
    stale = client.post(f"/api/v1/conflicts/{card['id']}/resolve", json={"choice": "keep"})
    assert stale.status_code == 409


def test_a_disputed_card_resolved_and_undone_keeps_its_history(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """Equal authority on a stable claim: an open card with no current value. Choosing moves it
    to Resolved; the undo brings the dispute back as a new open card, with the old one and the
    answer kept in its history."""
    say(pipe, tenant, script, "Meeting notes 1", "participant", "Federated Learning")
    say(pipe, tenant, script, "Meeting notes 2", "participant", "Graph Learning")
    listing = conflicts(client, status="open")
    assert (listing["open_count"], listing["resolved_count"]) == (1, 0)
    [card] = listing["cards"]
    assert (card["status"], card["group_status"], card["current_version_id"]) == (
        "open",
        "disputed",
        None,
    )
    assert card["opened_reason"] == "UNRESOLVED_CONFLICT" and card["needs_review"]
    assert not card["can_keep"] and len(card["choosable_version_ids"]) == 2
    url = f"/api/v1/conflicts/{card['id']}/resolve"
    graph = values(card)["Graph Learning"]["id"]
    # Nothing to keep, a version that isn't on the card, a missing choice or value, a stale
    # ETag, an unknown card.
    assert client.post(url, json={"choice": "keep"}).status_code == 409
    assert (
        client.post(url, json={"choice": "choose", "version_id": str(UUID(int=3))}).status_code
        == 409
    )
    assert client.post(url, json={}).status_code == 422
    assert client.post(url, json={"choice": "both_wrong"}).status_code == 422
    assert client.post(url, json={"choice": "choose"}).status_code == 422
    stale = client.post(
        url, json={"choice": "choose", "version_id": graph}, headers={"If-Match": '"999"'}
    )
    assert stale.status_code == 412
    assert client.get(f"/api/v1/conflicts/{UUID(int=4)}").status_code == 404

    resolved = client.post(url, json={"choice": "choose", "version_id": graph})
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["id"] == card["id"]  # the same episode, now closed by the user
    assert (body["status"], body["resolution"], body["group_status"]) == (
        "resolved",
        "user_correction",
        "resolved",
    )
    assert conflicts(client, status="open")["cards"] == []
    assert conflicts(client)["resolved_count"] == 1

    undo = client.post(f"/api/v1/memory/corrections/{body['undo_correction_id']}/undo")
    assert undo.status_code == 200, undo.text
    [reopened] = conflicts(client, status="open")["cards"]
    assert reopened["id"] != card["id"] and reopened["opened_reason"] == "CORRECTION_UNDONE"
    assert [e["id"] for e in reopened["history"]] == [card["id"]]
    assert [r["choice"] for r in reopened["resolutions"]] == ["choose"]
    assert set(values(reopened)) == {"Federated Learning", "Graph Learning"}
    # The correction stays in the history as undone; the two values are disputed again.
    assert history(pipe, tenant, "project") == [
        ("Federated Learning", "disputed", "direct_participant", "UNRESOLVED_CONFLICT"),
        ("Graph Learning", "disputed", "direct_participant", "UNRESOLVED_CONFLICT"),
        ("Graph Learning", "superseded", "user_correction", "CORRECTION_UNDONE"),
    ]
    detail = client.get(f"/api/v1/conflicts/{reopened['id']}")
    assert detail.status_code == 200 and detail.headers["ETag"] == f'"{reopened["row_version"]}"'
