"""Migration 0035_meeting_briefs (MVP2 8).

A fresh database is migrated to the revision before 0035 (whichever module's migration that is
once merged), given an MVP 2-shaped run record, then upgraded. The run keeps every value, the
``meeting_brief`` workflow is accepted, and the new tables enforce what ``MeetingBrief`` v1
needs: every item cited (checked again at commit), one live brief per event, ``outdated_at``
exactly when outdated, and append-only feedback.
"""

import secrets
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, create_engine, make_url, pool, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from autonoetic.db.bootstrap import alembic_config

pytestmark = pytest.mark.integration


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


def _seed(conn: Connection) -> dict[str, Any]:
    user = conn.execute(
        text(
            "INSERT INTO users (id, email, display_name, data_class, created_at) VALUES"
            " (gen_random_uuid(), 'me@example.edu', 'Ali Khan', 'synthetic', now()) RETURNING id"
        )
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO config_versions (id, content, content_hash, created_by, created_at)"
            " VALUES ('suggestion-0', '{}', 'h', 'system', now())"
        )
    )
    run = conn.execute(
        text(
            "INSERT INTO agent_runs (id, user_id, workflow, trigger, config_version, status,"
            " steps, model_calls, limits, started_at, finished_at) VALUES (gen_random_uuid(),"
            " :u, 'suggestion', 'system', 'suggestion-0', 'succeeded', '[]', 0, '{}', now(),"
            " now()) RETURNING id"
        ),
        {"u": user},
    ).scalar_one()
    project = conn.execute(
        text(
            "INSERT INTO entities (id, user_id, entity_type, display_name, name_key, created_at)"
            " VALUES (gen_random_uuid(), :u, 'project', 'StudySync', 'studysync', now())"
            " RETURNING id"
        ),
        {"u": user},
    ).scalar_one()
    return {"user": user, "run": run, "project": project}


def _brief(conn: Connection, ids: dict[str, Any], **extra: Any) -> Any:
    values = {"status": "generated", "outdated_at": None, "outdated_reason": None, **extra}
    return conn.execute(
        text(
            "INSERT INTO meeting_briefs (id, user_id, project_entity_id, status, generation_mode,"
            " trigger, window_start, generated_at, outdated_at, outdated_reason, agent_run_id,"
            " config_version, confidence) VALUES (gen_random_uuid(), :u, :p, :status,"
            " 'template', 'user', now() - interval '30 days', now() - interval '1 hour',"
            " :outdated_at, :outdated_reason, :r, 'meeting_brief-0',"
            ' \'{"evidence": 1, "entity": 1, "freshness": 1}\') RETURNING id'
        ),
        {"u": ids["user"], "p": ids["project"], "r": ids["run"], **values},
    ).scalar_one()


def _item(conn: Connection, ids: dict[str, Any], brief: Any, section: str, payload: str) -> Any:
    return conn.execute(
        text(
            "INSERT INTO brief_items (id, user_id, brief_id, section, ordinal, payload) VALUES"
            " (gen_random_uuid(), :u, :b, :s, (SELECT count(*) FROM brief_items WHERE"
            " brief_id = :b), CAST(:p AS jsonb)) RETURNING id"
        ),
        {"u": ids["user"], "b": brief, "s": section, "p": payload},
    ).scalar_one()


def test_meeting_briefs_tables_and_rules(owner_url: str) -> None:
    config = alembic_config(owner_url)
    before = ScriptDirectory.from_config(config).get_revision("0035_meeting_briefs").down_revision
    assert isinstance(before, str)
    command.upgrade(config, before)
    engine: Engine = create_engine(owner_url, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            ids = _seed(conn)
            old = conn.execute(
                text("SELECT row_to_json(r)::text FROM agent_runs r WHERE id = :r"),
                {"r": ids["run"]},
            ).scalar_one()
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(
                    text("UPDATE agent_runs SET workflow = 'meeting_brief' WHERE id = :r"),
                    {"r": ids["run"]},
                )
        command.upgrade(config, "0035_meeting_briefs")
        with engine.begin() as conn:
            # The existing run is untouched, and a brief run is now a valid workflow.
            assert (
                conn.execute(
                    text("SELECT row_to_json(r)::text FROM agent_runs r WHERE id = :r"),
                    {"r": ids["run"]},
                ).scalar_one()
                == old
            )
            conn.execute(
                text(
                    "INSERT INTO config_versions (id, content, content_hash, created_by,"
                    " created_at) VALUES ('meeting_brief-0', '{}', 'h', 'system', now())"
                )
            )
            ids["run"] = conn.execute(
                text(
                    "INSERT INTO agent_runs (id, user_id, workflow, trigger, config_version,"
                    " status, steps, model_calls, limits, started_at, finished_at) VALUES"
                    " (gen_random_uuid(), :u, 'meeting_brief', 'user', 'meeting_brief-0',"
                    " 'succeeded', '[]', 0, '{\"steps\": 12}', now(), now()) RETURNING id"
                ),
                {"u": ids["user"]},
            ).scalar_one()
            brief = _brief(conn, ids)
            cited = _item(conn, ids, brief, "deadlines", '{"subject": "Go-live"}')
            conn.execute(
                text(
                    "INSERT INTO brief_item_evidence (brief_item_id, user_id, brief_id,"
                    " evidence_kind, evidence_ref) VALUES (:i, :u, :b, 'fact_version',"
                    " gen_random_uuid())"
                ),
                {"i": cited, "u": ids["user"], "b": brief},
            )
            # A missing-evidence question is the one item that may cite nothing.
            _item(
                conn,
                ids,
                brief,
                "questions",
                '{"text": "Which project is this meeting about?", "reason": "missing_evidence"}',
            )

        # Every other item without evidence is refused when the transaction commits.
        with pytest.raises(DBAPIError, match="at least one evidence ID"):
            with engine.begin() as conn:
                _item(conn, ids, brief, "talking_points", '{"text": "Uncited"}')
        with pytest.raises(DBAPIError, match="at least one evidence ID"):
            with engine.begin() as conn:
                _item(conn, ids, brief, "questions", '{"text": "?", "reason": "conflict"}')

        with engine.begin() as conn:
            # One live brief per project-only brief: a second needs the first retired.
            with pytest.raises(IntegrityError), conn.begin_nested():
                _brief(conn, ids)
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(
                    text("UPDATE meeting_briefs SET status = 'outdated' WHERE id = :b"),
                    {"b": brief},
                )
            conn.execute(
                text(
                    "UPDATE meeting_briefs SET status = 'outdated', outdated_at = now(),"
                    " outdated_reason = 'changed' WHERE id = :b"
                ),
                {"b": brief},
            )
            newer = _brief(conn, ids)
            conn.execute(
                text("UPDATE meeting_briefs SET replaced_by = :n WHERE id = :b"),
                {"n": newer, "b": brief},
            )
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(
                    text("UPDATE meeting_briefs SET status = 'viewed' WHERE id = :n"),
                    {"n": newer},
                )
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(
                    text(
                        "INSERT INTO brief_feedback (id, user_id, brief_id, kind, section,"
                        " created_at) VALUES (gen_random_uuid(), :u, :b, 'section_usefulness',"
                        " 'participants', now())"
                    ),
                    {"u": ids["user"], "b": newer},
                )
            feedback = conn.execute(
                text(
                    "INSERT INTO brief_feedback (id, user_id, brief_id, kind, section, rating,"
                    " created_at) VALUES (gen_random_uuid(), :u, :b, 'section_usefulness',"
                    " 'participants', 4, now()) RETURNING id"
                ),
                {"u": ids["user"], "b": newer},
            ).scalar_one()
            with pytest.raises(DBAPIError, match="append-only"), conn.begin_nested():
                conn.execute(
                    text("UPDATE brief_feedback SET rating = 5 WHERE id = :f"), {"f": feedback}
                )
            # Deleting the project deletes its briefs, their items, evidence and feedback.
            conn.execute(text("DELETE FROM entities WHERE id = :p"), {"p": ids["project"]})
            left = conn.execute(
                text(
                    "SELECT (SELECT count(*) FROM meeting_briefs) + (SELECT count(*) FROM"
                    " brief_items) + (SELECT count(*) FROM brief_item_evidence) + (SELECT"
                    " count(*) FROM brief_feedback)"
                )
            ).scalar_one()
            assert left == 0
            # The brief run outlives its brief.
            assert (
                conn.execute(
                    text("SELECT workflow FROM agent_runs WHERE id = :r"), {"r": ids["run"]}
                ).scalar_one()
                == "meeting_brief"
            )
    finally:
        engine.dispose()
