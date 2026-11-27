"""MVP1 9: the MVP 1 demonstration scenario passes end to end, deterministically."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from autonoetic.clock import SimulatedClock
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState

from autonoetic_eval.demonstration import Demonstration, scripted_models, transcript
from autonoetic_eval.harness.stack import Engines, Stack

pytestmark = pytest.mark.integration


def test_the_changed_syllabus_demonstration_passes_every_check(
    database: Any, chroma_url: str, tmp_path: Path
) -> None:
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    with MockServer(MockState()) as mock:
        stack = Stack(
            engines=Engines(app=database.app, sync=database.sync, relay=database.relay),
            objects_root=tmp_path,
            vectors=ChromaVectorStore(chroma_url),
            embedder=HashingEmbedder(),
            gateway=LlmGateway(
                adapters={"stub": StubAdapter(responder=scripted_models)},
                routes=DEFAULT_ROUTES,
                clock=clock,
            ),
            clock=clock,
            mock=mock,
        )
        try:
            steps = Demonstration(stack).run()
        finally:
            stack.close()
    report = transcript(steps, models="scripted")
    failed = [f"{s.number}. {s.title}: {name}" for s in steps for name, ok in s.checks if not ok]
    assert not failed, report
    assert [s.title for s in steps] == [
        "Sign up",
        "Upload the syllabus",
        "Upload the new version",
        "Ask for the date",
        "Inspect the superseded value",
        "Correct another fact",
        "Delete the document",
    ]
    assert "checks passed" in report
