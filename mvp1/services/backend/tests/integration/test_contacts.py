"""MVP3 M3-03 Google Contacts: incremental consent, sync, identity, deletion and disconnect.

TC-4.6-02 (REQ-4.6-04, REQ-4.8-03): only names, email addresses and organizations are read and
kept, and a contact is authoritative alias evidence for identity resolution. Also the People
sync token and its ``EXPIRED_SYNC_TOKEN`` class of SRS Table 15, the per-purpose source
permissions of SRS 4.2, row-level security and the deletion cascade, against the real API,
worker dispatcher, sync runner and database roles, with the mock Google provider (People v1)
on a local port.
"""

from collections.abc import Iterator, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
import pytest
from autonoetic_contracts.enums import DataClass
from autonoetic_mock_providers import SMOKE_WORLD, MockServer, MockState
from autonoetic_mock_providers import people as mock_people
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.connectors.google_contacts.connector import PERSON_FIELDS
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.connectors.sdk.runner import SyncOutcome
from autonoetic.contacts.service import ContactsRuntime, sync_contacts_source
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.identity.resolver import intake_item
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.policy.context import AuthContext
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projections.relay import relay_once
from autonoetic.workers.dispatch import WorkerDeps, dispatch
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows
from tests.integration.identity_helpers import item, observe, source

pytestmark = pytest.mark.integration

API = "/api/v1"
SANA, ALI, NEWS, AYESHA = "people/c1001", "people/c1002", "people/c1003", "people/c1004"
# Fields the smoke contacts hold that must never be stored (REQ-4.6-04).
# Each needle has a space or a letter outside hex, so no random token, UUID or timestamp can
# contain it by chance.
NEVER_STORED = (
    "300 5550101",
    "Street 9",
    "17 April 1984",
    '"year": 1984',
    "prefers calls after six",
    "smoke-photo",
    "Omar Javed",
    "sana-javed.example.edu/private",
    "Associate Professor",
)
# The only columns a contact has (the schema test).
CONTACT_COLUMNS = {
    "id",
    "user_id",
    "source_id",
    "source_item_id",
    "resource_name",
    "names",
    "emails",
    "organizations",
    "etag",
    "provider_updated_at",
    "created_at",
    "updated_at",
    "row_version",
}


class NoVectors:
    """A vector store that keeps nothing: these tests are about the canonical store."""

    def upsert(self, *args: Any, **kwargs: Any) -> None:
        return None

    def delete(self, collection: str, ids: Sequence[str]) -> None:
        return None

    def list_ids(self, collection: str) -> set[str]:
        return set()

    def get(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {}

    def drop(self, collection: str) -> None:
        return None

    def query(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []


@pytest.fixture(scope="module")
def mock() -> Iterator[MockServer]:
    with MockServer(MockState.from_world(SMOKE_WORLD)) as server:
        yield server


@pytest.fixture(autouse=True)
def _reset_mock(mock: MockServer) -> None:
    mock.state.reset()


@pytest.fixture(scope="module")
def keyring() -> Keyring:
    return Keyring.from_spec(f"k1:{new_key()}", "k1")


class ContactsWorld:
    """API + worker + mock Google, sharing one simulated clock."""

    def __init__(self, db: Database, mock: MockServer, keyring: Keyring, root: Path) -> None:
        self.db, self.mock = db, mock
        self.clock = SimulatedClock(START)
        self.http = httpx.Client(timeout=2.0)
        self.sleeps: list[float] = []
        oauth = OAuthClientConfig(
            provider="google",
            client_id="mock-client-id",
            client_secret=SecretStr("mock-client-secret"),
            authorize_url=f"{mock.base_url}/o/oauth2/v2/auth",
            token_url=f"{mock.base_url}/token",
            revoke_url=f"{mock.base_url}/revoke",
            redirect_uri="http://testserver/api/v1/connections/google/callback",
        )
        self.calendar = CalendarRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{mock.base_url}/calendar/v3",
            sleep=self.sleeps.append,
        )
        self.runtime = ContactsRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{mock.base_url}/v1",
            sleep=self.sleeps.append,
        )
        self.deps = WorkerDeps(
            db.sync,
            FilesystemObjectStore(root),
            NoVectors(),
            HashingEmbedder(),
            self.clock,
            calendar=self.calendar,
            contacts=self.runtime,
        )
        self.settings = Settings(
            environment="test",
            google_client_id="mock-client-id",
            google_people_api_base=f"{mock.base_url}/v1",
        )

    def client(self, tenant: Tenant) -> TestClient:
        app = create_app(
            settings=self.settings, engine=self.db.app, clock=self.clock, calendar=self.calendar
        )
        client = TestClient(app)
        login = {"email": tenant.email, "password": PASSWORD}
        assert client.post(f"{API}/auth/login", json=login).status_code == 204
        return client

    def drain(self) -> None:
        for _ in range(30):
            result = relay_once(
                self.db.relay, lambda e: dispatch(self.deps, e), now=self.clock.now()
            )
            if result.published == 0:
                return
        raise AssertionError("outbox did not drain")

    def consent(self, client: TestClient, start_path: str) -> httpx.Response:
        start = client.post(start_path)
        assert start.status_code == 200, start.text
        consent = self.http.get(start.json()["authorization_url"], follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        return client.get(
            f"{API}/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )

    def connect(self, client: TestClient) -> dict[str, Any]:
        """Google connected for Calendar, then Contacts added by incremental consent."""
        calendar = self.consent(client, f"{API}/connections/google/start")
        assert calendar.status_code == 200, calendar.text
        contacts = self.consent(client, f"{API}/connections/google_contacts/start")
        assert contacts.status_code == 200, contacts.text
        body: dict[str, Any] = contacts.json()
        return body

    def collect(self, client: TestClient, on: bool = True, status: int = 200) -> dict[str, Any]:
        response = client.put(f"{API}/connections/google_contacts", json={"collect": on})
        assert response.status_code == status, response.text
        body: dict[str, Any] = response.json()
        return body

    def source_of(self, tenant: Tenant) -> UUID:
        rows = owner_rows(
            self.db,
            "SELECT id FROM sources WHERE user_id = :u AND source_type = 'contacts'",
            u=tenant.user_id,
        )
        source_id: UUID = rows[0][0]
        return source_id

    def sync(self, tenant: Tenant, kind: str = "poll") -> SyncOutcome:
        outcome = sync_contacts_source(
            self.db.sync,
            self.runtime,
            self.clock,
            user_id=tenant.user_id,
            source_id=self.source_of(tenant),
            kind=kind,
        )
        assert outcome is not None
        self.drain()
        return outcome

    def contacts(self, tenant: Tenant) -> dict[str, Any]:
        rows = owner_rows(
            self.db,
            "SELECT c.*, i.status AS item_status FROM contacts c"
            " JOIN source_items i ON i.id = c.source_item_id WHERE c.user_id = :u",
            u=tenant.user_id,
        )
        return {r.resource_name: r for r in rows}

    def person_of(self, tenant: Tenant, email: str) -> UUID | None:
        """The person (after merges) holding an address."""
        rows = owner_rows(
            self.db,
            "SELECT DISTINCT entity_canonical_id(a.entity_id) FROM entity_aliases a"
            " WHERE a.user_id = :u AND a.alias_type = 'email' AND a.value_normalized = :e",
            u=tenant.user_id,
            e=email,
        )
        assert len(rows) <= 1, rows
        return rows[0][0] if rows else None

    def change(self, change: dict[str, Any]) -> None:
        """A change at Google, an hour on, stamped by the mock's own clock."""
        self.clock.advance(timedelta(hours=1))
        self.mock.state.now = self.clock.now()
        self.mock.state.people.apply_change(change)

    def people_queries(self) -> list[dict[str, list[str]]]:
        return [
            parse_qs(query)
            for _, path, query in self.mock.state.query_log
            if path == "/v1/people/me/connections"
        ]


@pytest.fixture
def world(
    database: Database, mock: MockServer, keyring: Keyring, tmp_path: Path
) -> Iterator[ContactsWorld]:
    with database.owner.begin() as conn:  # only this test's events and schedules
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
        conn.execute(text("UPDATE sync_schedule SET next_poll_at = 'infinity'"))
    harness = ContactsWorld(database, mock, keyring, tmp_path / "objects")
    mock.state.now = START
    yield harness
    harness.http.close()


def contacts_tenant(database: Database, label: str) -> Tenant:
    """A tenant whose only live Google connection is the one the test makes."""
    tenant = make_tenant(database.app, START, label=label)
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE connected_accounts SET status = 'disconnected' WHERE id = :a"),
            {"a": tenant.account_id},
        )
    return tenant


@pytest.fixture
def owner(database: Database) -> Tenant:
    return contacts_tenant(database, "contacts")


def headers_and_invites(database: Database, tenant: Tenant) -> dict[str, UUID]:
    """What MVP 2's sources already told identity resolution before Contacts is connected: an
    email from Dr. Sana Javed, two invites naming Ali Khan at two different addresses, and an
    invite organized by Dr. Ayesha Malik."""
    with tenant_transaction(database.app, tenant.user_id) as session:
        mail = source(session, tenant.user_id, "gmail_label", START)
        calendar = source(session, tenant.user_id, "gcal_calendar", START)
        message = item(session, tenant.user_id, mail, START, "email_message")
        observe(session, tenant.user_id, message, START, name="Dr. Sana Javed",
                email="sana.javed@example.edu", role="sender")  # fmt: skip
        intake_item(session, tenant.user_id, message, START)
        for address in ("ali.khan@example.org", "ali.khan@example.edu"):
            invite = item(session, tenant.user_id, calendar, START, "calendar_event")
            observe(session, tenant.user_id, invite, START, name="Ali Khan", email=address)
            intake_item(session, tenant.user_id, invite, START)
        invite = item(session, tenant.user_id, calendar, START, "calendar_event")
        observe(session, tenant.user_id, invite, START, name="Dr. Ayesha Malik",
                email="supervisor@example.edu", role="organizer")  # fmt: skip
        intake_item(session, tenant.user_id, invite, START)
    found = {}
    for address in ("sana.javed@example.edu", "ali.khan@example.org", "ali.khan@example.edu",
                    "supervisor@example.edu"):  # fmt: skip
        rows = owner_rows(
            database,
            "SELECT entity_id FROM entity_aliases WHERE user_id = :u AND value_normalized = :e",
            u=tenant.user_id,
            e=address,
        )
        found[address] = rows[0][0]
    return found


def connected(world: ContactsWorld, owner: Tenant) -> TestClient:
    """Signed in, Contacts granted, collection started and synced once."""
    client = world.client(owner)
    world.connect(client)
    world.collect(client)
    world.drain()  # the first sync, requested when collection started
    return client


def decisions(world: ContactsWorld, tenant: Tenant, reason: str) -> list[Any]:
    return owner_rows(
        world.db,
        "SELECT decision, entity_ids, actor FROM identity_decisions WHERE user_id = :u"
        " AND reason_code = :r ORDER BY created_at, id",
        u=tenant.user_id,
        r=reason,
    )


# --- TC-4.6-02 -----------------------------------------------------------------------------------


def test_tc_4_6_02_contacts_are_authoritative_alias_evidence(
    world: ContactsWorld, owner: Tenant, database: Database
) -> None:
    before = headers_and_invites(database, owner)
    # MVP 2's rule kept the two Ali Khan addresses apart (a display name alone never merges).
    assert before["ali.khan@example.org"] != before["ali.khan@example.edu"]
    client = world.client(owner)
    body = world.connect(client)
    # Granting reads nothing yet (REQ-4.2-02).
    assert body["contacts"]["granted"] is True and body["contacts"]["collecting"] is False
    assert world.people_queries() == []
    started = world.collect(client)
    assert started["collecting"] is True
    world.drain()

    # Only the three fields were asked for, on every request.
    queries = world.people_queries()
    assert queries and all(q["personFields"] == [PERSON_FIELDS] for q in queries)
    contacts = world.contacts(owner)
    assert set(contacts) == {SANA, ALI, NEWS, AYESHA}
    sana = contacts[SANA]
    assert sana.names == ["Dr. Sana Javed"]
    assert sana.emails == ["sana.javed@example.edu", "sana.javed.home@mail.example.com"]
    assert sana.organizations == ["Example University"]

    # The contact matching the email header links to the header's person: no new person, and
    # its other address and name become that person's verified aliases.
    sana_person = before["sana.javed@example.edu"]
    assert world.person_of(owner, "sana.javed.home@mail.example.com") == sana_person
    aliases = owner_rows(
        world.db,
        "SELECT alias_type, value_normalized, verified, source_type FROM entity_aliases"
        " WHERE entity_id = :e AND source_type = 'contacts' ORDER BY alias_type, value_normalized",
        e=sana_person,
    )
    assert [(a.alias_type, a.value_normalized, a.verified) for a in aliases] == [
        ("email", "sana.javed.home@mail.example.com", True),
        ("email", "sana.javed@example.edu", True),
        ("name", "javed sana", False),
    ]
    # The contact holding both Ali Khan addresses merges the two people, as the user's word.
    org, edu = before["ali.khan@example.org"], before["ali.khan@example.edu"]
    assert world.person_of(owner, "ali.khan@example.org") == world.person_of(
        owner, "ali.khan@example.edu"
    )
    merges = decisions(world, owner, "AUTHORITATIVE_CONTACT")
    merged = [d for d in merges if d.decision == "merge"]
    assert len(merged) == 1 and set(merged[0].entity_ids) == {org, edu}
    assert merged[0].actor == "system"
    pair = owner_rows(
        world.db,
        "SELECT status, source_type, band, decided_by FROM identity_candidates"
        " WHERE user_id = :u AND source_type = 'contacts'",
        u=owner.user_id,
    )
    # The merge, and the name-only pair (Ayesha Malik) the system kept apart without asking.
    assert sorted((p.status, p.band, p.decided_by) for p in pair) == [
        ("merged", "auto_merge", "system"),
        ("separate", "keep_separate", "system"),
    ]
    # A name alone merges nothing: "Ayesha Malik" stays apart from "Dr. Ayesha Malik".
    ayesha = owner_rows(
        world.db,
        "SELECT DISTINCT entity_canonical_id(entity_id) FROM entity_aliases"
        " WHERE source_item_id = :i",
        i=contacts[AYESHA].source_item_id,
    )
    assert [r[0] for r in ayesha] != [before["supervisor@example.edu"]]
    assert world.person_of(owner, "supervisor@example.edu") == before["supervisor@example.edu"]
    # The shared mailbox is its own entity, merged with nobody.
    news = world.person_of(owner, "news@example.com")
    assert news not in (sana_person, world.person_of(owner, "ali.khan@example.org"))
    role = owner_rows(
        world.db,
        "SELECT verified, is_role_account FROM entity_aliases WHERE value_normalized ="
        " 'news@example.com' AND user_id = :u",  # the owner connection sees every user's rows
        u=owner.user_id,
    )
    assert [(r.verified, r.is_role_account) for r in role] == [(False, True)]

    summary = client.get(f"{API}/connections/google_contacts").json()
    assert (summary["contacts"], summary["people"]) == (4, 4)
    listed = client.get(f"{API}/contacts").json()["items"]
    by_name = {c["names"][0]: c for c in listed}
    assert by_name["Dr. Sana Javed"]["entity_id"] == str(sana_person)
    assert set(by_name["Dr. Sana Javed"]) == {
        "id", "names", "emails", "organizations", "entity_id", "updated_at"
    }  # fmt: skip


def test_no_other_contact_field_is_stored_even_when_google_sends_it(
    world: ContactsWorld, owner: Tenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The schema test (REQ-4.6-04): a contact has only these columns, and a People API that
    sends every field anyway (phones, addresses, birthdays, notes, photos, relations, URLs,
    job titles) leaves none of them anywhere in the database."""
    columns = owner_rows(
        world.db,
        "SELECT column_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND table_name = 'contacts'",
    )
    assert {c[0] for c in columns} == CONTACT_COLUMNS
    monkeypatch.setattr(mock_people, "_shown", lambda person, fields: person)
    connected(world, owner)
    assert len(world.contacts(owner)) == 4
    tables = owner_rows(
        world.db,
        "SELECT table_schema, table_name FROM information_schema.tables"
        " WHERE table_schema IN ('public', 'secrets') AND table_type = 'BASE TABLE'",
    )
    with world.db.owner.connect() as conn:
        for schema, table in tables:
            for needle in NEVER_STORED:
                found = conn.execute(
                    text(f'SELECT count(*) FROM "{schema}"."{table}" t WHERE t::text ILIKE :n'),
                    {"n": f"%{needle}%"},
                ).scalar_one()
                assert found == 0, f"{needle!r} stored in {schema}.{table}"
    # The source item carries no name either.
    titles = owner_rows(
        world.db,
        "SELECT DISTINCT title FROM source_items WHERE source_id = :s",
        s=world.source_of(owner),
    )
    assert [t[0] for t in titles] == ["Contact"]


# --- sync ----------------------------------------------------------------------------------------


def test_changes_arrive_by_sync_token_and_an_organization_leaves_identity_alone(
    world: ContactsWorld, owner: Tenant
) -> None:
    connected(world, owner)
    cursor = owner_rows(
        world.db,
        "SELECT cursor_type, value FROM sync_cursors WHERE source_id = :s",
        s=world.source_of(owner),
    )[0]
    assert cursor.cursor_type == "people_sync_token" and cursor.value
    decided = len(owner_rows(world.db, "SELECT id FROM identity_decisions"))
    world.change(
        {"op": "patch", "resource_name": SANA,
         "fields": {"organizations": [{"name": "Another University"}]}}
    )  # fmt: skip
    outcome = world.sync(owner)
    assert outcome.status == "succeeded" and not outcome.resynced
    assert outcome.items_seen == 1 and outcome.items_changed == 1
    assert world.people_queries()[-1]["syncToken"] == [cursor.value]
    assert world.contacts(owner)[SANA].organizations == ["Another University"]
    assert len(owner_rows(world.db, "SELECT id FROM identity_decisions")) == decided
    # A new address joins the person.
    world.change(
        {"op": "patch", "resource_name": AYESHA,
         "fields": {"emailAddresses": [{"value": "ayesha.malik@example.net"}]}}
    )  # fmt: skip
    world.sync(owner)
    assert world.person_of(owner, "ayesha.malik@example.net") is not None
    # A redelivered contact (same etag) changes nothing.
    again = world.sync(owner)
    assert again.items_changed == 0


def test_an_expired_sync_token_forces_one_full_resync(world: ContactsWorld, owner: Tenant) -> None:
    """SRS Table 15, People ``EXPIRED_SYNC_TOKEN``: one full listing, no duplicates, and a
    contact deleted meanwhile (which the full listing no longer shows) leaves use."""
    connected(world, owner)
    before = world.contacts(owner)
    world.change({"op": "delete", "resource_name": NEWS})
    world.mock.state.people.invalidate_sync_tokens()
    outcome = world.sync(owner)
    assert outcome.status == "succeeded" and outcome.resynced
    assert outcome.error_code == "cursor_invalid"
    assert outcome.items_changed == 0 and outcome.items_deleted == 1
    queries = world.people_queries()
    assert "syncToken" in queries[-2] and "syncToken" not in queries[-1]  # refused, then full
    after = world.contacts(owner)
    assert set(after) == set(before)
    assert after[NEWS].item_status == "deleted_at_provider"
    assert world.person_of(owner, "news@example.com") is None  # its evidence is retracted
    cursor = owner_rows(
        world.db,
        "SELECT full_sync_required, value FROM sync_cursors WHERE source_id = :s",
        s=world.source_of(owner),
    )[0]
    assert cursor.full_sync_required is False and cursor.value
    # A token older than Google's 7 days expires on its own too.
    world.clock.advance(timedelta(days=8))
    world.mock.state.now = world.clock.now()
    assert world.sync(owner).resynced


def test_a_deleted_contact_undoes_its_merge(
    world: ContactsWorld, owner: Tenant, database: Database
) -> None:
    before = headers_and_invites(database, owner)
    connected(world, owner)
    assert world.person_of(owner, "ali.khan@example.org") == world.person_of(
        owner, "ali.khan@example.edu"
    )
    world.change({"op": "delete", "resource_name": ALI})
    outcome = world.sync(owner)
    assert outcome.items_deleted == 1
    # The merge rested on the contact alone: it is undone, exactly.
    assert world.person_of(owner, "ali.khan@example.org") == before["ali.khan@example.org"]
    assert world.person_of(owner, "ali.khan@example.edu") == before["ali.khan@example.edu"]
    undone = decisions(world, owner, "SYSTEM_UNMERGE")
    assert len(undone) == 1 and undone[0].decision == "unmerge"
    left = owner_rows(
        world.db,
        "SELECT count(*) FROM entity_aliases WHERE source_item_id = :i",
        i=world.contacts(owner)[ALI].source_item_id,
    )
    assert left[0][0] == 0


def test_a_users_answer_outranks_a_contact(
    world: ContactsWorld, owner: Tenant, database: Database
) -> None:
    """Unmerged by the user, the two Ali Khans stay apart when the contact is read again."""
    before = headers_and_invites(database, owner)
    client = connected(world, owner)
    merged_away = next(
        e for e in (before["ali.khan@example.org"], before["ali.khan@example.edu"])
        if owner_rows(world.db, "SELECT status FROM entities WHERE id = :e", e=e)[0][0]
        == "merged"
    )  # fmt: skip
    response = client.post(f"{API}/entities/{merged_away}/unmerge")
    assert response.status_code in (200, 204), response.text
    world.change(
        {"op": "patch", "resource_name": ALI, "fields": {"names": [{"displayName": "Ali K."}]}}
    )
    world.sync(owner)
    assert world.person_of(owner, "ali.khan@example.org") != world.person_of(
        owner, "ali.khan@example.edu"
    )


# --- permissions, RLS, deletion and disconnect ---------------------------------------------------


def test_collection_needs_the_grant(world: ContactsWorld, owner: Tenant) -> None:
    client = world.client(owner)
    calendar = world.consent(client, f"{API}/connections/google/start")
    assert calendar.status_code == 200
    refused = client.put(f"{API}/connections/google_contacts", json={"collect": True})
    assert refused.status_code == 403
    # Unticking Contacts at Google's consent is refused, and Calendar stays.
    world.mock.state.oauth.granted_scopes = "https://www.googleapis.com/auth/calendar.readonly"
    unticked = world.consent(client, f"{API}/connections/google_contacts/start")
    assert unticked.status_code == 403
    assert world.people_queries() == []


def test_each_purpose_is_permitted_per_source(world: ContactsWorld, owner: Tenant) -> None:
    client = connected(world, owner)
    source_id = world.source_of(owner)
    assert len(client.get(f"{API}/contacts").json()["items"]) == 4
    assert (
        client.get(f"{API}/contacts", params={"purpose": "research_export"}).json()["items"] == []
    )
    denied = client.post(f"{API}/sources/{source_id}/permissions/chat/deny")
    assert denied.status_code in (200, 204), denied.text
    assert client.get(f"{API}/contacts").json()["items"] == []
    page = client.get(f"{API}/contacts", params={"purpose": "planning", "limit": 3}).json()
    assert len(page["items"]) == 3 and page["next_cursor"]
    rest = client.get(
        f"{API}/contacts", params={"purpose": "planning", "cursor": page["next_cursor"]}
    ).json()
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None


def test_another_user_sees_none_of_the_contacts(
    world: ContactsWorld, owner: Tenant, database: Database
) -> None:
    connected(world, owner)
    other = contacts_tenant(database, "contacts-other")
    with tenant_transaction(database.app, other.user_id) as session:
        assert session.execute(text("SELECT count(*) FROM contacts")).scalar_one() == 0
        contact_id = world.contacts(owner)[SANA].id
        eligible = session.execute(
            text("SELECT contact_eligible(:c, 'chat')"), {"c": contact_id}
        ).scalar_one()
        assert eligible is False
    assert world.client(other).get(f"{API}/contacts").json()["items"] == []


def test_deleting_a_contact_item_leaves_no_residue(
    world: ContactsWorld, owner: Tenant, database: Database
) -> None:
    headers_and_invites(database, owner)
    connected(world, owner)
    ali = world.contacts(owner)[ALI]
    ctx = AuthContext(owner.user_id, owner.user_id, DataClass.SYNTHETIC)
    request_id = request_document_deletion(
        world.db.app, ctx, ali.source_item_id, now=world.clock.now()
    )
    world.drain()
    status = owner_rows(
        world.db, "SELECT status, report FROM deletion_requests WHERE id = :r", r=request_id
    )[0]
    assert status.status == "completed", status.report
    assert ALI not in world.contacts(owner)
    assert world.person_of(owner, "ali.khan@example.org") != world.person_of(
        owner, "ali.khan@example.edu"
    )
    assert len(world.contacts(owner)) == 3


@pytest.mark.parametrize("choice", ["stop_collection", "stop_and_exclude", "stop_and_delete"])
def test_disconnecting_contacts_with_each_choice(
    world: ContactsWorld, owner: Tenant, choice: str
) -> None:
    client = connected(world, owner)
    response = client.post(f"{API}/connections/google_contacts/disconnect", json={"choice": choice})
    assert response.status_code == 200, response.text
    world.drain()
    source = owner_rows(
        world.db,
        "SELECT connection_status, retained_data_policy FROM sources WHERE id = :s",
        s=world.source_of(owner),
    )[0]
    assert source.connection_status == "disconnected"
    listed = client.get(f"{API}/contacts").json()["items"]
    if choice == "stop_collection":
        assert len(listed) == 4 and source.retained_data_policy == "usable"
    elif choice == "stop_and_exclude":
        assert listed == [] and len(world.contacts(owner)) == 4  # kept, never used
    else:
        assert listed == [] and world.contacts(owner) == {}
        aliases = owner_rows(
            world.db,
            "SELECT count(*) FROM entity_aliases WHERE user_id = :u AND source_type = 'contacts'",
            u=owner.user_id,
        )
        assert aliases[0][0] == 0
    # The Google grant is shared with Calendar: the token stays.
    account_id = response.json()["account_id"]
    tokens = owner_rows(
        world.db,
        "SELECT count(*) FROM secrets.oauth_tokens WHERE connected_account_id = :a",
        a=account_id,
    )
    assert tokens[0][0] == 1
    # Collecting again lists everything afresh.
    if choice != "stop_and_delete":
        world.collect(client)
        world.drain()
        assert "syncToken" not in world.people_queries()[-1]
