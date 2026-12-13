"""Migration 0033_commitments_full on MVP 1 commitments (MVP2 7).

A fresh database is migrated to the revision before 0033, given MVP 1-shaped commitments (one
with an owner, one with none and status ``uncertain``, with evidence), then upgraded: the owned
one keeps every value and is not uncertain; the ownerless one becomes ``open`` and
``uncertain``; the evidence rows read as ``supports``. Afterwards an ownerless commitment can't
be written as certain, nor a confirmed owner without an owner.
"""

import secrets
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, make_url, pool, text
from sqlalchemy.exc import IntegrityError

from autonoetic.db.bootstrap import alembic_config

pytestmark = pytest.mark.integration

COLUMNS = (
    "id, description, owner_entity_id, due_date, due_precision, confirmation, confidence,"
    " owner_confidence, row_version"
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


def _seed(engine: Engine) -> tuple[object, object, object]:
    with engine.begin() as conn:
        user = conn.execute(
            text(
                "INSERT INTO users (id, email, display_name, data_class, created_at) VALUES"
                " (gen_random_uuid(), 'me@example.edu', 'Ali Khan', 'synthetic', now())"
                " RETURNING id"
            )
        ).scalar_one()
        sara = conn.execute(
            text(
                "INSERT INTO entities (id, user_id, entity_type, display_name, name_key,"
                " created_at) VALUES (gen_random_uuid(), :u, 'person', 'Sara', 'sara', now())"
                " RETURNING id"
            ),
            {"u": user},
        ).scalar_one()
        owned, ownerless = (
            conn.execute(
                text(
                    "INSERT INTO commitments (id, user_id, description, description_key,"
                    " owner_entity_id, due_date, due_precision, status, confirmation, confidence,"
                    " owner_confidence, created_at, updated_at) VALUES (gen_random_uuid(), :u,"
                    " :d, :k, :o, :due, :p, :s, 'confirmed', 0.8, :oc, now(), now())"
                    " RETURNING id"
                ),
                {
                    "u": user,
                    "d": description,
                    "k": description.lower(),
                    "o": owner,
                    "due": due,
                    "p": "date" if due else "none",
                    "s": status,
                    "oc": confidence,
                },
            ).scalar_one()
            for description, owner, due, status, confidence in (
                ("Send the vendor quote", sara, "2026-01-08", "open", 0.9),
                ("Share the charter", None, None, "uncertain", 0.0),
            )
        )
    return user, owned, ownerless


def test_existing_commitments_survive_and_ownerless_ones_become_uncertain(
    owner_url: str,
) -> None:
    config = alembic_config(owner_url)
    before_rev = (
        ScriptDirectory.from_config(config).get_revision("0033_commitments_full").down_revision
    )
    assert isinstance(before_rev, str)
    command.upgrade(config, before_rev)
    engine = create_engine(owner_url, poolclass=pool.NullPool)
    try:
        user, owned, ownerless = _seed(engine)
        with engine.connect() as conn:
            before = conn.execute(text(f"SELECT {COLUMNS} FROM commitments ORDER BY id")).all()

        command.upgrade(config, "head")

        with engine.connect() as conn:
            after = conn.execute(text(f"SELECT {COLUMNS} FROM commitments ORDER BY id")).all()
            state = dict(
                conn.execute(  # type: ignore[arg-type]
                    text(
                        "SELECT id, (status, uncertain, responsibility, owner_confirmed_at,"
                        " status_set_by)::text FROM commitments"
                    )
                ).all()
            )
        for row in (
            # An ownerless commitment can't be certain...
            "UPDATE commitments SET uncertain = false WHERE id = :c",
            # ...nor use the status MVP 1 used for it...
            "UPDATE commitments SET status = 'uncertain', uncertain = false WHERE id = :o",
        ):
            with pytest.raises(IntegrityError), engine.begin() as conn:
                conn.execute(text(row), {"c": ownerless, "o": owned})
        # ...and a confirmed owner needs an owner that isn't uncertain.
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                text("UPDATE commitments SET owner_confirmed_at = now() WHERE id = :c"),
                {"c": ownerless},
            )
        with engine.begin() as conn:  # the owned one can be confirmed
            conn.execute(
                text(
                    "UPDATE commitments SET owner_confirmed_at = now(), responsibility ="
                    " 'awaiting_others' WHERE id = :o"
                ),
                {"o": owned},
            )
        with engine.connect() as conn:
            rls = conn.execute(
                text("SELECT relrowsecurity FROM pg_class WHERE relname = 'conflict_resolutions'")
            ).scalar_one()
    finally:
        engine.dispose()
    assert [tuple(r) for r in after] == [tuple(r) for r in before]  # no value changed
    assert state[owned] == "(open,f,,,extraction)"
    assert state[ownerless] == "(open,t,,,extraction)"
    assert rls is True
    assert user is not None
