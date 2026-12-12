"""MVP2 1 merge and unmerge (TC-4.8-02, REQ-4.8-06): property test, merge → unmerge restores
every reference and the graph.

Hypothesis is not a dependency (and none may be added), so the property is checked over seeded
random cases: for each seed, a small world of people with aliases, facts about them, facts
naming them as values and commitments they own; a random sequence of merges (each checked);
then every merge undone in a random order. After each unmerge the merges still in place are
exactly the ones not yet undone, and at the end the graph — every reference as reads see it,
every alias's owner, every entity's status — equals the graph before the first merge.
"""

import random
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.ids import uuid7
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.identity.features import canonical_id
from autonoetic.identity.merge import MergeError, merge_entities, unmerge_entity
from autonoetic.memory.entities import self_entity
from tests.integration.helpers import START, Database, Tenant, make_tenant
from tests.integration.identity_helpers import alias, person

pytestmark = pytest.mark.integration

SEEDS = range(24)
NAMES = ("Ali Khan", "Sara Ahmed", "Omar Farooq", "Zara Hussain", "Hira Siddiqui", "Bilal Ahmed")


def _fact(session: Session, user_id: UUID, subject: UUID, value: UUID | None) -> None:
    fact = session.execute(
        text(
            "INSERT INTO facts (id, user_id, subject_entity_id, predicate, claim_key,"
            " group_status, created_at, updated_at) VALUES (:id, :u, :s, 'supervised_by',"
            " md5(random()::text), 'resolved', :t, :t) RETURNING id"
        ),
        {"id": uuid7(START), "u": user_id, "s": subject, "t": START},
    ).scalar_one()
    payload = (
        '{"type": "entity", "entity_id": "%s"}' % value if value else '{"type": "text"}'  # noqa: UP031
    )
    session.execute(
        text(
            "INSERT INTO fact_versions (id, user_id, fact_id, value, value_display, value_hash,"
            " info_type, evidence_time, claim_status, claim_stability, verification,"
            " retention_tier, source_authority, source_reliability, confidence,"
            " selection_reason_code, created_by, created_at) VALUES (:id, :u, :f,"
            " CAST(:v AS jsonb), 'x', 'sha256:x', 'asserted_fact', :t, 'current', 'stable',"
            " 'user_confirmed', 'durable', 'user_correction', 1, 1, 'USER_CORRECTION', 'user', :t)"
        ),
        {"id": uuid7(START), "u": user_id, "f": fact, "v": payload, "t": START},
    )


def _commitment(session: Session, user_id: UUID, owner: UUID, other: UUID | None) -> None:
    session.execute(
        text(
            "INSERT INTO commitments (id, user_id, description, description_key, owner_entity_id,"
            " counterparty_entity_id, due_precision, status, confirmation, confidence,"
            " owner_confidence, created_at, updated_at) VALUES (:id, :u, 'Send the draft',"
            " md5(random()::text), :o, :c, 'none', 'open', 'proposed', 0.8, 0.8, :t, :t)"
        ),
        {"id": uuid7(START), "u": user_id, "o": owner, "c": other, "t": START},
    )


def _world(session: Session, tenant: Tenant, rng: random.Random) -> list[UUID]:
    me = self_entity(session, tenant.user_id, START).id
    people = [
        person(session, tenant.user_id, START, name,
               email=f"{name.split()[0].lower()}{i}@example.edu" if rng.random() < 0.6 else None)
        for i, name in enumerate(NAMES)
    ]  # fmt: skip
    for p in people:
        if rng.random() < 0.5:
            alias(session, tenant.user_id, p, START, "name", "Nick", "nick")
    everyone = [me, *people]
    for _ in range(10):
        _fact(session, tenant.user_id, rng.choice(everyone), rng.choice([None, *everyone]))
    for _ in range(4):
        _commitment(session, tenant.user_id, rng.choice(everyone), rng.choice([None, *everyone]))
    return everyone


def _graph(session: Session) -> dict[str, Any]:
    """Every reference as reads see it (through redirects), and the raw rows under them."""

    def rows(sql: str) -> list[tuple[Any, ...]]:
        return sorted(tuple(str(v) for v in r) for r in session.execute(text(sql)))

    return {
        "facts": rows(
            "SELECT id, subject_entity_id, entity_canonical_id(subject_entity_id) FROM facts"
        ),
        "values": rows(
            "SELECT id, value->>'entity_id',"
            " entity_canonical_id(CAST(value->>'entity_id' AS uuid)) FROM fact_versions"
            " WHERE value->>'entity_id' IS NOT NULL"
        ),
        "commitments": rows(
            "SELECT id, owner_entity_id, entity_canonical_id(owner_entity_id),"
            " counterparty_entity_id, entity_canonical_id(counterparty_entity_id)"
            " FROM commitments"
        ),
        "aliases": rows(
            "SELECT id, entity_id, entity_canonical_id(entity_id), value_hash FROM entity_aliases"
        ),
        "entities": rows("SELECT id, status, display_name, is_self FROM entities"),
        "redirects": rows("SELECT from_entity_id, to_entity_id FROM entity_redirects"),
    }


def _canonical_people(session: Session) -> list[UUID]:
    return [
        UUID(str(r[0]))
        for r in session.execute(
            text(
                "SELECT id FROM entities WHERE status = 'active' AND entity_type = 'person'"
                " ORDER BY id"
            )  # fmt: skip
        )
    ]


@pytest.fixture(scope="module")
def tenants(database: Database) -> list[Tenant]:
    return [make_tenant(database.app, START, label=f"merge{s}") for s in SEEDS]


@pytest.mark.parametrize("seed", SEEDS)
def test_merge_then_unmerge_restores_every_reference_and_the_graph(
    database: Database, tenants: list[Tenant], seed: int
) -> None:
    rng = random.Random(seed)  # noqa: S311 - reproducible cases, not security
    tenant = tenants[seed]
    with tenant_transaction(database.app, tenant.user_id) as session:
        _world(session, tenant, rng)
        before = _graph(session)
        history: list[tuple[UUID, dict[str, Any]]] = []  # (merged entity, graph before it)
        for _ in range(rng.randint(1, 5)):
            active = _canonical_people(session)
            if len(active) < 2:
                break
            keep, gone = rng.sample(active, 2)
            snapshot = _graph(session)
            decision = merge_entities(
                session, tenant.user_id, keep, gone, START, actor="user", reason="USER_SAME"
            )
            merged = decision.entity_ids[0]
            assert canonical_id(session, merged) == canonical_id(session, decision.entity_ids[1])
            # Every reference to the merged entity now reads as the kept one; nothing moved.
            after = _graph(session)
            assert [r[:2] for r in after["facts"]] == [r[:2] for r in snapshot["facts"]]
            assert [r[:2] for r in after["aliases"]] == [r[:2] for r in snapshot["aliases"]]
            history.append((merged, snapshot))

        # Undo in a random order: unmerging one never disturbs the others.
        order = list(history)
        rng.shuffle(order)
        undone: set[UUID] = set()
        for merged, _ in order:
            unmerge_entity(session, tenant.user_id, merged, START, actor="user")
            undone.add(merged)
            redirected = {UUID(r[0]) for r in _graph(session)["redirects"]}
            assert redirected == {m for m, _ in history} - undone
            # Undoing the last merge done restores the graph from just before it.
            if order and merged == history[-1][0] and len(undone) == 1:
                assert _graph(session) == history[-1][1]
        assert _graph(session) == before
        decisions = session.execute(
            text("SELECT decision, count(*) FROM identity_decisions GROUP BY decision")
        ).all()
        assert dict((d, n) for d, n in decisions) == (  # noqa: C402
            {"merge": len(history), "unmerge": len(history)} if history else {}
        )


def test_the_user_is_never_merged_away_and_bad_merges_are_refused(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="merge-self")
    with tenant_transaction(database.app, tenant.user_id) as session:
        me = self_entity(session, tenant.user_id, START).id
        ali = person(session, tenant.user_id, START, "Ali K.")
        decision = merge_entities(session, tenant.user_id, ali, me, START, actor="user",
                                  reason="USER_SAME")  # fmt: skip
        assert decision.entity_ids == [ali, me]  # Ali went into the user, not the other way
        with pytest.raises(MergeError, match="already_merged"):
            merge_entities(session, tenant.user_id, ali, me, START, actor="user",
                           reason="USER_SAME")  # fmt: skip
        with pytest.raises(MergeError, match="not_merged"):
            unmerge_entity(session, tenant.user_id, me, START, actor="user")
        session.execute(
            text(
                "INSERT INTO entities (id, user_id, entity_type, display_name, name_key,"
                " created_at) VALUES (:id, :u, 'project', 'CS-401', 'cs-401', now())"
            ),
            {"id": (project := uuid7(START)), "u": tenant.user_id},
        )
        with pytest.raises(MergeError, match="different_types"):
            merge_entities(session, tenant.user_id, project, me, START, actor="user",
                           reason="USER_SAME")  # fmt: skip
        unmerge_entity(session, tenant.user_id, ali, START, actor="user")
        # The pair is now "different people", so it is not proposed again.
        pair = session.execute(
            text("SELECT status, answer, decided_by FROM identity_candidates")
        ).one()
        assert tuple(pair) == ("separate", "different", "user")


def test_reads_follow_redirects(database: Database) -> None:
    tenant = make_tenant(database.app, START, label="merge-read")
    with tenant_transaction(database.app, tenant.user_id) as session:
        sara = person(session, tenant.user_id, START, "Sara Ahmed")
        sara2 = person(session, tenant.user_id, START, "S. Ahmed")
        _fact(session, tenant.user_id, sara2, None)
        merge_entities(session, tenant.user_id, sara, sara2, START, actor="user",
                       reason="USER_SAME")  # fmt: skip
        subject = session.execute(
            text(
                "SELECT e.display_name FROM facts f"
                " JOIN entities e ON e.id = entity_canonical_id(f.subject_entity_id)"
            )
        ).scalar_one()
        assert subject == "Sara Ahmed"
        outbox = session.execute(text("SELECT count(*) FROM entity_redirects")).scalar_one()
        assert outbox == 1
