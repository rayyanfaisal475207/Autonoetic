"""Connector SDK contract suite (Foundation 9; extended to Drive, MVP2 4, Gmail, MVP2 5,
Google Tasks, MVP3 M3-02, and Google Contacts, MVP3 M3-03).

Runs the real SDK, the Google connectors and the real database roles against the mock provider
on a local port, for every fault scenario the plan requires ("Required scenario tests"). The
reference Calendar connector has its own scenarios; the ``test_contract_*`` scenarios run the
same contract for Calendar, Drive, Gmail, Tasks and Contacts alike. Sleeping is injected, so retries are
verified without waiting.
"""

import base64
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
import pytest
from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.ids import uuid7
from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockServer, MockState
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from autonoetic.clock import SimulatedClock
from autonoetic.connectors.gmail.connector import GmailConfig, GmailConnector, classify_gmail
from autonoetic.connectors.google_calendar.connector import (
    GoogleCalendarConfig,
    GoogleCalendarConnector,
    classify_google,
)
from autonoetic.connectors.google_contacts.connector import (
    CONTACTS_READONLY_SCOPE,
    PERSON_FIELDS,
    GoogleContactsConfig,
    GoogleContactsConnector,
    classify_people,
)
from autonoetic.connectors.google_drive.connector import (
    GoogleDriveConfig,
    GoogleDriveConnector,
    classify_drive,
)
from autonoetic.connectors.google_tasks.connector import (
    TASKS_READONLY_SCOPE,
    GoogleTasksConfig,
    GoogleTasksConnector,
    classify_tasks,
)
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.oauth import (
    OAuthClientConfig,
    OAuthStateError,
    begin_authorization,
    complete_authorization,
    revoke_token,
)
from autonoetic.connectors.sdk.runner import SourceNotSyncableError, SyncOutcome, run_sync
from autonoetic.connectors.sdk.status import SyncState
from autonoetic.connectors.sdk.tokens import (
    StoredTokenSource,
    delete_tokens,
    rotate_token_keys,
    store_tokens,
)
from autonoetic.connectors.sdk.types import SyncBudget
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import OAuthTokens, Source
from autonoetic.policy.context import AuthContext
from tests.integration.helpers import START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

PRIMARY = "student@example.edu"
FAMILY = "family@group.calendar.example.com"
PRIMARY_EVENTS = 5


@pytest.fixture(scope="module")
def mock() -> Iterator[MockServer]:
    with MockServer(MockState.from_world(SMOKE_WORLD)) as server:
        yield server


@pytest.fixture(autouse=True)
def _reset_mock(mock: MockServer) -> None:
    mock.state.reset()


@pytest.fixture
def request_cleanup() -> Iterator[Any]:
    """Register httpx clients to close at the end of the test."""
    clients: list[httpx.Client] = []
    yield clients.append
    for client in clients:
        client.close()


@pytest.fixture(scope="module")
def keyring() -> Keyring:
    return Keyring.from_spec(f"k1:{new_key()}", "k1")


def oauth_config(mock: MockServer) -> OAuthClientConfig:
    return OAuthClientConfig(
        provider="google",
        client_id="mock-client-id",
        client_secret=SecretStr("mock-client-secret"),
        authorize_url=f"{mock.base_url}/o/oauth2/v2/auth",
        token_url=f"{mock.base_url}/token",
        revoke_url=f"{mock.base_url}/revoke",
        redirect_uri="http://localhost:8000/api/v1/connectors/google/callback",
    )


class Sink:
    """Idempotent test sink: one record per provider item and version."""

    def __init__(self) -> None:
        self.items: dict[str, SourceItemEnvelope] = {}
        self.calls = 0

    def __call__(self, session: Session, item: SourceItemEnvelope) -> bool:
        self.calls += 1
        current = self.items.get(item.provider_item_id)
        if current is not None and current.provider_version == item.provider_version:
            return False
        self.items[item.provider_item_id] = item
        return True


@dataclass
class Harness:
    db: Database
    mock: MockServer
    tenant: Tenant
    source_id: UUID
    keyring: Keyring
    clock: SimulatedClock = field(default_factory=lambda: SimulatedClock(START))
    sleeps: list[float] = field(default_factory=list)
    sink: Sink = field(default_factory=Sink)
    page_size: int = 2
    # Wide enough that a fault-free retry on a busy CI runner never times out too; the fault
    # delays below must stay above it.
    timeout_s: float = 2.0
    # Runs during each backoff wait: what the user may do between two attempts.
    during_wait: Callable[[], None] | None = None

    def __post_init__(self) -> None:
        self.http = httpx.Client(timeout=self.timeout_s)

    def wait(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        if self.during_wait is not None:
            self.during_wait()

    @property
    def ctx(self) -> AuthContext:
        return AuthContext(self.tenant.user_id, self.tenant.user_id, DataClass.SYNTHETIC)

    def connector(self, keyring: Keyring | None = None) -> GoogleCalendarConnector:
        tokens = StoredTokenSource(
            self.db.sync,
            user_id=self.tenant.user_id,
            account_id=self.tenant.account_id,
            keyring=keyring or self.keyring,
            oauth=oauth_config(self.mock),
            http=self.http,
            clock=self.clock,
        )
        http = ProviderHttp(
            self.http,
            tokens,
            now=self.clock.now,
            sleep=self.wait,
            classify=classify_google,
            rand=lambda: 0.0,
        )
        config = GoogleCalendarConfig(
            api_base=f"{self.mock.base_url}/calendar/v3", page_size=self.page_size
        )
        return GoogleCalendarConnector(http, config)

    def sync(self, budget: SyncBudget | None = None) -> SyncOutcome:
        return run_sync(
            self.db.sync,
            self.connector(),
            user_id=self.tenant.user_id,
            source_id=self.source_id,
            sink=self.sink,
            clock=self.clock,
            budget=budget,
        )

    def faults(self, *faults: Fault) -> None:
        self.mock.state.faults.extend(faults)

    def requests_to(self, fragment: str) -> int:
        return sum(1 for _, path in self.mock.state.requests if fragment in path)

    def cursor(self) -> tuple[Any, Any]:
        row = owner_rows(
            self.db,
            "SELECT value, full_sync_required FROM sync_cursors WHERE source_id = :s",
            s=self.source_id,
        )
        return (row[0][0], row[0][1]) if row else (None, None)

    def source_state(self) -> tuple[str, str]:
        row = owner_rows(
            self.db,
            "SELECT connection_status, retrieval_blocked_reason FROM sources WHERE id = :s",
            s=self.source_id,
        )[0]
        return row[0], row[1]


def connect(
    db: Database,
    mock: MockServer,
    tenant: Tenant,
    keyring: Keyring,
    http: httpx.Client,
    scopes: list[str] | None = None,
) -> None:
    """Full PKCE flow against the mock, then store the encrypted tokens."""
    config = oauth_config(mock)
    ctx = AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)
    with tenant_transaction(db.app, tenant.user_id) as session:
        redirect = begin_authorization(
            session,
            ctx,
            config,
            scopes or ["https://www.googleapis.com/auth/calendar.readonly"],
            keyring=keyring,
            now=START,
        )
    consent = http.get(redirect.url, follow_redirects=False)
    query = parse_qs(urlparse(consent.headers["location"]).query)
    assert query["state"] == [redirect.state]
    with tenant_transaction(db.app, tenant.user_id) as session:
        tokens = complete_authorization(
            session,
            config,
            code=query["code"][0],
            state=redirect.state,
            keyring=keyring,
            http=http,
            now=START,
        )
        store_tokens(session, tenant.account_id, tokens, keyring=keyring, now=START)


def add_calendar_source(db: Database, tenant: Tenant, calendar_id: str) -> UUID:
    source_id = uuid7(START)
    with tenant_transaction(db.app, tenant.user_id) as session:
        session.add(
            Source(
                id=source_id,
                user_id=tenant.user_id,
                connected_account_id=tenant.account_id,
                source_type="gcal_calendar",
                provider_container_id=calendar_id,
                display_name=calendar_id,
                connection_status="connected",
                retained_data_policy="usable",
                retrieval_blocked_reason="none",
                default_authority="system_of_record",
                default_reliability=0.9,
                default_sensitivity="normal",
                created_at=START,
                row_version=1,
            )
        )
    return source_id


@pytest.fixture
def harness(database: Database, mock: MockServer, keyring: Keyring) -> Iterator[Harness]:
    tenant = make_tenant(database.app, START, label="cal")
    h = Harness(database, mock, tenant, add_calendar_source(database, tenant, PRIMARY), keyring)
    connect(database, mock, tenant, keyring, h.http)
    yield h
    h.http.close()


# --- OAuth and token storage ----------------------------------------------------------------


def test_connect_stores_tokens_encrypted_and_unreadable_by_the_api(harness: Harness) -> None:
    rows = owner_rows(
        harness.db,
        "SELECT key_id, enc_access, enc_refresh FROM secrets.oauth_tokens WHERE connected_account_id = :a",
        a=harness.tenant.account_id,
    )
    assert len(rows) == 1 and rows[0].key_id == "k1"
    issued = list(harness.mock.state.access_tokens)
    assert issued and all(token.encode() not in bytes(rows[0].enc_access) for token in issued)
    with pytest.raises(ProgrammingError, match="permission denied"):
        with tenant_transaction(harness.db.app, harness.tenant.user_id) as session:
            session.execute(text("SELECT * FROM secrets.oauth_tokens")).all()
    assert harness.connector()._http._tokens.access_token() in issued  # type: ignore[attr-defined]


def test_authorization_state_is_single_use_per_user_and_expires(
    database: Database,
    mock: MockServer,
    keyring: Keyring,
    request_cleanup,  # type: ignore[no-untyped-def]
) -> None:
    a = make_tenant(database.app, START, label="st-a")
    b = make_tenant(database.app, START, label="st-b")
    config = oauth_config(mock)
    http = httpx.Client(timeout=2)
    request_cleanup(http)
    ctx_a = AuthContext(a.user_id, a.user_id, DataClass.SYNTHETIC)

    def begin() -> tuple[str, str]:
        with tenant_transaction(database.app, a.user_id) as session:
            redirect = begin_authorization(
                session, ctx_a, config, ["scope"], keyring=keyring, now=START
            )
        location = http.get(redirect.url, follow_redirects=False).headers["location"]
        return parse_qs(urlparse(location).query)["code"][0], redirect.state

    code, state = begin()
    with pytest.raises(OAuthStateError, match="unknown"):  # B cannot use A's state (RLS)
        with tenant_transaction(database.app, b.user_id) as session:
            complete_authorization(
                session, config, code=code, state=state, keyring=keyring, http=http, now=START
            )
    with tenant_transaction(database.app, a.user_id) as session:
        complete_authorization(
            session, config, code=code, state=state, keyring=keyring, http=http, now=START
        )
    with pytest.raises(OAuthStateError, match="already used"):
        with tenant_transaction(database.app, a.user_id) as session:
            complete_authorization(
                session, config, code=code, state=state, keyring=keyring, http=http, now=START
            )

    code, state = begin()
    with pytest.raises(OAuthStateError, match="expired"):
        with tenant_transaction(database.app, a.user_id) as session:
            complete_authorization(
                session,
                config,
                code=code,
                state=state,
                keyring=keyring,
                http=http,
                now=START + timedelta(minutes=11),
            )


def test_code_without_the_pkce_verifier_is_useless(mock: MockServer, request_cleanup) -> None:  # type: ignore[no-untyped-def]
    http = httpx.Client(timeout=2)
    request_cleanup(http)
    location = http.get(
        f"{mock.base_url}/o/oauth2/v2/auth",
        params={
            "client_id": "mock-client-id",
            "response_type": "code",
            "redirect_uri": "http://x/cb",
            "state": "s",
            "code_challenge": "c" * 43,
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    ).headers["location"]
    code = parse_qs(urlparse(location).query)["code"][0]
    response = http.post(
        f"{mock.base_url}/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "mock-client-id",
            "client_secret": "mock-client-secret",
            "code": code,
            "redirect_uri": "http://x/cb",
            "code_verifier": "stolen-code-wrong-verifier",
        },
    )
    assert response.json()["error"] == "invalid_grant"


def test_tokens_are_tenant_isolated(harness: Harness, database: Database) -> None:
    other = make_tenant(database.app, START, label="other")
    with tenant_transaction(database.sync, other.user_id) as session:
        assert session.get(OAuthTokens, harness.tenant.account_id) is None


def test_key_rotation_reencrypts_without_downtime(harness: Harness) -> None:
    old_key = harness.keyring.keys["k1"]
    k2 = new_key()
    rotating = Keyring({"k1": old_key, **Keyring.from_spec(f"k2:{k2}", "k2").keys}, "k2")
    assert rotate_token_keys(harness.db.sync, harness.tenant.user_id, rotating, now=START) == 1
    assert (
        owner_rows(
            harness.db,
            "SELECT key_id FROM secrets.oauth_tokens WHERE connected_account_id = :a",
            a=harness.tenant.account_id,
        )[0][0]
        == "k2"
    )
    only_new = Keyring.from_spec(f"k2:{k2}", "k2")  # the old key can now be removed
    assert harness.connector(only_new)._http._tokens.access_token()  # type: ignore[attr-defined]


def test_revoke_and_delete_tokens(harness: Harness) -> None:
    tokens = harness.connector()._http._tokens  # type: ignore[attr-defined]
    refresh = tokens._load().refresh_token
    assert revoke_token(harness.http, oauth_config(harness.mock), refresh)
    assert refresh not in harness.mock.state.refresh_tokens
    delete_tokens(harness.db.sync, harness.tenant.user_id, harness.tenant.account_id)
    assert (
        owner_rows(
            harness.db,
            "SELECT count(*) FROM secrets.oauth_tokens WHERE connected_account_id = :a",
            a=harness.tenant.account_id,
        )[0][0]
        == 0
    )


# --- sync lifecycle -------------------------------------------------------------------------


def test_initial_then_incremental_sync(harness: Harness) -> None:
    first = harness.sync()
    assert (first.status, first.state, first.items_seen) == (
        "succeeded",
        SyncState.UP_TO_DATE,
        PRIMARY_EVENTS,
    )
    cursor, full_required = harness.cursor()
    assert cursor and not full_required
    assert harness.requests_to(FAMILY) == 0  # unselected calendar is never read

    harness.mock.state.apply_change(
        PRIMARY, {"id": "supervisor-meeting-1", "start": {"dateTime": "2026-01-08T15:00:00+05:00"}}
    )
    harness.mock.state.apply_change(PRIMARY, {"id": "society-meetup", "status": "cancelled"})
    harness.mock.state.apply_change(
        PRIMARY, {"id": "lecture-ml_20260119T040000Z", "status": "cancelled"}
    )
    second = harness.sync()
    assert (second.status, second.items_seen, second.items_deleted) == ("succeeded", 3, 1)
    assert harness.sink.items[f"{PRIMARY}:society-meetup"].deleted
    # A cancelled recurring instance is a record of the cancellation, not a deletion.
    exception = harness.sink.items[f"{PRIMARY}:lecture-ml_20260119T040000Z"]
    assert not exception.deleted and exception.structured is not None
    assert exception.structured["status"] == "cancelled"
    assert exception.structured["recurringEventId"] == "lecture-ml"
    assert "summary" not in exception.structured
    assert harness.cursor()[0] != cursor
    jobs = owner_rows(
        harness.db,
        "SELECT kind FROM sync_jobs WHERE source_id = :s ORDER BY started_at, kind",
        s=harness.source_id,
    )
    assert sorted(j[0] for j in jobs) == ["incremental", "initial"]


def test_stale_cursor_triggers_one_full_resync_without_duplicates(harness: Harness) -> None:
    harness.sync()
    old_cursor = harness.cursor()[0]
    harness.mock.state.invalidate_sync_tokens()
    outcome = harness.sync()
    assert (
        outcome.resynced
        and outcome.status == "succeeded"
        and outcome.error_code == "cursor_invalid"
    )
    assert outcome.items_changed == 0  # same versions: nothing duplicated
    assert len(harness.sink.items) == PRIMARY_EVENTS
    assert harness.cursor()[0] not in (None, old_cursor)


def test_page_budget_leaves_a_partial_run_and_keeps_full_sync_pending(harness: Harness) -> None:
    outcome = harness.sync(SyncBudget(max_pages=1))
    assert outcome.status == "partial" and outcome.state is SyncState.DELAYED
    assert harness.cursor() == (None, True)


def test_rate_limit_retries_honour_retry_after(harness: Harness) -> None:
    harness.faults(Fault(kind="rate_limit_429", path="/events$", times=2, retry_after_s=2))
    outcome = harness.sync()
    assert outcome.status == "succeeded"
    assert harness.sleeps == [2, 2]


def test_google_403_rate_limit_reason_is_retried(harness: Harness) -> None:
    harness.faults(Fault(kind="rate_limit_403", path="/events$"))
    assert harness.sync().status == "succeeded"
    assert len(harness.sleeps) == 1


def test_timeouts_are_retried(harness: Harness) -> None:
    harness.faults(Fault(kind="timeout", path="/events$", delay_s=3.0))
    assert harness.sync().status == "succeeded"
    assert len(harness.sleeps) == 1


def test_retries_exhausted_dead_letters_and_keeps_the_cursor(harness: Harness) -> None:
    harness.sync()
    cursor = harness.cursor()[0]
    harness.faults(Fault(kind="server_error", path="/events$", times=5))
    outcome = harness.sync()
    assert (outcome.status, outcome.state) == ("failed", SyncState.DELAYED)
    assert harness.requests_to("/events") >= 5
    failure = owner_rows(
        harness.db,
        "SELECT error_class, attempts, dead_lettered_at FROM sync_failures WHERE sync_job_id = :j",
        j=outcome.job_id,
    )[0]
    assert failure.error_class == "retryable" and failure.attempts == 5 and failure.dead_lettered_at
    assert harness.cursor()[0] == cursor


def test_one_401_refreshes_the_token_and_continues(harness: Harness) -> None:
    harness.faults(Fault(kind="unauthorized", path="/events$"))
    assert harness.sync().status == "succeeded"
    assert harness.requests_to("/token") >= 2  # code exchange + refresh
    rotated = owner_rows(
        harness.db,
        "SELECT rotated_at FROM secrets.oauth_tokens WHERE connected_account_id = :a",
        a=harness.tenant.account_id,
    )[0][0]
    assert rotated is not None


def test_invalid_grant_requires_reauth_without_data_loss(harness: Harness) -> None:
    harness.sync()
    cursor, items = harness.cursor()[0], dict(harness.sink.items)
    harness.mock.state.expire_access_tokens()
    harness.mock.state.revoke_refresh_tokens()
    token_calls = harness.requests_to("/token")
    outcome = harness.sync()
    assert (outcome.status, outcome.state, outcome.error_code) == (
        "failed",
        SyncState.REAUTH_REQUIRED,
        "invalid_grant",
    )
    assert harness.requests_to("/token") == token_calls + 1  # refreshed once, never retried
    assert harness.sleeps == []
    assert harness.cursor()[0] == cursor and harness.sink.items == items  # nothing lost
    assert harness.source_state()[0] == "reauth_required"
    assert (
        owner_rows(
            harness.db,
            "SELECT status FROM connected_accounts WHERE id = :a",
            a=harness.tenant.account_id,
        )[0][0]
        == "reauth_required"
    )
    with pytest.raises(SourceNotSyncableError):
        harness.sync()


def test_permission_loss_blocks_the_source_without_retrying(harness: Harness) -> None:
    harness.faults(Fault(kind="forbidden", path="/events$"))
    outcome = harness.sync()
    assert (outcome.status, outcome.state, outcome.error_code) == (
        "failed",
        SyncState.ERROR,
        "forbidden",
    )
    assert harness.source_state()[1] == "permission_lost"
    assert harness.requests_to("/events") == 1 and harness.sleeps == []


def test_deleted_calendar_is_a_permission_loss(harness: Harness) -> None:
    harness.mock.state.deleted_calendars.add(PRIMARY)
    outcome = harness.sync()
    assert outcome.status == "failed" and harness.source_state()[1] == "permission_lost"


def test_duplicate_deliveries_are_idempotent(harness: Harness) -> None:
    harness.faults(Fault(kind="duplicate", path="/events$"))
    outcome = harness.sync()
    assert outcome.status == "succeeded"
    assert outcome.items_seen == PRIMARY_EVENTS + 1 and outcome.items_changed == PRIMARY_EVENTS
    assert len(harness.sink.items) == PRIMARY_EVENTS


def test_malformed_item_is_dead_lettered_and_the_rest_syncs(harness: Harness) -> None:
    harness.faults(Fault(kind="malformed_item", path="/events$"))
    outcome = harness.sync()
    assert outcome.status == "partial" and len(harness.sink.items) == PRIMARY_EVENTS
    failures = owner_rows(
        harness.db,
        "SELECT error_class, error_code FROM sync_failures WHERE sync_job_id = :j",
        j=outcome.job_id,
    )
    assert [(f.error_class, f.error_code) for f in failures] == [("malformed", "event_without_id")]


def test_malformed_body_is_not_retried(harness: Harness) -> None:
    harness.faults(Fault(kind="malformed_body", path="/events$"))
    outcome = harness.sync()
    assert outcome.status == "failed" and harness.sleeps == []
    assert (
        owner_rows(
            harness.db,
            "SELECT error_class FROM sync_failures WHERE sync_job_id = :j",
            j=outcome.job_id,
        )[0][0]
        == "malformed"
    )


def test_sync_jobs_are_tenant_isolated(harness: Harness, database: Database) -> None:
    harness.sync()
    other = make_tenant(database.app, START, label="jobs-other")
    with tenant_transaction(database.app, other.user_id) as session:
        assert session.execute(text("SELECT count(*) FROM sync_jobs")).scalar_one() == 0
        assert session.execute(text("SELECT count(*) FROM sync_cursors")).scalar_one() == 0
    with pytest.raises(LookupError):
        run_sync(
            database.sync,
            harness.connector(),
            user_id=other.user_id,
            source_id=harness.source_id,
            sink=harness.sink,
            clock=harness.clock,
        )


# --- the same contract for every Google connector (MVP2 4 Drive, MVP2 5 Gmail) ----------------------
#
# Each connector runs the shared SDK scenarios through a profile: how to connect it (its scope),
# which source it syncs, the provider path its first sync and its polls read (for faults), how
# to change the provider's data, how the provider refuses a cursor, and what must never be
# requested (an unselected calendar, an unpicked file, an unselected label).

DRIVE_FILE_ID, DRIVE_UNPICKED = "1PlanDocA", "1BudgetSheetB"
TASKS_MAIN, TASKS_ERRANDS = "MDk3NTY0MzIxMHNtb2tlLW1haW4", "MDk3NTY0MzIxMHNtb2tlLWVycmFuZHM"
TASKS_NEWEST = "c21va2Utdml2YS1yb29t"  # the smoke list's most recently updated task
GMAIL_LABEL, GMAIL_OTHER_LABEL = "Label_1", "Label_2"


@dataclass(frozen=True)
class Profile:
    name: str
    scopes: tuple[str, ...]
    source_type: str
    first_path: str  # read by the first (full) sync
    poll_path: str  # read by an incremental sync
    initial_items: int

    def container(self, tenant: Tenant) -> str:
        if self.name == "gmail":
            return str(tenant.account_id)
        if self.name == "tasks":
            return TASKS_MAIN
        if self.name == "contacts":
            return "people/me"
        return DRIVE_FILE_ID if self.name == "drive" else PRIMARY

    def prepare(self, mock: MockServer) -> None:
        if self.name == "drive":
            mock.state.drive.pick([DRIVE_FILE_ID])  # what the Picker does

    def change(self, mock: MockServer) -> None:
        if self.name == "calendar":
            mock.state.apply_change(PRIMARY, {"id": "society-meetup", "status": "cancelled"})
        elif self.name == "drive":
            mock.state.drive.apply_change({"op": "edit", "file_id": DRIVE_FILE_ID, "version": 2})
        elif self.name == "tasks":
            # Stamped after the list's newest change, so the updated-time cursor moves on.
            mock.state.tasks.apply_change(
                {
                    "op": "patch",
                    "list_id": TASKS_MAIN,
                    "task_id": TASKS_NEWEST,
                    "fields": {"notes": "Room changed to B2."},
                }
            )
        elif self.name == "contacts":
            mock.state.people.apply_change(
                {"op": "patch", "resource_name": "people/c1001",
                 "fields": {"organizations": [{"name": "Another University"}]}}
            )  # fmt: skip
        else:
            body = base64.urlsafe_b64encode(b"The viva is on 9 January.").decode().rstrip("=")
            mock.state.gmail.apply_change(
                {
                    "op": "add",
                    "message": {
                        "id": "18c1a0090",
                        "threadId": "18c1a0090",
                        "labelIds": [GMAIL_LABEL],
                        "internalDate": "1767600000000",
                        "payload": {
                            "mimeType": "text/plain",
                            "headers": [{"name": "Subject", "value": "Viva"}],
                            "body": {"size": 25, "data": body},
                        },
                    },
                }
            )

    def refuse_cursor(self, harness: "ProfiledHarness") -> None:
        if self.name == "calendar":
            harness.mock.state.invalidate_sync_tokens()  # 410
        elif self.name == "drive":
            harness.faults(Fault(kind="not_found", path="/drive/v3/changes$"))  # 404
        elif self.name == "tasks":
            # Google refuses an updatedMin older than it keeps changes for (400 by default).
            harness.mock.state.now = datetime(2026, 2, 1, tzinfo=UTC)
            harness.mock.state.tasks.invalidate_cursors()
        elif self.name == "contacts":
            harness.mock.state.people.invalidate_sync_tokens()  # 400 EXPIRED_SYNC_TOKEN
        else:
            harness.mock.state.gmail.invalidate_history()  # 404

    def never_requested(self, mock: MockServer) -> list[str]:
        """Requests that would break the connector's minimization rule (must stay empty)."""
        if self.name == "calendar":
            return [p for _, p in mock.state.requests if FAMILY in p]
        if self.name == "drive":
            return [p for _, p in mock.state.requests if DRIVE_UNPICKED in p]
        if self.name == "tasks":
            return [p for _, p in mock.state.requests if TASKS_ERRANDS in p]
        if self.name == "contacts":  # never a person field beyond the three kept
            return [
                f"{path}?{query}"
                for _, path, query in mock.state.query_log
                if path.startswith("/v1/people")
                and parse_qs(query).get("personFields") != [PERSON_FIELDS]
            ]
        bad = []
        for _, path, query in mock.state.query_log:
            params = parse_qs(query)
            labels = params.get("labelIds", []) + params.get("labelId", [])
            if path in ("/gmail/v1/users/me/messages", "/gmail/v1/users/me/history"):
                if labels != [GMAIL_LABEL]:
                    bad.append(f"{path}?{query}")
            elif path.split("/")[-1] in ("18c1a0003", "18c1a0004"):
                bad.append(path)  # a message without the selected label
        return bad


PROFILES = {
    "calendar": Profile(
        "calendar",
        ("https://www.googleapis.com/auth/calendar.readonly",),
        "gcal_calendar",
        "/events$",
        "/events$",
        PRIMARY_EVENTS,
    ),
    "drive": Profile(
        "drive",
        ("https://www.googleapis.com/auth/drive.file",),
        "gdrive_file",
        f"/drive/v3/files/{DRIVE_FILE_ID}$",
        "/drive/v3/changes$",
        1,
    ),
    "gmail": Profile(
        "gmail",
        ("https://www.googleapis.com/auth/gmail.readonly",),
        "gmail_mailbox",
        "/gmail/v1/users/me/messages$",
        "/gmail/v1/users/me/history$",
        2,  # the smoke mailbox's two messages with the selected label
    ),
    "tasks": Profile(
        "tasks",
        (TASKS_READONLY_SCOPE,),
        "gtasks_list",
        f"/tasks/v1/lists/{TASKS_MAIN}/tasks$",
        f"/tasks/v1/lists/{TASKS_MAIN}/tasks$",
        5,  # open, subtask, completed, completed and hidden, deleted
    ),
    "contacts": Profile(
        "contacts",
        (CONTACTS_READONLY_SCOPE,),
        "contacts",
        "/v1/people/me/connections$",
        "/v1/people/me/connections$",
        4,  # the smoke address book
    ),
}


class ProfiledHarness(Harness):
    profile: Profile

    def connector(self, keyring: Keyring | None = None) -> Any:
        tokens = StoredTokenSource(
            self.db.sync,
            user_id=self.tenant.user_id,
            account_id=self.tenant.account_id,
            keyring=keyring or self.keyring,
            oauth=oauth_config(self.mock),
            http=self.http,
            clock=self.clock,
        )
        if self.profile.name == "calendar":
            return super().connector(keyring)
        if self.profile.name == "drive":
            http = ProviderHttp(
                self.http,
                tokens,
                now=self.clock.now,
                sleep=self.wait,
                classify=classify_drive,
                rand=lambda: 0.0,
            )
            return GoogleDriveConnector(
                http, GoogleDriveConfig(api_base=f"{self.mock.base_url}/drive/v3")
            )
        if self.profile.name == "contacts":
            http = ProviderHttp(
                self.http,
                tokens,
                now=self.clock.now,
                sleep=self.wait,
                classify=classify_people,
                rand=lambda: 0.0,
            )
            return GoogleContactsConnector(
                http, GoogleContactsConfig(api_base=f"{self.mock.base_url}/v1")
            )
        if self.profile.name == "tasks":
            http = ProviderHttp(
                self.http,
                tokens,
                now=self.clock.now,
                sleep=self.wait,
                classify=classify_tasks,
                rand=lambda: 0.0,
            )
            return GoogleTasksConnector(
                http, GoogleTasksConfig(api_base=f"{self.mock.base_url}/tasks/v1")
            )
        http = ProviderHttp(
            self.http,
            tokens,
            now=self.clock.now,
            sleep=self.wait,
            classify=classify_gmail,
            rand=lambda: 0.0,
        )
        return GmailConnector(
            http,
            GmailConfig(api_base=f"{self.mock.base_url}/gmail/v1"),
            labels=(GMAIL_LABEL,),
        )


def add_source(db: Database, tenant: Tenant, profile: Profile) -> UUID:
    source_id = uuid7(START)
    with tenant_transaction(db.app, tenant.user_id) as session:
        session.add(
            Source(
                id=source_id,
                user_id=tenant.user_id,
                connected_account_id=tenant.account_id,
                source_type=profile.source_type,
                provider_container_id=profile.container(tenant),
                display_name=profile.name,
                connection_status="connected",
                retained_data_policy="usable",
                retrieval_blocked_reason="none",
                default_authority="user_explicit",
                default_reliability=0.8,
                default_sensitivity="personal",
                created_at=START,
                row_version=1,
            )
        )
    return source_id


@pytest.fixture(params=sorted(PROFILES))
def any_connector(
    request: pytest.FixtureRequest, database: Database, mock: MockServer, keyring: Keyring
) -> Iterator[ProfiledHarness]:
    profile = PROFILES[request.param]
    tenant = make_tenant(database.app, START, label=f"contract-{profile.name}")
    profile.prepare(mock)
    h = ProfiledHarness(database, mock, tenant, add_source(database, tenant, profile), keyring)
    h.profile = profile
    connect(database, mock, tenant, keyring, h.http, scopes=list(profile.scopes))
    yield h
    h.http.close()


def test_contract_initial_then_incremental_and_nothing_unselected(
    any_connector: ProfiledHarness,
) -> None:
    h = any_connector
    first = h.sync()
    assert (first.status, first.state) == ("succeeded", SyncState.UP_TO_DATE)
    assert first.items_seen == h.profile.initial_items
    cursor, full_required = h.cursor()
    assert cursor and not full_required
    h.profile.change(h.mock)
    second = h.sync()
    assert second.status == "succeeded" and second.items_changed >= 1
    assert h.cursor()[0] != cursor or h.profile.name == "drive"  # Drive keeps a quiet token
    jobs = owner_rows(
        h.db,
        "SELECT kind FROM sync_jobs WHERE source_id = :s ORDER BY started_at, kind",
        s=h.source_id,
    )
    assert sorted(j[0] for j in jobs) == ["incremental", "initial"]
    assert h.profile.never_requested(h.mock) == []


def test_contract_a_refused_cursor_means_one_full_resync_without_duplicates(
    any_connector: ProfiledHarness,
) -> None:
    h = any_connector
    h.sync()
    items = len(h.sink.items)
    h.profile.refuse_cursor(h)
    outcome = h.sync()
    assert outcome.resynced and outcome.status == "succeeded"
    assert outcome.error_code == "cursor_invalid"
    assert outcome.items_changed == 0 and len(h.sink.items) == items  # nothing duplicated
    assert h.cursor()[0] is not None


@pytest.mark.parametrize(
    ("fault", "expect_sleeps"),
    [
        (Fault(kind="rate_limit_429", times=2, retry_after_s=2), [2, 2]),
        (Fault(kind="rate_limit_403"), None),
        (Fault(kind="timeout", delay_s=3.0), None),
        (Fault(kind="server_error"), None),
    ],
)
def test_contract_transient_failures_are_retried(
    any_connector: ProfiledHarness, fault: Fault, expect_sleeps: list[float] | None
) -> None:
    h = any_connector
    h.faults(
        Fault(
            kind=fault.kind,
            path=h.profile.first_path,
            times=fault.times,
            retry_after_s=fault.retry_after_s,
            delay_s=fault.delay_s,
        )
    )
    assert h.sync().status == "succeeded"
    if expect_sleeps is not None:
        assert h.sleeps == expect_sleeps  # Retry-After honoured
    else:
        assert len(h.sleeps) == 1


def test_contract_retries_exhausted_dead_letter_and_keep_the_cursor(
    any_connector: ProfiledHarness,
) -> None:
    h = any_connector
    h.sync()
    cursor = h.cursor()[0]
    h.faults(Fault(kind="server_error", path=h.profile.poll_path, times=5))
    outcome = h.sync()
    assert (outcome.status, outcome.state) == ("failed", SyncState.DELAYED)
    failure = owner_rows(
        h.db,
        "SELECT error_class, attempts FROM sync_failures WHERE sync_job_id = :j",
        j=outcome.job_id,
    )[0]
    assert failure.error_class == "retryable" and failure.attempts == 5
    assert h.cursor()[0] == cursor


def test_contract_one_401_refreshes_the_token(any_connector: ProfiledHarness) -> None:
    h = any_connector
    h.faults(Fault(kind="unauthorized", path=h.profile.first_path))
    assert h.sync().status == "succeeded"
    assert h.requests_to("/token") >= 2  # code exchange + refresh


def test_contract_invalid_grant_requires_reauth_without_data_loss(
    any_connector: ProfiledHarness,
) -> None:
    h = any_connector
    h.sync()
    cursor, items = h.cursor()[0], dict(h.sink.items)
    h.mock.state.expire_access_tokens()
    h.mock.state.revoke_refresh_tokens()
    outcome = h.sync()
    assert (outcome.status, outcome.state, outcome.error_code) == (
        "failed",
        SyncState.REAUTH_REQUIRED,
        "invalid_grant",
    )
    assert h.sleeps == [] and h.cursor()[0] == cursor and h.sink.items == items
    assert h.source_state()[0] == "reauth_required"


def test_contract_permission_loss_blocks_the_source_without_retrying(
    any_connector: ProfiledHarness,
) -> None:
    h = any_connector
    h.faults(Fault(kind="forbidden", path=h.profile.first_path))
    outcome = h.sync()
    assert (outcome.status, outcome.state) == ("failed", SyncState.ERROR)
    assert h.source_state()[1] == "permission_lost" and h.sleeps == []


def test_contract_a_malformed_body_is_not_retried(any_connector: ProfiledHarness) -> None:
    h = any_connector
    h.faults(Fault(kind="malformed_body", path=h.profile.first_path))
    outcome = h.sync()
    assert outcome.status == "failed" and h.sleeps == []
    failure = owner_rows(
        h.db, "SELECT error_class FROM sync_failures WHERE sync_job_id = :j", j=outcome.job_id
    )[0]
    assert failure.error_class == "malformed"


def test_contract_sync_jobs_are_tenant_isolated(
    any_connector: ProfiledHarness, database: Database
) -> None:
    h = any_connector
    h.sync()
    other = make_tenant(database.app, START, label=f"jobs-{h.profile.name}")
    with tenant_transaction(database.app, other.user_id) as session:
        assert session.execute(text("SELECT count(*) FROM sync_jobs")).scalar_one() == 0
    with pytest.raises(LookupError):
        run_sync(
            database.sync,
            h.connector(),
            user_id=other.user_id,
            source_id=h.source_id,
            sink=h.sink,
            clock=h.clock,
        )


# --- REQ-4.2-09: permission before every retry (TC-4.2-03) -----------------------------------

STOPS = {
    "disconnected": "UPDATE sources SET connection_status = 'disconnected' WHERE id = :s",
    "excluded": "UPDATE sources SET retained_data_policy = 'excluded',"
    " retrieval_blocked_reason = 'excluded' WHERE id = :s",
    "deleting": "UPDATE sources SET retained_data_policy = 'delete_requested',"
    " retrieval_blocked_reason = 'deleting' WHERE id = :s",
    "product_consent": "UPDATE consents SET withdrawn_at = now() WHERE consent_type = 'product'"
    " AND user_id = (SELECT user_id FROM sources WHERE id = :s)",
    "source_consent": "INSERT INTO consents (id, user_id, consent_type, version, text_hash,"
    " granted_at, withdrawn_at) SELECT gen_random_uuid(), user_id, 'source:' || id::text, '1',"
    " 'sha256:' || repeat('0', 64), now(), now() FROM sources WHERE id = :s",
}


@pytest.mark.parametrize("stop", sorted(STOPS))
def test_contract_permission_is_rechecked_before_each_retry(
    any_connector: ProfiledHarness, stop: str
) -> None:
    """The user stops the source during a backoff wait: the next attempt is never made, the
    run ends ``collection_stopped`` and nothing is dead-lettered (REQ-4.2-09)."""
    h = any_connector
    h.faults(Fault(kind="server_error", path=h.profile.first_path, times=5))
    before = h.requests_to(h.profile.first_path.rstrip("$"))

    def user_stops() -> None:
        with h.db.owner.begin() as conn:
            conn.execute(text(STOPS[stop]), {"s": h.source_id})

    h.during_wait = user_stops
    outcome = h.sync()
    assert (outcome.status, outcome.error_code) == ("failed", "collection_stopped")
    assert h.requests_to(h.profile.first_path.rstrip("$")) - before == 1  # no retry was sent
    assert len(h.sleeps) == 1
    failures = owner_rows(
        h.db, "SELECT count(*) AS n FROM sync_failures WHERE sync_job_id = :j", j=outcome.job_id
    )
    assert failures[0].n == 0
    assert h.sink.items == {}


def test_contract_a_source_still_permitted_is_retried(any_connector: ProfiledHarness) -> None:
    """The recheck passes while nothing changed: the retry is made and the sync succeeds."""
    h = any_connector
    h.faults(Fault(kind="server_error", path=h.profile.first_path, times=2))
    checks: list[int] = []
    h.during_wait = lambda: checks.append(1)
    assert h.sync().status == "succeeded"
    assert len(checks) == 2


# --- REQ-4.2-17: a failure never widens access (TC-4.2-06) ------------------------------------

WIDENING_FAULTS = {
    "forbidden": Fault(kind="forbidden"),
    "not_found": Fault(kind="not_found"),
    "server_error_exhausted": Fault(kind="server_error", times=5),
    "rate_limited_exhausted": Fault(kind="rate_limit_429", times=5, retry_after_s=1),
    "malformed_body": Fault(kind="malformed_body"),
    "unauthorized_twice": Fault(kind="unauthorized", times=2),
}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _access(h: ProfiledHarness) -> dict[str, Any]:
    """Everything a failure could widen: the scopes granted, the user's sources, which of them
    are eligible for each purpose, and their permissions."""
    scopes = owner_rows(
        h.db, "SELECT scopes_granted FROM connected_accounts WHERE id = :a", a=h.tenant.account_id
    )[0][0]
    sources = owner_rows(
        h.db,
        "SELECT id, provider_container_id FROM sources WHERE user_id = :u ORDER BY id",
        u=h.tenant.user_id,
    )
    permissions = owner_rows(
        h.db,
        "SELECT source_id, purpose, allowed FROM source_permissions WHERE user_id = :u",
        u=h.tenant.user_id,
    )
    with tenant_transaction(h.db.app, h.tenant.user_id) as session:
        eligible = session.execute(
            text(
                "SELECT s.id, p.purpose FROM sources s"
                " CROSS JOIN (VALUES ('chat'), ('proactive'), ('planning')) AS p (purpose)"
                " WHERE source_eligible(s.id, p.purpose)"
            )
        ).all()
    return {
        "scopes": set(scopes),
        "sources": {r[0]: r[1] for r in sources},
        "eligible": {(r[0], r[1]) for r in eligible},
        "permissions": {(r[0], r[1]): r[2] for r in permissions},
    }


@pytest.mark.parametrize("fault", sorted(WIDENING_FAULTS))
def test_contract_no_failure_widens_scopes_eligibility_or_sources(
    any_connector: ProfiledHarness, fault: str
) -> None:
    """For every read failure: no scope is added, no source is added or switched to, nothing
    becomes eligible that was not, no permission is granted, nothing is written to the
    provider, and nothing beyond the selection is read (REQ-4.2-17)."""
    h = any_connector
    h.sync()
    h.profile.change(h.mock)  # the next sync has something to read
    before = _access(h)
    h.mock.state.requests.clear()
    h.mock.state.query_log.clear()
    f = WIDENING_FAULTS[fault]
    h.faults(
        Fault(kind=f.kind, path=h.profile.poll_path, times=f.times, retry_after_s=f.retry_after_s)
    )
    h.sync()
    after = _access(h)
    assert after["scopes"] <= before["scopes"]
    assert after["sources"] == before["sources"]  # none added, removed or switched
    assert after["eligible"] <= before["eligible"]
    assert all(
        not allowed or before["permissions"].get(key) is True
        for key, allowed in after["permissions"].items()
    )
    writes = [(m, p) for m, p in h.mock.state.requests if m in WRITE_METHODS and "/token" not in p]
    assert writes == []
    assert h.profile.never_requested(h.mock) == []
