"""Demo-data mode (MVP1 11): load a generated world into a demo user, reset it, and grant the
internal evaluator role. Offline: the world's calendars are served by the mock Google provider
in-process, the model is the configured gateway (the stub by default), and nothing leaves the
machine.

    uv run --package autonoetic-eval python -m autonoetic_eval.demo load datasets/worlds/dev-01
    uv run --package autonoetic-eval python -m autonoetic_eval.demo reset datasets/worlds/dev-01
    uv run --package autonoetic-eval python -m autonoetic_eval.demo grant-evaluator EMAIL
    uv run --package autonoetic-eval python -m autonoetic_eval.demo status

* ``load`` registers the world's persona as a synthetic user (``<persona>+demo@<domain>``) and
  replays its whole timeline through the real API and workers, on the world's own simulated
  dates. The account is recorded in ``demo_accounts``, so the web app shows a "Demo data"
  banner. Polling is switched off afterwards: the mock provider is gone once ``load`` ends.
* ``reset`` removes everything the demo user has (rows, vectors, stored files), keeping only
  the account itself (user, profile, sign-in, consents, sessions, roles) and its append-only
  audit log, then replays the world again into the same account. The state digest must match.
* ``grant-evaluator`` gives a synthetic user the ``evaluator`` role (the evaluation view).
  Real accounts can't hold it in MVP 1.

Uses the owner login (``AUTONOETIC_OWNER_DATABASE_URL``) for the operator steps: purge, the
demo record and roles. Synthetic accounts only: a real account is refused before anything runs.
"""

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings, get_settings
from autonoetic.db.engine import make_engine
from autonoetic.ingestion.objects import ObjectStore
from autonoetic.llm_gateway import build_gateway
from autonoetic.projection.embeddings import Embedder, embedder_from
from autonoetic.projection.vector_store import ChromaVectorStore, VectorStore, chunk_collection
from autonoetic_mock_providers import MockServer, MockState
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from autonoetic_eval.harness.replay import PASSWORD, WorldReplay
from autonoetic_eval.harness.stack import Engines, Stack

DEMO_TAG = "demo"
# What a reset keeps: the account itself and its append-only audit trail.
KEEP = frozenset(
    {
        "users",
        "user_profiles",
        "auth_identities",
        "consents",
        "sessions",
        "audit_log",
        "user_roles",
        "demo_accounts",
    }
)
OPERATOR = "autonoetic_eval.demo"


class DemoError(RuntimeError):
    """The demo can't be loaded or reset as asked."""


@dataclass(frozen=True)
class DemoAccount:
    user_id: UUID
    email: str
    password: str
    world_id: str
    digest: str
    steps: dict[str, int]
    resets: int


def _embedder(settings: Settings) -> Embedder:
    return embedder_from(settings)


@contextmanager
def demo_stack(
    world: Path, settings: Settings, *, objects_root: Path, engines: Engines | None = None
) -> Iterator[Stack]:
    """The real API, workers, database and Chroma, with the world's mock provider."""
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    resolved = engines or Engines(
        app=make_engine(settings.database_url),
        sync=make_engine(settings.sync_database_url),
        relay=make_engine(settings.relay_database_url),
    )
    with MockServer(MockState.from_world(world)) as mock:
        stack = Stack(
            engines=resolved,
            objects_root=objects_root,
            vectors=ChromaVectorStore(settings.chroma_url),
            embedder=_embedder(settings),
            gateway=build_gateway(settings, clock=clock, engine=resolved.app),
            clock=clock,
            mock=mock,
        )
        try:
            yield stack
        finally:
            stack.close()


class DemoReplay(WorldReplay):
    def resume(self, user_id: UUID) -> UUID:
        """Replay into an existing account (reset) instead of registering a new one."""
        self.stack.move_to(datetime.fromisoformat(self.timeline[0]["at"]))
        self.user_id = user_id
        self._sign_in()
        return user_id


def _account(owner: Engine, world_id: str) -> tuple[UUID, str, int] | None:
    with owner.connect() as conn:
        row = conn.execute(
            text(
                "SELECT d.user_id, u.data_class, d.resets FROM demo_accounts d"
                " JOIN users u ON u.id = d.user_id WHERE d.world_id = :w"
            ),
            {"w": world_id},
        ).first()
    return (row[0], row[1], row[2]) if row else None


def _replay(
    world: Path, stack: Stack, owner: Engine, *, user_id: UUID | None, resets: int
) -> DemoAccount:
    replay = DemoReplay(world, stack, tag=DEMO_TAG)
    try:
        uid = replay.resume(user_id) if user_id else replay.start()
        steps: dict[str, int] = {}
        for step in replay.timeline:
            outcome = replay.apply(step).outcome
            steps[outcome] = steps.get(outcome, 0) + 1
        digest = replay.digest()
    finally:
        replay.client.close()
    now = stack.clock.now()
    with owner.begin() as conn:
        # Offline: the mock provider stops with this command, so nothing polls Google later.
        conn.execute(text("DELETE FROM sync_schedule WHERE user_id = :u"), {"u": uid})
        conn.execute(
            text(
                "INSERT INTO demo_accounts (user_id, world_id, loaded_at, state_digest, resets)"
                " VALUES (:u, :w, :t, :d, :r) ON CONFLICT (user_id) DO UPDATE SET"
                " loaded_at = :t, state_digest = :d, resets = :r"
            ),
            {"u": uid, "w": replay.world_id, "t": now, "d": digest, "r": resets},
        )
    return DemoAccount(uid, replay.email, PASSWORD, replay.world_id, digest, steps, resets)


def load(world: Path, stack: Stack, owner: Engine) -> DemoAccount:
    world_id = DemoReplay(world, stack, tag=DEMO_TAG).world_id
    if _account(owner, world_id) is not None:
        raise DemoError(f"{world_id} is already loaded; use reset to start it again")
    return _replay(world, stack, owner, user_id=None, resets=0)


def _purge_order(owner: Engine) -> list[str]:
    """Every table with a user_id column except KEEP, children before parents."""
    with owner.connect() as conn:
        # public and the separate secrets schema (encrypted OAuth tokens); names as regclass
        # prints them, so they match the foreign-key query below.
        tables = {
            r[1] if r[0] == "public" else f"{r[0]}.{r[1]}"
            for r in conn.execute(
                text(
                    "SELECT c.table_schema, c.table_name FROM information_schema.columns c"
                    " JOIN information_schema.tables t ON t.table_name = c.table_name"
                    " AND t.table_schema = c.table_schema"
                    " WHERE c.table_schema IN ('public', 'secrets') AND c.column_name = 'user_id'"
                    " AND t.table_type = 'BASE TABLE'"
                )
            )
        } - KEEP
        edges = conn.execute(
            text(
                "SELECT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint"
                " WHERE contype = 'f' AND conrelid <> confrelid"
            )
        ).all()
    parents: dict[str, set[str]] = {t: set() for t in tables}
    for child, parent in edges:
        if child in tables and parent in tables:
            parents[child].add(parent)
    order: list[str] = []
    remaining = set(tables)
    while remaining:
        # A table goes once no remaining table depends on it.
        ready = sorted(t for t in remaining if not any(t in parents[o] for o in remaining - {t}))
        if not ready:  # a cycle: the purge retries whatever a cycle blocks
            ready = sorted(remaining)
        order.extend(ready)
        remaining -= set(ready)
    return order


def _cycle_links(owner: Engine, tables: set[str]) -> list[tuple[str, str, tuple[str, ...]]]:
    """The foreign keys that close a reference cycle between two of ``tables``, as (table,
    parent, columns) with every column but ``user_id`` nullable: setting those columns to NULL
    for the user breaks the cycle, so the purge can delete in order. MVP 1's tables had none;
    v1's suggestion candidates, timing decisions and suggestions (MVP 3) point round in one,
    and a later cycle is found the same way."""
    with owner.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.conrelid::regclass::text, c.confrelid::regclass::text,"
                " array_agg(a.attname::text ORDER BY a.attname),"
                " bool_and(NOT a.attnotnull OR a.attname = 'user_id')"
                " FROM pg_constraint c"
                " JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)"
                " WHERE c.contype = 'f' AND c.conrelid <> c.confrelid"
                " GROUP BY c.oid, c.conrelid, c.confrelid"
            )
        ).all()
    edges = [
        (child, parent, cols, nullable)
        for child, parent, cols, nullable in rows
        if child in tables and parent in tables
    ]
    parents: dict[str, set[str]] = {t: set() for t in tables}
    for child, parent, _, _ in edges:
        parents[child].add(parent)

    def reaches(start: str, goal: str) -> bool:
        seen, stack = set(), [start]
        while stack:
            table = stack.pop()
            if table == goal:
                return True
            if table not in seen:
                seen.add(table)
                stack.extend(parents[table])
        return False

    links = {
        (child, parent, tuple(c for c in cols if c != "user_id"))
        for child, parent, cols, nullable in edges
        if nullable and reaches(parent, child)
    }
    return sorted(links)


def purge(
    owner: Engine, vectors: VectorStore, objects: ObjectStore, user_id: UUID, *, model_version: str
) -> dict[str, int]:
    """Remove a synthetic user's data from PostgreSQL, Chroma and the object store."""
    with owner.connect() as conn:
        data_class = conn.execute(
            text("SELECT data_class FROM users WHERE id = :u"), {"u": user_id}
        ).scalar_one()
        if data_class != "synthetic":
            raise DemoError("only a synthetic account can be purged")
        keys = [
            r[0]
            for r in conn.execute(
                text("SELECT object_key FROM artifacts WHERE user_id = :u"), {"u": user_id}
            )
        ]
        collections = {
            r[0]
            for r in conn.execute(
                text("SELECT DISTINCT collection FROM embedding_refs WHERE user_id = :u"),
                {"u": user_id},
            )
        }
    removed: dict[str, int] = {}
    order = _purge_order(owner)
    links = _cycle_links(owner, set(order))
    with owner.begin() as conn:
        # Break each reference cycle: clear the nullable links that close it. A link a CHECK
        # keeps set is left; the other link of its cycle breaks it.
        for table, _, columns in links:
            assignments = ", ".join(f"{c} = NULL" for c in columns)
            try:
                with conn.begin_nested():
                    conn.execute(
                        text(f"UPDATE {table} SET {assignments} WHERE user_id = :u"),  # noqa: S608 - catalog names
                        {"u": user_id},
                    )
            except IntegrityError:
                continue
        # Dependency order first; a delete that still hits a foreign key (a cycle) is rolled
        # back to its savepoint and tried again on the next pass.
        remaining = list(order)
        while remaining:
            blocked = []
            for table in remaining:
                where = "user_id = :u"
                if table == "sources":
                    where += " AND source_type <> 'upload'"  # the account's upload source stays
                try:
                    with conn.begin_nested():
                        count = conn.execute(
                            text(f"DELETE FROM {table} WHERE {where}"),  # noqa: S608 - catalog names
                            {"u": user_id},
                        ).rowcount
                except IntegrityError:
                    blocked.append(table)
                    continue
                if count:
                    removed[table] = count
            if len(blocked) == len(remaining):
                raise DemoError(f"could not purge: {', '.join(blocked)} still referenced")
            remaining = blocked
    for collection in sorted(collections | {chunk_collection(user_id, model_version)}):
        vectors.drop(collection)  # a collection that never existed is already gone
    for key in keys:
        if objects.exists(key):
            objects.delete(key)
    removed["objects"] = len(keys)
    removed["collections"] = len(collections)
    return removed


def reset(world: Path, stack: Stack, owner: Engine) -> DemoAccount:
    world_id = DemoReplay(world, stack, tag=DEMO_TAG).world_id
    account = _account(owner, world_id)
    if account is None:
        raise DemoError(f"{world_id} is not loaded; use load first")
    user_id, data_class, resets = account
    if data_class != "synthetic":
        raise DemoError("only a synthetic account can be reset")
    purge(owner, stack.vectors, stack.objects, user_id, model_version=stack.embedder.model_version)
    return _replay(world, stack, owner, user_id=user_id, resets=resets + 1)


def grant_evaluator(owner: Engine, email: str, now: datetime) -> UUID:
    with owner.begin() as conn:
        row = conn.execute(
            text("SELECT id, data_class FROM users WHERE email = :e"), {"e": email}
        ).first()
        if row is None:
            raise DemoError(f"no account {email}")
        if row[1] != "synthetic":
            raise DemoError("in MVP 1 only a synthetic account can be an evaluator")
        conn.execute(
            text(
                "INSERT INTO user_roles (user_id, role, granted_at, granted_by)"
                " VALUES (:u, 'evaluator', :t, :b) ON CONFLICT DO NOTHING"
            ),
            {"u": row[0], "t": now, "b": OPERATOR},
        )
    return UUID(str(row[0]))


def status(owner: Engine) -> list[tuple[str, str, datetime, int]]:
    with owner.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT d.world_id, u.email, d.loaded_at, d.resets FROM demo_accounts d"
                " JOIN users u ON u.id = d.user_id ORDER BY d.world_id"
            )
        ).all()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-demo")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("load", "reset"):
        sub = commands.add_parser(name)
        sub.add_argument("world", type=Path, help="a built world, e.g. datasets/worlds/dev-01")
        sub.add_argument(
            "--objects-root", type=Path, default=None, help="the API's object store root"
        )
    grant = commands.add_parser("grant-evaluator")
    grant.add_argument("email")
    commands.add_parser("status")
    args = parser.parse_args(argv)

    settings = get_settings()
    owner = make_engine(settings.owner_database_url)
    if args.command == "grant-evaluator":
        grant_evaluator(owner, args.email, datetime.now(UTC))
        print(f"{args.email} can open the evaluation view.")
        return 0
    if args.command == "status":
        for world_id, email, loaded_at, resets in status(owner):
            print(f"{world_id}: {email} · loaded {loaded_at:%Y-%m-%d %H:%M} · resets {resets}")
        return 0
    root = args.objects_root or Path(settings.object_store_root)
    root.mkdir(parents=True, exist_ok=True)
    with demo_stack(args.world, settings, objects_root=root) as stack:
        try:
            account = (load if args.command == "load" else reset)(args.world, stack, owner)
        except DemoError as exc:
            print(f"error: {exc}")
            return 2
    print(f"{account.world_id} loaded into {account.email} (password: {account.password})")
    print(f"steps: {account.steps} · digest {account.digest[:19]} · resets {account.resets}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
