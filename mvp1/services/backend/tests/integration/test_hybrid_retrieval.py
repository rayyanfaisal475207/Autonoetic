"""MVP2 6 hybrid retrieval on the real database (REQ-4.8-09, REQ-4.10-06; TC-4.8-04).

The graph retriever starts from the entities a question names and walks the user's canonical
graph. Neo4j is not started here (RAM): the capability is off or Neo4j is unreachable, so
every walk runs on the PostgreSQL fallback and carries ``graph_unavailable``. The Neo4j path
is covered by the R5 parity tests (``test_graph_fallback``) and the unit tests.
"""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.projection.graph.model import NodeLabel
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.retrieval.graph import GRAPH_UNAVAILABLE
from autonoetic.retrieval.graph_retriever import graph_retrieve
from autonoetic.retrieval.hints import entity_hints
from autonoetic.retrieval.query import plan_query
from tests.integration.graph_helpers import unreachable_graph
from tests.integration.helpers import START, Database, Tenant, make_tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    claim,
    entity,
    pipe,
    script,
    tenant,
    upload,
)
from tests.integration.test_pipeline import Pipeline

pytestmark = pytest.mark.integration

PROPOSAL = (
    "FYP proposal: Bilal Ahmed works on the final year project, which is supervised by"
    " Dr. Ayesha Malik."
)
SCHEDULE = "FYP schedule: the final year project is due on Saturday 12 December 2026."


def world(script: Script) -> None:
    script.on(
        "FYP proposal",
        {
            "document_kind": "participant",
            "entities": [
                entity("e1", "Final year project", "project", PROPOSAL),
                entity("e2", "Dr. Ayesha Malik", "person", PROPOSAL),
                entity("e3", "Bilal Ahmed", "person", PROPOSAL),
            ],
            "claims": [
                claim("e1", "supervised_by", PROPOSAL, object="e2"),
                claim("e3", "works_on", PROPOSAL, object="e1"),
            ],
        },
    )
    script.on(
        "FYP schedule",
        {
            "document_kind": "official",
            "entities": [entity("e1", "Final year project", "project", SCHEDULE)],
            "claims": [
                claim(
                    "e1",
                    "has_deadline",
                    SCHEDULE,
                    date_text="Saturday 12 December 2026",
                    date_iso="2026-12-12",
                )
            ],
        },
    )


@pytest.fixture
def down() -> Iterator[GraphRepository]:
    repository = unreachable_graph()
    try:
        yield repository
    finally:
        repository.close()


def built(pipe: Pipeline, tenant: Tenant, script: Script) -> dict[str, UUID]:
    world(script)
    proposal = upload(pipe, tenant, PROPOSAL, "proposal.txt")
    schedule = upload(pipe, tenant, SCHEDULE, "schedule.txt")
    pipe.clock.advance(timedelta(minutes=1))
    return {"proposal": proposal, "schedule": schedule}


def entity_id(pipe: Pipeline, tenant: Tenant, name: str) -> UUID:
    rows = owner_rows(
        pipe.db,
        "SELECT id FROM entities WHERE user_id = :u AND display_name = :n AND status = 'active'",
        u=tenant.user_id,
        n=name,
    )
    return UUID(str(rows[0][0]))


def retrieve(pipe: Pipeline, tenant: Tenant, question: str, graph: GraphRepository | None) -> Any:
    plan = plan_query(question, now=pipe.clock.now(), timezone="UTC")
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        hints = entity_hints(session, plan)
        return graph_retrieve(
            session, graph, tenant.user_id, plan, hints, include_history=plan.include_history
        )


def test_entity_hints_name_what_the_question_mentions(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    built(pipe, tenant, script)
    plan = plan_query("Who supervises Bilal Ahmed's work?", now=pipe.clock.now(), timezone="UTC")
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        hints = entity_hints(session, plan)
    assert [(h.name, h.label) for h in hints] == [("Bilal Ahmed", NodeLabel.PERSON)]


def test_the_graph_reaches_two_hops_with_a_cited_path_on_the_fallback(
    pipe: Pipeline, tenant: Tenant, script: Script, down: GraphRepository
) -> None:
    """TC-4.8-04: with the graph off, and with Neo4j down, the retriever answers from
    PostgreSQL paths and says so."""
    built(pipe, tenant, script)
    bilal = entity_id(pipe, tenant, "Bilal Ahmed")
    fyp = entity_id(pipe, tenant, "Final year project")
    for graph, status in ((None, "disabled"), (down, "unavailable")):
        found = retrieve(pipe, tenant, "Who supervises Bilal Ahmed's work?", graph)
        assert (found.source, found.graph_status) == ("postgres", status)
        assert found.flags == (GRAPH_UNAVAILABLE,)
        facts = [c for c in found.candidates if c.kind == "fact_version"]
        supervised = next(c for c in facts if c.meta["predicate"] == "supervised_by")
        assert "Dr. Ayesha Malik" in supervised.text and supervised.retriever == "graph"
        (path,) = supervised.meta["graph_paths"]
        assert path["start"] == {"label": "Person", "id": str(bilal)}
        assert path["end"] == {"label": "Project", "id": str(fyp)}
        (step,) = path["steps"]
        assert step["rel"] == "WORKS_ON" and step["evidence"]
        # Every edge's citation is eligible evidence of that edge (REQ-4.10-06).
        with tenant_transaction(pipe.db.app, tenant.user_id) as session:
            for ref in step["evidence"]:
                assert session.execute(
                    text("SELECT retrieval_eligible(:k, :r, 'chat', false, :t)"),
                    {"k": ref["kind"], "r": ref["ref"], "t": pipe.clock.now()},
                ).scalar_one()
        # Two hops: the deadline of the project Bilal works on.
        deadline = next(c for c in facts if c.meta["predicate"] == "has_deadline")
        assert "12 December" in deadline.text


def test_nothing_is_reached_through_deleted_evidence_or_by_another_user(
    pipe: Pipeline, tenant: Tenant, script: Script, database: Database
) -> None:
    items = built(pipe, tenant, script)
    question = "Who supervises Bilal Ahmed's work?"
    other = make_tenant(database.app, START, label="hybrid-other")
    assert retrieve(pipe, other, question, None).candidates == []

    request_document_deletion(
        pipe.db.app, pipe.ctx(tenant), items["proposal"], now=pipe.clock.now()
    )
    pipe.drain()
    found = retrieve(pipe, tenant, question, None)
    assert all(c.meta.get("predicate") != "supervised_by" for c in found.candidates)
    assert all(not c.meta.get("graph_paths") for c in found.candidates)
