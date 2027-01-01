"""Cross-user isolation suite (implementation plan, "Cross-user isolation suite").

Blocking gate: two synthetic tenants with identical data. Tenant A must never read, change or
create B's rows, and a transaction with no tenant must see and write nothing.
"""

import hashlib
import json
import re
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.enums import DataClass, SourcePurpose
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from autonoetic.agents import (
    AgentRole,
    CanonicalWriteRefused,
    PostgresAgentStore,
    RunMode,
    RunNotResumableError,
    agent_config,
    inject_context,
)
from autonoetic.agents.policy import read_only_session
from autonoetic.api.app import create_app
from autonoetic.auth.service import login
from autonoetic.auth.terms import PRODUCT_TERMS_ENV, product_terms
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.connectors.sdk.runner import collectable
from autonoetic.db.engine import anonymous_transaction, tenant_transaction
from autonoetic.db.models import Entity
from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.ingestion.service import upload_document
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.repository import GraphConflictError, GraphRepository
from autonoetic.projection.graph.revalidate import revalidate_refs
from tests.agent_helpers import Harness, Script, all_tools
from tests.docs_fixtures import text_pdf
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows
from tests.integration.neo4j_helpers import Neo4jServer, connect

pytestmark = pytest.mark.integration

TENANT_TABLES = ("users", "user_profiles", "consents", "connected_accounts", "sources", "sessions")
# Tables with no rows for the fixture tenants yet; still checked for fail-closed reads.
EMPTY_TENANT_TABLES = (
    "oauth_pending",
    "sync_cursors",
    "sync_jobs",
    "sync_failures",
    "source_permissions",
    "tombstones",
    "chunks",
    "embedding_refs",
    "consumer_offsets",
    "reconciliation_runs",
    "calendar_candidates",
    "calendar_events",
    "identity_observations",
    "sync_schedule",
    "chat_sessions",
    "chat_messages",
    "feedback_events",
    "suggestions",
    "suggestion_evidence",
    "user_roles",
    "demo_accounts",
    "message_citations",
    "entities",
    "evidence",
    "extraction_runs",
    "extraction_proposals",
    "facts",
    "fact_versions",
    "fact_version_evidence",
    "commitments",
    "commitment_evidence",
    "idempotency_keys",
    "agent_runs",
    "decision_traces",
    "need_predictions",
    "suggestion_candidates",
    "timing_decisions",
    "notifications",
    "delivery_receipts",
    "snoozes",
    "drive_files",
    "gmail_labels",
    "gmail_mailboxes",
    "gmail_messages",
    "gmail_label_history",
    "gmail_attachments",
    "push_channels",
    "push_deliveries",
    "entity_aliases",
    "identity_candidates",
    "identity_decisions",
    "entity_redirects",
    "agent_checkpoints",
    "agent_tool_calls",
    "relationships",
    "relationship_evidence",
    "conflict_groups",
    "fact_corrections",
    "google_identity",
    "projection_status",
    "conflict_resolutions",
    "meeting_briefs",
    "brief_items",
    "brief_item_evidence",
    "brief_feedback",
    "query_signatures",
    "query_signature_examples",
    "retrieval_feedback_weights",
    "explanation_trust",
    "suggestion_acceptance",
    "timing_feedback_stats",
    "plan_suggestion_counts",
    "scheduled_jobs",
    "scheduled_job_runs",
    "goals",
    "goal_evidence",
    "goal_events",
    "milestones",
    "checkpoints",
    "onboarding_interviews",
    "activity_events",
    "behaviour_features",
    "feature_support",
    "behaviour_observations",
    "behaviour_suppressions",
    "behaviour_preferences",
    "task_list_candidates",
    "tasks",
    "task_versions",
    "contacts",
    "github_installations",
    "github_repo_candidates",
    "github_items",
    "github_deliveries",
    "plan_proposals",
    "plan_sessions",
    "plan_triggers",
    "daily_briefings",
    "digest_settings",
    "scheduled_notifications",
)
# Tables the API role cannot read at all: write-only for it (the audit log and the outbox, read
# by their own roles), or closed (sign-in secrets, the evaluation role's results).
CLOSED_TO_API_TABLES = ("audit_log", "outbox_events", "auth_identities", "eval_case_results")
DOCUMENT_TABLES = (
    "source_items",
    "artifacts",
    "document_versions",
    "deletion_requests",
    "deletion_tasks",
)


@pytest.fixture(scope="module")
def tenants(database: Database, tmp_path_factory: pytest.TempPathFactory) -> tuple[Tenant, Tenant]:
    a = make_tenant(database.app, START, label="a")
    b = make_tenant(database.app, START, label="b")
    store = FilesystemObjectStore(tmp_path_factory.mktemp("objects"))
    for tenant in (a, b):
        # A session row and an identical uploaded document for both tenants.
        assert login(database.app, tenant.email, PASSWORD, now=START, ttl=timedelta(hours=1))
        ctx = AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)
        upload_document(database.app, store, ctx, text_pdf(), "same.pdf", now=START)
        doomed = upload_document(
            database.app, store, ctx, text_pdf("To delete."), "x.pdf", now=START
        )
        request_document_deletion(database.app, ctx, doomed.item_id, now=START)
    return a, b


def _owner_column(table: str) -> str:
    return "id" if table == "users" else "user_id"


# --- database roles ---------------------------------------------------------------------------


def test_application_roles_cannot_bypass_rls(database: Database) -> None:
    rows = owner_rows(
        database,
        "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles "
        "WHERE rolname IN ('app_rw', 'eval_ro', 'outbox_relay', "
        "'autonoetic_api', 'autonoetic_eval', 'autonoetic_relay')",
    )
    assert len(rows) == 6
    assert all(not r.rolsuper and not r.rolbypassrls for r in rows)


def test_application_login_owns_no_tables(database: Database) -> None:
    rows = owner_rows(
        database,
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
        "AND tableowner IN ('autonoetic_api', 'app_rw', 'autonoetic_eval', 'autonoetic_relay')",
    )
    assert rows == []


def test_every_user_table_has_rls_enabled(database: Database) -> None:
    rows = owner_rows(
        database,
        "SELECT c.relname, c.relrowsecurity FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version' "
        "AND c.relname <> 'config_versions'",
    )
    assert rows, "no tables found"
    assert [r.relname for r in rows if not r.relrowsecurity] == []


def test_every_table_with_a_user_is_in_an_isolation_list(database: Database) -> None:
    """A table that holds a user's rows must be in one of the lists above, so the suite reads it
    as no tenant (and, for the seeded lists, as the other tenant) (SEC-02, SEC-03). A new table
    left out fails here instead of going unchecked."""
    rows = owner_rows(
        database,
        "SELECT DISTINCT c.table_name FROM information_schema.columns c "
        "JOIN information_schema.tables t ON t.table_schema = c.table_schema "
        "AND t.table_name = c.table_name "
        "WHERE c.table_schema = 'public' AND c.column_name = 'user_id' "
        "AND t.table_type = 'BASE TABLE'",
    )
    listed = set(TENANT_TABLES + DOCUMENT_TABLES + EMPTY_TENANT_TABLES + CLOSED_TO_API_TABLES)
    unlisted = sorted(r.table_name for r in rows if r.table_name not in listed)
    assert not unlisted, f"add to an isolation list: {unlisted}"


# --- (d) missing tenant fails closed ----------------------------------------------------------


@pytest.mark.parametrize("table", TENANT_TABLES + DOCUMENT_TABLES + EMPTY_TENANT_TABLES)
def test_no_tenant_sees_nothing(
    database: Database, tenants: tuple[Tenant, Tenant], table: str
) -> None:
    with anonymous_transaction(database.app) as session:
        assert session.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0


def test_no_tenant_cannot_write(database: Database, tenants: tuple[Tenant, Tenant]) -> None:
    a, _ = tenants
    with pytest.raises(ProgrammingError, match="row-level security"):
        with anonymous_transaction(database.app) as session:
            session.execute(
                text(
                    "INSERT INTO consents (id, user_id, consent_type, version, text_hash, granted_at)"
                    " VALUES (gen_random_uuid(), :uid, 'product', '1', :h, now())"
                ),
                {"uid": a.user_id, "h": "sha256:" + "0" * 64},
            )


def test_malformed_tenant_setting_errors(database: Database) -> None:
    with pytest.raises(DBAPIError), anonymous_transaction(database.app) as session:
        session.execute(text("SELECT set_config('app.user_id', 'not-a-uuid', true)"))
        session.execute(text("SELECT count(*) FROM users")).scalar_one()


_CONSENT = text("SELECT product_consent_active()")
_TERMS_SETTING = text("SELECT current_setting('app.product_terms_version', true)")


def test_missing_terms_version_fails_closed(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    """Migration 0063: product consent counts only for the terms version the transaction names.
    A transaction that sets the tenant but no version, or an empty or other version, has none."""
    a, _ = tenants  # registered under the current terms
    with tenant_transaction(database.app, a.user_id) as session:
        assert session.execute(_TERMS_SETTING).scalar_one() == product_terms().version
        assert session.execute(_CONSENT).scalar_one() is True
    with anonymous_transaction(database.app) as session:
        session.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": str(a.user_id)})
        assert session.execute(_TERMS_SETTING).scalar_one() in (None, "")
        assert session.execute(_CONSENT).scalar_one() is False
    for version in ("", "0.0-not-the-terms"):
        with tenant_transaction(database.app, a.user_id) as session:
            session.execute(
                text("SELECT set_config('app.product_terms_version', :v, true)"), {"v": version}
            )
            assert session.execute(_CONSENT).scalar_one() is False, version
    # The setting lasts only for its transaction: a pooled connection never carries it on.
    with anonymous_transaction(database.app) as session:
        assert session.execute(_TERMS_SETTING).scalar_one() in (None, "")


def test_the_worker_and_agent_paths_set_the_terms_version(
    database: Database, tenants: tuple[Tenant, Tenant], tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The sync runner's guard (``collectable``) and the agents' read-only session name the
    current terms version from the terms file, so they stop for a user whose consent is for
    another version. An agent can't change the version: its statement guard refuses
    ``set_config``."""
    a, _ = tenants
    assert collectable(database.app, a.user_id, a.source_id) is True
    with read_only_session(database.app, a.user_id) as session:
        assert session.execute(_TERMS_SETTING).scalar_one() == product_terms().version
        assert session.execute(_CONSENT).scalar_one() is True
    with pytest.raises(CanonicalWriteRefused):
        with read_only_session(database.app, a.user_id) as session:
            session.execute(text("SELECT set_config('app.product_terms_version', '', true)"))

    newer = tmp_path / "product-terms-9.9.json"
    newer.write_text(json.dumps({"version": "9.9", "paragraphs": ["Newer terms."]}))
    monkeypatch.setenv(PRODUCT_TERMS_ENV, str(newer))
    assert collectable(database.app, a.user_id, a.source_id) is False
    with read_only_session(database.app, a.user_id) as session:
        assert session.execute(_TERMS_SETTING).scalar_one() == "9.9"
        assert session.execute(_CONSENT).scalar_one() is False


# --- tenant A against tenant B ----------------------------------------------------------------


@pytest.mark.parametrize("table", TENANT_TABLES + DOCUMENT_TABLES)
def test_tenant_reads_only_own_rows(
    database: Database, tenants: tuple[Tenant, Tenant], table: str
) -> None:
    a, b = tenants
    col = _owner_column(table)
    with tenant_transaction(database.app, a.user_id) as session:
        owners = {row[0] for row in session.execute(text(f"SELECT {col} FROM {table}"))}
    assert owners == {a.user_id}
    # The rows exist: the owner sees both tenants.
    all_owners = {r[0] for r in owner_rows(database, f"SELECT {col} FROM {table}")}
    assert {a.user_id, b.user_id} <= all_owners


def test_tenant_cannot_read_other_tenant_by_id(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    with tenant_transaction(database.app, a.user_id) as session:
        assert (
            session.execute(
                text("SELECT 1 FROM sources WHERE id = :id"), {"id": b.source_id}
            ).first()
            is None
        )
        assert (
            session.execute(text("SELECT 1 FROM users WHERE id = :id"), {"id": b.user_id}).first()
            is None
        )


def test_tenant_cannot_update_other_tenant(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    with tenant_transaction(database.app, a.user_id) as session:
        result = session.execute(
            text("UPDATE sources SET display_name = 'hijacked' WHERE id = :id"), {"id": b.source_id}
        )
        assert result.rowcount == 0
    assert owner_rows(database, "SELECT display_name FROM sources WHERE id = :id", id=b.source_id)[
        0
    ][0] == ("Primary calendar")


def test_tenant_cannot_insert_for_other_tenant(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    with pytest.raises(ProgrammingError, match="row-level security"):
        with tenant_transaction(database.app, a.user_id) as session:
            session.execute(
                text(
                    "INSERT INTO sources (id, user_id, source_type, provider_container_id, display_name, created_at)"
                    " VALUES (gen_random_uuid(), :uid, 'upload', 'x', 'x', now())"
                ),
                {"uid": b.user_id},
            )


def test_source_cannot_use_another_tenants_account(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    with pytest.raises(DBAPIError), tenant_transaction(database.app, a.user_id) as session:
        session.execute(
            text(
                "INSERT INTO sources (id, user_id, connected_account_id, source_type,"
                " provider_container_id, display_name, created_at)"
                " VALUES (gen_random_uuid(), :uid, :acct, 'gcal_calendar', 'other', 'x', now())"
            ),
            {"uid": a.user_id, "acct": b.account_id},
        )


def _person(database: Database, owner: Tenant, name: str) -> object:
    with database.owner.begin() as conn:
        return conn.execute(
            text(
                "INSERT INTO entities (id, user_id, entity_type, display_name, name_key, created_at)"
                " VALUES (gen_random_uuid(), :u, 'person', :n, lower(:n), now()) RETURNING id"
            ),
            {"u": owner.user_id, "n": name},
        ).scalar_one()


def test_identity_rows_never_cross_users(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    """MVP2 1: a candidate, alias or redirect can't name another user's entity, and reads
    never follow another user's redirect."""
    a, b = tenants
    mine = _person(database, a, "Ali Khan")
    theirs = _person(database, b, "Ali Khan")
    statements = (
        "INSERT INTO identity_candidates (id, user_id, entity_id, candidate_entity_id,"
        " source_type, features, score, band, policy_version, status, created_at, updated_at)"
        " VALUES (gen_random_uuid(), :u, :mine, :theirs, 'gmail', '{}', 0.8, 'ask_user',"
        " 'identity-policy-v1', 'needs_review', now(), now())",
        "INSERT INTO entity_aliases (id, user_id, entity_id, alias_type, value_display,"
        " value_normalized, value_hash, source_type, origin, observed_at, created_at)"
        " VALUES (gen_random_uuid(), :u, :theirs, 'name', 'Ali Khan', 'ali khan',"
        " repeat('a', 64), 'user', 'user', now(), now())",
    )
    for statement in statements:
        with pytest.raises(DBAPIError), tenant_transaction(database.app, a.user_id) as session:
            session.execute(text(statement), {"u": a.user_id, "mine": mine, "theirs": theirs})
    # B's redirect is invisible to A: A's reads of B's entity ID resolve to nothing of B's.
    with database.owner.begin() as conn:
        other = _person(database, b, "Ali K.")
        decision = conn.execute(
            text(
                "INSERT INTO identity_decisions (id, user_id, decision, entity_ids, reason_code,"
                " actor, created_at) VALUES (gen_random_uuid(), :u, 'merge',"
                " ARRAY[:f, :t]::uuid[], 'USER_SAME', 'user', now()) RETURNING id"
            ),
            {"u": b.user_id, "f": other, "t": theirs},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO entity_redirects (from_entity_id, user_id, to_entity_id,"
                " decision_id, created_at) VALUES (:f, :u, :t, :d, now())"
            ),
            {"f": other, "u": b.user_id, "t": theirs, "d": decision},
        )
    with tenant_transaction(database.app, a.user_id) as session:
        assert (
            session.execute(text("SELECT entity_canonical_id(:e)"), {"e": other}).scalar_one()
            == other
        )
        assert session.execute(text("SELECT count(*) FROM entity_redirects")).scalar_one() == 0
    with tenant_transaction(database.app, b.user_id) as session:
        assert (
            session.execute(text("SELECT entity_canonical_id(:e)"), {"e": other}).scalar_one()
            == theirs
        )


def test_identity_decisions_are_append_only(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, _ = tenants
    person = _person(database, a, "Sara Ahmed")
    with tenant_transaction(database.app, a.user_id) as session:
        decision = session.execute(
            text(
                "INSERT INTO identity_decisions (id, user_id, decision, entity_ids, reason_code,"
                " actor, created_at) VALUES (gen_random_uuid(), :u, 'create', ARRAY[:e]::uuid[],"
                " 'NEW_PERSON', 'system', now()) RETURNING id"
            ),
            {"u": a.user_id, "e": person},
        ).scalar_one()
    with pytest.raises(ProgrammingError), tenant_transaction(database.app, a.user_id) as session:
        session.execute(
            text("UPDATE identity_decisions SET reason_code = 'X_CHANGED' WHERE id = :d"),
            {"d": decision},
        )
    with pytest.raises(DBAPIError), database.owner.begin() as conn:
        conn.execute(
            text("UPDATE identity_decisions SET reason_code = 'X_CHANGED' WHERE id = :d"),
            {"d": decision},
        )


def test_agent_runs_checkpoints_and_tool_calls_never_cross_users(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    """MVP2 8 (0034): an agent run of A's, paused with checkpoints and tool calls, is invisible
    to B; B can't attach a checkpoint or tool call to it, nor resume it."""
    a, b = tenants
    clock = SimulatedClock(START)

    def decide(view: Any) -> dict[str, Any]:
        if not any(o["kind"] == "tool" for o in view["observations"]):
            return {"kind": "tool", "tool": "draft_plan"}
        return {"kind": "confirm", "confirmation": "ADD_REMINDER"}

    h = Harness(
        store=PostgresAgentStore(database.app),
        clock=clock,
        script=Script(decide),
        tools=all_tools(),
        engine=database.app,
    )
    version, config = agent_config(AgentRole.PLANNING, RunMode.INTERACTIVE)
    with tenant_transaction(database.app, a.user_id) as session:
        enforcer = PolicyEnforcer(session, AuthContext(a.user_id, a.user_id, DataClass.SYNTHETIC))
        ctx = inject_context(
            enforcer,
            run_id=uuid4(),
            role=AgentRole.PLANNING,
            mode=RunMode.INTERACTIVE,
            purpose=SourcePurpose.CHAT,
            config_version=version,
        )
    assert h.runner.start(ctx, {"goal": "g1"}, config=config).status == "paused"
    run = ctx.run_id
    with tenant_transaction(database.app, b.user_id) as session:
        for table, column in (
            ("agent_runs", "id"),
            ("agent_checkpoints", "run_id"),
            ("agent_tool_calls", "run_id"),
            ("decision_traces", "run_id"),
        ):
            sql = f"SELECT count(*) FROM {table} WHERE {column} = :r"
            assert session.execute(text(sql), {"r": run}).scalar_one() == 0, table
    for owner in (a.user_id, b.user_id):  # B's own ID fails the key, A's fails RLS
        with pytest.raises(DBAPIError), tenant_transaction(database.app, b.user_id) as session:
            session.execute(
                text(
                    "INSERT INTO agent_checkpoints (id, user_id, run_id, seq, node, state,"
                    " counters, created_at) VALUES (gen_random_uuid(), :u, :r, 99, 'decide',"
                    " '{}', '{}', now())"
                ),
                {"u": owner, "r": run},
            )
        with pytest.raises(DBAPIError), tenant_transaction(database.app, b.user_id) as session:
            session.execute(
                text(
                    "INSERT INTO agent_tool_calls (id, user_id, run_id, step, role, tool, outcome,"
                    " created_at) VALUES (gen_random_uuid(), :u, :r, 1, 'planning', 'draft_plan',"
                    " 'ok', now())"
                ),
                {"u": owner, "r": run},
            )
    with pytest.raises(RunNotResumableError):
        h.runner.resume(b.user_id, run, confirmed=True)
    assert PostgresAgentStore(database.app).history(b.user_id, run) == []
    assert len(PostgresAgentStore(database.app).history(a.user_id, run)) == 5


def _versioned_fact(database: Database, owner: Tenant, subject: object) -> tuple[object, object]:
    """A fact with one current version of the owner's, written as the table owner."""
    with database.owner.begin() as conn:
        fact = conn.execute(
            text(
                "INSERT INTO facts (id, user_id, subject_entity_id, predicate, claim_key,"
                " group_status, created_at, updated_at) VALUES (gen_random_uuid(), :u, :s,"
                " 'supervised_by', 'k-' || gen_random_uuid(), 'resolved', now(), now())"
                " RETURNING id"
            ),
            {"u": owner.user_id, "s": subject},
        ).scalar_one()
        version = conn.execute(
            text(
                "INSERT INTO fact_versions (id, user_id, fact_id, value, value_display, value_hash,"
                " info_type, evidence_time, claim_status, claim_stability, verification,"
                " retention_tier, source_authority, source_reliability, confidence,"
                " selection_reason_code, created_by, created_at) VALUES (gen_random_uuid(), :u,"
                " :f, '{}'::jsonb, 'x', 'h', 'asserted_fact', now(), 'current', 'stable',"
                " 'user_confirmed', 'durable', 'user_correction', 1, 1, 'USER_CORRECTION', 'user',"
                " now()) RETURNING id"
            ),
            {"u": owner.user_id, "f": fact},
        ).scalar_one()
    return fact, version


_RELATIONSHIP = (
    "INSERT INTO relationships (id, user_id, relationship_key, owner_entity_id,"
    " subject_entity_id, predicate, object_entity_id, rel_status, version_no, is_latest,"
    " fact_id, source_authority, selection_reason_code, created_by, created_at)"
    " VALUES (gen_random_uuid(), :u,"
    " 'sha256:' || encode(sha256(gen_random_uuid()::text::bytea), 'hex'), :s, :s, 'supervised_by', :o,"
    " 'current', 1, true, :f, 'direct_participant', 'FIRST_EVIDENCE', 'system', now())"
    " RETURNING id"
)


def test_relationship_and_conflict_rows_never_cross_users(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    """MVP2 2: a relationship, conflict group or correction can't name another user's entity,
    fact or version."""
    a, b = tenants
    ali, sara = _person(database, a, "Ali Raza"), _person(database, a, "Sara Iqbal")
    theirs = _person(database, b, "Omar Shah")
    my_fact, _ = _versioned_fact(database, a, ali)
    their_fact, their_version = _versioned_fact(database, b, theirs)
    attempts = (
        (_RELATIONSHIP, {"u": a.user_id, "s": ali, "o": theirs, "f": my_fact}),
        (_RELATIONSHIP, {"u": a.user_id, "s": ali, "o": sara, "f": their_fact}),
        (
            "INSERT INTO conflict_groups (id, user_id, fact_id, kind, status, needs_review,"
            " opened_reason, version_ids, opened_at) VALUES (gen_random_uuid(), :u, :f,"
            " 'value_conflict', 'open', true, 'UNRESOLVED_CONFLICT', ARRAY[:v]::uuid[], now())",
            {"u": a.user_id, "f": their_fact, "v": their_version},
        ),
        (
            "INSERT INTO fact_corrections (id, user_id, fact_id, correction_version_id,"
            " previous_group_status, previous_states, created_at, undo_until)"
            " VALUES (gen_random_uuid(), :u, :f, :v, 'resolved', '[]'::jsonb, now(),"
            " now() + interval '10 minutes')",
            {"u": a.user_id, "f": my_fact, "v": their_version},
        ),
    )
    for statement, params in attempts:
        with pytest.raises(DBAPIError), tenant_transaction(database.app, a.user_id) as session:
            session.execute(text(statement), params)
    # A's own relationship is fine, and B sees none of it.
    with tenant_transaction(database.app, a.user_id) as session:
        session.execute(text(_RELATIONSHIP), {"u": a.user_id, "s": ali, "o": sara, "f": my_fact})
    with tenant_transaction(database.app, b.user_id) as session:
        assert session.execute(text("SELECT count(*) FROM relationships")).scalar_one() == 0


def test_feedback_rerank_rows_never_cross_users(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    """MVP2 10 and MVP3 M3-15: a signature, example, weight, trust, acceptance or timing row is
    its user's only; a weight can't hang on another user's signature."""
    a, b = tenants
    sig = uuid4()
    signature = (
        "INSERT INTO query_signatures (id, user_id, model_version, centroid, example_count,"
        " created_at, updated_at) VALUES (:s, :u, 'hash-v1-256', ARRAY[1.0, 0.0], 1, now(), now())"
    )
    weight = (
        "INSERT INTO retrieval_feedback_weights (user_id, signature_id, scope, item_key, pos, neg,"
        " updated_at) VALUES (:u, :s, 'item', 'item:x', 0, 1, now())"
    )
    trust = (
        "INSERT INTO explanation_trust (user_id, explanation_type, week, yes, partial, no,"
        " updated_at) VALUES (:u, 'answer', DATE '2026-12-07', 1, 0, 0, now())"
    )
    accepted = (
        "INSERT INTO suggestion_acceptance (user_id, rule, week, accepted, rejected, dismissed,"
        " updated_at) VALUES (:u, 'meeting_prep_due', DATE '2026-12-07', 1, 0, 0, now())"
    )
    timing = (
        "INSERT INTO timing_feedback_stats (user_id, rule, week, hour_bin, snoozed, not_now,"
        " updated_at) VALUES (:u, 'meeting_prep_due', DATE '2026-12-07', 3, 1, 0, now())"
    )
    with tenant_transaction(database.app, a.user_id) as session:
        for statement in (signature, weight, trust, accepted, timing):
            session.execute(text(statement), {"u": a.user_id, "s": sig})
    for statement, params in (
        (weight, {"u": b.user_id, "s": sig}),  # B's weight on A's signature
        (signature, {"u": a.user_id, "s": uuid4()}),  # B writing as A
        (trust, {"u": a.user_id, "s": None}),
        (accepted, {"u": a.user_id, "s": None}),
        (timing, {"u": a.user_id, "s": None}),
    ):
        with pytest.raises(DBAPIError), tenant_transaction(database.app, b.user_id) as session:
            session.execute(text(statement), params)
    with tenant_transaction(database.app, b.user_id) as session:
        for table in (
            "query_signatures",
            "retrieval_feedback_weights",
            "explanation_trust",
            "suggestion_acceptance",
            "timing_feedback_stats",
        ):
            assert session.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
        # ...and can't change or remove A's rows either.
        changed = session.execute(text("UPDATE suggestion_acceptance SET accepted = 9")).rowcount  # type: ignore[attr-defined]
        assert changed == 0
    with tenant_transaction(database.app, a.user_id) as session:
        session.execute(text("DELETE FROM query_signatures WHERE id = :s"), {"s": sig})
        session.execute(text("DELETE FROM explanation_trust"))
        assert session.execute(text("SELECT accepted FROM suggestion_acceptance")).scalar_one() == 1
        session.execute(text("DELETE FROM suggestion_acceptance"))
        assert session.execute(text("DELETE FROM timing_feedback_stats")).rowcount == 1  # type: ignore[attr-defined]
        assert (
            session.execute(text("SELECT count(*) FROM retrieval_feedback_weights")).scalar_one()
            == 0
        )  # cascaded from the signature


def test_an_undo_names_only_its_own_users_rating(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    """MVP2 10: an undo event's key carries ``user_id``, so even a direct insert can't undo
    another user's rating; a user's own undo is fine and cascades with the rating."""
    a, b = tenants
    rating = (
        "INSERT INTO feedback_events (id, user_id, client_event_id, target_type, target_id,"
        " feedback_type, handler_status, response, created_at) VALUES (:id, :u, :k, 'message',"
        " :t, 'relevant', 'pending', '{}'::jsonb, now())"
    )
    undo = (
        "INSERT INTO feedback_events (id, user_id, client_event_id, target_type, target_id,"
        " feedback_type, handler_status, response, created_at, undoes) VALUES (gen_random_uuid(),"
        " :u, :k, 'message', :t, 'undo', 'applied', '{}'::jsonb, now(), :r)"
    )
    mine, target = uuid4(), uuid4()
    with tenant_transaction(database.app, a.user_id) as session:
        session.execute(text(rating), {"id": mine, "u": a.user_id, "k": f"r-{mine}", "t": target})
    with pytest.raises(DBAPIError), tenant_transaction(database.app, b.user_id) as session:
        session.execute(text(undo), {"u": b.user_id, "k": f"undo:{mine}", "t": target, "r": mine})
    with tenant_transaction(database.app, b.user_id) as session:
        assert (
            session.execute(
                text("SELECT count(*) FROM feedback_events WHERE id = :r"), {"r": mine}
            ).scalar_one()
            == 0
        )
    with tenant_transaction(database.app, a.user_id) as session:
        session.execute(text(undo), {"u": a.user_id, "k": f"undo:{mine}", "t": target, "r": mine})
    with pytest.raises(DBAPIError), tenant_transaction(database.app, a.user_id) as session:
        session.execute(text(undo), {"u": a.user_id, "k": "again", "t": target, "r": mine})
    with tenant_transaction(database.app, a.user_id) as session:
        session.execute(text("DELETE FROM feedback_events WHERE id = :r"), {"r": mine})
        assert (
            session.execute(
                text("SELECT count(*) FROM feedback_events WHERE undoes = :r"), {"r": mine}
            ).scalar_one()
            == 0
        )  # cascaded from the rating


def test_relationship_versions_and_corrections_are_append_only(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    """Only the status columns of a relationship version, and only ``undone_at`` of a
    correction, may change; the owner must be the subject (REQ-4.8-07)."""
    a, _ = tenants
    ali, noor = _person(database, a, "Ali Akbar"), _person(database, a, "Noor Fatima")
    fact, version = _versioned_fact(database, a, ali)
    with tenant_transaction(database.app, a.user_id) as session:
        rel = session.execute(
            text(_RELATIONSHIP), {"u": a.user_id, "s": ali, "o": noor, "f": fact}
        ).scalar_one()
        correction = session.execute(
            text(
                "INSERT INTO fact_corrections (id, user_id, fact_id, correction_version_id,"
                " previous_group_status, previous_states, created_at, undo_until)"
                " VALUES (gen_random_uuid(), :u, :f, :v, 'resolved', '[]'::jsonb, now(),"
                " now() + interval '10 minutes') RETURNING id"
            ),
            {"u": a.user_id, "f": fact, "v": version},
        ).scalar_one()
    for statement in (
        "UPDATE relationships SET rel_status = 'former' WHERE id = :id",
        "UPDATE relationships SET object_entity_id = subject_entity_id WHERE id = :id",
        "UPDATE fact_corrections SET previous_states = '[{}]'::jsonb WHERE id = :id",
    ):
        target = correction if "fact_corrections" in statement else rel
        with (
            pytest.raises(ProgrammingError),
            tenant_transaction(database.app, a.user_id) as session,
        ):
            session.execute(text(statement), {"id": target})
    with tenant_transaction(database.app, a.user_id) as session:
        session.execute(
            text(
                "UPDATE relationships SET is_latest = false, superseded_by_version_id = :id"
                " WHERE id = :id"
            ),
            {"id": rel},
        )
        session.execute(
            text("UPDATE fact_corrections SET undone_at = now() WHERE id = :id"), {"id": correction}
        )
    with pytest.raises(DBAPIError), tenant_transaction(database.app, a.user_id) as session:
        session.execute(
            text(
                "INSERT INTO relationships (id, user_id, relationship_key, owner_entity_id,"
                " subject_entity_id, predicate, object_entity_id, rel_status, version_no,"
                " is_latest, fact_id, source_authority, selection_reason_code, created_by,"
                " created_at) VALUES (gen_random_uuid(), :u, 'sha256:' || repeat('b', 64), :o,"
                " :s, 'supervised_by', :o, 'current', 1, true, :f, 'direct_participant',"
                " 'FIRST_EVIDENCE', 'system', now())"
            ),
            {"u": a.user_id, "s": ali, "o": noor, "f": fact},
        )


def test_secrets_schema_is_closed_to_the_api_role(database: Database) -> None:
    rows = owner_rows(
        database,
        "SELECT has_schema_privilege('autonoetic_api', 'secrets', 'USAGE') AS api,"
        " has_schema_privilege('autonoetic_sync', 'secrets', 'USAGE') AS sync,"
        " c.relrowsecurity AS rls FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'secrets' AND c.relname = 'oauth_tokens'",
    )
    assert rows == [(False, True, True)]


@pytest.mark.parametrize("table", CLOSED_TO_API_TABLES)
def test_tables_closed_to_the_api_role_are_unreadable(
    database: Database, tenants: tuple[Tenant, Tenant], table: str
) -> None:
    a, _ = tenants
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(database.app, a.user_id) as session:
            session.execute(text(f"SELECT * FROM {table}")).all()


def test_auth_identities_are_unreadable(database: Database, tenants: tuple[Tenant, Tenant]) -> None:
    a, _ = tenants
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(database.app, a.user_id) as session:
            session.execute(text("SELECT * FROM auth_identities")).all()


def test_password_lookup_returns_only_the_requested_account(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, _ = tenants
    with anonymous_transaction(database.app) as session:
        rows = session.execute(
            text("SELECT user_id FROM auth_password_lookup(:e)"), {"e": a.email.upper()}
        ).all()
    assert [r.user_id for r in rows] == [a.user_id]  # citext: case-insensitive email


# --- Google Sign-In identities (AU1, migration 0031) ------------------------------------------

GOOGLE_ISSUER = "https://accounts.google.com"


def _google_identity(database: Database, owner: Tenant) -> UUID:
    """The owner's linked Google identity (one per user), written directly; idempotent."""
    with database.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO google_identity (id, user_id, issuer, subject, email, email_verified,"
                " linked_at) VALUES (gen_random_uuid(), :u, :iss, :sub, :email, true, now())"
                " ON CONFLICT (user_id) DO NOTHING"
            ),
            {
                "u": owner.user_id,
                "iss": GOOGLE_ISSUER,
                "sub": f"sub-{owner.user_id}",
                "email": owner.email,
            },
        )
        identity_id: UUID = conn.execute(
            text("SELECT id FROM google_identity WHERE user_id = :u"), {"u": owner.user_id}
        ).scalar_one()
    return identity_id


def test_google_identities_never_cross_users(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    mine, theirs = _google_identity(database, a), _google_identity(database, b)
    with tenant_transaction(database.app, a.user_id) as session:
        assert [r[0] for r in session.execute(text("SELECT id FROM google_identity"))] == [mine]
        hijack = session.execute(
            text("UPDATE google_identity SET email = 'x@example.edu' WHERE id = :id"),
            {"id": theirs},
        )
        assert hijack.rowcount == 0
        assert (
            session.execute(
                text("DELETE FROM google_identity WHERE id = :id"), {"id": theirs}
            ).rowcount
            == 0
        )
    with pytest.raises(ProgrammingError, match="row-level security"):
        with tenant_transaction(database.app, a.user_id) as session:
            session.execute(
                text(
                    "INSERT INTO google_identity (id, user_id, issuer, subject, email,"
                    " email_verified, linked_at) VALUES (gen_random_uuid(), :u, :iss, 'planted',"
                    " 'p@example.edu', true, now())"
                ),
                {"u": b.user_id, "iss": GOOGLE_ISSUER},
            )
    # A cannot move B's identity to itself, nor change who an identity is.
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(database.app, a.user_id) as session:
            session.execute(
                text("UPDATE google_identity SET subject = 'stolen' WHERE id = :id"), {"id": mine}
            )
    assert owner_rows(
        database, "SELECT user_id, email FROM google_identity WHERE id = :id", id=theirs
    ) == [(b.user_id, b.email)]


def test_google_identity_has_no_token_columns(database: Database) -> None:
    columns = {
        r[0]
        for r in owner_rows(
            database,
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_schema = 'public' AND table_name = 'google_identity'",
        )
    }
    assert columns == {
        "id",
        "user_id",
        "issuer",
        "subject",
        "email",
        "email_verified",
        "linked_at",
        "last_sign_in_at",
    }


def test_google_identity_is_closed_to_the_eval_role(database: Database) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        with database.eval.connect() as conn:
            conn.execute(text("SELECT * FROM google_identity")).all()


def test_google_lookup_returns_only_the_requested_identity(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    _google_identity(database, a)
    _google_identity(database, b)
    with anonymous_transaction(database.app) as session:
        rows = session.execute(
            text("SELECT user_id, data_class FROM auth_google_lookup(:iss, :sub)"),
            {"iss": GOOGLE_ISSUER, "sub": f"sub-{a.user_id}"},
        ).all()
        other_issuer = session.execute(
            text("SELECT user_id FROM auth_google_lookup('https://evil.example', :sub)"),
            {"sub": f"sub-{a.user_id}"},
        ).all()
    assert [(r.user_id, r.data_class) for r in rows] == [(a.user_id, "synthetic")]
    assert other_issuer == []


def test_password_set_answers_only_for_the_signed_in_user(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, _ = tenants
    with tenant_transaction(database.app, a.user_id) as session:
        assert session.execute(text("SELECT auth_password_set()")).scalar_one() is True
    with anonymous_transaction(database.app) as session:
        assert session.execute(text("SELECT auth_password_set()")).scalar_one() is False


# --- evaluation role -----------------------------------------------------------------------


def test_eval_role_sees_synthetic_users_only(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    real = make_tenant(database.app, START, label="real", data_class=DataClass.REAL)
    with database.eval.connect() as conn:
        user_ids = {r[0] for r in conn.execute(text("SELECT id FROM users"))}
        source_owners = {r[0] for r in conn.execute(text("SELECT user_id FROM sources"))}
    assert real.user_id not in user_ids
    assert real.user_id not in source_owners
    assert {t.user_id for t in tenants} <= user_ids
    with pytest.raises(ProgrammingError, match="permission denied"):
        with database.eval.connect() as conn:
            conn.execute(text("SELECT * FROM sessions")).all()


# --- (a) API: A's session requesting B's IDs returns 404 -------------------------------------


def _client(database: Database) -> TestClient:
    settings = Settings(environment="test", allow_real_data=False)
    return TestClient(
        create_app(settings=settings, engine=database.app, clock=SimulatedClock(START))
    )


def _signed_in(database: Database, tenant: Tenant) -> TestClient:
    client = _client(database)
    response = client.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
    assert response.status_code == 204, response.text
    return client


def _foreign_ids(database: Database, owner: Tenant) -> dict[str, object]:
    consent_id = owner_rows(
        database, "SELECT id FROM consents WHERE user_id = :u", u=owner.user_id
    )[0][0]
    session_id = owner_rows(
        database, "SELECT id FROM sessions WHERE user_id = :u", u=owner.user_id
    )[0][0]
    return {
        "consent_id": consent_id,
        "source_id": owner.source_id,
        "session_id": session_id,
        "user_id": owner.user_id,
        "item_id": owner_rows(
            database,
            "SELECT id FROM source_items WHERE user_id = :u AND status = 'active'",
            u=owner.user_id,
        )[0][0],
        "request_id": owner_rows(
            database, "SELECT id FROM deletion_requests WHERE user_id = :u", u=owner.user_id
        )[0][0],
        "account_id": owner.account_id,
        "proposal_id": _pending_proposal(database, owner),
        "fact_id": _fact(database, owner),
        "correction_id": owner_rows(
            database, "SELECT id FROM fact_corrections WHERE user_id = :u", u=owner.user_id
        )[0][0],
        **_chat(database, owner),
        **_insight(database, owner),
        **_identity(database, owner),
        "evidence_kind": "fact_version",
        "evidence_ref": owner_rows(
            database, "SELECT id FROM fact_versions WHERE user_id = :u LIMIT 1", u=owner.user_id
        )[0][0],
        "identity_id": _google_identity(database, owner),  # Google Sign-In (AU1)
        **_review(database, owner),  # commitments and conflict cards (MVP2 7)
        "brief_id": _brief(database, owner),  # meeting briefs (MVP2 8)
        **(goal := _goal(database, owner)),  # goals, milestones and checkpoints (MVP3 M3-05)
        **_observation(database, owner),  # behaviour observations (MVP3 M3-07)
        "task_id": _task(database, owner),  # tasks (MVP3 M3-02)
        **_plan(database, owner, goal["goal_id"]),  # plan proposals (MVP3 M3-08)
        "purpose": "chat",  # not an ID; a valid value so the route reaches its 404 check
        "run_id": uuid4(),  # evaluation runs: A is no evaluator, so every run is a 404
    }


def _plan(database: Database, owner: Tenant, goal_id: object) -> dict[str, object]:
    """A proposed plan of the owner's with one undecided session (MVP3 M3-08), written
    directly: accepting, rejecting or adding it to a calendar would be allowed to its owner."""
    params: dict[str, object] = {"u": owner.user_id, "p": uuid4(), "s": uuid4(), "g": goal_id}
    with database.owner.begin() as conn:
        for statement in (
            "INSERT INTO plan_proposals (id, user_id, agent_run_id, trigger, mode, horizon_start,"
            " horizon_end, goal_ids, proposal, config_version, expires_at, created_at, updated_at)"
            " VALUES (:p, :u, gen_random_uuid(), 'user_request', 'interactive', now(),"
            " now() + interval '7 days', ARRAY[CAST(:g AS uuid)], '{}'::jsonb, 'planning-v1',"
            " now() + interval '1 day', now(), now())",
            "INSERT INTO plan_sessions (plan_id, id, user_id, goal_id, proposed_start,"
            " proposed_end, start_at, end_at, reason_codes, evidence_ids, created_at, updated_at)"
            " VALUES (:p, :s, :u, :g, now() + interval '1 day', now() + interval '26 hours',"
            " now() + interval '1 day', now() + interval '26 hours', ARRAY['DEADLINE_RISK'],"
            " ARRAY[gen_random_uuid()], now(), now())",
        ):
            conn.execute(text(statement), params)
    return {"plan_id": params["p"], "plan_session_id": params["s"]}


def _task(database: Database, owner: Tenant) -> object:
    """A task of the owner's with no provider link (MVP3 M3-02), written directly."""
    with database.owner.begin() as conn:
        return conn.execute(
            text(
                "INSERT INTO tasks (id, user_id, title, status, due_precision, created_at,"
                " updated_at) VALUES (gen_random_uuid(), :u, 'Private task', 'open', 'none',"
                " now(), now()) RETURNING id"
            ),
            {"u": owner.user_id},
        ).scalar_one()


def _chat(database: Database, owner: Tenant) -> dict[str, object]:
    """A conversation of the owner's with one answer and a rating of it given just now (still
    undoable, MVP2 10), written directly."""
    with database.owner.begin() as conn:
        chat_id = conn.execute(
            text(
                "INSERT INTO chat_sessions (id, user_id, title, created_at)"
                " VALUES (gen_random_uuid(), :u, 'Private', now()) RETURNING id"
            ),
            {"u": owner.user_id},
        ).scalar_one()
        message_id = conn.execute(
            text(
                "INSERT INTO chat_messages (id, user_id, session_id, role, content, created_at)"
                " VALUES (gen_random_uuid(), :u, :s, 'assistant', 'secret', now()) RETURNING id"
            ),
            {"u": owner.user_id, "s": chat_id},
        ).scalar_one()
        feedback_id = conn.execute(
            text(
                "INSERT INTO feedback_events (id, user_id, client_event_id, target_type, target_id,"
                " feedback_type, handler_status, response, created_at) VALUES (gen_random_uuid(),"
                " :u, 'private-rating', 'message', :m, 'relevant', 'pending', '{}'::jsonb, now())"
                " RETURNING id"
            ),
            {"u": owner.user_id, "m": message_id},
        ).scalar_one()
    return {"chat_session_id": chat_id, "message_id": message_id, "feedback_id": feedback_id}


def _insight(database: Database, owner: Tenant) -> dict[str, object]:
    """A feed item and a snooze of the owner's, written directly (MC5)."""
    with database.owner.begin() as conn:
        notification_id = conn.execute(
            text(
                "INSERT INTO notifications (id, user_id, kind, need_type, topic_key, title, body,"
                " status, created_at) VALUES (gen_random_uuid(), :u, 'suggestion',"
                " 'deadline_at_risk', 'cs-401', 'Private', 'secret', 'unread', now()) RETURNING id"
            ),
            {"u": owner.user_id},
        ).scalar_one()
        snooze_id = conn.execute(
            text(
                "INSERT INTO snoozes (id, user_id, scope, target, until, created_at)"
                " VALUES (gen_random_uuid(), :u, 'topic', 'cs-401', now() + interval '1 day',"
                " now()) RETURNING id"
            ),
            {"u": owner.user_id},
        ).scalar_one()
    return {"notification_id": notification_id, "snooze_id": snooze_id}


def _goal(database: Database, owner: Tenant) -> dict[str, object]:
    """A draft goal of the owner's with a proposed milestone and an open question, written
    directly: every write on them would be allowed to their owner."""
    params: dict[str, object] = {"u": owner.user_id, "g": uuid4(), "m": uuid4(), "c": uuid4()}
    with database.owner.begin() as conn:
        for statement in (
            "INSERT INTO goals (id, user_id, title, goal_type, status, completion_condition,"
            " priority, origin, user_stated, created_at, updated_at) VALUES (:g, :u, 'Private',"
            " 'one_off', 'draft', 'secret', 'normal', 'user', true, now(), now())",
            "INSERT INTO milestones (id, user_id, goal_id, order_index, title, due_date,"
            " due_precision, status, status_changed_at, created_at, updated_at) VALUES (:m, :u,"
            " :g, 0, 'Private', current_date, 'date', 'proposed', now(), now(), now())",
            "INSERT INTO checkpoints (id, user_id, goal_id, milestone_id, trigger, due_key,"
            " planned_for, status, created_at) VALUES (:c, :u, :g, :m, 'milestone_due', 'x',"
            " now(), 'pending', now())",
        ):
            conn.execute(text(statement), params)
    return {"goal_id": params["g"], "milestone_id": params["m"], "checkpoint_id": params["c"]}


def _observation(database: Database, owner: Tenant) -> dict[str, object]:
    """An active observation of the owner's and a rule that deleted another, written directly:
    correcting, suppressing, deleting or lifting would be allowed to their owner."""
    params: dict[str, object] = {"u": owner.user_id, "o": uuid4(), "s": uuid4()}
    with database.owner.begin() as conn:
        for statement in (
            "INSERT INTO behaviour_observations (id, user_id, observation_type, variant,"
            " subject_key, statement_template_id, parameters, display_text, support_count,"
            " distinct_periods, periods_in_window, window_start, window_end, confidence,"
            " support_score, consistency_score, recency_score, first_observed_at,"
            " last_reinforced_at, status, config_version, retention_expires_at, created_at,"
            " updated_at) VALUES (:o, :u, 'preferred_work_window', 'morning', 'user',"
            ' \'preferred_work_window/v1\', \'{"weeks": 4, "part_of_day": "morning"}\','
            " 'Private', 16, 4, 4, now() - interval '28 days', now(), 0.5, 1, 1, 0.5,"
            " now() - interval '28 days', now(), 'active', 'behaviour-v1',"
            " now() + interval '120 days', now(), now())",
            "INSERT INTO behaviour_suppressions (id, user_id, mode, observation_type, variant,"
            " subject_key, created_at) VALUES (:s, :u, 'delete', 'preferred_work_window',"
            " 'evening', 'user', now())",
        ):
            conn.execute(text(statement), params)
    return {"observation_id": params["o"], "suppression_id": params["s"]}


def _identity(database: Database, owner: Tenant) -> dict[str, object]:
    """Two people of the owner's and a review pair between them, written directly (MVP2 1)."""
    with database.owner.begin() as conn:
        people = [
            conn.execute(
                text(
                    "INSERT INTO entities (id, user_id, entity_type, display_name, name_key,"
                    " created_at) VALUES (gen_random_uuid(), :u, 'person', 'Ali Khan',"
                    " 'ali khan', now()) RETURNING id"
                ),
                {"u": owner.user_id},
            ).scalar_one()
            for _ in range(2)
        ]
        candidate = conn.execute(
            text(
                "INSERT INTO identity_candidates (id, user_id, entity_id, candidate_entity_id,"
                " source_type, features, score, band, policy_version, status, created_at,"
                " updated_at) VALUES (gen_random_uuid(), :u, :a, :b, 'gmail', '{}', 0.8,"
                " 'ask_user', 'identity-policy-v1', 'needs_review', now(), now()) RETURNING id"
            ),
            {"u": owner.user_id, "a": people[0], "b": people[1]},
        ).scalar_one()
    return {"entity_id": people[0], "candidate_id": candidate}


def _fact(database: Database, owner: Tenant) -> object:
    """A fact of the owner's with one current version, written directly."""
    with database.owner.begin() as conn:
        entity = conn.execute(
            text(
                "INSERT INTO entities (id, user_id, entity_type, display_name, name_key, created_at)"
                " VALUES (gen_random_uuid(), :u, 'project', 'CS-401', 'cs-401', now()) RETURNING id"
            ),
            {"u": owner.user_id},
        ).scalar_one()
        fact = conn.execute(
            text(
                "INSERT INTO facts (id, user_id, subject_entity_id, predicate, claim_key, group_status,"
                " created_at, updated_at) VALUES (gen_random_uuid(), :u, :e, 'course_code',"
                " md5(random()::text), 'resolved', now(), now()) RETURNING id"
            ),
            {"u": owner.user_id, "e": entity},
        ).scalar_one()
        version = conn.execute(
            text(
                "INSERT INTO fact_versions (id, user_id, fact_id, value, value_display, value_hash,"
                " info_type, evidence_time, claim_status, claim_stability, verification,"
                " retention_tier, source_authority, source_reliability, confidence,"
                " selection_reason_code, created_by, created_at) VALUES (gen_random_uuid(), :u, :f,"
                ' \'{"type": "text", "text": "CS-401"}\', \'CS-401\', \'sha256:x\','
                " 'asserted_fact', now(), 'current', 'stable', 'user_confirmed', 'durable',"
                " 'user_correction', 1, 1, 'USER_CORRECTION', 'user', now()) RETURNING id"
            ),
            {"u": owner.user_id, "f": fact},
        ).scalar_one()
        conn.execute(
            text("UPDATE facts SET current_version_id = :v WHERE id = :f"),
            {"v": version, "f": fact},
        )
        # The version is the owner's correction, still undoable (MVP2 2).
        conn.execute(
            text(
                "INSERT INTO fact_corrections (id, user_id, fact_id, correction_version_id,"
                " previous_group_status, previous_states, created_at, undo_until)"
                " VALUES (gen_random_uuid(), :u, :f, :v, 'resolved', '[]'::jsonb, now(),"
                " now() + interval '10 minutes')"
            ),
            {"u": owner.user_id, "f": fact, "v": version},
        )
    return fact


def _review(database: Database, owner: Tenant) -> dict[str, object]:
    """A commitment with no owner and a conflict card on the owner's fact (MVP2 7), written
    directly; ``_fact`` has run first."""
    with database.owner.begin() as conn:
        commitment = conn.execute(
            text(
                "INSERT INTO commitments (id, user_id, description, description_key,"
                " due_precision, status, confirmation, confidence, owner_confidence, uncertain,"
                " created_at, updated_at) VALUES (gen_random_uuid(), :u, 'Send the quote',"
                " 'send the quote', 'none', 'open', 'proposed', 0.8, 0, true, now(), now())"
                " RETURNING id"
            ),
            {"u": owner.user_id},
        ).scalar_one()
        conflict = conn.execute(
            text(
                "INSERT INTO conflict_groups (id, user_id, fact_id, kind, status, needs_review,"
                " opened_reason, version_ids, opened_at) SELECT gen_random_uuid(), f.user_id,"
                " f.id, 'value_conflict', 'open', true, 'UNRESOLVED_CONFLICT',"
                " ARRAY[f.current_version_id], now() FROM facts f WHERE f.user_id = :u"
                " AND f.current_version_id IS NOT NULL LIMIT 1 RETURNING id"
            ),
            {"u": owner.user_id},
        ).scalar_one()
    return {"commitment_id": commitment, "conflict_id": conflict}


def _brief(database: Database, owner: Tenant) -> object:
    """A project brief of the owner's (MVP2 8), written directly."""
    with database.owner.begin() as conn:
        project = conn.execute(
            text(
                "INSERT INTO entities (id, user_id, entity_type, display_name, name_key,"
                " created_at) VALUES (gen_random_uuid(), :u, 'project', 'StudySync',"
                " 'studysync', now()) RETURNING id"
            ),
            {"u": owner.user_id},
        ).scalar_one()
        return conn.execute(
            text(
                "INSERT INTO meeting_briefs (id, user_id, project_entity_id, status,"
                " generation_mode, trigger, window_start, generated_at, config_version,"
                " confidence) VALUES (gen_random_uuid(), :u, :p, 'generated', 'template',"
                " 'user', now() - interval '30 days', now(), 'test',"
                ' \'{"evidence": 1, "entity": 1, "freshness": 1}\'::jsonb) RETURNING id'
            ),
            {"u": owner.user_id, "p": project},
        ).scalar_one()


def _pending_proposal(database: Database, owner: Tenant) -> object:
    """A pending confirmation of the owner's, written directly (no worker runs here)."""
    version_id = owner_rows(
        database, "SELECT id FROM document_versions WHERE user_id = :u LIMIT 1", u=owner.user_id
    )[0][0]
    with database.owner.begin() as conn:
        run_id = conn.execute(
            text(
                "INSERT INTO extraction_runs (id, user_id, document_version_id, task, route, adapter,"
                " model_key, prompt_id, prompt_version, config_version, status, started_at)"
                " VALUES (gen_random_uuid(), :u, :v, 'combined', 'extraction', 'stub', 'stub/stub-v1',"
                " 'memory-extraction', '1', 'test', 'succeeded', now()) RETURNING id"
            ),
            {"u": owner.user_id, "v": version_id},
        ).scalar_one()
        return conn.execute(
            text(
                "INSERT INTO extraction_proposals (id, user_id, extraction_run_id, kind, payload,"
                " status, needs_confirmation, created_at) VALUES (gen_random_uuid(), :u, :r, 'goal',"
                " '{}'::jsonb, 'pending', true, now()) RETURNING id"
            ),
            {"u": owner.user_id, "r": run_id},
        ).scalar_one()


def test_every_route_with_an_id_returns_404_for_another_tenants_id(
    database: Database, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    client = _signed_in(database, a)
    foreign = _foreign_ids(database, b)
    checked = 0
    # Generated from the OpenAPI route list, so every new route with an ID is covered.
    paths: dict[str, dict[str, object]] = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    for template, operations in paths.items():
        params = re.findall(r"{(\w+)}", template)
        if not params:
            continue
        missing = [p for p in params if p not in foreign]
        assert not missing, f"isolation suite has no foreign ID for {template}: add one"
        path = template
        for p in params:
            path = path.replace("{" + p + "}", str(foreign[p]))
        for method in operations:
            response = client.request(method.upper(), path, json={} if method != "get" else None)
            assert response.status_code == 404, f"{method} {template} -> {response.status_code}"
            checked += 1
    assert checked >= 2
    # B's consent is still active after A tried to withdraw it.
    assert (
        owner_rows(
            database, "SELECT withdrawn_at FROM consents WHERE id = :id", id=foreign["consent_id"]
        )[0][0]
        is None
    )
    # ...B's source was neither put up for deletion nor its failures resolved (R3)...
    assert owner_rows(
        database,
        "SELECT connection_status, retained_data_policy, retrieval_blocked_reason"
        " FROM sources WHERE id = :s",
        s=foreign["source_id"],
    ) == [("connected", "usable", "none")]
    assert owner_rows(
        database,
        "SELECT count(*) FROM deletion_requests WHERE scope = 'source' AND target = :s",
        s=str(foreign["source_id"]),
    ) == [(0,)]
    # ...B's conversation was neither renamed nor deleted, nor its answer regenerated...
    assert owner_rows(
        database,
        "SELECT s.title, count(m.id) FROM chat_sessions s"
        " JOIN chat_messages m ON m.session_id = s.id WHERE s.id = :s GROUP BY s.title",
        s=foreign["chat_session_id"],
    ) == [("Private", 1)]
    # ...B's rating was not undone (MVP2 10)...
    assert owner_rows(
        database,
        "SELECT count(*) FROM feedback_events WHERE undoes = :f",
        f=foreign["feedback_id"],
    ) == [(0,)]
    # ...B's feed item is still unread and B's snooze still in effect...
    assert owner_rows(
        database, "SELECT status FROM notifications WHERE id = :n", n=foreign["notification_id"]
    ) == [("unread",)]
    assert owner_rows(
        database, "SELECT cancelled_at FROM snoozes WHERE id = :s", s=foreign["snooze_id"]
    ) == [(None,)]
    # ...B's people were neither merged, unmerged nor deleted, nor their pair answered...
    assert owner_rows(
        database, "SELECT status FROM entities WHERE id = :e", e=foreign["entity_id"]
    ) == [("active",)]
    assert owner_rows(
        database,
        "SELECT status, answer FROM identity_candidates WHERE id = :c",
        c=foreign["candidate_id"],
    ) == [("needs_review", None)]
    # ...B's Google identity was not unlinked...
    assert owner_rows(
        database, "SELECT user_id FROM google_identity WHERE id = :i", i=foreign["identity_id"]
    ) == [(b.user_id,)]
    # ...B's commitment was neither confirmed, marked not mine nor finished, and B's conflict
    # card was not answered (MVP2 7)...
    assert owner_rows(
        database,
        "SELECT confirmation, status, responsibility, uncertain FROM commitments WHERE id = :c",
        c=foreign["commitment_id"],
    ) == [("proposed", "open", None, True)]
    assert owner_rows(
        database, "SELECT status FROM conflict_groups WHERE id = :g", g=foreign["conflict_id"]
    ) == [("open",)]
    # ...B's brief was neither opened (viewed) nor given feedback (MVP2 8)...
    assert owner_rows(
        database,
        "SELECT b.status, b.viewed_at, count(f.id) FROM meeting_briefs b"
        " LEFT JOIN brief_feedback f ON f.brief_id = b.id WHERE b.id = :b"
        " GROUP BY b.status, b.viewed_at",
        b=foreign["brief_id"],
    ) == [("generated", None, 0)]
    # ...B's goal was neither changed, confirmed nor removed, nor its milestone and question,
    # and the goal B's document proposed was not decided (MVP3 M3-05)...
    assert owner_rows(
        database,
        "SELECT g.status, g.row_version, m.status, m.row_version, c.status FROM goals g"
        " JOIN milestones m ON m.goal_id = g.id JOIN checkpoints c ON c.goal_id = g.id"
        " WHERE g.id = :g",
        g=foreign["goal_id"],
    ) == [("draft", 1, "proposed", 1, "pending")]
    # ...B's plan session was neither accepted, rejected nor drafted to a calendar (M3-08)...
    assert owner_rows(
        database,
        "SELECT p.status, s.status, s.decision, s.calendar_draft_at FROM plan_proposals p"
        " JOIN plan_sessions s ON s.plan_id = p.id WHERE p.id = :p",
        p=foreign["plan_id"],
    ) == [("proposed", "proposed", None, None)]
    # ...B's observation was neither corrected, suppressed nor deleted, and B's rule that
    # deleted another was not lifted (MVP3 M3-07)...
    assert owner_rows(
        database,
        "SELECT status, row_version FROM behaviour_observations WHERE id = :o",
        o=foreign["observation_id"],
    ) == [("active", 1)]
    assert owner_rows(
        database,
        "SELECT o.id FROM behaviour_suppressions o WHERE o.user_id = :u",
        u=b.user_id,
    ) == [(foreign["suppression_id"],)]
    assert owner_rows(
        database, "SELECT count(*) FROM behaviour_preferences WHERE user_id = :u", u=b.user_id
    ) == [(0,)]
    assert owner_rows(
        database,
        "SELECT status FROM extraction_proposals WHERE id = :p",
        p=foreign["proposal_id"],
    ) == [("pending",)]
    # ...and B's fact was neither corrected, confirmed, pinned nor deleted.
    assert owner_rows(
        database,
        "SELECT claim_status, value_display FROM fact_versions WHERE fact_id = :f",
        f=foreign["fact_id"],
    ) == [("current", "CS-401")]
    assert owner_rows(
        database, "SELECT pinned_at FROM facts WHERE id = :f", f=foreign["fact_id"]
    ) == [(None,)]


def test_lists_return_only_own_rows(database: Database, tenants: tuple[Tenant, Tenant]) -> None:
    a, b = tenants
    client = _signed_in(database, a)
    consents = client.get("/api/v1/consents").json()
    b_consents = {
        str(r[0])
        for r in owner_rows(database, "SELECT id FROM consents WHERE user_id = :u", u=b.user_id)
    }
    assert consents and not ({c["id"] for c in consents} & b_consents)
    # The activity history (SEC-11): A's own audit rows only, even with B's row as the cursor.
    seqs = {
        str(r.seq): r.user_id
        for r in owner_rows(
            database,
            "SELECT seq, user_id FROM audit_log WHERE user_id IN (:a, :b)",
            a=a.user_id,
            b=b.user_id,
        )
    }
    b_seqs = sorted((int(q) for q, u in seqs.items() if u == b.user_id), reverse=True)
    events = client.get("/api/v1/audit-events").json()["items"]
    assert events and all(seqs[e["id"]] == a.user_id for e in events)
    paged = client.get("/api/v1/audit-events", params={"cursor": str(b_seqs[0] + 1)}).json()
    assert all(seqs[e["id"]] == a.user_id for e in paged["items"])
    # Explanation trust (MVP2 10): only A's own ratings count, never B's.
    with database.owner.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO explanation_trust (user_id, explanation_type, week, yes, partial, no,"
                " updated_at) VALUES (:u, 'answer', DATE '2026-12-07', 5, 0, 0, now())"
            ),
            {"u": b.user_id},
        )
    try:
        trust = client.get("/api/v1/feedback/trust").json()["explanation_types"]
        assert [(t["explanation_type"], t["ratings"]) for t in trust] == [
            ("answer", 0),
            ("suggestion", 0),
        ]
    finally:
        with database.owner.begin() as conn:
            conn.execute(text("DELETE FROM explanation_trust WHERE user_id = :u"), {"u": b.user_id})
    assert client.get("/api/v1/me").json()["id"] == str(a.user_id)


def test_duplicates_and_batches_only_match_own_uploads(
    database: Database, tenants: tuple[Tenant, Tenant], tmp_path_factory: pytest.TempPathFactory
) -> None:
    """MC4: ``duplicate_of`` never names another user's document, in a single or batch upload."""
    a, b = tenants
    settings = Settings(environment="test", allow_real_data=False)
    store = FilesystemObjectStore(tmp_path_factory.mktemp("objects-dup"))
    ctx_b = AuthContext(b.user_id, b.user_id, DataClass.SYNTHETIC)
    only_b = text_pdf("Uploaded by B first.")
    b_item = upload_document(database.app, store, ctx_b, only_b, "b.pdf", now=START).item_id
    client = TestClient(
        create_app(
            settings=settings,
            engine=database.app,
            clock=SimulatedClock(START),
            object_store=store,
        )
    )
    login_body = {"email": a.email, "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=login_body).status_code == 204
    a_same = owner_rows(
        database,
        "SELECT source_item_id FROM artifacts WHERE user_id = :u AND sha256 = :h",
        u=a.user_id,
        h=hashlib.sha256(text_pdf()).hexdigest(),
    )[0][0]

    single = client.post(
        "/api/v1/documents", files={"file": ("same.pdf", text_pdf(), "application/pdf")}
    )
    assert single.status_code == 200 and single.json()["duplicate_of"] == str(a_same)
    response = client.post(
        "/api/v1/documents/batch",
        files=[
            ("files", ("same.pdf", text_pdf(), "application/pdf")),
            ("files", ("b.pdf", only_b, "application/pdf")),
        ],
    )
    assert response.status_code == 200, response.text
    same, mine = response.json()["items"]
    assert same["status"] == "duplicate" and same["document"]["duplicate_of"] == str(a_same)
    assert mine["status"] == "created" and mine["document"]["item_id"] != str(b_item)


# --- Neo4j (MVP2 3; mvp2/README.md A25) -------------------------------------------------------
# Neo4j Community has no row-level security: isolation rests on GraphRepository's $user_id
# scoping, the per-label canonical_id constraints and PostgreSQL revalidation of every ID.


class _QuerySpy:
    """Wraps the real driver and records every query and its parameters."""

    def __init__(self, driver: Any) -> None:
        self._driver = driver
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute_query(self, query: str, parameters: dict[str, Any], **kwargs: Any) -> Any:
        self.calls.append((query, dict(parameters)))
        return self._driver.execute_query(query, parameters, **kwargs)

    def verify_connectivity(self) -> None:
        self._driver.verify_connectivity()

    def close(self) -> None:
        self._driver.close()


def _same_graph(graph: GraphRepository, user: UUID) -> dict[str, UUID]:
    """The same shape for every tenant: Ali works on a project about a topic."""
    ids = {
        "ali": uuid4(),
        "project": uuid4(),
        "topic": uuid4(),
        "works_on": uuid4(),
        "about": uuid4(),
    }
    graph.upsert_node(
        user, NodeLabel.PERSON, ids["ali"], row_version=1, properties={"name": "Ali Khan"}
    )
    graph.upsert_node(user, NodeLabel.PROJECT, ids["project"], row_version=1)
    graph.upsert_node(user, NodeLabel.TOPIC, ids["topic"], row_version=1)
    graph.upsert_edge(
        user,
        RelType.WORKS_ON,
        ids["works_on"],
        source=(NodeLabel.PERSON, ids["ali"]),
        target=(NodeLabel.PROJECT, ids["project"]),
        row_version=1,
    )
    graph.upsert_edge(
        user,
        RelType.ABOUT_TOPIC,
        ids["about"],
        source=(NodeLabel.PROJECT, ids["project"]),
        target=(NodeLabel.TOPIC, ids["topic"]),
        row_version=1,
    )
    return ids


def _visible(graph: GraphRepository, user: UUID, start: UUID) -> set[UUID]:
    found = {r.canonical_id for r in graph.neighbours(user, NodeLabel.PERSON, start, hops=2).items}
    for label in NodeLabel:
        found |= {v.canonical_id for v in graph.node_versions(user, label).items}
    for rel in RelType:
        found |= {v.canonical_id for v in graph.edge_versions(user, rel).items}
    return found


def test_graph_reads_never_cross_tenants(graph: GraphRepository) -> None:
    a, b = uuid4(), uuid4()
    graph_a, graph_b = _same_graph(graph, a), _same_graph(graph, b)
    assert _visible(graph, a, graph_a["ali"]) == set(graph_a.values())
    assert _visible(graph, b, graph_b["ali"]) == set(graph_b.values())
    # A asking about B's node by its exact ID sees nothing.
    assert graph.neighbours(a, NodeLabel.PERSON, graph_b["ali"], hops=2).items == ()
    assert graph.residue(a, NodeLabel.PERSON, [graph_b["ali"]]).count == 0
    assert graph.residue(b).count == 5


def test_graph_writes_never_reach_another_tenant(graph: GraphRepository) -> None:
    a, b = uuid4(), uuid4()
    graph_b = _same_graph(graph, b)
    # Overwrite B's node: refused by the canonical_id constraint, never merged.
    with pytest.raises(GraphConflictError):
        graph.upsert_node(a, NodeLabel.PERSON, graph_b["ali"], row_version=99)
    # Link to B's nodes: they are not A's endpoints.
    mine = uuid4()
    graph.upsert_node(a, NodeLabel.PERSON, mine, row_version=1)
    link = graph.upsert_edge(
        a,
        RelType.SUPERVISES,
        uuid4(),
        source=(NodeLabel.PERSON, mine),
        target=(NodeLabel.PERSON, graph_b["ali"]),
        row_version=1,
    )
    assert (link.applied, link.detail) == (False, "missing_endpoint")
    # Delete B's nodes or edges by ID, or everything of A's: B is untouched.
    assert graph.delete_nodes(a, NodeLabel.PERSON, [graph_b["ali"]]).count == 0
    assert graph.delete_edges(a, RelType.WORKS_ON, [graph_b["works_on"]]).count == 0
    assert graph.delete_user(a).count == 1
    assert _visible(graph, b, graph_b["ali"]) == set(graph_b.values())
    assert [v.row_version for v in graph.node_versions(b, NodeLabel.PERSON).items] == [1]


def test_every_graph_query_is_scoped_to_the_callers_user_id(neo4j_server: Neo4jServer) -> None:
    real = connect(neo4j_server)
    spy = _QuerySpy(real._driver)  # wrap the real driver to record queries
    graph = GraphRepository(spy)
    try:
        a = uuid4()
        ids = _same_graph(graph, a)
        _visible(graph, a, ids["ali"])
        graph.residue(a)
        graph.delete_edges(a, RelType.WORKS_ON, [ids["works_on"]])
        graph.delete_nodes(a, NodeLabel.TOPIC, [ids["topic"]])
        graph.delete_user(a)
        assert len(spy.calls) > 40
        for query, params in spy.calls:
            assert "$user_id" in query, query
            assert params["user_id"] == str(a), query
    finally:
        graph.close()


def test_planted_cross_tenant_graph_data_is_never_returned(
    database: Database, graph: GraphRepository, neo4j_server: Neo4jServer
) -> None:
    """Data the repository would never write (a corrupt projection, a bug, a manual edit):
    an edge from A's node to B's node, and a node labelled as A's that carries the canonical
    ID of B's PostgreSQL row. A's traversal stops at the tenant boundary, and revalidation in
    PostgreSQL (RLS as A) drops B's ID."""
    from neo4j import GraphDatabase

    tenant_a = make_tenant(database.app, START, label="graph-iso-a")
    tenant_b = make_tenant(database.app, START, label="graph-iso-b")
    b_entity = uuid7(START)
    with tenant_transaction(database.sync, tenant_b.user_id) as session:
        session.add(
            Entity(
                id=b_entity,
                user_id=tenant_b.user_id,
                entity_type="person",
                display_name="Ali Khan",
                name_key="ali khan",
                email_key=None,
                is_self=False,
                status="active",
                created_at=START,
                row_version=1,
            )
        )
    graph_a, graph_b = _same_graph(graph, tenant_a.user_id), _same_graph(graph, tenant_b.user_id)
    planted = uuid4()
    with GraphDatabase.driver(
        neo4j_server.url, auth=(neo4j_server.user, neo4j_server.password)
    ) as raw:
        raw.execute_query(
            "MATCH (a:Person {canonical_id: $a}), (b:Person {canonical_id: $b}) "
            "CREATE (a)-[:SUPERVISES {canonical_id: $edge, user_id: $user_a, row_version: 1, "
            "claim_status: 'current'}]->(b) "
            "CREATE (x:Person {canonical_id: $b_entity, user_id: $user_a, row_version: 1, "
            "claim_status: 'current'}) "
            "CREATE (a)-[:MEMBER_OF {canonical_id: $planted, user_id: $user_a, row_version: 1, "
            "claim_status: 'current'}]->(x)",
            {
                "a": str(graph_a["ali"]),
                "b": str(graph_b["ali"]),
                "edge": str(uuid4()),
                "user_a": str(tenant_a.user_id),
                "b_entity": str(b_entity),
                "planted": str(planted),
            },
        )
    refs = graph.neighbours(tenant_a.user_id, NodeLabel.PERSON, graph_a["ali"], hops=2).items
    returned = {r.canonical_id for r in refs}
    assert not returned & set(graph_b.values())  # the edge into B's graph is not followed
    assert b_entity in returned  # the graph alone cannot tell; PostgreSQL can
    with tenant_transaction(database.sync, tenant_a.user_id) as session:
        checked = revalidate_refs(session, refs)
    assert b_entity not in {r.canonical_id for r in checked.refs}
    with tenant_transaction(database.sync, tenant_b.user_id) as session:
        # B's own view of the same ID confirms it: the drop above is RLS, not a missing row.
        assert session.get(Entity, b_entity) is not None
