"""Run the evaluation harness against a local stack (PostgreSQL and Chroma from Compose).

    uv run --package autonoetic-eval python -m autonoetic_eval.harness \\
        datasets/worlds/dev-01 --conditions A,B,B_prime,C --limit 30 --report eval/reports/dev-01.md

Database URLs come from the usual ``AUTONOETIC_*`` settings. Set
``AUTONOETIC_EVAL_DATABASE_URL`` (the ``autonoetic_eval`` login) to record ``eval_runs``;
without it the report is written but nothing is recorded. The model is whatever the gateway
settings say: the stub by default, which costs nothing.
"""

import argparse
import json
import os
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from autonoetic.clock import SimulatedClock
from autonoetic.config import get_settings
from autonoetic.db.engine import make_engine
from autonoetic.llm_gateway import build_gateway
from autonoetic.projection.embeddings import Embedder, HashingEmbedder, HttpEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState

from autonoetic_eval.harness.conditions import Condition
from autonoetic_eval.harness.report import render
from autonoetic_eval.harness.runner import evaluate_world
from autonoetic_eval.harness.stack import Engines, Stack


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-harness")
    parser.add_argument("world", type=Path, help="a built world, e.g. datasets/worlds/dev-01")
    parser.add_argument("--conditions", default="A,B,B_prime,C")
    parser.add_argument("--limit", type=int, default=None, help="stratified case subset size")
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args(argv)

    settings = get_settings()
    eval_url = os.environ.get("AUTONOETIC_EVAL_DATABASE_URL")
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    embedder: Embedder = (
        HttpEmbedder(
            settings.embed_server_url, settings.embed_model_version, settings.embed_dimension
        )
        if settings.embedder == "http"
        and settings.embed_server_url
        and settings.embed_model_version
        else HashingEmbedder()
    )
    engines = Engines(
        app=make_engine(settings.database_url),
        sync=make_engine(settings.sync_database_url),
        relay=make_engine(settings.relay_database_url),
        eval=make_engine(eval_url) if eval_url else None,
    )
    with (
        tempfile.TemporaryDirectory() as root,
        MockServer(MockState.from_world(args.world)) as mock,
    ):
        stack = Stack(
            engines=engines,
            objects_root=Path(root),
            vectors=ChromaVectorStore(settings.chroma_url),
            embedder=embedder,
            gateway=build_gateway(settings, clock=clock, engine=engines.app),
            clock=clock,
            mock=mock,
        )
        try:
            evaluation = evaluate_world(
                args.world,
                stack,
                conditions=[Condition(c) for c in args.conditions.split(",")],
                limit=args.limit,
                tag=uuid.uuid4().hex[:8],
            )
        finally:
            stack.close()
    report = render(evaluation)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding="utf-8")
    print(report)
    print(json.dumps(evaluation["run_ids"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
