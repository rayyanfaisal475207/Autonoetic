"""Migration 0029_identity on MVP 1 data (A20: expand, don't re-key).

A fresh database is migrated to 0028, given MVP 1-shaped rows (the user's own entity, a person
found in a document with an address, a project and an office mailbox), then upgraded: every
entity keeps its ID, row and references, and gets its name and address as aliases with the
document as provenance.
"""

import hashlib
import secrets
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from sqlalchemy import Connection, create_engine, make_url, pool, text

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


def _insert(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar_one()


def _mvp1_rows(conn: Connection) -> dict[str, Any]:
    user = _insert(
        conn,
        "INSERT INTO users (id, email, display_name, data_class, created_at) VALUES"
        " (gen_random_uuid(), 'me@example.edu', 'Ali Khan', 'synthetic', now()) RETURNING id",
    )
    source = _insert(
        conn,
        "INSERT INTO sources (id, user_id, source_type, provider_container_id, display_name,"
        " created_at) VALUES (gen_random_uuid(), :u, 'upload', 'uploads', 'Uploads', now())"
        " RETURNING id",
        u=user,
    )
    item = _insert(
        conn,
        "INSERT INTO source_items (id, user_id, source_id, provider_item_id, item_kind, title,"
        " first_seen_at, last_seen_at, origin_fingerprint, data_class) VALUES"
        " (gen_random_uuid(), :u, :s, 'doc-1', 'upload', 'Outline', now(), now(), 'fp',"
        " 'synthetic') RETURNING id",
        u=user,
        s=source,
    )
    version = _insert(
        conn,
        "INSERT INTO document_versions (id, user_id, source_item_id, version_no, content_hash,"
        " created_at, updated_at) VALUES (gen_random_uuid(), :u, :i, 1, 'h', now(), now())"
        " RETURNING id",
        u=user,
        i=item,
    )
    body = "Instructor: Dr. Ayesha Malik (ayesha.malik@example.edu)."
    chunk = _insert(
        conn,
        "INSERT INTO chunks (id, user_id, document_version_id, ordinal, text, char_start,"
        " char_end, token_count, text_hash) VALUES (gen_random_uuid(), :u, :v, 0, :t, 0, :n, 9,"
        " 'sha256:' || repeat('0', 64)) RETURNING id",
        u=user,
        v=version,
        t=body,
        n=len(body),
    )
    evidence = _insert(
        conn,
        "INSERT INTO evidence (id, user_id, source_item_id, document_version_id, chunk_id,"
        " span_start, span_end, doc_start, doc_end, excerpt_hash, evidence_time, observed_at,"
        " source_authority, source_reliability, origin_fingerprint, sensitivity, data_class)"
        " VALUES (gen_random_uuid(), :u, :i, :v, :c, 0, 10, 0, 10, 'sha256:' || repeat('1', 64),"
        " now(), now(), 'authoritative_issuer', 0.9, 'fp', 'normal', 'synthetic') RETURNING id",
        u=user,
        i=item,
        v=version,
        c=chunk,
    )
    run = _insert(
        conn,
        "INSERT INTO extraction_runs (id, user_id, document_version_id, task, route, adapter,"
        " model_key, prompt_id, prompt_version, config_version, status, started_at) VALUES"
        " (gen_random_uuid(), :u, :v, 'combined', 'extraction', 'stub', 'stub/stub-v1',"
        " 'memory-extraction', '1', 'test', 'succeeded', now()) RETURNING id",
        u=user,
        v=version,
    )
    ids: dict[str, Any] = {"user": user, "item": item}
    for key, kind, name, name_key, email, is_self in (
        ("self", "person", "Ali Khan", "ali khan", "me@example.edu", True),
        ("ayesha", "person", "Dr. Ayesha Malik", "ayesha malik", "ayesha.malik@example.edu", False),
        ("project", "project", "CS-401", "cs-401", None, False),
        ("office", "organization", "SE Office", "se office", "office@example.edu", False),
    ):
        ids[key] = _insert(
            conn,
            "INSERT INTO entities (id, user_id, entity_type, display_name, name_key, email_key,"
            " is_self, created_at) VALUES (gen_random_uuid(), :u, :k, :n, :nk, :e, :s, now())"
            " RETURNING id",
            u=user,
            k=kind,
            n=name,
            nk=name_key,
            e=email,
            s=is_self,
        )
    for key in ("ayesha", "project"):
        conn.execute(
            text(
                "INSERT INTO extraction_proposals (id, user_id, extraction_run_id, kind, payload,"
                " evidence_id, status, decided_by, entity_id, created_at) VALUES"
                " (gen_random_uuid(), :u, :r, 'entity_mention', '{}', :ev, 'accepted', 'rule',"
                " :e, now())"
            ),
            {"u": user, "r": run, "ev": evidence, "e": ids[key]},
        )
    return ids


def test_backfill_keeps_every_entity_and_adds_aliases(owner_url: str) -> None:
    config = alembic_config(owner_url)
    command.upgrade(config, "0028_push_channels")
    engine = create_engine(owner_url, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            ids = _mvp1_rows(conn)
            before = conn.execute(text("SELECT * FROM entities ORDER BY id")).all()
        command.upgrade(config, "head")
        with engine.connect() as conn:
            after = conn.execute(
                text(
                    "SELECT id, user_id, entity_type, display_name, name_key, email_key, is_self,"
                    " status, created_at, row_version FROM entities ORDER BY id"
                )
            ).all()
            rows = conn.execute(
                text(
                    "SELECT entity_id, alias_type, value_display, value_normalized, value_hash,"
                    " tokens, source_item_id, origin, verified, is_role_account"
                    " FROM entity_aliases ORDER BY alias_type, value_normalized"
                )
            ).all()
            canonical = conn.execute(
                text("SELECT entity_canonical_id(:e)"), {"e": ids["ayesha"]}
            ).scalar_one()
    finally:
        engine.dispose()
    assert [tuple(r) for r in after] == [tuple(r) for r in before]  # nothing re-keyed
    assert canonical == ids["ayesha"]
    aliases = {(r.entity_id, r.alias_type): r for r in rows}
    assert len(rows) == 7  # four names, three addresses
    ayesha = aliases[(ids["ayesha"], "name")]
    assert ayesha.value_display == "Dr. Ayesha Malik"
    assert ayesha.value_normalized == "ayesha malik" and ayesha.tokens == ["ayesha", "malik"]
    assert ayesha.source_item_id == ids["item"] and ayesha.origin == "backfill"
    assert ayesha.value_hash == hashlib.sha256(b"name:ayesha malik").hexdigest()
    assert aliases[(ids["self"], "name")].source_item_id is None
    assert aliases[(ids["self"], "email")].verified is True  # the account's own address
    assert aliases[(ids["ayesha"], "email")].verified is False
    assert aliases[(ids["office"], "email")].is_role_account is True
    assert aliases[(ids["ayesha"], "email")].is_role_account is False
    assert aliases[(ids["office"], "name")].value_normalized == "office se"  # token-sorted
