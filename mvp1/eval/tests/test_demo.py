"""MVP1 11 done-when: the demo loads and resets offline (the mock provider, the stub model,
local PostgreSQL and Chroma)."""

import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from autonoetic.config import Settings
from autonoetic_worldgen.build import build_world
from sqlalchemy import text

from autonoetic_eval.demo import (
    DemoError,
    _cycle_links,
    _purge_order,
    demo_stack,
    grant_evaluator,
    load,
    reset,
    status,
)
from autonoetic_eval.harness.stack import Engines

pytestmark = pytest.mark.integration
DATASETS = Path(__file__).resolve().parents[2] / "datasets"


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("demo-world") / "dev-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", path / "spec")
    build_world(path)
    yield path


def count(database: Any, sql: str, **params: Any) -> int:
    with database.owner.connect() as conn:
        return int(conn.execute(text(sql), params).scalar_one())


def test_the_demo_loads_and_resets_offline(
    world: Path, database: Any, chroma_url: str, tmp_path: Path
) -> None:
    settings = Settings(environment="test", chroma_url=chroma_url)
    engines = Engines(app=database.app, sync=database.sync, relay=database.relay)
    objects = tmp_path / "objects"

    with demo_stack(world, settings, objects_root=objects, engines=engines) as stack:
        assert set(stack.gateway.routes[r].adapter for r in ("extraction", "answer")) == {"stub"}
        first = load(world, stack, database.owner)
        with pytest.raises(DemoError, match="already loaded"):
            load(world, stack, database.owner)
    uid = first.user_id
    assert first.email.endswith(".edu") and "+demo@" in first.email
    assert not {o for o in first.steps if o.startswith(("rejected", "unknown"))}, first.steps
    loaded = {
        "documents": count(database, "SELECT count(*) FROM source_items WHERE user_id = :u"
                           " AND item_kind = 'upload' AND status = 'active'", u=uid),
        "chunks": count(database, "SELECT count(*) FROM chunks WHERE user_id = :u", u=uid),
        "events": count(database, "SELECT count(*) FROM calendar_events WHERE user_id = :u", u=uid),
        "objects": sum(1 for p in objects.rglob("*") if p.is_file()),
    }  # fmt: skip
    assert loaded["documents"] > 0 and loaded["chunks"] > 0 and loaded["events"] > 0
    # Offline afterwards: nothing is scheduled to poll a provider that no longer runs.
    assert count(database, "SELECT count(*) FROM sync_schedule WHERE user_id = :u", u=uid) == 0
    audit_before = count(database, "SELECT count(*) FROM audit_log WHERE user_id = :u", u=uid)

    # The demo user plays with it: a conversation that a reset must remove.
    with database.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO chat_sessions (id, user_id, title, created_at)"
                " VALUES (gen_random_uuid(), :u, 'Playing', now())"
            ),
            {"u": uid},
        )

    with demo_stack(world, settings, objects_root=objects, engines=engines) as stack:
        second = reset(world, stack, database.owner)
    assert second.user_id == uid and second.resets == 1
    assert second.digest == first.digest  # the same state as a fresh load
    assert count(database, "SELECT count(*) FROM chat_sessions WHERE user_id = :u", u=uid) == 0
    assert count(database, "SELECT count(*) FROM users WHERE email = :e", e=first.email) == 1
    after = {
        "documents": count(database, "SELECT count(*) FROM source_items WHERE user_id = :u"
                           " AND item_kind = 'upload' AND status = 'active'", u=uid),
        "chunks": count(database, "SELECT count(*) FROM chunks WHERE user_id = :u", u=uid),
        "events": count(database, "SELECT count(*) FROM calendar_events WHERE user_id = :u", u=uid),
        "objects": sum(1 for p in objects.rglob("*") if p.is_file()),
    }  # fmt: skip
    assert after == loaded
    # The audit trail is append-only: a reset adds to it and removes nothing.
    assert (
        count(database, "SELECT count(*) FROM audit_log WHERE user_id = :u", u=uid) > audit_before
    )
    [(world_id, email, _, resets)] = [s for s in status(database.owner) if s[1] == first.email]
    assert (world_id, resets) == (first.world_id, 1)

    grant_evaluator(database.owner, first.email, datetime.now(UTC))
    grant_evaluator(database.owner, first.email, datetime.now(UTC))  # idempotent
    assert count(database, "SELECT count(*) FROM user_roles WHERE user_id = :u", u=uid) == 1
    with pytest.raises(DemoError, match="no account"):
        grant_evaluator(database.owner, "nobody@example.edu", datetime.now(UTC))


def test_every_reference_cycle_the_purge_meets_has_a_link_it_can_clear(database: Any) -> None:
    """M3-26: v1's suggestion candidates, timing decisions and suggestions point round in a
    cycle, and the purge could not reset the demo. Each cycle between the purged tables must
    close on a nullable link, which the purge clears first; a new cycle without one fails here,
    not in a reset.
    (Whether a CHECK keeps a link set is the demo test's to find: it purges real v1 rows.)"""
    tables = set(_purge_order(database.owner))
    links = _cycle_links(database.owner, tables)
    assert ("suggestion_candidates", "timing_decisions", ("delivery_of",)) in links
    with database.owner.connect() as conn:
        edges = {
            (child, parent)
            for child, parent in conn.execute(
                text(
                    "SELECT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint"
                    " WHERE contype = 'f' AND conrelid <> confrelid"
                )
            )
            if child in tables and parent in tables
        }
    # With the clearable links gone, no cycle is left: every table can be deleted in order.
    remaining = edges - {(child, parent) for child, parent, _ in links}
    left = set(tables)
    while left:
        ready = {t for t in left if not any(p == t and c in left for c, p in remaining)}
        assert ready, f"a reference cycle with no nullable link: {sorted(left)}"
        left -= ready
