"""MVP2 6 without a database: the evidence package v2, its reason codes and disclosures."""

from datetime import UTC, datetime
from uuid import UUID

from autonoetic.answers.evidence import build_package
from autonoetic.evidence.package import conflicts, disclosures, item_reasons, package_v2
from autonoetic.retrieval.query import plan_query
from autonoetic.retrieval.retrievers import Candidate

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def plan(question: str):  # type: ignore[no-untyped-def]
    return plan_query(question, now=NOW, timezone="UTC")


def fact(n: int, status: str = "current", **meta: object) -> Candidate:
    base = {
        "claim_status": status,
        "group_status": "resolved",
        "claim_key": "fyp|has_deadline",
        "spans": [],
        "created_by": "extraction",
        "retrievers": ["structured", "graph"],
        "ranks": {"structured": 1, "graph": 2},
        "source_type": "upload",
        "independence_group": "og_1",
        "origins": 2,
        "authority": "authoritative_issuer",
        **meta,
    }
    return Candidate(
        "fact_version", UUID(int=n), "structured", 1, 0.03, "FYP deadline: 12 Dec", meta=base
    )


def flagged_chunk(n: int) -> Candidate:
    meta = {
        "title": "Email",
        "version_no": 1,
        "provenance": "email",
        "injection": "addressed_to_ai",
    }
    return Candidate("chunk", UUID(int=n), "keyword", 2, text="FYP deadline 12 Dec", meta=meta)


def test_reason_codes_say_how_an_item_was_found_and_what_it_is() -> None:
    reasons = item_reasons(fact(1, graph_paths=[{"steps": []}]))
    assert reasons[:2] == ["retrieved_by_structured", "retrieved_by_graph"]
    for code in (
        "found_by_several_retrievers",
        "connected_by_graph_path",
        "current_value",
        "authoritative_source",
        "independently_corroborated",
    ):
        assert code in reasons
    assert item_reasons(fact(2, "superseded", stale=True))[2:] == [
        "found_by_several_retrievers",
        "earlier_value",
        "authoritative_source",
        "independently_corroborated",
        "may_be_out_of_date",
    ]
    chunk = item_reasons(flagged_chunk(3))
    assert "injection_flagged" in chunk and "untrusted_email_content" in chunk


def test_disclosures_cover_missing_access_and_the_cited_items_only() -> None:
    package = build_package(
        [fact(1, "disputed"), fact(2, stale=True), flagged_chunk(3)], plan("FYP deadline?")
    )
    assert disclosures(package, [], []) == []
    assert disclosures(package, ["E3"], [{"reason": "excluded", "count": 1}]) == ["missing_access"]
    assert disclosures(package, ["E1", "E2"], []) == ["stale", "conflicting"]
    assert conflicts(package) == [
        {
            "claim_key": "fyp|has_deadline",
            "version_ids": [str(UUID(int=1))],
            "labels": ["E1"],
            "status": "disputed",
        }
    ]


def test_the_v2_document_holds_ids_codes_and_scores_only() -> None:
    package = build_package([fact(1), flagged_chunk(3)], plan("FYP deadline?"))
    document = package_v2(
        package,
        package_id=UUID(int=9),
        time_point=NOW,
        retrievers=["structured", "keyword", "semantic", "graph"],
        blocked=[{"reason": "excluded", "count": 2}],
        flags=["graph_unavailable"],
    )
    assert document["version"] == 2 and document["flags"] == ["graph_unavailable"]
    first, second = document["items"]
    assert first["evidence_id"] == "E1" and first["retriever"] == ["structured", "graph"]
    assert first["freshness_state"] == "fresh" and first["independence_group"] == "og_1"
    assert second["flagged"] and second["untrusted"]
    assert "12 Dec" not in str(document)  # no evidence text
    assert document["sufficiency"] == {
        "status": "sufficient",
        "method": "rules",
        "reason": None,
        "slots": document["sufficiency"]["slots"],  # labels only (R5)
        "missing_slots": [],
    }
    assert all(v is None or v.startswith("E") for v in document["sufficiency"]["slots"].values())


def test_why_and_why_not_cannot_call_a_model() -> None:
    """REQ-4.10-05: the explanation code has no gateway to call."""
    import ast
    import inspect

    from autonoetic.api import routes_explain
    from autonoetic.evidence import explain

    for module in (explain, routes_explain):
        tree = ast.parse(inspect.getsource(module))
        imported = [
            node.module if isinstance(node, ast.ImportFrom) else alias.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for alias in node.names
        ]
        assert not [m for m in imported if m and ("llm_gateway" in m or "answers" in m)]
    assert explain.MODEL_CALLS == 0
