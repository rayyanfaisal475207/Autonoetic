"""MVP2 1 identity resolution against PostgreSQL: mention intake, blocking and features."""

from datetime import timedelta

import pytest
from autonoetic_contracts.ids import uuid7
from sqlalchemy import text

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import EntityRedirect, IdentityDecision
from autonoetic.identity.features import (
    block,
    context_of,
    identifiers_of,
    load_profile,
    member_ids,
)
from autonoetic.identity.mentions import Origin, SourceType, make_mention, observation_mentions
from autonoetic.memory.entities import self_entity
from tests.integration.helpers import START, Database, Tenant, make_tenant
from tests.integration.identity_helpers import alias, item, observe, person, source

pytestmark = pytest.mark.integration


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="idn")


def test_calendar_observations_become_one_mention_per_person(
    database: Database, tenant: Tenant
) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        event = item(session, tenant.user_id, tenant.source_id, START, "calendar_event")
        observe(session, tenant.user_id, event, START, name="Sara Ahmed",
                email="Sara.Ahmed@example.edu", role="attendee")  # fmt: skip
        observe(session, tenant.user_id, event, START, name="Sara Ahmed",
                email="sara.ahmed@example.edu", role="organizer")  # fmt: skip
        observe(session, tenant.user_id, event, START, name=None, email="me@example.edu",
                is_self=True)  # fmt: skip
        observe(session, tenant.user_id, event, START, name="Omar", email=None)
        mentions = observation_mentions(session, event)
    assert [(m.source_type, m.role, m.email, m.name, m.is_self) for m in mentions] == [
        (SourceType.CALENDAR, "organizer", "sara.ahmed@example.edu", "Sara Ahmed", False),
        (SourceType.CALENDAR, "attendee", None, "Omar", False),
        (SourceType.CALENDAR, "attendee", "me@example.edu", None, True),
    ]
    assert all(m.origin is Origin.OBSERVATION and m.source_item_id == event for m in mentions)


def test_blocking_by_address_name_key_and_name_word(database: Database, tenant: Tenant) -> None:
    other = make_tenant(database.app, START, label="idn-other")
    with tenant_transaction(database.app, other.user_id) as session:
        person(session, other.user_id, START, "Ali Khan", email="ali.khan@example.edu")
    with tenant_transaction(database.app, tenant.user_id) as session:
        ali = person(session, tenant.user_id, START, "Ali Khan", email="ali.khan@example.edu")
        usman = person(session, tenant.user_id, START, "Usman Tariq")
        person(session, tenant.user_id, START, "Hira Siddiqui")

        def mention(name: str | None, email: str | None = None) -> list[object]:
            m = make_mention(
                source_type=SourceType.GMAIL, origin=Origin.OBSERVATION, name=name,
                email=email, observed_at=START,
            )  # fmt: skip
            return list(block(session, m))

        assert mention(None, "ALI.KHAN@example.edu") == [ali]  # never the other user's Ali
        assert mention("Khan, Ali") == [ali]
        assert mention("Usman") == [usman]
        assert mention("Al") == []  # words under three letters don't block
        assert mention("Sara Ahmed", "sara@example.edu") == []
        # The user (display name "Ali Khan") is never a candidate, even by name.
        me = self_entity(session, tenant.user_id, START)
        alias(session, tenant.user_id, me.id, START, "name", "Ali Khan", "ali khan")
        assert me.id not in mention("Ali Khan")


def test_blocking_follows_redirects(database: Database, tenant: Tenant) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        a = person(session, tenant.user_id, START, "Sara Ahmed", email="sara@example.edu")
        b = person(session, tenant.user_id, START, "S. Ahmed")
        decision = IdentityDecision(
            id=uuid7(START), user_id=tenant.user_id, decision="merge", entity_ids=[a, b],
            candidate_id=None, reverses_decision_id=None, reason_code="USER_SAME",
            actor="user", policy_version=None, created_at=START,
        )  # fmt: skip
        session.add(decision)
        session.flush()
        session.add(
            EntityRedirect(
                from_entity_id=a,
                user_id=tenant.user_id,
                to_entity_id=b,
                decision_id=decision.id,
                created_at=START,
            )  # fmt: skip
        )
        session.execute(text("UPDATE entities SET status = 'merged' WHERE id = :a"), {"a": a})
        session.flush()
        m = make_mention(
            source_type=SourceType.GMAIL, origin=Origin.OBSERVATION, name=None,
            email="sara@example.edu", observed_at=START,
        )  # fmt: skip
        assert block(session, m) == [b]
        assert set(member_ids(session, b)) == {a, b}
        profile = load_profile(session, b, START, timedelta(days=60))
        assert profile.emails == {"sara@example.edu"}
        assert profile.names == {"ahmed sara", "ahmed s."}


def test_context_keys_and_co_participants(database: Database, tenant: Tenant) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        uploads = source(session, tenant.user_id, "upload", START)
        one = item(session, tenant.user_id, uploads, START, "upload")
        two = item(session, tenant.user_id, uploads, START, "upload")
        for target in (one, two):
            observe(session, tenant.user_id, target, START, name="Sara Ahmed",
                    email="sara@example.edu", role="recipient")  # fmt: skip
            observe(session, tenant.user_id, target, START, name="Me", email="me@example.edu",
                    role="sender", is_self=True)  # fmt: skip
            observe(session, tenant.user_id, target, START, name="Office",
                    email="office@example.edu", role="recipient")  # fmt: skip
        m = make_mention(
            source_type=SourceType.EML, origin=Origin.OBSERVATION, name="Ali Khan",
            email=None, observed_at=START, source_item_id=one,
        )  # fmt: skip
        excluded = {"email:me@example.edu"}
        mine = context_of(session, [one], own=identifiers_of(m), excluded=excluded)
        theirs = context_of(session, [two], own=set(), excluded=excluded)
    assert mine.keys == {f"item:{one}"}
    # The user and the shared mailbox are no context; Sara, who is in both, is.
    assert mine.others == theirs.others == {"email:sara@example.edu"}
