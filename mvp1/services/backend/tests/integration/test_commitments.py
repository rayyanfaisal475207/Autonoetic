"""MVP2 7: commitments with owners, confirmation and third-party handling (SRS REQ-4.12-08,
REQ-4.19-04, REQ-4.19-05; test plan TC-4.12-03, commitment parts).

The model is the scripted stub of ``test_memory``: every test knows what each document "said".
"""

import smtplib
import socket
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from autonoetic.db.engine import tenant_transaction
from autonoetic.suggestions.detector import commitment_due
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_conflicts import _eml
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    client,
    entity,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

SARA_LINE = "Sara will send the vendor quote by Thursday 8 January 2026."
CHARTER_LINE = "I'll get the charter over before the review on Wednesday 7 January 2026."
ROOM_LINE = "I will book the demo room by Wednesday 7 January 2026."


def _commitment(description: str, quote: str, owner: str | None, owner_confidence: float,
                due: str | None = None, **extra: Any) -> dict[str, Any]:  # fmt: skip
    return {
        "description": description,
        "owner": owner,
        "due_text": due,
        "chunk": "C1",
        "quote": quote,
        "confidence": 0.85,
        "owner_confidence": owner_confidence,
        **extra,
    }


def plant(pipe: Pipeline, tenant: Tenant, script: Script) -> dict[str, str]:
    """TC-4.12-03's commitments: Sara's from an email; one with no clear owner (the email's
    "I" could be the sender or the user); and one of the user's own, from their notes."""
    email_body = f"Hi team,\n\n{SARA_LINE}\n{CHARTER_LINE}\n\nThanks"
    script.on(
        "vendor quote",
        {
            "document_kind": "participant",
            "entities": [
                entity("e1", "Sara", "person", SARA_LINE),
            ],
            "claims": [],
            "commitments": [
                _commitment(
                    "Send the vendor quote", SARA_LINE, "e1", 0.92, "Thursday 8 January 2026"
                ),
                # The model can't tell whose "I" this is: no owner.
                _commitment(
                    "Share the revised charter", CHARTER_LINE, None, 0.0, "Wednesday 7 January 2026"
                ),
            ],
            "goals": [],
        },
    )
    upload(
        pipe,
        tenant,
        _eml(
            email_body,
            subject="Vendor quote",
            sender="Bilal Hussain <bilal@example.edu>",
            message_id="<vq1@example.edu>",
        ),
        "vendor.eml",
    )
    script.on(
        "demo room",
        {
            "document_kind": "personal",
            "entities": [entity("e1", "I", "person", ROOM_LINE, is_self=True)],
            "claims": [],
            "commitments": [
                _commitment("Book the demo room", ROOM_LINE, "e1", 0.95, "Wednesday 7 January 2026")
            ],
            "goals": [],
        },
    )
    upload(pipe, tenant, f"My notes.\n{ROOM_LINE}\n", "notes.txt")
    return {"sara": "Send the vendor quote", "charter": "Share the revised charter",
            "room": "Book the demo room"}  # fmt: skip


def listed(client: TestClient, **params: str) -> dict[str, dict[str, Any]]:
    response = client.get("/api/v1/commitments", params=params)
    assert response.status_code == 200, response.text
    return {c["description"]: c for c in response.json()}


def reminders(pipe: Pipeline, tenant: Tenant) -> list[str]:
    """What the suggestion detector would remind about in the next week (a need that is no
    longer open is dropped by the gates after it)."""
    now = pipe.clock.now()
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        needs = commitment_due(session, now, now + timedelta(days=7), "Asia/Karachi")
    return sorted(n.title.split(" — ")[0] for n in needs if n.open)


def test_tc_4_12_03_commitments_owner_due_and_the_unclear_one_flagged(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """Sara's commitment is listed with owner, due date and evidence; the one with no clear
    owner is flagged and not assigned; the user's own is theirs."""
    plant(pipe, tenant, script)
    shown = listed(client)
    sara = shown["Send the vendor quote"]
    assert (sara["owner"]["name"], sara["due_date"], sara["due_precision"]) == (
        "Sara",
        "2026-01-08",
        "date",
    )
    assert sara["state"] == "awaiting_others" and not sara["uncertain"]
    assert [e["quote"] for e in sara["evidence"]] == [SARA_LINE]
    assert sara["evidence"][0]["document_title"] == "vendor.eml"
    charter = shown["Share the revised charter"]
    assert charter["state"] == "owner_unclear" and charter["uncertain"]
    assert charter["owner"] is None and charter["owner_confidence"] == 0.0
    assert [c["is_self"] for c in charter["owner_choices"]][:1] == [True]  # "Me" offered first
    room = shown["Book the demo room"]
    assert room["state"] == "mine" and room["owner"]["is_self"]
    # Filters.
    assert set(listed(client, view="owner_unclear")) == {"Share the revised charter"}
    assert set(listed(client, view="awaiting_others")) == {"Send the vendor quote"}
    assert set(listed(client, view="mine")) == {"Book the demo room"}


def test_an_uncertain_owner_is_never_assigned_silently(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    plant(pipe, tenant, script)
    charter = listed(client)["Share the revised charter"]
    url = f"/api/v1/commitments/{charter['id']}"
    # Confirming without saying whose it is is refused: nothing is assigned.
    refused = client.post(f"{url}/confirm", json={})
    assert refused.status_code == 409 and "owner_required" in refused.text
    # Confirming the commitment from the MVP 1 confirmation queue doesn't assign it either.
    queue = client.get("/api/v1/memory/confirmations").json()
    pending = next(q for q in queue if q["summary"] == "Share the revised charter")
    assert (
        client.post(f"/api/v1/memory/confirmations/{pending['proposal_id']}/confirm").status_code
        == 200
    )
    after = listed(client)["Share the revised charter"]
    assert (after["state"], after["owner"], after["confirmation"]) == (
        "owner_unclear",
        None,
        "confirmed",
    )
    assert not after["reminders"]
    # The user says it is theirs, with a due date: confirmed owner and due date.
    stale = client.post(f"{url}/confirm", json={"owner_is_me": True}, headers={"If-Match": '"1"'})
    assert stale.status_code == 412
    mine = client.post(
        f"{url}/confirm",
        json={"owner_is_me": True, "due": "Friday 9 January 2026"},
        headers={"If-Match": f'"{after["row_version"]}"'},
    )
    assert mine.status_code == 200, mine.text
    body = mine.json()
    assert (body["state"], body["owner_confirmed"], body["due_date"], body["due_confirmed"]) == (
        "mine",
        True,
        "2026-01-09",
        True,
    )
    assert body["reminders"] and mine.headers["ETag"] == f'"{body["row_version"]}"'
    unreadable = client.post(f"{url}/confirm", json={"owner_is_me": True, "due": "soonish"})
    assert unreadable.status_code == 422
    # Audited with codes only.
    actions = owner_rows(
        pipe.db,
        "SELECT action, details FROM audit_log WHERE user_id = :u AND target_type = 'commitment'"
        " ORDER BY seq",
        u=tenant.user_id,
    )
    assert [a[0] for a in actions] == ["commitment.confirmed"]
    assert actions[0][1]["owner"] == "self" and actions[0][1]["due_set"] is True


def test_no_reminder_for_an_unconfirmed_owner_or_someone_elses_commitment(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """Done when: no reminder or suggestion for an unconfirmed-owner commitment (REQ-4.19-05),
    and none for a third party's (tracked as awaiting others)."""
    plant(pipe, tenant, script)
    # Nothing is confirmed yet: no reminder at all.
    assert reminders(pipe, tenant) == []
    queue = client.get("/api/v1/memory/confirmations").json()
    for item in queue:
        if item["kind"] == "commitment":
            path = f"/api/v1/memory/confirmations/{item['proposal_id']}/confirm"
            assert client.post(path).status_code == 200
    shown = listed(client)
    assert {d: c["confirmation"] for d, c in shown.items()} == dict.fromkeys(shown, "confirmed")
    # All three confirmed as commitments: only the user's own, with a clear owner, is reminded.
    assert reminders(pipe, tenant) == ["Book the demo room"]
    assert {d: c["reminders"] for d, c in shown.items()} == {
        "Send the vendor quote": False,
        "Share the revised charter": False,
        "Book the demo room": True,
    }
    # The suggestion route agrees: the first card is the user's own commitment.
    card = client.post("/api/v1/suggestions/suggest-now").json()["suggestion"]
    assert card is not None and card["title"].startswith("Book the demo room")
    # Confirming Sara as the owner keeps it awaiting others: still no reminder.
    sara = shown["Send the vendor quote"]
    confirmed = client.post(
        f"/api/v1/commitments/{sara['id']}/confirm", json={"owner_entity_id": sara["owner"]["id"]}
    ).json()
    assert (confirmed["state"], confirmed["owner_confirmed"], confirmed["reminders"]) == (
        "awaiting_others",
        True,
        False,
    )
    assert reminders(pipe, tenant) == ["Book the demo room"]
    # Done: no reminder for it either.
    room = shown["Book the demo room"]
    done = client.patch(f"/api/v1/commitments/{room['id']}", json={"status": "done"})
    assert done.status_code == 200 and done.json()["status"] == "done"
    assert reminders(pipe, tenant) == []
    assert set(listed(client, status="done")) == {"Book the demo room"}


def test_not_mine_and_awaiting_others(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    plant(pipe, tenant, script)
    shown = listed(client)
    room, charter, sara = (
        shown["Book the demo room"],
        shown["Share the revised charter"],
        shown["Send the vendor quote"],
    )
    # "Not mine" on something extracted as the user's: the user is no longer the owner.
    response = client.post(f"/api/v1/commitments/{room['id']}/not-mine")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["state"], body["owner"], body["uncertain"], body["reminders"]) == (
        "not_mine",
        None,
        True,
        False,
    )
    # "Not mine", it's Sara's: awaiting others, with Sara as the confirmed owner.
    named = client.post(
        f"/api/v1/commitments/{charter['id']}/not-mine",
        json={"owner_entity_id": sara["owner"]["id"]},
    ).json()
    assert (named["state"], named["owner"]["name"], named["owner_confirmed"]) == (
        "awaiting_others",
        "Sara",
        True,
    )
    # The user can't name themselves as the owner of something that isn't theirs, nor anyone
    # who isn't one of their people.
    me = next(c for c in charter["owner_choices"] if c["is_self"])
    path = f"/api/v1/commitments/{charter['id']}/not-mine"
    assert client.post(path, json={"owner_entity_id": me["id"]}).status_code == 422
    assert client.post(path, json={"owner_entity_id": str(UUID(int=5))}).status_code == 422
    assert set(listed(client, view="not_mine")) == {"Book the demo room"}
    assert set(listed(client, view="awaiting_others")) == {
        "Send the vendor quote",
        "Share the revised charter",
    }
    # Both answered: the confirmation queue doesn't ask about them again.
    queue = client.get("/api/v1/memory/confirmations").json()
    assert {q["summary"] for q in queue if q["kind"] == "commitment"} == {"Send the vendor quote"}
    # 404 for an unknown commitment; 422 for a missing status.
    assert client.post(f"/api/v1/commitments/{UUID(int=7)}/confirm").status_code == 404
    assert client.patch(f"/api/v1/commitments/{room['id']}", json={}).status_code == 422


def test_a_status_the_user_set_is_not_changed_back_by_evidence(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """A later source reporting the commitment done updates it, linked as a status update;
    once the user sets the status, evidence doesn't change it."""
    plant(pipe, tenant, script)
    line = "Sara sent the vendor quote this morning."
    script.on(
        "sent the vendor quote",
        {
            "document_kind": "participant",
            "entities": [entity("e1", "Sara", "person", line)],
            "claims": [],
            "commitments": [
                _commitment("Send the vendor quote", line, "e1", 0.9, status="done"),
            ],
            "goals": [],
        },
    )
    upload(pipe, tenant, f"Update.\n{line}\n", "update.txt")
    sara = listed(client, status="done")["Send the vendor quote"]
    assert sorted(e["role"] for e in sara["evidence"]) == ["status_update", "supports"]
    reopened = client.patch(f"/api/v1/commitments/{sara['id']}", json={"status": "open"})
    assert reopened.json()["status"] == "open"
    upload(pipe, tenant, f"Another update.\n{line}\n", "update-2.txt")
    assert listed(client)["Send the vendor quote"]["status"] == "open"


class OutboundCallError(AssertionError):
    pass


class Outbound:
    """Every way out of the process, armed to fail loudly and be recorded: Python sockets, real
    HTTP transports (the test client's own transport is in-process) and SMTP."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.monkeypatch = monkeypatch
        self.attempts: list[str] = []

    def _refuse(self, what: str) -> Any:
        def blocked(*args: Any, **kwargs: Any) -> Any:
            self.attempts.append(what)
            raise OutboundCallError(f"outbound call attempted: {what}")

        return blocked

    def arm(self) -> None:
        patch = self.monkeypatch.setattr
        patch(socket.socket, "connect", self._refuse("socket.connect"))
        patch(socket.socket, "connect_ex", self._refuse("socket.connect_ex"))
        patch(socket, "create_connection", self._refuse("socket.create_connection"))
        patch(httpx.HTTPTransport, "handle_request", self._refuse("httpx"))
        patch(httpx.AsyncHTTPTransport, "handle_async_request", self._refuse("httpx-async"))
        patch(smtplib.SMTP, "__init__", self._refuse("smtp"))


@pytest.fixture
def outbound(monkeypatch: pytest.MonkeyPatch) -> Outbound:
    return Outbound(monkeypatch)


def test_no_outbound_call_and_no_third_party_is_ever_told(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient, outbound: Outbound
) -> None:
    """Done when: third parties are never contacted (asserted: no outbound call exists). Every
    commitment action runs with every way out of the process blocked; nothing is queued for
    anyone, and the only notifications are the user's own in-app feed."""
    plant(pipe, tenant, script)  # ingestion indexes into Chroma over HTTP: before arming
    outbound.arm()
    before = owner_rows(
        pipe.db,
        "SELECT (SELECT count(*) FROM outbox_events WHERE user_id = :u),"
        " (SELECT count(*) FROM notifications WHERE user_id = :u),"
        " (SELECT count(*) FROM delivery_receipts WHERE user_id = :u)",
        u=tenant.user_id,
    )
    shown = listed(client)
    sara, charter = shown["Send the vendor quote"], shown["Share the revised charter"]
    owner = sara["owner"]["id"]
    for method, path, body in (
        ("POST", f"{sara['id']}/confirm", {"owner_entity_id": owner}),
        ("POST", f"{charter['id']}/not-mine", {"owner_entity_id": owner}),
        ("PATCH", sara["id"], {"status": "done"}),
        ("PATCH", sara["id"], {"status": "open"}),
    ):
        response = client.request(method, f"/api/v1/commitments/{path}", json=body)
        assert response.status_code == 200, response.text
    listed(client, view="awaiting_others")
    assert outbound.attempts == []
    after = owner_rows(
        pipe.db,
        "SELECT (SELECT count(*) FROM outbox_events WHERE user_id = :u),"
        " (SELECT count(*) FROM notifications WHERE user_id = :u),"
        " (SELECT count(*) FROM delivery_receipts WHERE user_id = :u)",
        u=tenant.user_id,
    )
    assert after == before


def test_an_ownerless_item_on_the_users_own_list_is_theirs(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """G4 (DEV-01..03 todo-list): "Book a library study room" on the user's own to-do list names
    no owner, so it is the user's, still waiting for their confirmation. A group's item on the
    same list ("We need to tidy the lab") stays unclear."""
    book = "- Book a library study room for the DS-630 project"
    tidy = "- We need to tidy the lab before Friday"
    script.on(
        "To do",
        {
            "document_kind": "personal",
            "entities": [],
            "claims": [],
            "commitments": [
                _commitment("Book a library study room", book, None, 0.0),
                _commitment("Tidy the lab", tidy, None, 0.0),
            ],
            "goals": [],
        },
    )
    upload(pipe, tenant, f"To do\n{book}\n{tidy}\n", "todo.txt")
    shown = listed(client)
    room = shown["Book a library study room"]
    assert (room["state"], room["owner"]["is_self"], room["uncertain"]) == ("mine", True, False)
    assert room["confirmation"] == "proposed"
    lab = shown["Tidy the lab"]
    assert (lab["state"], lab["owner"], lab["uncertain"]) == ("owner_unclear", None, True)


def test_an_email_senders_i_will_is_the_senders_and_a_to_do_for_someone_is_the_users(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    """G4 (DEV-01, DEV-03): the model gave Maryam's "I will run the coverage report" to the user,
    and the user's "Send the revised charter to Dr. Ayesha Malik" to Dr. Malik. In an email
    "I" is its sender; on the user's own list the user acts and the person named is the one it
    is for."""
    run = "I will run the coverage report by Tuesday 24 March 2026."
    script.on(
        "coverage report",
        {
            "document_kind": "participant",
            "entities": [entity("e1", "Ayesha Siddiqui", "person", run, is_self=True)],
            "claims": [],
            "commitments": [_commitment("Run the coverage report", run, "e1", 0.95)],
            "goals": [],
        },
    )
    upload(
        pipe,
        tenant,
        _eml(
            f"Hi,\n\n{run}\n\nMaryam",
            subject="coverage report",
            sender="Maryam Sheikh <maryam@example.edu>",
            message_id="<cov1@example.edu>",
        ),
        "coverage.eml",
    )
    send = "- Send the revised project charter to Dr. Ayesha Malik by Friday 6 February 2026"
    script.on(
        "My list",
        {
            "document_kind": "personal",
            "entities": [entity("e1", "Dr. Ayesha Malik", "person", send)],
            "claims": [],
            "commitments": [_commitment("Send the revised project charter", send, "e1", 0.9)],
            "goals": [],
        },
    )
    upload(pipe, tenant, f"My list\n{send}\n", "list.txt")

    shown = listed(client)
    coverage = shown["Run the coverage report"]
    assert coverage["owner"]["name"] == "Maryam Sheikh" and not coverage["owner"]["is_self"]
    assert coverage["state"] == "awaiting_others"
    charter = shown["Send the revised project charter"]
    assert (charter["state"], charter["owner"]["is_self"]) == ("mine", True)
    assert charter["counterparty"]["name"] == "Dr. Ayesha Malik"
