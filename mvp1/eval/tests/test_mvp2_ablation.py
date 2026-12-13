"""MVP2 6: the F13 retrieval ablations really differ from C (A18). Through the harness's own
``answer`` and the chat API, on a small world with scripted extraction: C−graph loses what only
the graph retriever reaches, C−temporal loses the earlier value a history question needs, and
each run's provenance says the flags were honoured (from what the answer runs recorded)."""

import json
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from autonoetic.clock import SimulatedClock
from autonoetic.db.engine import tenant_transaction
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic_eval.harness.conditions import CaseOutput, Condition, answer, flags_for
from autonoetic_eval.harness.replay import CONSENT_TEXT, CONSENT_VERSION, PASSWORD
from autonoetic_eval.harness.runs import provenance
from autonoetic_eval.harness.stack import Engines, Stack

pytestmark = pytest.mark.integration
REPO = Path(__file__).resolve().parents[2]

PROPOSAL = (
    "FYP proposal: Bilal Ahmed works on the final year project, which is supervised by"
    " Dr. Ayesha Malik."
)
SCHEDULE = "FYP schedule: the final year project is due on Saturday 12 December 2026."
SCHEDULE_V2 = SCHEDULE.replace("Saturday 12 December 2026", "Monday 14 December 2026")


def _entity(ref: str, name: str, kind: str, quote: str) -> dict[str, Any]:
    return {"ref": ref, "name": name, "type": kind, "chunk": "C1", "quote": quote}


def _claim(subject: str, predicate: str, quote: str, **extra: Any) -> dict[str, Any]:
    return {
        "subject": subject,
        "predicate": predicate,
        "chunk": "C1",
        "quote": quote,
        "confidence": 0.9,
        **extra,
    }


def _deadline(quote: str, when: str, iso: str) -> dict[str, Any]:
    return {
        "document_kind": "official",
        "entities": [_entity("e1", "Final year project", "project", quote)],
        "claims": [_claim("e1", "has_deadline", quote, date_text=when, date_iso=iso)],
    }


DRAFTS = [  # first marker found in the prompt wins
    ("Monday 14 December", _deadline(SCHEDULE_V2, "Monday 14 December 2026", "2026-12-14")),
    ("FYP schedule", _deadline(SCHEDULE, "Saturday 12 December 2026", "2026-12-12")),
    (
        "FYP proposal",
        {
            "document_kind": "participant",
            "entities": [
                _entity("e1", "Final year project", "project", PROPOSAL),
                _entity("e2", "Dr. Ayesha Malik", "person", PROPOSAL),
                _entity("e3", "Bilal Ahmed", "person", PROPOSAL),
            ],
            "claims": [
                _claim("e1", "supervised_by", PROPOSAL, object="e2"),
                _claim("e3", "works_on", PROPOSAL, object="e1"),
            ],
        },
    ),
]


def respond(model: str, messages: Sequence[Message], schema: dict[str, Any] | None) -> str | None:
    """Scripted extraction; the answer model abstains (the test compares what was retrieved)."""
    if any(m.content.startswith("You answer a user's question") for m in messages):
        return json.dumps({"abstain": True, "abstain_reason": "not_stated"})
    document = "\n".join(m.content for m in messages)
    for marker, draft in DRAFTS:
        if marker in document:
            return json.dumps(draft)
    return None


@pytest.fixture
def stack(database: Any, chroma_url: str, tmp_path: Path) -> Iterator[Stack]:
    clock = SimulatedClock(datetime(2026, 12, 1, 9, tzinfo=UTC))
    gateway = LlmGateway(
        adapters={"stub": StubAdapter(responder=respond)}, routes=DEFAULT_ROUTES, clock=clock
    )
    with MockServer(MockState()) as mock:
        built = Stack(
            engines=Engines(app=database.app, sync=database.sync, relay=database.relay),
            objects_root=tmp_path / "objects",
            vectors=ChromaVectorStore(chroma_url),
            embedder=HashingEmbedder(),
            gateway=gateway,
            clock=clock,
            mock=mock,
        )
        try:
            yield built
        finally:
            built.close()


def _user(stack: Stack, client: TestClient, tag: str) -> tuple[UUID, str]:
    email = f"ablation+{tag}@example.edu"
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "display_name": "Ablation",
            "timezone": "UTC",
            "accept_product_consent": True,
            "product_consent_version": CONSENT_VERSION,
            "product_consent_text": CONSENT_TEXT,
            "data_class": "synthetic",
        },
    )
    assert registered.status_code == 201, registered.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 204
    chat = client.post("/api/v1/chat/sessions", json={"title": "ablation"}).json()["id"]
    return UUID(registered.json()["user_id"]), str(chat)


def _upload(stack: Stack, client: TestClient, body: str, name: str) -> str:
    response = client.post("/api/v1/documents", files={"file": (name, body.encode(), "text/plain")})
    assert response.status_code == 201, response.text
    stack.drain()
    return str(response.json()["item_id"])


def _facts(stack: Stack, user_id: UUID, out: CaseOutput) -> set[str]:
    """predicate:status of the fact versions an answer run retrieved."""
    ids = [r.id for r in out.retrieved if r.kind == "fact_version"]
    if not ids:
        return set()
    with tenant_transaction(stack.engines.app, user_id) as session:
        rows = session.execute(
            text(
                "SELECT f.predicate || ':' || v.claim_status FROM fact_versions v"
                " JOIN facts f ON f.id = v.fact_id WHERE v.id::text = ANY(:ids)"
            ),
            {"ids": ids},
        )
        return {r[0] for r in rows}


def _ask(
    stack: Stack, client: TestClient, user: tuple[UUID, str], question: str
) -> dict[str, CaseOutput]:
    user_id, chat = user
    out = {}
    for name in ("C", "C-graph", "C-temporal"):
        flags = flags_for(name)
        out[name] = answer(Condition.C, stack, client, chat, user_id, question, flags)
        assert out[name].error is None, out[name].error
        honoured = provenance(flags, dataset_version="x", repo=REPO, recorded=[out[name].switches])
        assert honoured["flags_honoured"], name
    return out


def test_c_minus_graph_and_c_minus_temporal_differ_from_c(stack: Stack) -> None:
    client = stack.client()
    user = _user(stack, client, "one")
    _upload(stack, client, PROPOSAL, "proposal.txt")
    schedule = _upload(stack, client, SCHEDULE, "schedule.txt")
    stack.move_to(stack.clock.now() + timedelta(days=1))
    replaced = client.post(
        f"/api/v1/documents/{schedule}/versions",
        files={"file": ("schedule.txt", SCHEDULE_V2.encode(), "text/plain")},
    )
    assert replaced.status_code == 201, replaced.text
    stack.drain()

    graph = _ask(stack, client, user, "Who supervises Bilal Ahmed's work?")
    assert graph["C"].switches == {"graph": True, "temporal": True}
    assert graph["C-graph"].switches == {"graph": False, "temporal": True}
    assert "supervised_by:current" in _facts(stack, user[0], graph["C"])
    assert "supervised_by:current" not in _facts(stack, user[0], graph["C-graph"])
    assert {r.id for r in graph["C"].retrieved} != {r.id for r in graph["C-graph"].retrieved}

    history = _ask(stack, client, user, "What was the final year project deadline originally?")
    assert history["C-temporal"].switches == {"graph": True, "temporal": False}
    assert "has_deadline:superseded" in _facts(stack, user[0], history["C"])
    assert "has_deadline:superseded" not in _facts(stack, user[0], history["C-temporal"])
    assert "has_deadline:current" in _facts(stack, user[0], history["C-temporal"])
