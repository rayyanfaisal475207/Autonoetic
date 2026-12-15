"""The identity replay and the E04 adapter against PostgreSQL and Chroma (MVP2 1, R3).

DEV-01 is replayed through the product up to a day after its Drive connection (documents,
the calendar, Gmail's first sync and the Drive pick, with scripted extraction), then the gold
mentions are read from the identity tables. The full model-free E04 run over every DEV world is
``python -m autonoetic_eval.mvp2.e04`` (its numbers are in eval/reports/mvp2-e04-model-free).
"""

import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from autonoetic.db.engine import tenant_transaction
from autonoetic.identity.merge import merge_entities, unmerge_entity
from sqlalchemy import text

from autonoetic_eval.adapters.identity import IdentityRead, read_identity
from autonoetic_eval.harness.database import Database
from autonoetic_eval.mvp2.identity_replay import IdentityReplay, identity_stack
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import identity

pytestmark = pytest.mark.integration


class Replayed:
    def __init__(self, world: Mvp2World, replay: IdentityReplay, read: IdentityRead) -> None:
        self.world, self.replay, self.read = world, replay, read
        self.rows = identity.gold(world)

    def merged(self, row: dict[str, Any]) -> bool:
        clusters = self.read.clusters
        a, b = row["a"]["mention_id"], row["b"]["mention_id"]
        return a in clusters and b in clusters and clusters[a] == clusters[b]


@pytest.fixture(scope="module")
def replayed(
    dev01: Path, database: Database, chroma_url: str, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Replayed]:
    world = Mvp2World.load(dev01)
    root = tmp_path_factory.mktemp("identity-objects")
    with identity_stack(dev01, database, chroma_url, root) as stack:
        replay = IdentityReplay(dev01, stack, tag=uuid.uuid4().hex[:8])
        replay.run(until=world.drive_connect_at + timedelta(days=1))
        yield Replayed(world, replay, replay.identity(identity.gold(world)))


def test_the_replay_connects_gmail_and_drive_through_the_api(replayed: Replayed) -> None:
    outcomes = {r.kind: r.outcome for r in replayed.replay.results}
    assert outcomes["connect_calendar"] == "connected"
    assert outcomes["connect_gmail"] == "connected"
    assert outcomes["connect_drive"] == "connected"
    assert not [r for r in replayed.replay.results if r.outcome.startswith("rejected")]
    assert replayed.replay.gmail_source is not None
    assert len(replayed.replay.drive_sources) == len(replayed.world.picked)


def test_every_mention_the_app_has_seen_is_found_in_the_identity_tables(
    replayed: Replayed,
) -> None:
    read = replayed.read
    assert read.clusters, "no gold mention was found"
    # A mention is missing only because its item isn't stored yet (it arrives later in the
    # world), never because resolution skipped a stored item.
    assert set(read.missing.values()) <= {"no_item"}
    kinds = {
        m["kind"]
        for row in replayed.rows
        for m in (row["a"], row["b"])
        if m["mention_id"] in read.clusters
    }
    assert {"email_header", "calendar_attendee", "drive_owner", "document"} <= kinds
    tables = read.tables
    assert tables["aliases_by_origin"]["observation"] > 0
    assert tables["aliases_by_origin"]["extraction"] > 0


def test_the_hard_rules_hold_on_the_gold(replayed: Replayed) -> None:
    for row in replayed.rows:
        if row["reason"] in ("name_collision", "role_mailbox", "different_person"):
            assert not replayed.merged(row), row["pair_id"]  # never merged on a name or mailbox
        if replayed.merged(row):
            assert row["same"], row["pair_id"]


def test_the_same_exact_address_is_one_person_and_bands_follow_the_clusters(
    replayed: Replayed,
) -> None:
    read = replayed.read
    exact = [
        row
        for row in replayed.rows
        if row["a"].get("email")
        and row["a"].get("email") == row["b"].get("email")
        and row["a"]["mention_id"] in read.clusters
        and row["b"]["mention_id"] in read.clusters
    ]
    assert exact
    for row in exact:
        assert replayed.merged(row), row["pair_id"]
        assert read.bands[row["pair_id"]] == "merge"
    for pair_id, band in read.bands.items():
        row = next(r for r in replayed.rows if r["pair_id"] == pair_id)
        assert (band == "merge") == replayed.merged(row)


def test_clusters_follow_redirects(replayed: Replayed) -> None:
    """A merge made after the replay moves the merged person's mentions into the kept cluster;
    reading again after the unmerge gives the clusters back exactly."""
    replay, read = replayed.replay, replayed.read
    assert replay.user_id is not None
    found = {m: e for m, e in read.entity_of.items() if read.clusters[m] == e}
    now = replay.stack.clock.now()
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        people = session.execute(
            text(
                "SELECT id FROM entities WHERE id = ANY(CAST(:ids AS uuid[]))"
                " AND entity_type = 'person' AND status = 'active' AND NOT is_self ORDER BY id"
            ),
            {"ids": sorted(set(found.values()))},
        ).all()
        keep, gone = (str(r[0]) for r in people[:2])
        merge_entities(session, replay.user_id, UUID(keep), UUID(gone), now,
                       actor="user", reason="USER_MERGE")  # fmt: skip
    merged = replay.identity(replayed.rows)
    moved = [m for m, e in found.items() if e == gone]
    assert moved and all(merged.clusters[m] == keep for m in moved)
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        unmerge_entity(session, replay.user_id, UUID(gone), now, actor="user")
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        again = read_identity(session, replayed.rows, replay.items)
    assert again.clusters == read.clusters
