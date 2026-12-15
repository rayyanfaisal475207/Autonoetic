"""Migration 0034_agent_runs on existing run records (MVP2 8).

A fresh database is migrated to 0029, given MVP 1-shaped run records (a finished answer run with
its trace, and an extraction run still running), then upgraded: both rows keep every value, read
as pipeline runs (no role, mode, context or counters), and the running one can still be finished
exactly as the extraction worker finishes it.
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

COLUMNS = (
    "id, user_id, workflow, trigger, condition, config_version, status, termination_reason,"
    " steps, model_calls, tokens_in, tokens_out, limits, latency_ms, started_at, finished_at"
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


def test_existing_runs_survive_and_still_finish(owner_url: str) -> None:
    config = alembic_config(owner_url)
    # The revision just before 0034, whichever module's migration that is once merged.
    before = ScriptDirectory.from_config(config).get_revision("0034_agent_runs").down_revision
    assert isinstance(before, str)
    command.upgrade(config, before)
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
                    "INSERT INTO config_versions (id, content, content_hash, created_by,"
                    " created_at) VALUES ('cross_source_qa-0', '{}', 'h', 'system', now()),"
                    " ('memory_extraction-0', '{}', 'h', 'system', now())"
                )
            )
            answer, extraction = (
                conn.execute(
                    text(
                        "INSERT INTO agent_runs (id, user_id, workflow, trigger, config_version,"
                        " status, steps, model_calls, limits, started_at, finished_at) VALUES"
                        " (gen_random_uuid(), :u, :w, 'user', :c, :s, '[{\"name\": \"plan\"}]',"
                        " 2, '{\"k\": 10}', now(), :f) RETURNING id"
                    ),
                    {"u": user, "w": workflow, "c": f"{workflow}-0", "s": status, "f": finished},
                ).scalar_one()
                for workflow, status, finished in (
                    ("cross_source_qa", "succeeded", "2026-12-01T09:00:00Z"),
                    ("memory_extraction", "running", None),
                )
            )
            conn.execute(
                text(
                    "INSERT INTO decision_traces (run_id, user_id, trace, created_at)"
                    ' VALUES (:r, :u, \'{"condition": "C"}\', now())'
                ),
                {"r": answer, "u": user},
            )
            before = conn.execute(text(f"SELECT {COLUMNS} FROM agent_runs ORDER BY id")).all()

        command.upgrade(config, "head")

        with engine.begin() as conn:
            after = conn.execute(text(f"SELECT {COLUMNS} FROM agent_runs ORDER BY id")).all()
            new = conn.execute(
                text("SELECT role, mode, run_context, limits_used FROM agent_runs")
            ).all()
            # The extraction worker finishes its run as before.
            conn.execute(
                text(
                    "UPDATE agent_runs SET status = 'succeeded', finished_at = now(),"
                    " model_calls = 3 WHERE id = :r"
                ),
                {"r": extraction},
            )
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text("UPDATE agent_runs SET status = 'paused', finished_at = NULL WHERE id = :r"),
                {"r": answer},
            )
        with engine.connect() as conn:
            traces = conn.execute(text("SELECT count(*) FROM decision_traces")).scalar_one()
            constraints = set(
                conn.execute(
                    text(
                        "SELECT conname FROM pg_constraint"
                        " WHERE conrelid = 'agent_runs'::regclass AND contype = 'c'"
                    )
                ).scalars()
            )
    finally:
        engine.dispose()
    assert [tuple(r) for r in after] == [tuple(r) for r in before]  # nothing changed
    assert all(tuple(r) == (None, None, None, None) for r in new)
    assert traces == 1
    assert {"agent_runs_open_check", "agent_runs_agent_shape_check"} <= constraints
    assert "agent_runs_check" not in constraints  # replaced by agent_runs_open_check
