"""MVP2 11 push channels for Calendar and Drive (TC-4.2-07), against the mock providers.

Runs the real API (``POST /api/v1/webhooks/google``), worker dispatcher, scheduler scans and
database roles against the mock Google provider on a local port. The mock's push sender is
pointed at the API, so a notification travels as Google would send it: the mock signs nothing
here (channels carry the token the app chose) and posts ``X-Goog-*`` headers.
"""

import hashlib
import json
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockServer, MockState
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.api.rate_limits import MemoryRateLimitStore
from autonoetic.calendar.schedule import claim_and_request
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.drive.service import DriveRuntime
from autonoetic.gmail.service import GmailRuntime
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic.projections.relay import relay_once
from autonoetic.push.channels import PushConfig, claim_and_request_renewals
from autonoetic.workers.dispatch import WorkerDeps, dispatch
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

PRIMARY = "student@example.edu"
GROUP = "fyp-group@group.calendar.example.edu"
PLAN, BUDGET = "1PlanDocA", "1BudgetSheetB"
HOOK = "/api/v1/webhooks/google"
BASE = "http://testserver"


@pytest.fixture(scope="module")
def mock() -> Iterator[MockServer]:
    with MockServer(MockState.from_world(SMOKE_WORLD)) as server:
        yield server


@pytest.fixture(autouse=True)
def _reset_mock(mock: MockServer) -> None:
    mock.state.reset()
    mock.state.now = START


@pytest.fixture(scope="module")
def keyring() -> Keyring:
    return Keyring.from_spec(f"k1:{new_key()}", "k1")


class Push:
    """API + worker + scheduler + mock Google on one simulated clock; the mock's pushes go to
    the API's webhook."""

    def __init__(
        self,
        db: Database,
        mock: MockServer,
        keyring: Keyring,
        chroma_url: str,
        root: Path,
        **settings: Any,
    ) -> None:
        self.db, self.mock = db, mock
        self.clock = SimulatedClock(START)
        self.http = httpx.Client(timeout=5.0)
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
        self.drive = DriveRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{mock.base_url}/drive/v3",
            sleep=self.sleeps.append,
        )
        self.gmail = GmailRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{mock.base_url}/gmail/v1",
            sleep=self.sleeps.append,
            quota_store=MemoryRateLimitStore(),
        )
        self.settings = Settings(
            environment="test",
            google_client_id="mock-client-id",
            google_picker_api_key="browser-key",
            google_cloud_project_number="123456789012",
            google_picker_url=f"{mock.base_url}/picker",
            google_jwks_url=f"{mock.base_url}/oauth2/v3/certs",
            google_gmail_api_base=f"{mock.base_url}/gmail/v1",
            **{"push_webhook_base_url": BASE, **settings},
        )
        self.deps = WorkerDeps(
            db.sync,
            FilesystemObjectStore(root),
            ChromaVectorStore(chroma_url),
            HashingEmbedder(),
            self.clock,
            calendar=self.calendar,
            drive=self.drive,
            gmail=self.gmail,
            push=PushConfig.from_settings(self.settings),
        )
        self.google = TestClient(self.app())  # Google's side: no session, no cookies
        self.delivered: list[int] = []
        self.account = ""  # the connected Google account (tests that connect one set it)
        mock.state.push_post = self._deliver

    def app(self) -> Any:
        return create_app(
            settings=self.settings, engine=self.db.app, clock=self.clock, calendar=self.calendar
        )

    def _deliver(self, url: str, headers: dict[str, str], body: bytes) -> int:
        parts = urlparse(url)
        assert f"{parts.scheme}://{parts.netloc}" == BASE
        status = self.google.post(parts.path, headers=headers, content=body).status_code
        self.delivered.append(status)
        return status

    def client(self, tenant: Tenant) -> TestClient:
        client = TestClient(self.app())
        login = {"email": tenant.email, "password": PASSWORD}
        assert client.post("/api/v1/auth/login", json=login).status_code == 204
        return client

    def advance(self, delta: timedelta) -> None:
        self.clock.advance(delta)
        self.mock.state.now = self.clock.now()

    def drain(self) -> list[str]:
        ran: list[str] = []
        for _ in range(30):
            result = relay_once(
                self.db.relay, lambda e: ran.extend(dispatch(self.deps, e)), now=self.clock.now()
            )
            if result.published == 0:
                return ran
        raise AssertionError("outbox did not drain")

    def close(self) -> None:
        verifier = self.google.app.state.pubsub_verifier()  # type: ignore[attr-defined]
        if verifier is not None:
            verifier.http.close()  # the JWKS client the webhook app made
        self.google.close()
        self.http.close()

    def consent(self, client: TestClient, start_path: str, **body: Any) -> dict[str, Any]:
        start = client.post(start_path, json=body or None)
        assert start.status_code == 200, start.text
        consent = self.http.get(start.json()["authorization_url"], follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        callback = client.get(
            "/api/v1/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )
        assert callback.status_code == 200, callback.text
        answer: dict[str, Any] = callback.json()
        return answer

    def connect_calendar(self, client: TestClient, *calendars: str) -> str:
        account: str = self.consent(client, "/api/v1/connections/google/start")["id"]
        response = client.put(
            f"/api/v1/connections/{account}/calendars", json={"calendar_ids": list(calendars)}
        )
        assert response.status_code == 200, response.text
        self.drain()
        return account

    def pick(self, client: TestClient, account: str, *file_ids: str) -> None:
        self.mock.state.drive.pick(list(file_ids))
        response = client.post(
            "/api/v1/connections/drive/picker",
            json={"account_id": account, "file_ids": list(file_ids)},
        )
        assert response.status_code == 200, response.text
        self.drain()

    def channels(self, tenant: Tenant, provider: str | None = None) -> list[Any]:
        rows = owner_rows(
            self.db,
            "SELECT * FROM push_channels WHERE user_id = :u ORDER BY created_at, id",
            u=tenant.user_id,
        )
        return [r for r in rows if provider is None or r.provider == provider]

    def active(self, tenant: Tenant, provider: str = "google_calendar") -> Any:
        (row,) = [r for r in self.channels(tenant, provider) if r.state == "active"]
        return row

    def push(self, kind: str, channel_id: str, **options: Any) -> httpx.Response:
        return self.http.post(
            f"{self.mock.base_url}/_admin/push/{kind}", json={"channel_id": channel_id, **options}
        )

    def push_syncs(self, tenant: Tenant) -> list[str]:
        """Sources a push asked to sync, in order (from the outbox)."""
        rows = owner_rows(
            self.db,
            "SELECT payload->>'source_id' AS source_id FROM outbox_events"
            " WHERE user_id = :u AND payload->>'action' = 'sync' AND payload->>'kind' = 'push'"
            " ORDER BY seq",
            u=tenant.user_id,
        )
        return [r.source_id for r in rows]

    def jobs(self, tenant: Tenant) -> list[str]:
        rows = owner_rows(
            self.db,
            "SELECT kind FROM sync_jobs WHERE user_id = :u ORDER BY started_at, id",
            u=tenant.user_id,
        )
        return [r.kind for r in rows]

    def audits(self, action: str) -> list[Any]:
        return owner_rows(
            self.db, "SELECT * FROM audit_log WHERE action = :a ORDER BY seq", a=action
        )

    def watch_calls(self) -> list[str]:
        return [
            f"{method} {path}"
            for method, path in self.mock.state.requests
            if method == "POST" and ("watch" in path or "channels/stop" in path)
        ]

    def mock_event(self, calendar_id: str, event_id: str, summary: str) -> None:
        start = (self.clock.now() + timedelta(days=2)).isoformat().replace("+00:00", "Z")
        end = (self.clock.now() + timedelta(days=2, hours=1)).isoformat().replace("+00:00", "Z")
        self.mock.state.apply_change(
            calendar_id,
            {
                "id": event_id,
                "summary": summary,
                "start": {"dateTime": start},
                "end": {"dateTime": end},
            },
        )

    def titles(self, tenant: Tenant) -> set[str]:
        rows = owner_rows(
            self.db, "SELECT title FROM calendar_events WHERE user_id = :u", u=tenant.user_id
        )
        return {r.title for r in rows}


def _push_rig(
    database: Database,
    mock: MockServer,
    keyring: Keyring,
    chroma_url: str,
    tmp_path: Path,
    **settings: Any,
) -> Push:
    return Push(database, mock, keyring, chroma_url, tmp_path, **settings)


@pytest.fixture
def push(
    database: Database, mock: MockServer, keyring: Keyring, chroma_url: str, tmp_path: Path
) -> Iterator[Push]:
    rig = _push_rig(database, mock, keyring, chroma_url, tmp_path)
    yield rig
    rig.close()


@pytest.fixture
def tenant(database: Database) -> Tenant:
    """A fresh tenant. The relay and the scheduler's scans are cross-user, so every earlier
    test's pending events, schedules and channels are set aside: only this test's run."""
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
        conn.execute(
            text(
                "UPDATE sync_schedule SET next_poll_at = 'infinity', next_reconcile_at = 'infinity'"
            )
        )
        conn.execute(
            text(
                "UPDATE push_channels SET state = 'stopped', renew_at = NULL"
                " WHERE state IN ('active', 'stopping', 'opening')"
            )
        )
    return make_tenant(database.app, START, label="push")


@pytest.fixture
def client(push: Push, tenant: Tenant) -> Iterator[TestClient]:
    with push.client(tenant) as client:
        yield client


def _headers(channel: Any, token: str, *, number: int = 1, state: str = "exists") -> dict[str, str]:
    return {
        "X-Goog-Channel-ID": channel.channel_id,
        "X-Goog-Channel-Token": token,
        "X-Goog-Resource-ID": channel.resource_id,
        "X-Goog-Resource-State": state,
        "X-Goog-Message-Number": str(number),
    }


# --- push is off by default ----------------------------------------------------------------------


def test_push_is_off_without_a_public_webhook_url(
    database: Database,
    mock: MockServer,
    keyring: Keyring,
    chroma_url: str,
    tmp_path: Path,
    tenant: Tenant,
) -> None:
    rig = _push_rig(database, mock, keyring, chroma_url, tmp_path, push_webhook_base_url=None)
    assert rig.deps.push is None
    with rig.client(tenant) as client:
        rig.connect_calendar(client, PRIMARY)
    assert rig.channels(tenant) == []
    assert rig.watch_calls() == []
    headers = {
        "X-Goog-Channel-ID": "abc",
        "X-Goog-Channel-Token": "t",
        "X-Goog-Resource-ID": "r",
        "X-Goog-Resource-State": "exists",
        "X-Goog-Message-Number": "1",
    }
    assert rig.google.post(HOOK, headers=headers).status_code == 404
    # The renewal scan has nothing to claim either.
    assert claim_and_request_renewals(database.sync, now=rig.clock.now()) == 0
    rig.close()


def test_the_webhook_base_must_be_an_https_origin() -> None:
    with pytest.raises(ValueError, match="https"):
        Settings(environment="staging", push_webhook_base_url="http://staging.example")
    with pytest.raises(ValueError, match="https"):
        Settings(environment="staging", push_webhook_base_url="https://staging.example/hooks")
    assert Settings(
        environment="staging", push_webhook_base_url="https://staging.example"
    ).push_enabled


# --- Calendar channels ---------------------------------------------------------------------------


def test_a_selected_calendar_gets_a_channel_whose_token_is_stored_hashed(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    push.connect_calendar(client, PRIMARY, GROUP)
    rows = push.channels(tenant, "google_calendar")
    assert len(rows) == 2 and {r.state for r in rows} == {"active"}
    for row in rows:
        at_google = push.mock.state.calendar_channels[row.channel_id]
        assert at_google["address"] == f"{BASE}{HOOK}"
        assert row.resource_id == at_google["resourceId"]
        assert row.token_hash == hashlib.sha256(at_google["token"].encode()).hexdigest()
        assert at_google["token"] not in {str(v) for v in row._mapping.values()}
        # Asked for 7 days; renewal is due a day before expiry.
        assert row.expires_at == START + timedelta(days=7)
        assert row.renew_at == START + timedelta(days=6)
    # A later sync finds the channel current and opens nothing more.
    claim_and_request(push.db.sync, now=START + timedelta(minutes=15))
    push.advance(timedelta(minutes=15))
    push.drain()
    assert len(push.channels(tenant)) == 2
    assert len([c for c in push.watch_calls() if "watch" in c]) == 2


def test_a_push_enqueues_the_incremental_sync_and_nothing_else(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    push.connect_calendar(client, PRIMARY)
    channel = push.active(tenant)
    source_id = str(channel.source_id)
    push.mock_event(PRIMARY, "pushed-1", "Viva rehearsal")
    assert push.push("calendar", channel.channel_id, resource_state="exists").json() == {
        "statuses": [204]
    }
    assert push.push_syncs(tenant) == [source_id]
    assert "Viva rehearsal" not in push.titles(tenant)  # the webhook itself reads nothing
    push.drain()
    assert "Viva rehearsal" in push.titles(tenant)
    assert push.jobs(tenant).count("webhook") == 1
    row = push.active(tenant)
    assert row.last_push_at == START and row.last_message_number is not None


def test_the_sync_message_after_a_watch_is_accepted_without_a_sync(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    push.connect_calendar(client, PRIMARY)
    channel = push.active(tenant)
    jobs = push.jobs(tenant)
    assert push.push("calendar", channel.channel_id, resource_state="sync").json() == {
        "statuses": [204]
    }
    push.drain()
    assert push.push_syncs(tenant) == []
    assert push.jobs(tenant) == jobs


def test_a_wrong_channel_token_is_401_with_a_security_audit_event(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    push.connect_calendar(client, PRIMARY)
    channel = push.active(tenant)
    before = len(push.audits("webhook.rejected"))
    assert push.push("calendar", channel.channel_id, wrong_token=True).json() == {"statuses": [401]}
    # A forged request with the right channel and resource IDs but no token at all.
    headers = _headers(channel, "")
    assert push.google.post(HOOK, headers=headers).status_code == 401
    audits = push.audits("webhook.rejected")[before:]
    assert [a.user_id for a in audits] == [tenant.user_id, tenant.user_id]
    assert [a.details["reason"] for a in audits] == ["bad_token", "bad_token"]
    assert audits[0].target_id == str(channel.id) and audits[0].ip_hash
    assert push.push_syncs(tenant) == []
    # The right token with another resource ID is refused as well.
    token = push.mock.state.calendar_channels[channel.channel_id]["token"]
    forged = {**_headers(channel, token, number=99), "X-Goog-Resource-ID": "another-resource"}
    assert push.google.post(HOOK, headers=forged).status_code == 401
    assert push.audits("webhook.rejected")[-1].details["reason"] == "resource_mismatch"


def test_an_unknown_channel_is_404_and_audited(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    push.connect_calendar(client, PRIMARY)
    channel = push.active(tenant)
    before = len(push.audits("webhook.unknown_channel"))
    headers = {**_headers(channel, "anything"), "X-Goog-Channel-ID": "never-issued-by-the-app"}
    response = push.google.post(HOOK, headers=headers)
    assert response.status_code == 404
    assert "never-issued" not in response.text
    (audit,) = push.audits("webhook.unknown_channel")[before:]
    assert audit.user_id is None and audit.details["reason"] == "unknown_channel"
    # Not even a channel notification: 400.
    assert push.google.post(HOOK, headers={"X-Goog-Channel-ID": "x"}).status_code == 400


def test_a_channel_nobody_wants_is_404_and_stopped_at_google(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    account = push.connect_calendar(client, PRIMARY, GROUP)
    group_source = owner_rows(
        push.db,
        "SELECT id FROM sources WHERE user_id = :u AND provider_container_id = :c",
        u=tenant.user_id,
        c=GROUP,
    )[0][0]
    group = next(r for r in push.channels(tenant) if r.source_id == group_source)
    # Deselect GROUP: its channel is still open at Google until something stops it.
    response = client.put(
        f"/api/v1/connections/{account}/calendars", json={"calendar_ids": [PRIMARY]}
    )
    assert response.status_code == 200, response.text
    assert group.channel_id in push.mock.state.calendar_channels
    assert push.push("calendar", group.channel_id).json() == {"statuses": [404]}
    assert push.push_syncs(tenant) == []
    push.drain()  # the worker sends channels.stop
    assert group.channel_id not in push.mock.state.calendar_channels
    assert next(r for r in push.channels(tenant) if r.id == group.id).state == "stopped"
    assert push.audits("webhook.unknown_channel")[-1].details["reason"] == "channel_active"
    # Google is told again if it keeps sending (here: the mock still had it before the stop).
    assert push.push("calendar", group.channel_id).status_code == 404  # gone at the mock too


def test_a_replayed_delivery_asks_for_one_sync(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    push.connect_calendar(client, PRIMARY)
    channel = push.active(tenant)
    assert push.push("calendar", channel.channel_id, replay=True).json() == {"statuses": [204, 204]}
    assert push.push_syncs(tenant) == [str(channel.source_id)]
    count = owner_rows(
        push.db,
        "SELECT count(*) FROM push_deliveries WHERE channel_row_id = :c",
        c=channel.id,
    )[0][0]
    assert count == 1


def test_a_missed_push_is_caught_by_polling_and_reconciliation(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    push.connect_calendar(client, PRIMARY)
    assert push.active(tenant)
    # The change happens, but its push never arrives.
    push.mock_event(PRIMARY, "missed-1", "Lab moved to room 4")
    push.advance(timedelta(hours=1))
    claims = claim_and_request(push.db.sync, now=push.clock.now())
    assert [c.kind for c in claims] == ["reconcile"]  # polling is never switched off by push
    push.drain()
    assert "Lab moved to room 4" in push.titles(tenant)
    assert push.jobs(tenant)[-1] == "reconcile"


# --- renewal ------------------------------------------------------------------------------------


@pytest.fixture
def short(
    database: Database, mock: MockServer, keyring: Keyring, chroma_url: str, tmp_path: Path
) -> Iterator[Push]:
    """Channels asked for one hour: renewal is due after 30 minutes."""
    rig = _push_rig(database, mock, keyring, chroma_url, tmp_path, push_channel_ttl_hours=1)
    yield rig
    rig.close()


def test_renewal_replaces_a_short_expiry_channel_before_it_expires(
    short: Push, tenant: Tenant
) -> None:
    with short.client(tenant) as client:
        short.connect_calendar(client, PRIMARY)
    old = short.active(tenant)
    assert old.expires_at == START + timedelta(hours=1)
    assert old.renew_at == START + timedelta(minutes=30)
    assert claim_and_request_renewals(short.db.sync, now=START + timedelta(minutes=29)) == 0
    short.advance(timedelta(minutes=31))
    assert claim_and_request_renewals(short.db.sync, now=short.clock.now()) == 1
    short.drain()
    new = short.active(tenant)
    assert new.id != old.id and new.expires_at == short.clock.now() + timedelta(hours=1)
    replaced = next(r for r in short.channels(tenant) if r.id == old.id)
    assert replaced.state == "stopped" and replaced.replaced_by == new.id
    # The replacement was granted before the old channel was stopped.
    calls = short.watch_calls()
    assert calls[-2:] == [
        f"POST /calendar/v3/calendars/{PRIMARY}/events/watch",
        "POST /calendar/v3/channels/stop",
    ]
    assert set(short.mock.state.calendar_channels) == {new.channel_id}
    assert short.push("calendar", new.channel_id).json() == {"statuses": [204]}
    assert short.push_syncs(tenant) == [str(new.source_id)]
    # Claimed once: the next scan has nothing until the new channel is due.
    assert claim_and_request_renewals(short.db.sync, now=short.clock.now()) == 0


def test_a_failed_renewal_keeps_the_old_channel_and_is_retried(short: Push, tenant: Tenant) -> None:
    with short.client(tenant) as client:
        short.connect_calendar(client, PRIMARY)
    old = short.active(tenant)
    short.mock.state.faults.append(
        Fault("forbidden", path=r".*/events/watch$", method="POST", times=1)
    )
    short.advance(timedelta(minutes=31))
    claim_and_request_renewals(short.db.sync, now=short.clock.now())
    short.drain()
    kept = short.active(tenant)
    assert kept.id == old.id and kept.renew_failures == 1
    assert kept.last_error_code == "forbidden"
    assert kept.renew_at == short.clock.now() + timedelta(minutes=5)
    failed = [r for r in short.channels(tenant) if r.state == "failed"]
    assert len(failed) == 1 and failed[0].last_error_code == "forbidden"
    # The old channel still delivers, and polling goes on.
    assert short.push("calendar", old.channel_id).json() == {"statuses": [204]}
    assert [c.kind for c in claim_and_request(short.db.sync, now=short.clock.now())] == ["poll"]
    short.drain()
    # Retried after the backoff, and this time it works.
    short.advance(timedelta(minutes=5))
    assert claim_and_request_renewals(short.db.sync, now=short.clock.now()) == 1
    short.drain()
    new = short.active(tenant)
    assert new.id != old.id and new.renew_failures == 0
    assert set(short.mock.state.calendar_channels) == {new.channel_id}


def test_a_lapsed_channel_is_replaced_by_the_next_sync(short: Push, tenant: Tenant) -> None:
    """Renewal failed until the channel expired: polling went on, and the first sync after
    the outage opens a fresh channel."""
    with short.client(tenant) as client:
        short.connect_calendar(client, PRIMARY)
    old = short.active(tenant)
    short.advance(timedelta(hours=2))
    assert short.push("calendar", old.channel_id).status_code == 409  # Google sends nothing
    claim_and_request(short.db.sync, now=short.clock.now())
    short.drain()
    new = short.active(tenant)
    assert new.id != old.id and new.expires_at > short.clock.now()
    assert next(r for r in short.channels(tenant) if r.id == old.id).state == "stopped"
    # Expired channels are not stopped at Google (it already dropped them).
    assert short.watch_calls().count("POST /calendar/v3/channels/stop") == 0


def test_disconnect_stops_the_accounts_channels_before_revoking(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    account = push.connect_calendar(client, PRIMARY, GROUP)
    assert len(push.mock.state.calendar_channels) == 2
    assert client.post(f"/api/v1/connections/{account}/disconnect", json={}).status_code == 200
    push.drain()
    assert push.mock.state.calendar_channels == {}
    assert {r.state for r in push.channels(tenant)} == {"stopped"}
    stops = [i for i, (_, p) in enumerate(push.mock.state.requests) if p.endswith("channels/stop")]
    revoke = [i for i, (_, p) in enumerate(push.mock.state.requests) if p == "/revoke"]
    assert stops and revoke and max(stops) < min(revoke)


# --- Drive: one changes channel per account ------------------------------------------------------


def test_one_drive_channel_covers_every_picked_file(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    account = push.consent(client, "/api/v1/connections/google/start")["id"]
    push.consent(client, "/api/v1/connections/google_drive/start", account_id=account)
    push.pick(client, account, PLAN, BUDGET)
    (channel,) = push.channels(tenant, "google_drive")
    assert channel.state == "active" and channel.source_id is None
    assert channel.channel_id in push.mock.state.drive.channels
    sources = {
        str(r.id)
        for r in owner_rows(
            push.db,
            "SELECT id FROM sources WHERE user_id = :u AND source_type = 'gdrive_file'",
            u=tenant.user_id,
        )
    }
    push.mock.state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    assert push.push("drive", channel.channel_id).json() == {"statuses": [204]}
    assert set(push.push_syncs(tenant)) == sources and len(push.push_syncs(tenant)) == 2
    push.drain()
    versions = owner_rows(
        push.db,
        "SELECT count(*) FROM document_versions v JOIN drive_files f"
        " ON f.source_id = (SELECT source_id FROM source_items WHERE id = v.source_item_id)"
        " WHERE f.file_id = :f AND f.user_id = :u",
        f=PLAN,
        u=tenant.user_id,
    )[0][0]
    assert versions == 2
    assert push.jobs(tenant).count("webhook") == 2
    # A wrong token on the Drive channel is refused like Calendar's.
    assert push.push("drive", channel.channel_id, wrong_token=True).json() == {"statuses": [401]}


def test_the_drive_channel_is_stopped_when_no_picked_file_is_left(
    push: Push, client: TestClient, tenant: Tenant
) -> None:
    account = push.consent(client, "/api/v1/connections/google/start")["id"]
    push.consent(client, "/api/v1/connections/google_drive/start", account_id=account)
    push.pick(client, account, PLAN)
    (channel,) = push.channels(tenant, "google_drive")
    source_id = owner_rows(
        push.db,
        "SELECT id FROM sources WHERE user_id = :u AND source_type = 'gdrive_file'",
        u=tenant.user_id,
    )[0][0]
    response = client.post(
        "/api/v1/connections/google_drive/disconnect",
        json={
            "account_id": account,
            "choice": "stop_collection",
            "source_ids": [str(source_id)],
        },
    )
    assert response.status_code == 200, response.text
    # The next notification finds nothing to sync: 404, and the channel is stopped.
    assert push.push("drive", channel.channel_id).json() == {"statuses": [404]}
    push.drain()
    assert push.mock.state.drive.channels == {}
    assert push.channels(tenant, "google_drive")[0].state == "stopped"


# --- Gmail through Pub/Sub ---------------------------------------------------------------------

TOPIC = "projects/mock-project/topics/gmail-push"
PUSH_ACCOUNT = "gmail-push@mock-project.iam.gserviceaccount.com"
PUBSUB = f"{BASE}/api/v1/webhooks/pubsub"
ADDRESS = "student@example.edu"
SMOKE_MESSAGE = SMOKE_WORLD / "gmail" / "messages" / "18c1a0001.json"


@pytest.fixture
def gpush(
    database: Database, mock: MockServer, keyring: Keyring, chroma_url: str, tmp_path: Path
) -> Iterator[Push]:
    rig = _push_rig(
        database,
        mock,
        keyring,
        chroma_url,
        tmp_path,
        gmail_pubsub_topic=TOPIC,
        pubsub_push_service_account=PUSH_ACCOUNT,
    )
    yield rig
    rig.close()


def _select(rig: Push, client: TestClient, *labels: str) -> None:
    # Every test tenant also has a fixture Google account (make_tenant): name the real one.
    response = client.put(
        "/api/v1/connections/gmail/labels",
        json={"account_id": rig.account, "label_ids": list(labels)},
    )
    assert response.status_code == 200, response.text
    rig.drain()


def _connect_gmail(rig: Push, client: TestClient, *labels: str) -> None:
    rig.account = rig.consent(client, "/api/v1/connections/google/start")["id"]
    rig.consent(client, "/api/v1/connections/gmail/start", account_id=rig.account)
    _select(rig, client, *labels)


def _push_gmail(rig: Push, **options: Any) -> list[int]:
    response = rig.http.post(
        f"{rig.mock.base_url}/_admin/push/gmail",
        json={"url": PUBSUB, "audience": PUBSUB, **options},
    )
    assert response.status_code == 200, response.text
    statuses: list[int] = response.json()["statuses"]
    return statuses


def _new_message(rig: Push, message_id: str, labels: list[str]) -> None:
    message = json.loads(SMOKE_MESSAGE.read_text(encoding="utf-8"))
    message.update({"id": message_id, "threadId": message_id, "labelIds": labels})
    rig.mock.state.gmail.apply_change({"op": "add", "message": message})


def _gmail_ids(rig: Push, tenant: Tenant) -> set[str]:
    rows = owner_rows(
        rig.db, "SELECT message_id FROM gmail_messages WHERE user_id = :u", u=tenant.user_id
    )
    return {r.message_id for r in rows}


def test_gmail_watches_only_the_selected_labels(gpush: Push, tenant: Tenant) -> None:
    with gpush.client(tenant) as client:
        _connect_gmail(gpush, client, "Label_2", "Label_1")
    watch = gpush.mock.state.gmail.watch
    assert watch is not None
    assert watch["topicName"] == TOPIC
    assert watch["labelIds"] == ["Label_1", "Label_2"]
    assert watch["labelFilterBehavior"] == "include"
    (row,) = gpush.channels(tenant, "gmail")
    assert row.state == "active" and row.label_ids == ["Label_1", "Label_2"]
    assert row.token_hash is None and row.resource_id is None
    assert row.address_hash == hashlib.sha256(ADDRESS.encode()).hexdigest()
    assert ADDRESS not in {str(v) for v in row._mapping.values()}
    assert row.expires_at == START + timedelta(days=7)


def test_a_verified_gmail_push_enqueues_the_history_sync(gpush: Push, tenant: Tenant) -> None:
    with gpush.client(tenant) as client:
        _connect_gmail(gpush, client, "Label_1")
    (row,) = gpush.channels(tenant, "gmail")
    _new_message(gpush, "18c1a0901", ["INBOX", "Label_1"])
    assert _push_gmail(gpush) == [204]
    assert gpush.push_syncs(tenant) == [str(row.source_id)]
    assert "18c1a0901" not in _gmail_ids(gpush, tenant)  # the webhook itself reads nothing
    gpush.drain()
    assert "18c1a0901" in _gmail_ids(gpush, tenant)
    assert gpush.jobs(tenant).count("webhook") == 1


@pytest.mark.parametrize(
    ("option", "reason"),
    [("forged", "bad_signature"), ("expired", "expired"), ("wrong_audience", "wrong_audience")],
)
def test_an_invalid_push_token_is_401_with_a_security_audit_event(
    gpush: Push, tenant: Tenant, option: str, reason: str
) -> None:
    with gpush.client(tenant) as client:
        _connect_gmail(gpush, client, "Label_1")
    before = len(gpush.audits("webhook.rejected"))
    assert _push_gmail(gpush, **{option: True}) == [401]
    (audit,) = gpush.audits("webhook.rejected")[before:]
    assert audit.user_id is None and audit.ip_hash
    assert audit.details == {"webhook": "pubsub", "reason": reason}
    assert gpush.push_syncs(tenant) == []


def test_a_push_without_a_token_is_401(gpush: Push, tenant: Tenant) -> None:
    body = {"message": {"data": "e30=", "messageId": "1"}, "subscription": "s"}
    assert gpush.google.post("/api/v1/webhooks/pubsub", json=body).status_code == 401
    assert gpush.audits("webhook.rejected")[-1].details["reason"] == "missing_token"


def test_a_redelivered_gmail_push_asks_for_one_sync(gpush: Push, tenant: Tenant) -> None:
    with gpush.client(tenant) as client:
        _connect_gmail(gpush, client, "Label_1")
    assert _push_gmail(gpush, replay=True) == [204, 204]
    assert len(gpush.push_syncs(tenant)) == 1


def test_changing_the_labels_watches_again_and_none_stops_the_watch(
    gpush: Push, tenant: Tenant
) -> None:
    with gpush.client(tenant) as client:
        _connect_gmail(gpush, client, "Label_1")
        (first,) = gpush.channels(tenant, "gmail")
        _select(gpush, client, "Label_1", "Label_2")
        watch = gpush.mock.state.gmail.watch
        assert watch is not None and watch["labelIds"] == ["Label_1", "Label_2"]
        second = gpush.active(tenant, "gmail")
        assert second.label_ids == ["Label_1", "Label_2"]
        replaced = next(r for r in gpush.channels(tenant, "gmail") if r.id == first.id)
        assert replaced.state == "stopped" and replaced.replaced_by == second.id
        # A new watch replaces the old one at Gmail: users.stop would end the new one too.
        assert not any(p.endswith("/stop") for _, p in gpush.mock.state.requests)
        _select(gpush, client)
    assert gpush.mock.state.gmail.watch is None  # users.stop
    assert {r.state for r in gpush.channels(tenant, "gmail")} == {"stopped"}


def test_a_push_for_a_mailbox_no_longer_watched_is_acknowledged(
    gpush: Push, tenant: Tenant
) -> None:
    with gpush.client(tenant) as client:
        _connect_gmail(gpush, client, "Label_1")
        response = client.post(
            "/api/v1/connections/gmail/disconnect", json={"account_id": gpush.account}
        )
        assert response.status_code == 200, response.text
    gpush.drain()
    assert gpush.mock.state.gmail.watch is None
    # Gmail still had a message in flight: acknowledged (or Pub/Sub redelivers for a week).
    gpush.mock.state.gmail.watch = {
        "topicName": TOPIC,
        "labelIds": ["Label_1"],
        "labelFilterBehavior": "include",
        "expiration": START + timedelta(days=7),
    }
    before = len(gpush.audits("webhook.unknown_channel"))
    assert _push_gmail(gpush) == [204]
    (audit,) = gpush.audits("webhook.unknown_channel")[before:]
    assert audit.details["reason"] == "unknown_mailbox"
    assert gpush.push_syncs(tenant) == []


def test_the_gmail_watch_is_renewed_before_it_expires(gpush: Push, tenant: Tenant) -> None:
    with gpush.client(tenant) as client:
        _connect_gmail(gpush, client, "Label_1")
    old = gpush.active(tenant, "gmail")
    assert old.renew_at == START + timedelta(days=6)
    gpush.advance(timedelta(days=6, minutes=1))
    assert claim_and_request_renewals(gpush.db.sync, now=gpush.clock.now()) == 1
    gpush.drain()
    new = gpush.active(tenant, "gmail")
    assert new.id != old.id and new.expires_at == gpush.clock.now() + timedelta(days=7)
    watch = gpush.mock.state.gmail.watch
    assert watch is not None and watch["expiration"] == new.expires_at
    assert not any(p.endswith("/stop") for _, p in gpush.mock.state.requests)
    assert _push_gmail(gpush) == [204]


def test_without_pubsub_settings_gmail_polls(push: Push, tenant: Tenant) -> None:
    """Push is on for Calendar and Drive, but no topic or push identity: no Gmail watch."""
    with push.client(tenant) as client:
        _connect_gmail(push, client, "Label_1")
    assert push.channels(tenant, "gmail") == []
    assert push.mock.state.gmail.watch is None
    body = {"message": {"data": "e30=", "messageId": "1"}}
    assert push.google.post("/api/v1/webhooks/pubsub", json=body).status_code == 404
