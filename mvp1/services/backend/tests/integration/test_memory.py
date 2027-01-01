"""MVP1 4: upload → parse → extraction → evidence-checked facts, versions and commitments.

The model is the gateway's stub with a scripted responder, so every test knows exactly what the
"model" proposed and can check what the backend accepted, rejected or held for confirmation.
"""

import dataclasses
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.enums import DataClass
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from autonoetic.api.app import create_app
from autonoetic.commitments.owner import OWNER_CONFIDENCE_MIN
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.extraction.prompt import PROMPT_VERSION
from autonoetic.extraction.service import extract_document_version
from autonoetic.ingestion.service import add_version, upload_document
from autonoetic.llm_gateway import (
    DEFAULT_ROUTES,
    DatabaseAuditSink,
    GenerationParams,
    LlmGateway,
    Message,
    ModelRoute,
    ProviderKind,
    ProviderPolicy,
    SpendCap,
)
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.types import Completion, EmbeddingBatch
from autonoetic.policy.context import AuthContext
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

OUTLINE = (
    "CS-401 Machine Learning\n\n"
    "The midterm exam is on Saturday 14 March 2026, 09:00 in Hall B.\n\n"
    "Instructor: Dr. Ayesha Malik.\n\n"
    "Bilal will share the lab notes by Friday 13 March 2026."
)
OUTLINE_V2 = OUTLINE.replace("Saturday 14 March 2026, 09:00", "Saturday 21 March 2026, 09:00")
MIDTERM = "The midterm exam is on Saturday 14 March 2026, 09:00 in Hall B."


def entity(ref: str, name: str, kind: str, quote: str, **extra: Any) -> dict[str, Any]:
    return {"ref": ref, "name": name, "type": kind, "chunk": "C1", "quote": quote, **extra}


def claim(
    subject: str, predicate: str, quote: str, confidence: float = 0.9, **extra: Any
) -> dict[str, Any]:
    return {
        "subject": subject,
        "predicate": predicate,
        "chunk": "C1",
        "quote": quote,
        "confidence": confidence,
        **extra,
    }


def outline_draft(
    midterm: str = MIDTERM, date: str = "Saturday 14 March 2026, 09:00"
) -> dict[str, Any]:
    return {
        "document_kind": "official",
        "entities": [
            entity("e1", "CS-401", "project", "CS-401 Machine Learning"),
            entity("e2", "Dr. Ayesha Malik", "person", "Instructor: Dr. Ayesha Malik."),
            entity(
                "e3", "Bilal", "person", "Bilal will share the lab notes by Friday 13 March 2026."
            ),
        ],
        "claims": [
            claim(
                "e1",
                "event_time",
                midterm,
                qualifier="midterm",
                date_text=date,
                date_iso="2026-03-14T09:00",
            ),
            claim("e1", "event_location", midterm, 0.85, qualifier="midterm", value="Hall B"),
            claim("e1", "supervised_by", "Instructor: Dr. Ayesha Malik.", object="e2"),
            # Not in its quote: a hallucinated weight must be rejected.
            claim("e1", "assessment_weight", midterm, qualifier="midterm", value="40%"),
            # A quote that is not in the document.
            claim(
                "e1",
                "topic_of",
                "Office hours are on Wednesday.",
                qualifier="office hours",
                value="Wednesday",
            ),
            # Low confidence: held for the user.
            claim("e1", "project_title", "CS-401 Machine Learning", 0.4, value="Machine Learning"),
        ],
        "commitments": [
            {
                "description": "Share the lab notes",
                "owner": "e3",
                "due_text": "Friday 13 March 2026",
                "chunk": "C1",
                "quote": "Bilal will share the lab notes by Friday 13 March 2026.",
                "confidence": 0.8,
                "owner_confidence": 0.9,
            }
        ],
        "goals": [],
    }


class Script:
    """A stub responder: the first rule whose marker is in the document answers."""

    def __init__(self) -> None:
        self.rules: list[tuple[str, dict[str, Any]]] = []

    def on(self, marker: str, draft: dict[str, Any]) -> None:
        self.rules.insert(0, (marker, draft))

    def __call__(self, model: str, messages: Sequence[Message], schema: Any) -> str | None:
        document = "\n".join(m.content for m in messages)  # a repair turn carries the document too
        for marker, draft in self.rules:
            if marker in document:
                return json.dumps(draft)
        return json.dumps({"document_kind": "personal"})


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def pipe(database: Database, chroma_url: str, tmp_path: Path, script: Script) -> Pipeline:
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
    pipeline = Pipeline(database, chroma_url, tmp_path / "objects")
    gateway = LlmGateway(
        adapters={"stub": StubAdapter(responder=script)},
        routes=DEFAULT_ROUTES,
        clock=pipeline.clock,
    )
    pipeline.deps = dataclasses.replace(pipeline.deps, gateway=gateway)
    return pipeline


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="mem")


@pytest.fixture
def client(pipe: Pipeline, tenant: Tenant) -> Iterator[TestClient]:
    app = create_app(
        settings=Settings(environment="test"),
        engine=pipe.db.app,
        clock=pipe.clock,
        object_store=pipe.objects,
    )
    with TestClient(app) as c:
        assert (
            c.post(
                "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
            ).status_code
            == 204
        )
        yield c


def upload(pipe: Pipeline, tenant: Tenant, body: str, name: str) -> UUID:
    result = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), body.encode(), name, now=pipe.clock.now()
    )
    pipe.drain()
    return result.item_id


def facts(pipe: Pipeline, tenant: Tenant) -> dict[tuple[str, str | None], list[Any]]:
    rows = owner_rows(
        pipe.db,
        "SELECT f.predicate, f.qualifier_key, v.value_display, v.claim_status, v.selection_reason_code,"
        " v.verification, f.group_status FROM facts f JOIN fact_versions v ON v.fact_id = f.id"
        " WHERE f.user_id = :u ORDER BY v.created_at",
        u=tenant.user_id,
    )
    out: dict[tuple[str, str | None], list[Any]] = {}
    for row in rows:
        out.setdefault((row[0], row[1]), []).append(tuple(row[2:]))
    return out


def test_extraction_keeps_only_claims_supported_by_their_evidence(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    assert sorted(pipe.ran) == [
        "behaviour_trigger",  # an upload is no approved activity source: it does nothing
        "brief_refresher",
        "chroma_projector",
        "extractor",
        # v1, the default since M3-26: each change is a detection pass, the new version and
        # each memory change extraction publishes
        *["need_detector"] * 4,
        "parser",
        "planning_trigger",  # an upload is no calendar event: it plans nothing
    ]

    found = facts(pipe, tenant)
    assert found[("event_time", "midterm")] == [
        ("Saturday 14 March 2026, 09:00", "current", "FIRST_EVIDENCE", "unverified", "resolved")
    ]
    assert found[("event_location", "midterm")][0][:2] == ("Hall B", "current")
    assert found[("supervised_by", None)][0][:2] == ("Dr. Ayesha Malik", "current")
    assert ("assessment_weight", "midterm") not in found and ("project_title", None) not in found

    value = owner_rows(
        pipe.db,
        "SELECT v.value FROM fact_versions v JOIN facts f ON f.id = v.fact_id"
        " WHERE f.user_id = :u AND f.predicate = 'event_time'",
        u=tenant.user_id,
    )[0][0]
    assert value["value"] == "2026-03-14T09:00:00+05:00" and value["method"] == "parser"

    # Every evidence span is exact chunk text; nothing stores a copy of it.
    spans = owner_rows(
        pipe.db,
        "SELECT substr(c.text, e.span_start + 1, e.span_end - e.span_start), e.source_authority"
        " FROM evidence e JOIN chunks c ON c.id = e.chunk_id WHERE e.source_item_id = :i",
        i=item_id,
    )
    assert MIDTERM in {s[0] for s in spans} and {s[1] for s in spans} == {"authoritative_issuer"}

    proposals = owner_rows(
        pipe.db,
        "SELECT kind, status, reject_reason FROM extraction_proposals WHERE user_id = :u",
        u=tenant.user_id,
    )
    rejected = sorted(r[2] for r in proposals if r[1] == "rejected")
    assert rejected == ["quote_not_found", "value_not_in_evidence"]
    assert sorted(r[0] for r in proposals if r[1] == "pending") == ["claim", "commitment"]

    run = owner_rows(
        pipe.db,
        "SELECT status, prompt_version, model_key, proposals_accepted, proposals_pending,"
        " proposals_rejected, tokens_in > 0 FROM extraction_runs WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert run == [("succeeded", PROMPT_VERSION, "stub/stub-v1", 6, 2, 2, True)]

    # The same run as an agent run (REQ-4.22-13): configuration version, model calls, steps
    # and a trace of IDs and counts only (MC3).
    agent = owner_rows(
        pipe.db,
        "SELECT a.workflow, a.trigger, a.status, a.config_version = x.config_version,"
        " a.model_calls > 0, a.tokens_in > 0, a.steps, d.trace, c.content->'prompts'"
        " FROM agent_runs a JOIN extraction_runs x ON x.id = a.id"
        " JOIN decision_traces d ON d.run_id = a.id"
        " JOIN config_versions c ON c.id = a.config_version WHERE a.user_id = :u",
        u=tenant.user_id,
    )
    assert len(agent) == 1
    workflow, trigger, status, same_version, calls, tokens, steps, trace, prompts = agent[0]
    assert (workflow, trigger, status, same_version, calls, tokens) == (
        "memory_extraction",
        "system",
        "succeeded",
        True,
        True,
        True,
    )
    assert [s["name"] for s in steps] == ["extract", "persist"]
    assert trace["proposals"] == {"accepted": 6, "pending": 2, "rejected": 2}
    assert prompts == {"memory-extraction": PROMPT_VERSION}
    assert "Hall B" not in json.dumps(trace)

    commitment = owner_rows(
        pipe.db,
        "SELECT c.description, c.due_date::text, c.confirmation, e.display_name FROM commitments c"
        " JOIN entities e ON e.id = c.owner_entity_id WHERE c.user_id = :u",
        u=tenant.user_id,
    )
    assert commitment == [("Share the lab notes", "2026-03-13", "proposed", "Bilal")]


def test_extraction_is_idempotent(pipe: Pipeline, tenant: Tenant, script: Script) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    version_id = owner_rows(
        pipe.db, "SELECT id FROM document_versions WHERE source_item_id = :i", i=item_id
    )[0][0]
    assert pipe.deps.gateway is not None
    again = extract_document_version(
        pipe.db.sync,
        pipe.deps.gateway,
        user_id=tenant.user_id,
        document_version_id=version_id,
        now=pipe.clock.now(),
    )
    assert again.status == "skipped"
    assert (
        len(
            owner_rows(
                pipe.db, "SELECT 1 FROM extraction_runs WHERE user_id = :u", u=tenant.user_id
            )
        )
        == 1
    )


def test_a_new_document_version_supersedes_and_history_is_kept(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    script.on(
        "21 March",
        outline_draft(MIDTERM.replace("14 March", "21 March"), "Saturday 21 March 2026, 09:00"),
    )
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item_id,
        OUTLINE_V2.encode(),
        "outline.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()

    versions = facts(pipe, tenant)[("event_time", "midterm")]
    assert [v[:3] for v in versions] == [
        ("Saturday 14 March 2026, 09:00", "superseded", "FIRST_EVIDENCE"),
        ("Saturday 21 March 2026, 09:00", "current", "SAME_SOURCE_NEWER_VERSION"),
    ]
    # The unchanged location is reinforced, not duplicated.
    assert len(facts(pipe, tenant)[("event_location", "midterm")]) == 1

    current = client.get("/api/v1/memory/facts").json()
    midterm = next(f for f in current if f["predicate"] == "event_time")
    assert [v["value_display"] for v in midterm["versions"]] == ["Saturday 21 March 2026, 09:00"]
    assert midterm["versions"][0]["evidence"][0]["version_no"] == 2
    assert midterm["subject"]["name"] == "CS-401"
    history = client.get("/api/v1/memory/facts", params={"include_history": True}).json()
    midterm = next(f for f in history if f["predicate"] == "event_time")
    assert [v["claim_status"] for v in midterm["versions"]] == ["superseded", "current"]


def test_a_value_restated_after_being_superseded_becomes_current_again(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    script.on(
        "21 March",
        outline_draft(MIDTERM.replace("14 March", "21 March"), "Saturday 21 March 2026, 09:00"),
    )
    for body in (OUTLINE_V2, OUTLINE + "\n\nRevised again."):
        add_version(
            pipe.db.app,
            pipe.objects,
            pipe.ctx(tenant),
            item_id,
            body.encode(),
            "outline.txt",
            now=pipe.clock.now(),
        )
        pipe.drain()
    versions = facts(pipe, tenant)[("event_time", "midterm")]
    assert [(v[0], v[1]) for v in versions] == [
        ("Saturday 14 March 2026, 09:00", "superseded"),
        ("Saturday 21 March 2026, 09:00", "superseded"),
        ("Saturday 14 March 2026, 09:00", "current"),
    ]


def test_authority_and_equal_authority_conflicts(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    rumour = "Someone said the CS-401 midterm moved to Hall C."
    script.on(
        "Someone said",
        {
            "document_kind": "hearsay",
            "entities": [entity("e1", "CS-401", "project", rumour)],
            "claims": [
                claim(
                    "e1",
                    "event_location",
                    rumour,
                    qualifier="midterm",
                    value="Hall C",
                    hearsay=True,
                )
            ],
        },
    )
    upload(pipe, tenant, rumour, "rumour.txt")
    location = facts(pipe, tenant)[("event_location", "midterm")]
    assert [v[:3] for v in location] == [
        ("Hall B", "current", "FIRST_EVIDENCE"),
        ("Hall C", "disputed", "LOWER_AUTHORITY"),
    ]

    for marker, examiner in (("Notes one", "Prof. Naveed Ahmed"), ("Notes two", "Dr. Saba Karim")):
        line = f"{marker}: the external examiner for CS-401 is {examiner}."
        script.on(
            marker,
            {
                "document_kind": "participant",
                "entities": [
                    entity("e1", "CS-401", "project", line),
                    entity("e2", examiner, "person", line),
                ],
                "claims": [
                    claim("e1", "supervised_by", line, qualifier="external examiner", object="e2")
                ],
            },
        )
        upload(pipe, tenant, line, f"{marker}.txt")
    examiner = facts(pipe, tenant)[("supervised_by", "external examiner")]
    assert [(v[0], v[1], v[4]) for v in examiner] == [
        ("Prof. Naveed Ahmed", "disputed", "disputed"),
        ("Dr. Saba Karim", "disputed", "disputed"),
    ]
    assert examiner[1][2] == "UNRESOLVED_CONFLICT"


def test_low_confidence_items_wait_for_confirmation(
    pipe: Pipeline, tenant: Tenant, script: Script, client: TestClient
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    queue = client.get("/api/v1/memory/confirmations").json()
    assert sorted(q["kind"] for q in queue) == ["claim", "commitment"]
    title = next(q for q in queue if q["kind"] == "claim")
    assert title["summary"] == "project_title: Machine Learning"
    assert title["evidence"]["quote"] == "CS-401 Machine Learning"

    decided = client.post(f"/api/v1/memory/confirmations/{title['proposal_id']}/confirm")
    assert decided.status_code == 200 and decided.json()["status"] == "accepted"
    assert facts(pipe, tenant)[("project_title", None)][0][:2] == ("Machine Learning", "current")
    assert facts(pipe, tenant)[("project_title", None)][0][3] == "user_confirmed"
    again = client.post(f"/api/v1/memory/confirmations/{title['proposal_id']}/confirm")
    assert again.status_code == 409

    task = next(q for q in queue if q["kind"] == "commitment")
    assert (
        client.post(f"/api/v1/memory/confirmations/{task['proposal_id']}/reject").json()["status"]
        == "rejected"
    )
    assert client.get("/api/v1/memory/commitments").json() == []
    assert client.post(f"/api/v1/memory/confirmations/{UUID(int=7)}/confirm").status_code == 404


def test_deleting_a_document_removes_its_memory_and_keeps_facts_stated_elsewhere(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    outline = upload(pipe, tenant, OUTLINE, "outline.txt")
    notice = "Exam notice: the CS-401 midterm is in Hall B."
    script.on(
        "Exam notice",
        {
            "document_kind": "official",
            "entities": [entity("e1", "CS-401", "project", notice)],
            "claims": [claim("e1", "event_location", notice, qualifier="midterm", value="Hall B")],
        },
    )
    notice_id = upload(pipe, tenant, notice, "notice.txt")
    supporting = owner_rows(
        pipe.db,
        "SELECT DISTINCT e.source_item_id FROM fact_version_evidence fe JOIN evidence e"
        " ON e.id = fe.evidence_id JOIN fact_versions v ON v.id = fe.fact_version_id"
        " JOIN facts f ON f.id = v.fact_id WHERE f.user_id = :u AND f.predicate = 'event_location'",
        u=tenant.user_id,
    )
    assert {r[0] for r in supporting} == {outline, notice_id}  # reinforced by the notice

    request_document_deletion(pipe.db.app, pipe.ctx(tenant), outline, now=pipe.clock.now())
    pipe.drain()

    request = owner_rows(
        pipe.db, "SELECT status, report FROM deletion_requests WHERE target = :t", t=str(outline)
    )[0]
    assert request[0] == "completed" and request[1]["residue"] == {
        "postgres": 0,
        "chroma": 0,
        "neo4j": 0,
        "object": 0,
    }
    left = facts(pipe, tenant)
    assert ("event_time", "midterm") not in left and ("supervised_by", None) not in left
    assert left[("event_location", "midterm")][0][:2] == ("Hall B", "current")
    items = owner_rows(
        pipe.db, "SELECT DISTINCT source_item_id FROM evidence WHERE user_id = :u", u=tenant.user_id
    )
    assert items == [(notice_id,)]
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM extraction_runs WHERE user_id = :u", u=tenant.user_id
    ) == [(1,)]
    assert owner_rows(
        pipe.db, "SELECT count(*) FROM commitments WHERE user_id = :u", u=tenant.user_id
    ) == [(0,)]
    names = {
        r[0]
        for r in owner_rows(
            pipe.db, "SELECT display_name FROM entities WHERE user_id = :u", u=tenant.user_id
        )
    }
    assert "Dr. Ayesha Malik" not in names and "Bilal" not in names and "CS-401" in names


def test_deleting_a_replaced_document_removes_every_version_it_gave_a_fact(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """A replaced document gave one fact two versions (the original, then the new value); its
    deletion removes both in one change. Found by the MVP 1 demonstration: one fact.deleted
    event per version, all at the same aggregate version, broke the outbox's unique key."""
    script.on("CS-401 Machine Learning", outline_draft())
    item_id = upload(pipe, tenant, OUTLINE, "outline.txt")
    script.on(
        "21 March",
        outline_draft(MIDTERM.replace("14 March", "21 March"), "Saturday 21 March 2026, 09:00"),
    )
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item_id,
        OUTLINE_V2.encode(),
        "outline.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    assert len(facts(pipe, tenant)[("event_time", "midterm")]) == 2

    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item_id, now=pipe.clock.now())
    pipe.drain()
    request = owner_rows(
        pipe.db, "SELECT status, report FROM deletion_requests WHERE target = :t", t=str(item_id)
    )[0]
    assert request[0] == "completed", request[1]
    assert request[1]["residue"] == {"postgres": 0, "chroma": 0, "neo4j": 0, "object": 0}
    assert ("event_time", "midterm") not in facts(pipe, tenant)
    deleted = owner_rows(
        pipe.db,
        "SELECT count(*) FROM outbox_events WHERE user_id = :u AND event_type = 'fact.deleted'",
        u=tenant.user_id,
    )[0][0]
    assert deleted >= 1


def test_fact_versions_are_append_only(pipe: Pipeline, tenant: Tenant, script: Script) -> None:
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    with pytest.raises(DBAPIError, match="append-only"):
        with tenant_transaction(pipe.db.app, tenant.user_id) as session:
            session.execute(text("UPDATE fact_versions SET confidence = 0.1"))
    with pytest.raises(DBAPIError, match="only be removed by deletion"):
        with tenant_transaction(pipe.db.app, tenant.user_id) as session:
            session.execute(text("UPDATE fact_versions SET value_display = 'changed'"))


class HostedNeverCalled:
    kind = ProviderKind.HOSTED
    name = "anthropic"

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        raise AssertionError("real data reached a hosted model")

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        raise AssertionError("unused")


def test_real_data_is_never_extracted_by_a_hosted_model(database: Database, pipe: Pipeline) -> None:
    real = make_tenant(database.app, START, label="real", data_class=DataClass.REAL)
    pipe.deps = dataclasses.replace(
        pipe.deps,
        gateway=LlmGateway(
            adapters={"stub": StubAdapter(), "anthropic": HostedNeverCalled()},
            routes={**DEFAULT_ROUTES, "extraction": ModelRoute("anthropic", "claude-opus-5-5")},
            clock=pipe.clock,
            policy=ProviderPolicy(hosted_enabled=True),
            spend_cap=SpendCap(10.0),
            audit=DatabaseAuditSink(database.app),
        ),
    )
    ctx = AuthContext(real.user_id, real.user_id, DataClass.REAL)
    upload_document(
        database.app,
        pipe.objects,
        ctx,
        b"Private note: dentist on Friday.",
        "n.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    assert owner_rows(
        pipe.db, "SELECT status, error_code FROM extraction_runs WHERE user_id = :u", u=real.user_id
    ) == [("failed", "policy_blocked")]
    audit = owner_rows(
        pipe.db,
        "SELECT details->>'reason' FROM audit_log WHERE user_id = :u"
        " AND action = 'llm.call_blocked'",
        u=real.user_id,
    )
    assert audit == [("real_data_to_unapproved_provider",)]
    assert owner_rows(pipe.db, "SELECT count(*) FROM facts WHERE user_id = :u", u=real.user_id) == [
        (0,)
    ]


NOTES = (
    "Lab meeting notes\n\nBilal sent the lab notes on Monday.\n\nBilal may book Lab 2 for the demo."
)


def test_commitments_v2_store_the_stated_status_and_an_unclear_owner_as_uncertain(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """M11 through R7's owner policy: with commitments v2 the stored status is the one the text
    states, and an owner the text makes unclear (below ``OWNER_CONFIDENCE_MIN``) sets the
    commitment's ``uncertain`` flag; the status stays open, done or cancelled."""
    pipe.deps = dataclasses.replace(pipe.deps, extraction_commitments="2")
    bilal = entity("e1", "Bilal", "person", "Bilal sent the lab notes on Monday.")
    # The main call (MVP 1's prompt and schema) finds Bilal and one commitment with no owner.
    script.on(
        "Lab meeting notes",
        {
            "document_kind": "participant",
            "entities": [bilal],
            "claims": [],
            "commitments": [
                {
                    "description": "send the lab notes",
                    "chunk": "C1",
                    "quote": "Bilal sent the lab notes on Monday.",
                    "confidence": 0.9,
                    "owner_confidence": 0.0,
                }
            ],
            "goals": [],
        },
    )
    # The commitment call (commitments v2) replaces them, with owners, confidence and status.
    script.on(
        "list only the commitments",
        {
            "commitments": [
                {
                    "description": "send the lab notes",
                    "owner": "e1",
                    "chunk": "C1",
                    "quote": "Bilal sent the lab notes on Monday.",
                    "confidence": 0.9,
                    "owner_confidence": 1.0,
                    "status": "done",
                },
                {
                    "description": "book Lab 2 for the demo",
                    "owner": "e1",
                    "chunk": "C1",
                    "quote": "Bilal may book Lab 2 for the demo.",
                    "confidence": 0.8,
                    "owner_confidence": 0.4,
                },
            ]
        },
    )
    upload(pipe, tenant, NOTES, "notes.txt")
    rows = owner_rows(
        pipe.db,
        "SELECT description, status, uncertain, owner_entity_id IS NOT NULL FROM commitments"
        " WHERE user_id = :u ORDER BY description",
        u=tenant.user_id,
    )
    assert rows == [
        ("book Lab 2 for the demo", "open", True, True),  # the proposed owner, not established
        ("send the lab notes", "done", False, True),
    ]
    proposals = owner_rows(
        pipe.db,
        "SELECT payload->'proposal'->>'status' FROM extraction_proposals"
        " WHERE user_id = :u AND kind = 'commitment' ORDER BY payload->'proposal'->>'status'",
        u=tenant.user_id,
    )
    assert proposals == [("done",), ("open",)]  # "uncertain" is never proposed
    prompts = owner_rows(
        pipe.db,
        "SELECT c.content->'prompts', c.content->'thresholds'->'owner_confidence_min'"
        " FROM extraction_runs x JOIN config_versions c ON c.id = x.config_version"
        " WHERE x.user_id = :u",
        u=tenant.user_id,
    )
    # R7's owner threshold (commitments/owner.py), recorded with commitments v2
    assert prompts == [
        ({"memory-extraction": PROMPT_VERSION, "memory-commitments": "2"}, OWNER_CONFIDENCE_MIN)
    ]


def test_a_relation_from_an_entity_to_itself_is_refused(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """G2 (E05): "Dr. Ayesha Malik supervised_by Dr. Ayesha Malik", whether the model names one
    mention twice or two mentions of one person, is rejected; the real relation is kept."""
    draft = outline_draft()
    draft["entities"].append(
        entity("e4", "Ayesha Malik", "person", "Instructor: Dr. Ayesha Malik.")
    )
    draft["claims"] += [
        claim("e2", "supervised_by", "Instructor: Dr. Ayesha Malik.", object="e2"),
        claim("e2", "supervised_by", "Instructor: Dr. Ayesha Malik.", object="e4"),
    ]
    script.on("CS-401 Machine Learning", draft)
    upload(pipe, tenant, OUTLINE, "outline.txt")

    assert [v[0] for v in facts(pipe, tenant)[("supervised_by", None)]] == ["Dr. Ayesha Malik"]
    refused = owner_rows(
        pipe.db,
        "SELECT count(*) FROM extraction_proposals WHERE user_id = :u"
        " AND reject_reason = 'self_relation'",
        u=tenant.user_id,
    )[0][0]
    assert refused == 2


def test_a_course_code_and_its_full_name_are_one_subject(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """G2 (R3, E11, E21): the outline names "CS-401", the notice "CS-401 Machine Learning"; the
    midterm's time from both is one fact, so the change is seen. Another course stays apart."""
    draft = outline_draft()
    draft["entities"][0] = entity("e1", "CS-401", "project", "CS-401 Machine Learning")
    script.on("CS-401 Machine Learning", draft)
    upload(pipe, tenant, OUTLINE, "outline.txt")
    notice = (
        "Exam office notice for CS-401 Machine Learning\n\n"
        "The midterm exam is now on Saturday 21 March 2026, 09:00 in Hall B.\n\n"
        "CS-403 Software Quality has its quiz on Friday 20 March 2026."
    )
    moved = "The midterm exam is now on Saturday 21 March 2026, 09:00 in Hall B."
    quiz = "CS-403 Software Quality has its quiz on Friday 20 March 2026."
    script.on(
        "Exam office notice",
        {
            "document_kind": "official",
            "entities": [
                entity("e1", "CS-401 Machine Learning", "project", "CS-401 Machine Learning"),
                entity("e2", "CS-403 Software Quality", "project", quiz),
            ],
            "claims": [
                claim(
                    "e1",
                    "event_time",
                    moved,
                    qualifier="midterm",
                    date_text="Saturday 21 March 2026, 09:00",
                    date_iso="2026-03-21T09:00",
                ),
                claim(
                    "e2",
                    "event_time",
                    quiz,
                    qualifier="quiz",
                    date_text="Friday 20 March 2026",
                    date_iso="2026-03-20",
                ),
            ],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, notice, "notice.txt")

    rows = owner_rows(
        pipe.db,
        "SELECT e.display_name, count(DISTINCT f.id), count(v.id) FROM facts f"
        " JOIN entities e ON e.id = f.subject_entity_id JOIN fact_versions v ON v.fact_id = f.id"
        " WHERE f.user_id = :u AND f.predicate = 'event_time' GROUP BY e.display_name"
        " ORDER BY e.display_name",
        u=tenant.user_id,
    )
    assert [tuple(r) for r in rows] == [("CS-401", 1, 2), ("CS-403 Software Quality", 1, 1)]


def test_an_event_date_the_model_put_on_the_event_joins_the_projects_fact(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """G2 (R4, E11): the notice's model put the moved midterm on the event "Midterm examination";
    the notice names one project, so the date is keyed as CS-401's midterm time and the change
    is a new version of the outline's fact."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    moved = "The CS-401 midterm examination is now on Saturday 21 March 2026, 09:00."
    script.on(
        "Exam office notice",
        {
            "document_kind": "official",
            "entities": [
                entity("e1", "CS-401", "project", moved),
                entity("e2", "Midterm examination", "event", moved),
            ],
            "claims": [
                claim(
                    "e2",
                    "event_time",
                    moved,
                    date_text="Saturday 21 March 2026, 09:00",
                    date_iso="2026-03-21T09:00",
                )
            ],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, f"Exam office notice\n\n{moved}", "notice.txt")

    versions = facts(pipe, tenant)[("event_time", "midterm")]
    assert [v[:2] for v in versions] == [
        ("Saturday 14 March 2026, 09:00", "superseded"),
        ("Saturday 21 March 2026, 09:00", "current"),
    ]
    subjects = owner_rows(
        pipe.db,
        "SELECT DISTINCT e.display_name FROM facts f JOIN entities e ON e.id = f.subject_entity_id"
        " WHERE f.user_id = :u AND f.predicate = 'event_time'",
        u=tenant.user_id,
    )
    assert [r[0] for r in subjects] == ["CS-401"]


def test_a_date_for_one_event_is_one_fact_whatever_predicate_the_model_chose(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """G2 (E11, DEV-01 x001-x004): the outline gives the midterm's time as event_time; the
    notice gives the new date as a project_status of "midterm exam". It is the same fact."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    moved = "CS-401 update: midterm exam on Saturday 21 March 2026, 09:00."
    script.on(
        "CS-401 update",
        {
            "document_kind": "official",
            "entities": [entity("e1", "CS-401", "project", moved)],
            "claims": [
                claim(
                    "e1",
                    "project_status",
                    moved,
                    qualifier="midterm exam",
                    date_text="Saturday 21 March 2026, 09:00",
                    date_iso="2026-03-21T09:00",
                )
            ],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, moved, "update.txt")

    found = facts(pipe, tenant)
    assert [v[:2] for v in found[("event_time", "midterm")]] == [
        ("Saturday 14 March 2026, 09:00", "superseded"),
        ("Saturday 21 March 2026, 09:00", "current"),
    ]
    assert not [k for k in found if k[0] == "project_status"]


def test_an_event_named_with_a_course_code_joins_that_courses_fact(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """G2 (DEV-01 x005): the notice names no project, only the event "CS-401 midterm exam";
    its new hall is CS-401's midterm location."""
    script.on("CS-401 Machine Learning", outline_draft())
    upload(pipe, tenant, OUTLINE, "outline.txt")
    moved = "The CS-401 midterm exam moves to Hall C."
    script.on(
        "Hall notice",
        {
            "document_kind": "official",
            "entities": [entity("e1", "CS-401 midterm exam", "event", moved)],
            "claims": [claim("e1", "event_location", moved, value="Hall C")],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, f"Hall notice\n\n{moved}", "hall.txt")

    versions = facts(pipe, tenant)[("event_location", "midterm")]
    assert [v[0] for v in versions] == ["Hall B", "Hall C"]


def test_a_project_the_documents_first_batch_names_anchors_a_date_in_a_later_batch(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """G2: a long outline names CS-401 at the top, and its midterm hall about 3,000 tokens later
    (another extraction batch, whose model names only the event). The hall is CS-401's."""
    from uuid import uuid4

    from autonoetic.parsing.chunker import chunk_document
    from autonoetic.parsing.parsers import parse_txt

    top = "CS-401 Machine Learning outline. Instructor: Dr. Sana Javed."
    hall = "Mark-B. The midterm exam is held in Hall D."
    filler = "\n\n".join(
        f"Week {n}. Lectures cover topic {n} in depth, with readings, worked examples and a "
        "short practice set that students attempt before the tutorial each week." * 6
        for n in range(1, 16)
    )
    body = f"{top}\n\n{filler}\n\n{hall}\n"
    chunks = chunk_document(parse_txt(body.encode()), uuid4())
    label = next(f"C{c.ordinal + 1}" for c in chunks if "Hall D" in c.text)
    assert label != "C1"
    script.on(
        "Mark-B",
        {
            "document_kind": "official",
            "entities": [entity("e1", "midterm exam", "event", hall, chunk=label)],
            "claims": [claim("e1", "event_location", hall, value="Hall D", chunk=label)],
            "commitments": [],
            "goals": [],
        },
    )
    script.on(
        "Machine Learning outline",
        {
            "document_kind": "official",
            "entities": [entity("e1", "CS-401", "project", top)],
            "claims": [],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, body, "outline.txt")

    subjects = owner_rows(
        pipe.db,
        "SELECT e.display_name, f.qualifier_key FROM facts f"
        " JOIN entities e ON e.id = f.subject_entity_id"
        " WHERE f.user_id = :u AND f.predicate = 'event_location'",
        u=tenant.user_id,
    )
    assert [tuple(s) for s in subjects] == [("CS-401", "midterm")]


def test_deterministic_values_and_a_stated_preference_are_stored_with_their_provenance(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """R6 (REQ-4.7-01, -02): a URL and a duration the model missed are stored as facts and
    their proposals say ``deterministic``; a preference stated as something to avoid is stored
    with the ``avoid`` qualifier and its typed form."""
    body = (
        "Thesis Workshop notes\n\n"
        "Thesis Workshop page: https://lms.example.edu/thesis\n"
        "The Thesis Workshop lasts 90 minutes.\n"
        "Note from Ayesha Khan: no email reminders after 9 pm, please."
    )
    stated = "Note from Ayesha Khan: no email reminders after 9 pm, please."
    script.on(
        "Thesis Workshop notes",
        {
            "document_kind": "personal",
            "entities": [
                entity("e1", "Thesis Workshop", "event", "Thesis Workshop page"),
                entity("e2", "Ayesha Khan", "person", stated),
            ],
            "claims": [
                claim(
                    "e2",
                    "prefers_notification_style",
                    stated,
                    value="email reminders after 9 pm",
                )
            ],
            "commitments": [],
            "goals": [],
        },
    )
    upload(pipe, tenant, body, "workshop.txt")

    stored = facts(pipe, tenant)
    assert stored[("url_of", None)][0][0] == "https://lms.example.edu/thesis"
    assert stored[("duration_of", None)][0][0] == "90 minutes"
    assert stored[("prefers_notification_style", "avoid")][0][0] == "email reminders after 9 pm"

    proposals = {
        (r[0]["proposal"]["predicate"], r[0]["proposal"]["extractor"]): r[0]
        for r in owner_rows(
            pipe.db,
            "SELECT payload FROM extraction_proposals WHERE user_id = :u AND kind = 'claim'",
            u=tenant.user_id,
        )
    }
    assert ("url_of", "deterministic") in proposals
    assert ("duration_of", "deterministic") in proposals
    preference = proposals[("prefers_notification_style", "model")]["preference"]
    assert (preference["preference_kind"], preference["polarity"]) == (
        "notification_style",
        "avoids",
    )

    # The database refuses a predicate it does not know (migration 0062 keeps the check).
    with pytest.raises(DBAPIError):
        with pipe.db.owner.begin() as conn:
            conn.execute(
                text("UPDATE facts SET predicate = 'not_a_predicate' WHERE user_id = :u"),
                {"u": tenant.user_id},
            )
