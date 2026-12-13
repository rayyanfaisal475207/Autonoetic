"""``autonoetic-admin``: operator commands (MVP2 3).

    autonoetic-admin backfill --store neo4j [--user ID ...]
    autonoetic-admin backfill --store chroma [--reembed] [--user ID ...]

* ``--store neo4j``: full rebuild of each user's graph from PostgreSQL (delete the user's
  nodes, edges and projection status, then project everything). Needs the graph capability on
  (``AUTONOETIC_GRAPH_ENABLED``) and Neo4j up; the schema is ensured first. Use it after
  turning the capability on, after a lost or wiped volume, or after a Neo4j upgrade.
* ``--store chroma``: rebuild each user's vector collection for the current embedding model.
  With ``--reembed`` (REQ-4.8-11, TC-4.3-06), after an embedding model change: embed every
  chunk with the current model, then drop the collections and records of every other model.

Without ``--user`` every user is processed, listed through the nightly reconciliation's user
directory. Users are processed one at a time; each line printed is one user's result, so a run
that stops part-way is resumed by passing the remaining users. Runs as the sync worker role,
under each user's RLS tenant, like the workers.
"""

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from uuid import UUID

from autonoetic.clock import system_clock
from autonoetic.config import Settings, get_settings
from autonoetic.db.engine import make_engine

log = logging.getLogger(__name__)


def _users(settings: Settings, explicit: Sequence[str]) -> list[UUID]:
    if explicit:
        return [UUID(u) for u in explicit]
    from autonoetic.projection.nightly import user_directory_from

    directory = user_directory_from(settings)
    if directory is None:
        raise SystemExit("no user directory configured: pass --user, or set it up (SETUP.md)")
    return directory.user_ids()


def _backfill_neo4j(settings: Settings, users: list[UUID], echo: Callable[[str], None]) -> int:
    from autonoetic.projection.graph.projector import GraphUnavailableError
    from autonoetic.projection.graph.reconcile import rebuild_graph
    from autonoetic.projection.graph.repository import graph_repository_from

    graph = graph_repository_from(settings)
    if not graph.enabled:
        echo("the graph capability is off: set AUTONOETIC_GRAPH_ENABLED=true")
        return 2
    engine = make_engine(settings.sync_database_url)
    failed = 0
    try:
        if graph.ensure_schema() != "ok":
            echo("Neo4j is not reachable")
            return 1
        for user_id in users:
            try:
                result = rebuild_graph(engine, graph, user_id=user_id, now=system_clock.now())
            except GraphUnavailableError as exc:
                failed += 1
                echo(f"{user_id} neo4j unavailable ({exc}); pending rows left for the drain")
                continue
            echo(f"{user_id} neo4j written={result.written}")
    finally:
        graph.close()
        engine.dispose()
    return 1 if failed else 0


def _backfill_chroma(
    settings: Settings, users: list[UUID], reembed: bool, echo: Callable[[str], None]
) -> int:
    from autonoetic.projection.embeddings import embedder_from
    from autonoetic.projection.reconcile import rebuild_user, reembed_user
    from autonoetic.projection.vector_store import ChromaVectorStore

    engine = make_engine(settings.sync_database_url)
    vectors = ChromaVectorStore(settings.chroma_url)
    embedder = embedder_from(settings)
    try:
        for user_id in users:
            now = system_clock.now()
            if reembed:
                result = reembed_user(engine, vectors, embedder, user_id=user_id, now=now)
                echo(
                    f"{user_id} chroma model={embedder.model_version} projected={result.projected}"
                    f" dropped={len(result.dropped_collections)} refs_removed={result.removed_refs}"
                )
            else:
                count = rebuild_user(engine, vectors, embedder, user_id=user_id, now=now)
                echo(f"{user_id} chroma model={embedder.model_version} projected={count}")
    finally:
        engine.dispose()
    return 0


def run(argv: Sequence[str], echo: Callable[[str], None] = print) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-admin", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    backfill = commands.add_parser("backfill", help="rebuild a derived store from PostgreSQL")
    backfill.add_argument("--store", choices=["neo4j", "chroma"], required=True)
    backfill.add_argument(
        "--reembed", action="store_true", help="chroma: re-embed with the current model"
    )
    backfill.add_argument("--user", action="append", default=[], help="a user ID (repeatable)")
    args = parser.parse_args(list(argv))
    if args.reembed and args.store != "chroma":
        parser.error("--reembed applies to --store chroma")
    settings = get_settings()
    users = _users(settings, args.user)
    if args.store == "neo4j":
        return _backfill_neo4j(settings, users, echo)
    return _backfill_chroma(settings, users, args.reembed, echo)


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    return run(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
