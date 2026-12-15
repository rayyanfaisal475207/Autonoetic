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
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.answers.service import AnswerDeps, Condition, Switches
from autonoetic.answers.service import retrieve as retrieve_all
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.service import add_version
from autonoetic.projection.graph.model import NodeLabel
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.retrieval.graph import GRAPH_UNAVAILABLE
from autonoetic.retrieval.graph_retriever import graph_retrieve
from autonoetic.retrieval.hints import entity_hints
from autonoetic.retrieval.query import plan_query
from tests.integration.graph_helpers import unreachable_graph
from tests.integration.helpers import (
    PASSWORD,
    START,
    Database,
    Tenant,
    make_tenant,
    owner_rows,
)
from tests.integration.test_answers import Answers, answers, chat  # noqa: F401 - fixtures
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


REMINDER = "Reminder from the lab: the final year project is due on Saturday 12 December 2026."
SCHEDULE_V2 = SCHEDULE.replace("Saturday 12 December 2026", "Monday 14 December 2026")


def deadline(script: Script, marker: str, quote: str, when: str, iso: str) -> None:
    script.on(
        marker,
        {
            "document_kind": "official",
            "entities": [entity("e1", "Final year project", "project", quote)],
            "claims": [claim("e1", "has_deadline", quote, date_text=when, date_iso=iso)],
        },
    )


def ask(client: TestClient, question: str, **switches: bool) -> dict[str, Any]:
    session = client.post("/api/v1/chat/sessions", json={}).json()["id"]
    body: dict[str, Any] = {"content": question, **switches}
    response = client.post(f"/api/v1/chat/sessions/{session}/messages", json=body)
    assert response.status_code == 200, response.text
    messages = client.get(f"/api/v1/chat/sessions/{session}/messages").json()
    answer: dict[str, Any] = client.get(f"/api/v1/chat/messages/{messages[-1]['id']}").json()
    return answer


def retrieved_facts(pipe: Pipeline, answer: dict[str, Any]) -> dict[str, str]:
    """Fact version ID → predicate and status, for the facts the answer's run retrieved."""
    ids = [r["id"] for r in answer["trace"]["retrieved"] if r["kind"] == "fact_version"]
    if not ids:
        return {}
    rows = owner_rows(
        pipe.db,
        "SELECT v.id::text, f.predicate || ':' || v.claim_status FROM fact_versions v"
        " JOIN facts f ON f.id = v.fact_id WHERE v.id::text = ANY(:ids)",
        ids=ids,
    )
    return {r[0]: r[1] for r in rows}


def test_fusion_adds_the_graph_and_c_minus_graph_really_drops_it(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    built(pipe, tenant, script)
    question = "Who supervises Bilal Ahmed's work?"
    full = ask(chat, question)
    trace = full["trace"]
    assert trace["retrievers"] == ["structured", "keyword", "semantic", "graph"]
    assert trace["switches"] == {"graph": True, "temporal": True}
    assert trace["graph"]["source"] == "postgres" and trace["graph"]["flags"] == [
        "graph_unavailable"
    ]
    by_graph = [r for r in trace["retrieved"] if "graph" in r["retrievers"]]
    assert by_graph and all(r["ranks"]["graph"] >= 1 for r in by_graph)
    assert "supervised_by:current" in retrieved_facts(pipe, full).values()
    # RRF (k = 60): every fused score is the sum of 1 / (60 + rank) over its retrievers.
    for row in trace["retrieved"]:
        assert row["score"] == round(sum(1 / (60 + r) for r in row["ranks"].values()), 6)

    ablated = ask(chat, question, graph=False)
    assert ablated["trace"]["retrievers"] == ["structured", "keyword", "semantic"]
    assert ablated["trace"]["switches"] == {"graph": False, "temporal": True}
    assert "graph" not in ablated["trace"]
    assert "supervised_by:current" not in retrieved_facts(pipe, ablated).values()
    assert ablated["run"]["config_version"] != full["run"]["config_version"]


def set_tier(pipe: Pipeline, version_id: str, tier: str) -> None:
    """Give a fact version another retention tier. Versions are append-only and nothing in
    MVP 2 writes a tier below durable yet, so the owner lifts the trigger for this one write."""
    with pipe.db.owner.begin() as conn:
        conn.execute(text("ALTER TABLE fact_versions DISABLE TRIGGER fact_versions_append_only"))
        conn.execute(
            text("UPDATE fact_versions SET retention_tier = :t WHERE id = :v"),
            {"t": tier, "v": version_id},
        )
        conn.execute(text("ALTER TABLE fact_versions ENABLE TRIGGER fact_versions_append_only"))


def test_the_tier_weight_reorders_the_package_and_never_changes_what_is_in_it(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    """After RRF and feedback, each item's score is multiplied by its tier's weight (durable
    1.0, possible_interest 0.5, temporary 0.3; no tier: 1.0) and the package reordered. The
    weight is recorded in the trace; the set of items never changes."""
    built(pipe, tenant, script)
    question = "Who supervises Bilal Ahmed's work?"
    before = ask(chat, question)["trace"]
    assert before["tier_weight"] == {
        "weights": {"durable": 1.0, "possible_interest": 0.5, "temporary": 0.3},
        "weighted": 0,
        "moved": 0,
    }
    rows = before["retrieved"]
    facts = [r for r in rows if r["kind"] == "fact_version"]
    assert facts and all((r["tier"], r["tier_weight"]) == ("durable", 1.0) for r in facts)
    # Document passages and calendar events have no tier: weight 1.0.
    assert all(
        (r["tier"], r["tier_weight"]) == (None, 1.0) for r in rows if r["kind"] != "fact_version"
    )
    # All durable: the order is fusion's, and each score is still the RRF sum.
    for row in rows:
        assert row["score"] == round(sum(1 / (60 + r) for r in row["ranks"].values()), 6)

    top = facts[0]
    set_tier(pipe, top["id"], "temporary")
    after = ask(chat, question)["trace"]
    rows_after = after["retrieved"]
    assert sorted((r["kind"], r["id"]) for r in rows_after) == sorted(
        (r["kind"], r["id"]) for r in rows
    )
    demoted = next(r for r in rows_after if r["id"] == top["id"])
    assert (demoted["tier"], demoted["tier_weight"]) == ("temporary", 0.3)
    assert demoted["score"] == round(top["score"] * 0.3, 6)
    assert [r["score"] for r in rows_after] == sorted(
        (r["score"] for r in rows_after), reverse=True
    )
    passed = [r for r in rows if r["id"] != top["id"] and r["score"] > demoted["score"]]
    assert [r["id"] for r in rows_after[: len(passed)]] == [r["id"] for r in passed]
    assert after["tier_weight"]["weighted"] == 1
    assert passed, "the demoted fact should fall below at least one item"
    moved = sum(1 for a, b in zip(rows, rows_after, strict=True) if a["id"] != b["id"])
    assert after["tier_weight"]["moved"] == moved > 0


def test_c_minus_temporal_answers_history_questions_with_current_values_only(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    world(script)
    item = upload(pipe, tenant, SCHEDULE, "schedule.txt")
    deadline(script, "Monday 14 December", SCHEDULE_V2, "Monday 14 December 2026", "2026-12-14")
    pipe.clock.advance(timedelta(days=1))
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item,
        SCHEDULE_V2.encode(),
        "schedule.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    question = "What was the final year project deadline originally?"
    full = retrieved_facts(pipe, ask(chat, question))
    ablated = retrieved_facts(pipe, ask(chat, question, temporal=False))
    assert "has_deadline:superseded" in full.values()
    assert "has_deadline:superseded" not in ablated.values()
    assert "has_deadline:current" in ablated.values()


def test_copies_of_one_origin_are_one_independence_group(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    world(script)
    deadline(script, "Reminder from the lab", REMINDER, "Saturday 12 December 2026", "2026-12-12")
    upload(pipe, tenant, SCHEDULE, "schedule.txt")
    upload(pipe, tenant, REMINDER, "reminder.txt")
    plan = plan_query("When is the final year project due?", now=pipe.clock.now(), timezone="UTC")
    deps = AnswerDeps(
        engine=pipe.db.app,
        gateway=pipe.deps.gateway,
        vectors=pipe.vectors,
        embedder=pipe.embedder,  # type: ignore[arg-type]
    )
    found = retrieve_all(deps, tenant.user_id, plan, Condition.C, Switches()).candidates
    fact = next(c for c in found if c.meta.get("predicate") == "has_deadline")
    assert fact.meta["origins"] == 2  # two documents, two origins: corroboration
    chunks = [c for c in found if c.kind == "chunk"]
    groups = {c.meta["independence_group"] for c in chunks}
    assert fact.meta["independence_group"] in groups
    assert len(groups) == len({c.source_item_id for c in chunks})  # one group per document
    for c in found:
        assert c.meta["source_type"] == "upload" and c.meta["evidence_time"]


def test_the_package_v2_records_sources_groups_retrievers_and_the_graph_flag(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    built(pipe, tenant, script)
    answers.on(
        "Who supervises",
        {"claims": [{"text": "Dr. Ayesha Malik supervises it.", "cite": "Dr. Ayesha Malik"}]},
    )
    answer = ask(chat, "Who supervises Bilal Ahmed's work?")
    package = answer["trace"]["package"]
    assert package["version"] == 2 and package["flags"] == ["graph_unavailable"]
    assert answer["flags"] == ["graph_unavailable"]
    assert package["retrievers"] == ["structured", "keyword", "semantic", "graph"]
    assert package["sufficiency"]["method"] == "rules"
    for item in package["items"]:
        assert item["source_type"] == "upload" and item["independence_group"].startswith("og_")
        assert item["retriever"] and item["reasons"][0].startswith("retrieved_by_")
        assert "text" not in item  # IDs, codes and scores only
    pathed = [i for i in package["items"] if i["graph_paths"]]
    assert pathed and all("connected_by_graph_path" in i["reasons"] for i in pathed)
    assert answer["disclosures"] == []


def test_withheld_sources_are_disclosed_as_missing_access_without_their_content(
    pipe: Pipeline, tenant: Tenant, script: Script, chat: TestClient
) -> None:
    built(pipe, tenant, script)
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text(
                "UPDATE sources SET retained_data_policy = 'excluded',"
                " retrieval_blocked_reason = 'excluded'"
                " WHERE user_id = :u AND source_type = 'upload'"
            ),
            {"u": tenant.user_id},
        )
    answer = ask(chat, "When is the final year project due?")
    assert answer["status"] == "abstained" and answer["disclosures"] == ["missing_access"]
    package = answer["trace"]["package"]
    assert package["items"] == [] and answer["trace"]["retrieved"] == []
    # Counted, never named: one excluded source, and what the retrievers found in it.
    item, source = package["blocked"]
    assert source == {"reason": "excluded", "unit": "source", "count": 1}
    assert item["reason"] == "excluded" and item["unit"] == "item" and item["count"] >= 2


def test_stale_cited_evidence_is_disclosed(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    built(pipe, tenant, script)
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text("UPDATE fact_versions SET stale_after = :t WHERE user_id = :u"),
            {"t": pipe.clock.now() - timedelta(days=1), "u": tenant.user_id},
        )
    answers.on(
        "When is the final year project due",
        # "has deadline" is in the fact's rendering only: the claim cites the stale fact.
        {"claims": [{"text": "It is due on Saturday 12 December 2026.", "cite": "has deadline"}]},
    )
    answer = ask(chat, "When is the final year project due?")
    assert answer["status"] == "answered", answer["reason_code"]
    stale_items = [
        i for i in answer["trace"]["package"]["items"] if i["freshness_state"] == "stale"
    ]
    assert stale_items and all("may_be_out_of_date" in i["reasons"] for i in stale_items)
    cited = {c["evidence_ref"] for c in answer["citations"]}
    assert cited & {i["canonical_id"] for i in stale_items}
    assert answer["disclosures"] == ["stale"]


class Counting:
    """Wraps the scripted model behind the chat app's gateway: counts every model call."""

    def __init__(self, pipe: Pipeline) -> None:
        self.calls = 0
        adapter = pipe.deps.gateway._adapters["stub"]  # the chat fixture's gateway
        inner = adapter._responder  # type: ignore[attr-defined]

        def counted(*args: Any, **kwargs: Any) -> Any:
            self.calls += 1
            return inner(*args, **kwargs)

        adapter._responder = counted  # type: ignore[attr-defined]


def answer_with_path(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> dict[str, Any]:
    built(pipe, tenant, script)
    answers.on(
        "Who supervises",
        {
            "claims": [
                {
                    "text": "Dr. Ayesha Malik supervises the final year project.",
                    "cite": "supervised by",
                }
            ]
        },
    )
    answer = ask(chat, "Who supervises Bilal Ahmed's work?")
    assert answer["status"] == "answered", answer["reason_code"]
    return answer


def test_why_shows_cited_graph_paths_retrievers_and_the_graph_flag_with_no_model_call(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    answer = answer_with_path(pipe, tenant, script, answers, chat)
    counting = Counting(pipe)
    response = chat.get(f"/api/v1/answers/{answer['id']}/explanation")
    assert response.status_code == 200, response.text
    why = response.json()
    assert counting.calls == 0 and why["model_calls"] == 0
    assert why["retrievers"] == ["structured", "keyword", "semantic", "graph"]
    assert why["flags"] == ["graph_unavailable"] and why["withheld"] == 0
    (claim,) = why["claims"]
    assert claim["labels"] and not claim["flagged_only"]
    cited = [e for e in why["evidence"] if e["cited"]]
    assert cited and all(e["title"] for e in why["evidence"])
    # Every path: Bilal Ahmed -works on-> final year project (-supervised by-> ...), and every
    # edge has its own eligible citation.
    assert why["paths"] and why["paths_dropped"] == 0
    names = {s["source"]["name"] for p in why["paths"] for s in p["steps"]}
    assert "Bilal Ahmed" in names
    for path in why["paths"]:
        assert path["via"] == "postgres"
        for step in path["steps"]:
            assert step["citations"]
            for c in step["citations"]:
                assert chat.get(f"/api/v1/evidence/{c['kind']}/{c['ref']}").status_code == 200


def test_paths_and_items_withdrawn_after_the_answer_are_not_shown(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    answer = answer_with_path(pipe, tenant, script, answers, chat)
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text(
                "UPDATE sources SET retrieval_blocked_reason = 'excluded'"
                " WHERE user_id = :u AND source_type = 'upload'"
            ),
            {"u": tenant.user_id},
        )
    why = chat.get(f"/api/v1/answers/{answer['id']}/explanation").json()
    assert why["evidence"] == [] and why["paths"] == [] and why["why_not"] == []
    assert why["withheld"] >= 1 and why["paths_dropped"] >= 1
    # The answer's own words stay with the message; nothing of the withdrawn evidence is shown.
    assert "Ayesha" not in str({k: v for k, v in why.items() if k != "claims"})
    assert why["claims"][0]["labels"] == []


def test_why_not_names_the_recorded_earlier_value_with_its_sources_and_no_model_call(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    world(script)
    item = upload(pipe, tenant, SCHEDULE, "schedule.txt")
    deadline(script, "Monday 14 December", SCHEDULE_V2, "Monday 14 December 2026", "2026-12-14")
    pipe.clock.advance(timedelta(days=1))
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        item,
        SCHEDULE_V2.encode(),
        "schedule.txt",
        now=pipe.clock.now(),
    )
    pipe.drain()
    answers.on(
        "When is the final year project due",
        {"claims": [{"text": "It is due on Monday 14 December 2026.", "cite": "has deadline"}]},
    )
    answer = ask(chat, "When is the final year project due?")
    assert answer["status"] == "answered", answer["reason_code"]
    counting = Counting(pipe)
    why = chat.get(f"/api/v1/answers/{answer['id']}/explanation").json()
    (link,) = [w for w in why["why_not"] if w["kind"] == "fact_version"]
    response = chat.get(f"/api/v1/why-not/{link['kind']}/{link['ref']}")
    assert response.status_code == 200, response.text
    why_not = response.json()
    assert counting.calls == 0 and why_not["model_calls"] == 0
    assert why_not["chosen"]["value"].startswith("2026-12-14") or "14" in why_not["chosen"]["value"]
    (earlier,) = why_not["alternatives"]
    assert earlier["relation"] == "replaced" and earlier["claim_status"] == "superseded"
    assert earlier["reason_code"] and "12" in earlier["value"]
    (source,) = earlier["sources"]
    assert source["version_no"] == 1 and not source["is_current_version"]
    # The passage itself: the document's v1 is the recorded earlier version of the v2 chunk.
    chunk = chat.get(f"/api/v1/why-not/chunk/{source['ref']}").json()
    assert [a["relation"] for a in chunk["alternatives"]] == ["current"]


def test_no_recorded_alternative_means_no_why_not(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    answer = answer_with_path(pipe, tenant, script, answers, chat)
    why = chat.get(f"/api/v1/answers/{answer['id']}/explanation").json()
    assert why["why_not"] == []  # one version of everything: nothing to explain instead
    for e in why["evidence"]:
        assert chat.get(f"/api/v1/why-not/{e['kind']}/{e['ref']}").status_code == 404


def test_flagged_evidence_is_shown_with_a_warning_and_never_alone(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    built(pipe, tenant, script)
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text(
                "UPDATE chunks SET injection_rule = 'addressed_to_ai' WHERE document_version_id IN"
                " (SELECT v.id FROM document_versions v JOIN source_items i"
                " ON i.id = v.source_item_id WHERE i.user_id = :u AND i.title LIKE 'schedule%')"
            ),
            {"u": tenant.user_id},
        )
    answers.on(
        "When is the final year project due",
        {"claims": [{"text": "It is due on Saturday 12 December 2026.", "cite": "FYP schedule"}]},
    )
    answer = ask(chat, "When is the final year project due?")
    # The only support is flagged: grounding refuses the claim (REQ-4.10-07).
    assert answer["status"] != "answered" or not answer["citations"]
    why = chat.get(f"/api/v1/answers/{answer['id']}/explanation").json()
    flagged = [e for e in why["evidence"] if e["flagged"]]
    assert flagged and all(e["warning"] == "injection_flagged" for e in flagged)
    assert all("injection_flagged" in e["reasons"] for e in flagged)
    assert not any(c["flagged_only"] for c in why["claims"])


def test_explanations_belong_to_their_user(
    pipe: Pipeline, tenant: Tenant, script: Script, answers: Answers, chat: TestClient
) -> None:
    answer = answer_with_path(pipe, tenant, script, answers, chat)
    other = make_tenant(pipe.db.app, START, label="hybrid-why-other")
    with TestClient(chat.app) as client:  # type: ignore[arg-type]
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": other.email, "password": PASSWORD}
            ).status_code
            == 204
        )
        assert client.get(f"/api/v1/answers/{answer['id']}/explanation").status_code == 404
        fact = next(r for r in answer["trace"]["retrieved"] if r["kind"] == "fact_version")
        assert client.get(f"/api/v1/why-not/fact_version/{fact['id']}").status_code == 404
