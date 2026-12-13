"""MVP2 6 without a database: entity hints and the graph retriever's trust rules.

The graph retriever offers only what PostgreSQL confirms: a node Neo4j reached over an edge
PostgreSQL does not have, or over an edge without eligible evidence, is never a candidate.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest

from autonoetic.projection.graph.model import GraphRef, NodeLabel, RelType
from autonoetic.projection.graph.source import EdgeSpec
from autonoetic.retrieval import graph_retriever
from autonoetic.retrieval.graph import GRAPH_UNAVAILABLE, GraphNeighbours
from autonoetic.retrieval.graph_retriever import GraphPath, PathStep, graph_retrieve
from autonoetic.retrieval.hints import EntityHint, _meaningful, _words, entity_hints
from autonoetic.retrieval.query import plan_query

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
USER = UUID(int=1)
BILAL, FYP, GHOST, DOC = UUID(int=10), UUID(int=11), UUID(int=12), UUID(int=13)
EDGE = UUID(int=20)
CHUNK = UUID(int=30)


def plan(question: str):  # type: ignore[no-untyped-def]
    return plan_query(question, now=NOW, timezone="Asia/Karachi")


class Rows:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self.rows = rows

    def all(self) -> list[tuple[Any, ...]]:
        return self.rows


class AliasSession:
    """Answers the hints query with fixed (id, type, display name, alias) rows."""

    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self.rows = rows

    def execute(self, *_args: Any, **_kwargs: Any) -> Rows:
        return Rows(self.rows)


def test_names_are_folded_like_identity_resolution() -> None:
    assert _words("Dr. Ayesha Malik") == ["ayesha", "malik"]
    assert _words("Who supervises Bilal Ahmed's project?")[:3] == ["who", "supervises", "bilal"]
    assert _words("the final year project.")[-1] == "project"
    assert _meaningful(["final", "year", "project"]) and not _meaningful(["the", "of"])
    assert not _meaningful(["al"])


def test_hints_need_every_word_of_a_name_and_prefer_the_longest() -> None:
    session = AliasSession(
        [
            (BILAL, "person", "Bilal Ahmed", "Bilal Ahmed"),
            (BILAL, "person", "Bilal Ahmed", "Bilal"),
            (FYP, "project", "Final year project", "Final year project"),
            (GHOST, "person", "Sara Iqbal", "Sara Iqbal"),
            (DOC, "topic", "The", "The"),  # a stopword name never matches
        ]
    )
    hints = entity_hints(session, plan("When is Bilal Ahmed's final year project due?"))  # type: ignore[arg-type]
    assert [(h.entity_id, h.label, h.words) for h in hints] == [
        (FYP, NodeLabel.PROJECT, 3),
        (BILAL, NodeLabel.PERSON, 2),
    ]
    assert entity_hints(session, plan("When is Sara due?")) == []  # type: ignore[arg-type]


def test_paths_are_recorded_with_ids_and_types_only() -> None:
    step = PathStep(
        RelType.WORKS_ON,
        EDGE,
        (NodeLabel.PERSON, BILAL),
        (NodeLabel.PROJECT, FYP),
        "current",
        (("chunk", CHUNK),),
    )
    path = GraphPath((NodeLabel.PERSON, BILAL), (NodeLabel.PROJECT, FYP), (step,), "postgres")
    assert path.as_json() == {
        "start": {"label": "Person", "id": str(BILAL)},
        "end": {"label": "Project", "id": str(FYP)},
        "steps": [
            {
                "rel": "WORKS_ON",
                "edge_id": str(EDGE),
                "source": {"label": "Person", "id": str(BILAL)},
                "target": {"label": "Project", "id": str(FYP)},
                "claim_status": "current",
                "evidence": [{"kind": "chunk", "ref": str(CHUNK)}],
            }
        ],
        "via": "postgres",
    }


@pytest.fixture
def walked(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Neo4j "answers" with the project (an edge PostgreSQL has) and a ghost (one it hasn't)."""
    seen: dict[str, Any] = {"evidence": [], "offered": None}
    refs = (
        GraphRef(NodeLabel.PROJECT, FYP, 1, "current", 1, ("WORKS_ON",)),
        GraphRef(NodeLabel.PERSON, GHOST, 1, "current", 1, ("WORKS_ON",)),
    )
    edge = EdgeSpec(RelType.WORKS_ON, EDGE, (NodeLabel.PERSON, BILAL), (NodeLabel.PROJECT, FYP))

    def neighbours(*_a: Any, **_k: Any) -> GraphNeighbours:
        return GraphNeighbours(refs, "neo4j", "ok", 0)

    def canonical_paths(*_a: Any, **_k: Any) -> dict[Any, Any]:
        return {(NodeLabel.PROJECT, FYP): (edge,)}

    def edge_evidence(_s: Any, spec: EdgeSpec, *_a: Any, **_k: Any) -> tuple[Any, ...]:
        seen["evidence"].append(spec.canonical_id)
        return seen.get("edge_refs", (("chunk", CHUNK),))

    def candidates(_s: Any, _p: Any, reached: list[Any], _k: int) -> list[Any]:
        seen["offered"] = [(depth, node, path) for depth, _, node, path in reached]
        return []

    monkeypatch.setattr(graph_retriever, "neighbours", neighbours)
    monkeypatch.setattr(graph_retriever, "canonical_paths", canonical_paths)
    monkeypatch.setattr(graph_retriever, "edge_evidence", edge_evidence)
    monkeypatch.setattr(graph_retriever, "_candidates", candidates)
    return seen


HINT = EntityHint(BILAL, NodeLabel.PERSON, "Bilal Ahmed", "ahmed bilal", 2)


def test_a_node_reached_over_an_edge_postgresql_lacks_is_dropped(walked: dict[str, Any]) -> None:
    result = graph_retrieve(None, None, USER, plan("Bilal?"), [HINT], include_history=False)  # type: ignore[arg-type]
    assert (result.source, result.graph_status, result.flags) == ("neo4j", "ok", ())
    assert result.dropped == 1  # the ghost
    offered = walked["offered"]
    assert [(depth, node) for depth, node, _ in offered] == [
        (0, (NodeLabel.PERSON, BILAL)),
        (1, (NodeLabel.PROJECT, FYP)),
    ]
    path = offered[1][2]
    assert path.via == "neo4j" and path.steps[0].evidence == (("chunk", CHUNK),)


def test_an_edge_without_eligible_evidence_drops_its_path(walked: dict[str, Any]) -> None:
    walked["edge_refs"] = ()
    result = graph_retrieve(None, None, USER, plan("Bilal?"), [HINT], include_history=False)  # type: ignore[arg-type]
    assert result.dropped == 2
    assert [node for _, node, _ in walked["offered"]] == [(NodeLabel.PERSON, BILAL)]


def test_no_hint_walks_nothing() -> None:
    result = graph_retrieve(None, None, USER, plan("anything"), [], include_history=False)  # type: ignore[arg-type]
    assert not result.ran and result.candidates == [] and result.flags == ()


def test_the_fallback_flag_is_carried(
    walked: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(*_a: Any, **_k: Any) -> GraphNeighbours:
        return GraphNeighbours((), "postgres", "unavailable", 0)

    monkeypatch.setattr(graph_retriever, "neighbours", down)
    result = graph_retrieve(None, None, USER, plan("Bilal?"), [HINT], include_history=False)  # type: ignore[arg-type]
    assert (result.source, result.graph_status) == ("postgres", "unavailable")
    assert result.flags == (GRAPH_UNAVAILABLE,)


def test_fusion_records_every_retriever_its_ranks_and_graph_paths() -> None:
    from autonoetic.retrieval.retrievers import Candidate, fuse

    path = {"start": {"label": "Person", "id": "b"}, "steps": [], "end": {}, "via": "postgres"}
    keyword = [Candidate("chunk", CHUNK, "keyword", 2, text="x")]
    graph = [
        Candidate("chunk", CHUNK, "graph", 1, meta={"graph_paths": [path]}),
        Candidate("chunk", UUID(int=31), "graph", 2, meta={"graph_paths": [path]}),
    ]
    first, second = fuse([keyword, graph], limit=5)
    assert first.id == CHUNK and first.meta["retrievers"] == ["keyword", "graph"]
    assert first.meta["ranks"] == {"keyword": 2, "graph": 1}
    assert first.score == round(1 / 62 + 1 / 61, 6) and first.text == "x"
    assert first.meta["graph_paths"] == [path]
    assert second.meta["retrievers"] == ["graph"] and second.score == round(1 / 62, 6)


def test_switches_name_the_ablation() -> None:
    from autonoetic.answers.service import Switches

    assert not Switches().ablation and Switches().as_dict() == {"graph": True, "temporal": True}
    assert Switches(graph=False).ablation and Switches(temporal=False).ablation
