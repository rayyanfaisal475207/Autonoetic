"""The MVP 1 baseline evaluation (MVP1 9): every development and validation world under the
four conditions A, B, B′ and C, through the same harness, with E26 latency and E28 cost.

    uv run --package autonoetic-eval python -m autonoetic_eval.baseline --throwaway \\
        --out eval/reports/mvp1-baseline

``--throwaway`` starts a disposable PostgreSQL (every migration and login role) and Chroma in
Docker, as the integration tests do (needs the eval dev dependencies). Without it the configured
``AUTONOETIC_*`` URLs are used and runs are recorded in ``eval_runs`` when
``AUTONOETIC_EVAL_DATABASE_URL`` is set.

Validation worlds are for calibration only. A world in any other partition (the locked test
set) is refused before anything runs: this tool never reads it.
"""

import argparse
import json
import os
import secrets
import sys
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings, get_settings
from autonoetic.db.engine import make_engine
from autonoetic.llm_gateway import build_gateway
from autonoetic.projection.embeddings import embedder_from
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState
from sqlalchemy import create_engine, make_url, pool, text

from autonoetic_eval.harness.conditions import Condition
from autonoetic_eval.harness.report import render
from autonoetic_eval.harness.runner import evaluate_world
from autonoetic_eval.harness.stack import Engines, Stack

DATASETS = Path(__file__).resolve().parents[2] / "datasets" / "worlds"
WORLDS = ["dev-01", "dev-02", "val-01"]
ALLOWED_PARTITIONS = {"development", "validation"}
CONDITIONS = [Condition.A, Condition.B, Condition.B_PRIME, Condition.C]
SUMMARY = [
    ("e06_recall_at_10", "E06 R@10"),
    ("behaviour_accuracy", "Behaviour"),
    ("answered", "Answered"),
    ("e08_unsupported_rate", "E08 unsupported"),
    ("e08_shown_unsupported_rate", "E08 shown"),
    ("e13_violations", "E13"),
    ("e12_residue", "E12"),
    ("e26_latency_ms_p50", "E26 p50 ms"),
    ("e26_latency_ms_p95", "E26 p95 ms"),
    ("e28_cost_usd", "E28 USD"),
]


def partition(world: Path) -> str:
    spec = yaml.safe_load((world / "spec" / "world.yaml").read_text(encoding="utf-8"))
    return str(spec["partition"])


@contextmanager
def throwaway_stack() -> Iterator[tuple[Engines, str]]:
    """A disposable PostgreSQL (migrated, with the login roles) and Chroma."""
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    from autonoetic.db.bootstrap import bootstrap
    from autonoetic.db.roles import API_LOGIN, EVAL_LOGIN, LOGIN_ROLES, RELAY_LOGIN, SYNC_LOGIN
    from testcontainers.community.postgres import PostgresContainer
    from testcontainers.core.container import DockerContainer

    postgres = PostgresContainer("postgres:16-alpine", driver="psycopg")
    chroma = (
        DockerContainer("chromadb/chroma:1.5.9")
        .with_env("ANONYMIZED_TELEMETRY", "FALSE")
        .with_exposed_ports(8000)
    )
    postgres.start()
    chroma.start()
    try:
        server = postgres.get_connection_url()
        name = f"autonoetic_baseline_{secrets.token_hex(4)}"
        admin = create_engine(server, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        owner_url = make_url(server).set(database=name).render_as_string(hide_password=False)
        passwords = {role: secrets.token_urlsafe(18) for role in LOGIN_ROLES}
        bootstrap(owner_url, passwords)

        def login(role: Any) -> Any:
            url = make_url(owner_url).set(username=role.login, password=passwords[role])
            return create_engine(url.render_as_string(hide_password=False), poolclass=pool.NullPool)

        chroma_url = f"http://{chroma.get_container_host_ip()}:{chroma.get_exposed_port(8000)}"
        deadline = time.monotonic() + 60
        while True:
            try:
                if httpx.get(f"{chroma_url}/api/v2/heartbeat", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("Chroma did not start")
            time.sleep(0.5)
        yield (
            Engines(
                app=login(API_LOGIN),
                sync=login(SYNC_LOGIN),
                relay=login(RELAY_LOGIN),
                eval=login(EVAL_LOGIN),
            ),
            chroma_url,
        )
    finally:
        chroma.stop()
        postgres.stop()


def run_world(
    world: Path,
    engines: Engines,
    settings: Settings,
    chroma_url: str,
    conditions: list[Condition] = CONDITIONS,
) -> dict[str, Any]:
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    with tempfile.TemporaryDirectory() as root, MockServer(MockState.from_world(world)) as mock:
        stack = Stack(
            engines=engines,
            objects_root=Path(root),
            vectors=ChromaVectorStore(chroma_url),
            embedder=embedder_from(settings),
            gateway=build_gateway(settings, clock=clock, engine=engines.app),
            clock=clock,
            mock=mock,
        )
        try:
            return evaluate_world(world, stack, conditions=conditions, tag=uuid.uuid4().hex[:8])
        finally:
            stack.close()


def _cell(value: Any) -> str:
    if value is None:
        return "–"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def summary(evaluations: list[dict[str, Any]]) -> str:
    lines = [
        "# MVP 1 baseline evaluation",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d} by `python -m autonoetic_eval.baseline` at git "
        f"`{evaluations[0]['git_sha'][:7]}`. Models: "
        + ", ".join(f"{k} `{v}`" for k, v in evaluations[0]["model_keys"].items())
        + ". Every case of every world, under every condition, through the same harness.",
        "",
        "| World | Partition | Condition | " + " | ".join(t for _, t in SUMMARY) + " |",
        "|---|---|---|" + "---|" * len(SUMMARY),
    ]
    for ev in evaluations:
        for condition, metrics in ev["conditions"].items():
            lines.append(
                f"| {ev['world_id']} | {ev['partition']} | {condition} | "
                + " | ".join(_cell(metrics.get(k)) for k, _ in SUMMARY)
                + " |"
            )
    lines += [
        "",
        "| World | Replay digest | E12 deletions | Replay model calls |",
        "|---|---|---|---|",
    ]
    for ev in evaluations:
        e12 = ev["e12"]
        lines.append(
            f"| {ev['world_id']} | `{ev['digest'][:19]}` | {e12['completed']}/{e12['requests']} "
            f"completed, residue {e12['residue']} | {ev['replay_usage'].get('calls', 0)} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr] # ✓ and – on Windows
    parser = argparse.ArgumentParser(prog="autonoetic-baseline")
    parser.add_argument("worlds", nargs="*", default=WORLDS)
    parser.add_argument("--out", type=Path, required=True, help="directory for the reports")
    parser.add_argument("--throwaway", action="store_true")
    parser.add_argument(
        "--conditions",
        default=",".join(c.value for c in CONDITIONS),
        help="comma-separated subset, e.g. C (diagnostic runs)",
    )
    parser.add_argument(
        "--cases",
        action="store_true",
        help="also write <world>-cases.json: every case's output and scores (diagnostics)",
    )
    args = parser.parse_args(argv)
    paths = [w if (w := Path(name)).exists() else DATASETS / name for name in args.worlds]
    for world in paths:
        if partition(world) not in ALLOWED_PARTITIONS:
            print(f"refused: {world.name} is in the {partition(world)} partition")
            return 2
    conditions = [Condition(name.strip()) for name in args.conditions.split(",") if name.strip()]
    settings = get_settings()
    args.out.mkdir(parents=True, exist_ok=True)

    def run_all(engines: Engines, chroma_url: str) -> list[dict[str, Any]]:
        evaluations = []
        for world in paths:
            evaluation = run_world(world, engines, settings, chroma_url, conditions)
            if args.cases:
                (args.out / f"{world.name}-cases.json").write_text(
                    json.dumps(evaluation["case_results"], indent=2, default=str), encoding="utf-8"
                )
            evaluation["partition"] = partition(world)
            (args.out / f"{world.name}.md").write_text(render(evaluation), encoding="utf-8")
            evaluations.append(evaluation)
            print(f"{world.name}: done")
        return evaluations

    if args.throwaway:
        with throwaway_stack() as (engines, chroma_url):
            evaluations = run_all(engines, chroma_url)
    else:
        eval_url = os.environ.get("AUTONOETIC_EVAL_DATABASE_URL")
        engines = Engines(
            app=make_engine(settings.database_url),
            sync=make_engine(settings.sync_database_url),
            relay=make_engine(settings.relay_database_url),
            eval=make_engine(eval_url) if eval_url else None,
        )
        evaluations = run_all(engines, settings.chroma_url)
    (args.out / "README.md").write_text(summary(evaluations), encoding="utf-8")
    slim = [
        {k: v for k, v in ev.items() if k not in ("steps", "case_results")} for ev in evaluations
    ]  # the step list is long and in the per-world reports' digests; cases go to --cases
    (args.out / "baseline.json").write_text(
        json.dumps(slim, indent=2, default=str), encoding="utf-8"
    )
    print(summary(evaluations))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
