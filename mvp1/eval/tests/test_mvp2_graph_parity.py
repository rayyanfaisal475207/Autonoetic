"""The graph parity part: a replay with the graph off is skipped, never scored as parity."""

from uuid import uuid4

from autonoetic.projection.graph.repository import GraphRepository

from autonoetic_eval.mvp2.graph_parity import graph_parity
from autonoetic_eval.mvp2.real_model import PARTS


def test_graph_parity_is_a_part() -> None:
    assert "graph_parity" in PARTS


def test_graph_off_is_skipped_without_touching_the_database() -> None:
    engine = object()  # never used: the check stops before any query
    for graph in (None, GraphRepository(None)):
        result = graph_parity(engine, graph, uuid4())  # type: ignore[arg-type]
        assert result == {"skipped": "graph_enabled is off"}
