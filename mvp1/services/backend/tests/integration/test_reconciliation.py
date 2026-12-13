"""Nightly reconciliation (REQ-4.8-10; MVP2 3): per user, per store, with a drift metric
recorded in ``reconciliation_runs`` and the deleted-data orphans the alert reads."""

from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from prometheus_client import REGISTRY
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.service import upload_document
from autonoetic.projection.nightly import (
    NightlySchedule,
    SyncUserDirectory,
    nightly_reconcilers,
    reconcile_nightly,
)
from autonoetic.projection.reconcile import latest_drift
from tests import docs_fixtures as f
from tests.integration.helpers import START, Database, Tenant, make_tenant, owner_rows
from tests.integration.test_pipeline import SYLLABUS_V1, Pipeline

pytestmark = pytest.mark.integration


@pytest.fixture
def pipe(database: Database, chroma_url: str, tmp_path: Path) -> Pipeline:
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
    return Pipeline(database, chroma_url, tmp_path / "objects")


def _sample(name: str, store: str) -> float:
    return REGISTRY.get_sample_value(name, {"store": store}) or 0.0


def _runs_over_alert() -> float:
    """Chroma runs whose drift was above 0.5%: what the ReconciliationDrift alert counts."""
    within = REGISTRY.get_sample_value(
        "autonoetic_reconciliation_drift_ratio_bucket", {"store": "chroma", "le": "0.005"}
    )
    return _sample("autonoetic_reconciliation_drift_ratio_count", "chroma") - (within or 0.0)


def _nightly(pipe: Pipeline, user_id: UUID, hours: int = 0) -> dict[str, object]:
    reconcilers = nightly_reconcilers(pipe.db.sync, pipe.vectors, pipe.embedder)
    return dict(
        reconcile_nightly(
            pipe.db.sync, reconcilers, user_id=user_id, now=START + timedelta(hours=hours)
        )
    )


def _upload(pipe: Pipeline, tenant: Tenant, name: str) -> UUID:
    item = upload_document(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        f.pdf_lines([*SYLLABUS_V1 * 3, [f"File {name}."]]),
        name,
        now=START,
    )
    pipe.drain()
    return item.item_id


def test_nightly_run_records_drift_per_store_and_runs_once_a_night(pipe: Pipeline) -> None:
    drifted = make_tenant(pipe.db.app, START, label="nightly-a")
    clean = make_tenant(pipe.db.app, START, label="nightly-b")
    _upload(pipe, drifted, "a.pdf")
    _upload(pipe, clean, "b.pdf")
    collection = pipe.collection(drifted)
    ids = sorted(pipe.vectors.list_ids(collection))
    pipe.vectors.delete(collection, ids[:1])  # one vector lost
    runs_before = (
        REGISTRY.get_sample_value(
            "autonoetic_reconciliation_runs_total", {"store": "chroma", "outcome": "succeeded"}
        )
        or 0.0
    )
    over_before = _runs_over_alert()

    first = _nightly(pipe, drifted.user_id)["chroma"]
    assert first is not None and (first.checked, first.missing) == (len(ids), 1)
    assert first.drift == pytest.approx(1 / len(ids))
    assert _nightly(pipe, clean.user_id)["chroma"].drift == 0.0  # type: ignore[union-attr]
    with tenant_transaction(pipe.db.sync, drifted.user_id) as session:
        assert latest_drift(session, "chroma") == pytest.approx(1 / len(ids))
        assert latest_drift(session, "neo4j") is None

    # The same night again (a scheduler restart, a redelivered task): skipped.
    assert _nightly(pipe, drifted.user_id, hours=3) == {"chroma": None}
    # The next night: repaired, so no drift.
    assert _nightly(pipe, drifted.user_id, hours=24)["chroma"].drift == 0.0  # type: ignore[union-attr]
    rows = owner_rows(
        pipe.db,
        "SELECT store, checked, missing FROM reconciliation_runs WHERE user_id = :u"
        " ORDER BY started_at",
        u=drifted.user_id,
    )
    assert [tuple(r) for r in rows] == [("chroma", len(ids), 1), ("chroma", len(ids), 0)]
    assert (
        REGISTRY.get_sample_value(
            "autonoetic_reconciliation_runs_total", {"store": "chroma", "outcome": "succeeded"}
        )
        == runs_before + 3
    )
    # Only the drifted run is above the 0.5% bucket the alert reads.
    over_after = _runs_over_alert()
    assert over_after - over_before == 1


def test_orphans_of_deleted_data_are_counted_and_excluded_items_are_not(pipe: Pipeline) -> None:
    tenant = make_tenant(pipe.db.app, START, label="nightly-orphans")
    kept = _upload(pipe, tenant, "kept.pdf")
    excluded = _upload(pipe, tenant, "excluded.pdf")
    deleted = _upload(pipe, tenant, "deleted.pdf")
    collection = pipe.collection(tenant)
    residue = pipe.vectors.get(collection, sorted(pipe.vectors.list_ids(collection)))
    deleted_vectors = {i: v for i, v in residue.items() if v[1]["source_item_id"] == str(deleted)}
    request_document_deletion(pipe.db.app, pipe.ctx(tenant), deleted, now=START)
    pipe.drain()  # the coordinator removes the vectors, objects and chunks
    assert not pipe.vectors.list_ids(collection) & deleted_vectors.keys()
    # Residue deletion should have removed: put one vector back.
    vector_id, (vector, meta) = next(iter(sorted(deleted_vectors.items())))
    pipe.vectors.upsert(collection, [vector_id], [vector], [meta])
    with pipe.db.owner.begin() as conn:  # Stop and Exclude, as the disconnect flow sets it
        conn.execute(
            text("UPDATE source_items SET status = 'excluded' WHERE id = :i"), {"i": excluded}
        )
    excluded_vectors = sum(1 for _, m in residue.values() if m["source_item_id"] == str(excluded))
    before = _sample("autonoetic_reconciliation_deleted_orphans_total", "chroma")

    result = _nightly(pipe, tenant.user_id)["chroma"]

    assert result is not None
    assert (result.orphaned, result.deleted_orphans) == (excluded_vectors + 1, 1)
    assert _sample("autonoetic_reconciliation_deleted_orphans_total", "chroma") == before + 1
    remaining = pipe.vectors.get(collection, sorted(pipe.vectors.list_ids(collection)))
    assert {m["source_item_id"] for _, m in remaining.values()} == {str(kept)}


def test_the_sync_role_lists_active_users_and_the_api_role_cannot(database: Database) -> None:
    a = make_tenant(database.app, START, label="dir-a")
    b = make_tenant(database.app, START, label="dir-b")
    gone = make_tenant(database.app, START, label="dir-gone")
    with database.owner.begin() as conn:
        conn.execute(text("UPDATE users SET status = 'deleted' WHERE id = :u"), {"u": gone.user_id})
    listed = SyncUserDirectory(database.sync).user_ids()
    assert {a.user_id, b.user_id} <= set(listed) and gone.user_id not in listed
    assert listed == sorted(listed)
    with database.sync.connect() as conn:  # RLS still hides the table itself
        assert list(conn.execute(text("SELECT id FROM users"))) == []
    for function in (
        "sync_user_ids()",
        "projection_pending_users('neo4j', 10)",
        "projection_backlog('neo4j')",
    ):
        with database.app.connect() as conn, pytest.raises(ProgrammingError):
            conn.execute(text(f"SELECT {function}"))  # API login: permission denied

    with database.owner.begin() as conn:  # one pending graph row for a
        conn.execute(
            text(
                "INSERT INTO projection_status (user_id, store, item_kind, item_type,"
                " canonical_id, row_version, fingerprint, state, updated_at) VALUES (:u, 'neo4j',"
                " 'node', 'Person', gen_random_uuid(), 1, repeat('0', 64), 'pending', now())"
            ),
            {"u": a.user_id},
        )
    with database.sync.connect() as conn:
        pending = list(conn.scalars(text("SELECT projection_pending_users('neo4j', 1000)")))
        backlog = conn.scalar(text("SELECT projection_backlog('neo4j')"))
    assert a.user_id in pending and b.user_id not in pending
    assert backlog is not None and backlog >= 1
    with database.owner.begin() as conn:
        conn.execute(text("DELETE FROM projection_status WHERE user_id = :u"), {"u": a.user_id})

    sent: list[UUID] = []
    schedule = NightlySchedule(SyncUserDirectory(database.sync), sent.append, hour_utc=2)
    night = START.replace(hour=1)
    assert schedule.tick(night) == 0  # before the hour
    assert schedule.tick(night + timedelta(hours=1)) == len(listed)
    assert schedule.tick(night + timedelta(hours=5)) == 0  # once a night
    assert schedule.tick(night + timedelta(days=1, hours=1)) == len(listed)
    assert sent.count(a.user_id) == 2
