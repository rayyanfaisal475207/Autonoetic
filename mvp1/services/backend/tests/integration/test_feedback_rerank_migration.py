"""Migration 0036_feedback_rerank on an existing database (MVP2 10).

A fresh database is migrated to the revision before 0036 (read from the script, so it follows
whatever the chain becomes), given a user with stored feedback and a Chroma reconciliation run,
then upgraded: the existing rows are untouched, the four tables exist with RLS, the
reconciliation runs accept the ``feedback`` store, and the tables' checks hold.
"""

import secrets
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, make_url, pool, text
from sqlalchemy.exc import IntegrityError

from autonoetic.db.bootstrap import alembic_config

pytestmark = pytest.mark.integration

REVISION = "0036_feedback_rerank"
TABLES = (
    "explanation_trust",
    "query_signature_examples",
    "query_signatures",
    "retrieval_feedback_weights",
)


@pytest.fixture
def owner_url(server_owner_url: str) -> Iterator[str]:
    name = f"autonoetic_mig_{secrets.token_hex(4)}"
    admin = create_engine(server_owner_url, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield make_url(server_owner_url).set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def test_feedback_tables_arrive_with_rls_and_existing_rows_survive(owner_url: str) -> None:
    config = alembic_config(owner_url)
    before_rev = ScriptDirectory.from_config(config).get_revision(REVISION).down_revision
    assert isinstance(before_rev, str)
    command.upgrade(config, before_rev)
    engine = create_engine(owner_url, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            user = conn.execute(
                text(
                    "INSERT INTO users (id, email, display_name, data_class, created_at) VALUES"
                    " (gen_random_uuid(), 'me@example.edu', 'Ali Khan', 'synthetic', now())"
                    " RETURNING id"
                )
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO feedback_events (id, user_id, client_event_id, target_type,"
                    " target_id, citation_ref, feedback_type, handler_status, response,"
                    " created_at) VALUES (gen_random_uuid(), :u, 'k', 'citation',"
                    " gen_random_uuid(), gen_random_uuid(), 'not_relevant', 'pending',"
                    " '{}'::jsonb, now())"
                ),
                {"u": user},
            )
            conn.execute(
                text(
                    "INSERT INTO reconciliation_runs (id, user_id, store, started_at)"
                    " VALUES (gen_random_uuid(), :u, 'chroma', now())"
                ),
                {"u": user},
            )

        command.upgrade(config, REVISION)

        with engine.begin() as conn:
            # The stored event keeps its values and is numbered (insertion order).
            assert conn.execute(text("SELECT client_event_id, seq FROM feedback_events")).all() == [
                ("k", 1)
            ]
            assert conn.execute(text("SELECT store FROM reconciliation_runs")).scalars().all() == [
                "chroma"
            ]
            rls = dict(
                conn.execute(
                    text(
                        "SELECT relname, relrowsecurity FROM pg_class"
                        " WHERE relname = ANY(:t) AND relkind = 'r'"
                    ),
                    {"t": list(TABLES)},
                ).all()
            )
            assert rls == dict.fromkeys(TABLES, True)
            conn.execute(
                text(
                    "INSERT INTO reconciliation_runs (id, user_id, store, started_at)"
                    " VALUES (gen_random_uuid(), :u, 'feedback', now())"
                ),
                {"u": user},
            )
        for statement in (
            "INSERT INTO reconciliation_runs (id, user_id, store, started_at)"
            " VALUES (gen_random_uuid(), :u, 'elsewhere', now())",
            # A weight with no rating is never stored...
            "INSERT INTO query_signatures (id, user_id, model_version, centroid, example_count,"
            " created_at, updated_at) VALUES ('00000000-0000-0000-0000-000000000001', :u, 'm',"
            " ARRAY[1.0], 1, now(), now());"
            " INSERT INTO retrieval_feedback_weights (user_id, signature_id, scope, item_key,"
            " pos, neg, updated_at) VALUES (:u, '00000000-0000-0000-0000-000000000001', 'item',"
            " 'item:x', 0, 0, now())",
            # ...and a trust week starts on a Monday.
            "INSERT INTO explanation_trust (user_id, explanation_type, week, yes, partial, no,"
            " updated_at) VALUES (:u, 'answer', DATE '2026-12-08', 1, 0, 0, now())",
        ):
            with pytest.raises(IntegrityError), engine.begin() as conn:
                for part in statement.split(";"):
                    conn.execute(text(part), {"u": user})

        command.upgrade(config, "head")
    finally:
        engine.dispose()
