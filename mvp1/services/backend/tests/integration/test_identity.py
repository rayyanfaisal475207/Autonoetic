"""MVP2 1 identity resolution against PostgreSQL (TC-4.8-01, TC-4.8-02, TC-4.8-05).

Mention intake, blocking and features; then (later commits) scoring and the per-source policy,
merge and unmerge, the review queue and person deletion.
"""

from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.ids import uuid7
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import EntityRedirect, IdentityDecision
from autonoetic.identity.backfill import backfill_user
from autonoetic.identity.features import (
    block,
    context_of,
    identifiers_of,
    load_profile,
    member_ids,
)
from autonoetic.identity.mentions import Origin, SourceType, make_mention, observation_mentions
from autonoetic.identity.resolver import Resolution, intake_item, resolve_mention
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


# --- scoring and the per-source policy (TC-4.8-01) ---------------------------------------------


def _resolve(session: Session, tenant: Tenant, **kw: object) -> Resolution | None:
    values: dict[str, object] = {
        "source_type": SourceType.GMAIL,
        "origin": Origin.OBSERVATION,
        "name": None,
        "email": None,
        "observed_at": START,
    }
    values.update(kw)
    mention = make_mention(**values)  # type: ignore[arg-type]
    return resolve_mention(session, tenant.user_id, mention, START)


def _rows(session: Session, sql: str, **params: object) -> list[Any]:
    return list(session.execute(text(sql), params))


def test_the_same_address_across_sources_is_one_person(database: Database, tenant: Tenant) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        uploads = source(session, tenant.user_id, "upload", START)
        mail = item(session, tenant.user_id, uploads, START, "upload")
        event = item(session, tenant.user_id, tenant.source_id, START, "calendar_event")
        first = _resolve(session, tenant, name="Sara Ahmed", email="sara@example.edu",
                         source_item_id=mail, source_type=SourceType.EML)  # fmt: skip
        again = _resolve(session, tenant, name="Sara A.", email="SARA@example.edu",
                         source_item_id=event, source_type=SourceType.CALENDAR)  # fmt: skip
        assert first and again and first.created and not again.created
        assert again.entity_id == first.entity_id and again.reason == "EMAIL_EXACT"
        names = _rows(
            session,
            "SELECT value_display FROM entity_aliases WHERE entity_id = :e AND alias_type = 'name'"
            " ORDER BY value_display",
            e=first.entity_id,
        )
        assert [r[0] for r in names] == ["Sara A.", "Sara Ahmed"]
        decisions = _rows(
            session, "SELECT decision, reason_code, policy_version FROM identity_decisions"
            " ORDER BY created_at, decision"
        )  # fmt: skip
        assert {tuple(d) for d in decisions} == {
            ("create", "NO_CANDIDATE", "identity-policy-v1.2"),
            ("link", "EMAIL_EXACT", "identity-policy-v1.2"),
        }
        # Seen again from the same item: the same mention, nothing new decided.
        assert _resolve(session, tenant, name="Sara Ahmed", email="sara@example.edu",
                        source_item_id=mail, source_type=SourceType.EML).reason == "SAME_MENTION"  # type: ignore[union-attr]  # fmt: skip


def test_a_shared_name_alone_never_merges_and_asks_with_context_or_a_new_address(
    database: Database, tenant: Tenant
) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        uploads = source(session, tenant.user_id, "upload", START)
        one, two, three = (item(session, tenant.user_id, uploads, START, "upload") for _ in "123")
        for target in (one, two):  # Bilal is in the first two messages, not the third
            observe(session, tenant.user_id, target, START, name="Bilal Ahmed",
                    email="bilal@example.edu", role="recipient")  # fmt: skip
        student = _resolve(session, tenant, name="Ali Khan", email="ali.khan@student.example.edu",
                           source_item_id=one, source_type=SourceType.EML)  # fmt: skip
        ta = _resolve(session, tenant, name="Ali Khan", email="ali.khan.ta@example.edu",
                      source_item_id=two, source_type=SourceType.EML)  # fmt: skip
        stranger = _resolve(session, tenant, name="Ali Khan", email="akhan@elsewhere.example.com",
                            source_item_id=three, source_type=SourceType.EML)  # fmt: skip
        assert student and ta and stranger
        assert len({student.entity_id, ta.entity_id, stranger.entity_id}) == 3  # never merged
        assert ta.review  # context (Bilal) → asked
        # No context, but the full name of a known person from an address new to them: how a
        # second (personal) address first appears, so it is a question too (the new-address
        # ask, M3-22b), never a merge.
        assert len(stranger.review) == 2
        pairs = _rows(
            session,
            "SELECT status, band, policy_version, features->>'context_overlap',"
            " features->>'same_name_new_address' FROM identity_candidates ORDER BY created_at",
        )
        assert [tuple(p) for p in pairs] == [
            ("needs_review", "ask_user", "identity-policy-v1.2", "true", "true"),
            ("needs_review", "ask_user", "identity-policy-v1.2", "false", "true"),
            ("needs_review", "ask_user", "identity-policy-v1.2", "false", "true"),
        ]
        # The three Ali Khans are one question: one feed item, not one per pair (M3-22b).
        feed = _rows(session, "SELECT kind, need_type, topic_key, status, title FROM notifications")
        assert [(f[0], f[1], f[3]) for f in feed] == [
            ("identity_review", "identity_review", "unread")
        ]
        assert feed[0][2] == f"identity:{ta.review[0]}" and "Ali" not in feed[0][4]


def test_a_first_name_that_may_be_several_people_is_one_question(
    database: Database, tenant: Tenant
) -> None:
    """M3-22b: "Ali" in a message both Ali Khans wrote in is a question about both, put to the
    user once; answering one pair keeps the question open, the last one closes it. A short name
    is never merged, and is not asked about without shared context."""
    from autonoetic.identity.review import answer, queue

    with tenant_transaction(database.app, tenant.user_id) as session:
        uploads = source(session, tenant.user_id, "upload", START)
        mail, elsewhere = (item(session, tenant.user_id, uploads, START, "upload") for _ in "12")
        student = _resolve(session, tenant, name="Ali Khan", email="ali.khan@student.example.edu",
                           source_item_id=mail, source_type=SourceType.EML)  # fmt: skip
        ta = _resolve(session, tenant, name="Ali Khan", email="ali.khan.ta@example.edu",
                      source_item_id=mail, source_type=SourceType.EML)  # fmt: skip
        assert student and ta and not ta.review  # two addresses on one message: two people
        evidence = _evidence(session, tenant, mail)
        ali = _resolve(session, tenant, name="Ali", source_item_id=mail,
                       source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION,
                       evidence_id=evidence)  # fmt: skip
        assert ali and ali.created and len(ali.review) == 2  # never merged, asked about both
        reasons = _rows(session, "SELECT DISTINCT features->>'short_name', band FROM"
                        " identity_candidates WHERE status = 'needs_review'")  # fmt: skip
        assert [tuple(r) for r in reasons] == [("true", "ask_user")]
        unread = "SELECT topic_key FROM notifications WHERE status = 'unread'"
        assert [r[0] for r in _rows(session, unread)] == [f"identity:{ali.review[0]}"]
        waiting = queue(session, START)
        assert len(waiting) == 2 and len({w.question_id for w in waiting} & set(ali.review)) == 1
        # "Ali" elsewhere, with nobody in common: no question.
        alone = _resolve(session, tenant, name="Ali", source_item_id=elsewhere,
                         source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION,
                         evidence_id=_evidence(session, tenant, elsewhere))  # fmt: skip
        assert alone and not alone.review
        first, second = ali.review
        answer(session, tenant.user_id, first, "different", START)
        assert [r[0] for r in _rows(session, unread)] == [f"identity:{second}"]  # still open
        answer(session, tenant.user_id, second, "same", START)
        assert _rows(session, unread) == []
        read = _rows(session, "SELECT count(*) FROM notifications WHERE status = 'read'")
        assert read[0][0] == 1  # one question, answered


def test_two_addresses_on_one_invite_are_two_people(database: Database, tenant: Tenant) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        event = item(session, tenant.user_id, tenant.source_id, START, "calendar_event")
        for email in ("ali.khan@student.example.edu", "ali.khan.ta@example.edu"):
            observe(session, tenant.user_id, event, START, name="Ali Khan", email=email)
        observe(session, tenant.user_id, event, START, name="Sara", email="sara@example.edu")
        assert intake_item(session, tenant.user_id, event, START) == 3
        rows = _rows(session, "SELECT status, features->>'context_overlap' FROM identity_candidates"
                     " WHERE band = 'keep_separate'")  # fmt: skip
        assert ("separate", "true") in [tuple(r) for r in rows]
        assert _rows(session, "SELECT count(*) FROM identity_candidates WHERE status ="
                     " 'needs_review'")[0][0] == 0  # fmt: skip


def test_role_accounts_never_merge_but_the_same_mailbox_is_one(
    database: Database, tenant: Tenant
) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        uploads = source(session, tenant.user_id, "upload", START)
        one, two = (item(session, tenant.user_id, uploads, START, "upload") for _ in "12")
        ayesha = _resolve(session, tenant, name="Dr. Ayesha Malik", email="ayesha@example.edu",
                          source_item_id=one, source_type=SourceType.EML)  # fmt: skip
        office = _resolve(session, tenant, name="Dr. Ayesha Malik", email="info@example.edu",
                          source_item_id=one, source_type=SourceType.EML)  # fmt: skip
        office_again = _resolve(session, tenant, name="SE Office", email="info@example.edu",
                                source_item_id=two, source_type=SourceType.EML)  # fmt: skip
        assert ayesha and office and office_again
        assert office.entity_id != ayesha.entity_id and office.review == []
        assert office_again.entity_id == office.entity_id
        assert office_again.reason == "ROLE_MAILBOX_SAME_ADDRESS"
        flagged = _rows(session, "SELECT is_role_account FROM entity_aliases WHERE"
                        " alias_type = 'email' AND value_normalized = 'info@example.edu'")  # fmt: skip
        assert {r[0] for r in flagged} == {True}


def test_an_extracted_name_never_merges_without_an_exact_address(
    database: Database, tenant: Tenant
) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        uploads = source(session, tenant.user_id, "upload", START)
        mail, doc, other_doc = (item(session, tenant.user_id, uploads, START, "upload")
                                for _ in "123")  # fmt: skip
        header = _resolve(session, tenant, name="Hira Siddiqui", email="hira@example.edu",
                          source_item_id=mail, source_type=SourceType.EML)  # fmt: skip
        evidence = _evidence(session, tenant, doc)
        named = _resolve(session, tenant, name="Hira Siddiqui", source_item_id=doc,
                         source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION,
                         evidence_id=evidence)  # fmt: skip
        again = _resolve(session, tenant, name="Dr. Hira Siddiqui", source_item_id=doc,
                         source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION,
                         evidence_id=evidence)  # fmt: skip
        with_address = _resolve(session, tenant, name="H. Siddiqui", email="hira@example.edu",
                                source_item_id=other_doc, source_type=SourceType.EXTRACTION,
                                origin=Origin.EXTRACTION,
                                evidence_id=_evidence(session, tenant, other_doc))  # fmt: skip
        assert header and named and again and with_address
        assert named.entity_id != header.entity_id and named.created
        assert again.entity_id == named.entity_id  # the same name in the same document
        assert with_address.entity_id == header.entity_id and with_address.reason == "EMAIL_EXACT"


def test_a_known_full_name_in_a_document_is_a_question_unless_two_people_have_it(
    database: Database, tenant: Tenant
) -> None:
    """M3-26: "Hira Siddiqui" in a document beside the Hira Siddiqui of an email header, with
    nothing in common, is one question, never a merge. A full name two people are known to
    have (two addresses on one invite) is not asked about on the name alone."""
    with tenant_transaction(database.app, tenant.user_id) as session:
        uploads = source(session, tenant.user_id, "upload", START)
        mail, doc, notes = (item(session, tenant.user_id, uploads, START, "upload") for _ in "123")
        invite_item = item(session, tenant.user_id, tenant.source_id, START, "calendar_event")
        header = _resolve(session, tenant, name="Hira Siddiqui", email="hira@example.edu",
                          source_item_id=mail, source_type=SourceType.EML)  # fmt: skip
        named = _resolve(session, tenant, name="Dr. Hira Siddiqui", source_item_id=doc,
                         source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION,
                         evidence_id=_evidence(session, tenant, doc))  # fmt: skip
        assert header and named and named.created and named.entity_id != header.entity_id
        assert named.reason == "REVIEW_SAME_FULL_NAME" and len(named.review) == 1
        pair = _rows(
            session,
            "SELECT status, band, features->>'same_full_name', features->>'context_overlap'"
            " FROM identity_candidates WHERE entity_id = :e",
            e=named.entity_id,
        )
        assert [tuple(r) for r in pair] == [("needs_review", "ask_user", "true", "false")]
        # A first name alone, or an initial, is not a full name: no question without context.
        short = _resolve(session, tenant, name="H. Siddiqui", source_item_id=notes,
                         source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION,
                         evidence_id=_evidence(session, tenant, notes))  # fmt: skip
        assert short and short.review == []

        # Two Ali Khans on one invite are two people (kept separate on that evidence) ...
        for email in ("ali.khan@student.example.edu", "ali.khan.ta@example.edu"):
            observe(session, tenant.user_id, invite_item, START, name="Ali Khan", email=email)
        assert intake_item(session, tenant.user_id, invite_item, START) == 2
        # ... so "Ali Khan" in a document points at neither, and is not asked about.
        other = item(session, tenant.user_id, uploads, START, "upload")
        ali = _resolve(session, tenant, name="Ali Khan", source_item_id=other,
                       source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION,
                       evidence_id=_evidence(session, tenant, other))  # fmt: skip
        assert ali and ali.created and ali.review == []
        assert ali.reason == "NAME_ONLY_NO_CONTEXT"
        merged = _rows(session, "SELECT count(*) FROM entity_redirects")
        assert merged[0][0] == 0  # nothing was merged on a name


def test_i_and_the_users_addresses_are_the_user(database: Database, tenant: Tenant) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        uploads = source(session, tenant.user_id, "upload", START)
        note = item(session, tenant.user_id, uploads, START, "upload")
        me = self_entity(session, tenant.user_id, START)
        i = _resolve(session, tenant, name="I", source_item_id=note,
                     source_type=SourceType.EXTRACTION, origin=Origin.EXTRACTION,
                     evidence_id=_evidence(session, tenant, note))  # fmt: skip
        header = _resolve(session, tenant, name="Ali Khan", email=tenant.email,
                          source_item_id=note, source_type=SourceType.EML, is_self=True)  # fmt: skip
        assert i and header and i.entity_id == header.entity_id == me.id
        assert i.reason == "IS_SELF"
        verified = _rows(session, "SELECT verified FROM entity_aliases WHERE entity_id = :e"
                         " AND alias_type = 'email'", e=me.id)  # fmt: skip
        assert [r[0] for r in verified] == [True]


def test_intake_reconciles_an_items_observations(database: Database, tenant: Tenant) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        event = item(session, tenant.user_id, tenant.source_id, START, "calendar_event")
        observe(session, tenant.user_id, event, START, name="Omar Farooq", email="omar@example.edu")
        observe(session, tenant.user_id, event, START, name="Zara", email="zara@example.edu")
        assert intake_item(session, tenant.user_id, event, START) == 2
        assert intake_item(session, tenant.user_id, event, START) == 2  # idempotent
        session.execute(text("DELETE FROM identity_observations WHERE email = 'zara@example.edu'"))
        intake_item(session, tenant.user_id, event, START)
        left = _rows(session, "SELECT value_normalized FROM entity_aliases WHERE"
                     " alias_type = 'email' ORDER BY 1")  # fmt: skip
        assert [r[0] for r in left] == ["omar@example.edu"]
        assert _rows(session, "SELECT count(*) FROM entities WHERE entity_type = 'person'"
                     " AND NOT is_self")[0][0] == 2  # Zara's entity waits for the orphan sweep  # fmt: skip


def _evidence(session: Session, tenant: Tenant, item_id: UUID) -> UUID:
    """A minimal evidence span in the item, for an extracted mention's provenance."""
    version = session.execute(
        text(
            "INSERT INTO document_versions (id, user_id, source_item_id, version_no,"
            " content_hash, created_at, updated_at) VALUES (gen_random_uuid(), :u, :i,"
            " (SELECT coalesce(max(version_no), 0) + 1 FROM document_versions"
            "  WHERE source_item_id = :i), 'h', now(), now()) RETURNING id"
        ),
        {"u": tenant.user_id, "i": item_id},
    ).scalar_one()
    chunk = session.execute(
        text(
            "INSERT INTO chunks (id, user_id, document_version_id, ordinal, text, char_start,"
            " char_end, token_count, text_hash) VALUES (gen_random_uuid(), :u, :v, 0,"
            " 'Hira Siddiqui', 0, 13, 2, 'sha256:' || repeat('0', 64)) RETURNING id"
        ),
        {"u": tenant.user_id, "v": version},
    ).scalar_one()
    return UUID(
        str(
            session.execute(
                text(
                    "INSERT INTO evidence (id, user_id, source_item_id, document_version_id,"
                    " chunk_id, span_start, span_end, doc_start, doc_end, excerpt_hash,"
                    " evidence_time, observed_at, source_authority, source_reliability,"
                    " origin_fingerprint, sensitivity, data_class) VALUES (gen_random_uuid(),"
                    " :u, :i, :v, :c, 0, 13, 0, 13, 'sha256:' || repeat('1', 64), now(), now(),"
                    " 'direct_participant', 0.8, 'fp', 'normal', 'synthetic') RETURNING id"
                ),
                {"u": tenant.user_id, "i": item_id, "v": version, "c": chunk},
            ).scalar_one()
        )
    )


def test_backfill_runs_intake_over_existing_items_once(database: Database, tenant: Tenant) -> None:
    """A20: observations stored before MVP2 1 are resolved by the backfill, idempotently."""
    with tenant_transaction(database.app, tenant.user_id) as session:
        event = item(session, tenant.user_id, tenant.source_id, START, "calendar_event")
        observe(session, tenant.user_id, event, START, name="Omar Farooq", email="omar@example.edu")
        observe(session, tenant.user_id, event, START, name="Dr. Zoë Khan", email=None)
    first = backfill_user(database.app, tenant.user_id, START)
    again = backfill_user(database.app, tenant.user_id, START)
    assert first == {"renormalized": 0, "items": 1, "mentions": 2}
    assert again == first
    with tenant_transaction(database.app, tenant.user_id) as session:
        rows = _rows(session, "SELECT value_normalized FROM entity_aliases ORDER BY 1")
        assert [r[0] for r in rows] == ["farooq omar", "khan zoe", "omar@example.edu"]
        assert (
            _rows(session, "SELECT count(*) FROM identity_decisions WHERE decision = 'create'")[0][
                0
            ]
            == 2
        )
