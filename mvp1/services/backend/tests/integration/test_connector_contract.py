"""Connector SDK contract suite (Foundation 9).

Runs the real SDK, the reference Google Calendar connector and the real database roles against
the mock provider on a local port, for every fault scenario the plan requires ("Required
scenario tests"). Sleeping is injected, so retries are verified without waiting.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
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
from autonoetic.connectors.google_calendar.connector import (
    GoogleCalendarConfig,
    GoogleCalendarConnector,
    classify_google,
)
from autonoetic.connectors.sdk.crypto import Keyring, new_key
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
    timeout_s: float = 0.5

    def __post_init__(self) -> None:
        self.http = httpx.Client(timeout=self.timeout_s)

    @property
    def ctx(self) -> AuthContext:
        return AuthContext(self.tenant.user_id, self.tenant.user_id, DataClass.SYNTHETIC)

    def connector(self, keyring: Keyring | None = None) -> GoogleCalendarConnector:
        from autonoetic.connectors.sdk.http import ProviderHttp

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
            sleep=self.sleeps.append,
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
    db: Database, mock: MockServer, tenant: Tenant, keyring: Keyring, http: httpx.Client
) -> None:
    """Full PKCE flow against the mock, then store the encrypted tokens."""
    config = oauth_config(mock)
    ctx = AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)
    with tenant_transaction(db.app, tenant.user_id) as session:
        redirect = begin_authorization(
            session,
            ctx,
            config,
            ["https://www.googleapis.com/auth/calendar.readonly"],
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
    harness.faults(Fault(kind="timeout", path="/events$", delay_s=1.2))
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
