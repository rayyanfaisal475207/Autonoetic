"""The deterministic stub stack the integration tests and the scheduled evaluation run on.

The answer model is scripted from the world's gold (:func:`scripted_answers`), so the numbers
measure the pipeline around the model (retrieval, sufficiency, grounding, citations, deletion
and isolation invariants), not a model's quality. A metric that moves between two runs of the
same world means the code changed what the pipeline does.
"""

import json
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from autonoetic.clock import SimulatedClock
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message
from autonoetic.llm_gateway.adapters.stub import Responder, StubAdapter
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState

from autonoetic_eval.harness.cases import load_cases
from autonoetic_eval.harness.database import Database
from autonoetic_eval.harness.stack import Engines, Stack


def scripted_answers(world: Path) -> Responder:
    """A scripted answer model: it answers only when an evidence item contains the gold answer
    (or an acceptable variant), citing that item; otherwise it abstains. Extraction stays the
    plain stub. This exercises sufficiency, grounding and citation scoring end to end."""
    gold = {c.question: c for c in load_cases(world)}
    block = re.compile(r"\[(E\d+)\][^\n]*\n(.*?)(?=\n\n\[E\d+\]|\Z)", re.S)

    def respond(
        model: str, messages: Sequence[Message], schema: dict[str, Any] | None
    ) -> str | None:
        if not any(m.content.startswith("You answer a user's question") for m in messages):
            return None  # extraction and judges: the stub's minimal reply
        user = next(m.content for m in messages if m.role == "user")
        question = user.split("\n", 1)[0].removeprefix("Question: ")
        case = gold.get(question)
        targets = []
        if case is not None and case.gold_answer:
            targets = [case.gold_answer, *case.acceptable_variants]
        for label, body in block.findall(user):
            for target in targets:
                if target and target.casefold() in body.casefold():
                    return json.dumps({"claims": [{"text": target, "evidence": [label]}]})
        return json.dumps({"abstain": True, "abstain_reason": "not_stated"})

    return respond


@contextmanager
def stub_stack(
    world: Path, database: Database, chroma_url: str, root: Path, *, scripted: bool = False
) -> Iterator[Stack]:
    """A harness stack on the stub model and hashing embeddings: deterministic and free. With
    ``scripted``, answers come from :func:`scripted_answers`."""
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    adapter = StubAdapter(responder=scripted_answers(world)) if scripted else StubAdapter()
    gateway = LlmGateway(adapters={"stub": adapter}, routes=DEFAULT_ROUTES, clock=clock)
    with MockServer(MockState.from_world(world)) as mock:
        stack = Stack(
            engines=Engines(
                app=database.app, sync=database.sync, relay=database.relay, eval=database.eval
            ),
            objects_root=root,
            vectors=ChromaVectorStore(chroma_url),
            embedder=HashingEmbedder(),
            gateway=gateway,
            clock=clock,
            mock=mock,
        )
        try:
            yield stack
        finally:
            stack.close()
