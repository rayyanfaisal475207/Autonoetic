"""MVP3 M3-04 GitHub App: install, choose repositories, sync, webhooks, reconciliation, deletion.

TC-4.6-03 (REQ-4.6-05 to -07): a dropped webhook delivery is recovered by the REST-cursor
reconciliation, and three inactive weeks produce no productivity, effort or failure inference.
SRS Table 26 rows 3 and 4: a forged delivery is refused (401, audited) and a duplicate is
processed once; a repository removed from the installation becomes ``permission_lost``. Also
the read-only permission check, logins as alias evidence (REQ-4.8-01, -02), the allow-list of
stored fields, per-purpose source permissions, row-level security and the deletion cascade,
against the real API, worker dispatcher, sync runner and database roles, with the mock GitHub
App on a local port.
"""

import json
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import httpx
import pytest
from autonoetic_contracts.enums import DataClass
from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockServer, MockState
from autonoetic_mock_providers.github import github_delivery
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.behaviour import jobs as behaviour_jobs
from autonoetic.behaviour.template_lint import forbidden_in, load_labels
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.connectors.github.app_auth import load_private_key
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.github import jobs as github_jobs
from autonoetic.github.service import GitHubRuntime, github_oauth, sync_github_source
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.policy.context import AuthContext
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projections.relay import relay_once
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.registry import JobContext
from autonoetic.workers.dispatch import WorkerDeps, dispatch
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

API = "/api/v1"
# After the smoke fixture's last record (2026-01-09): the REST cursor follows GitHub's own
# ``updated_at`` times, so every change a test makes is stamped later than the fixture's.
NOW = datetime(2026, 1, 12, 9, 0, tzinfo=UTC)
REPO = "acme-labs/web-portal"
REPO_ID = 6100001
HIDDEN = "acme-labs/infra-notes"
CALLBACK = "http://testserver/api/v1/connections/github/callback"
WEBHOOK = f"{API}/webhooks/github"
# What the mock adds under the ``with_code`` fault, and the fixture fields beyond the
# allow-list: none of it may be stored anywhere (REQ-4.6-05).
NEVER_STORED = (
    "API_KEY",
    "src/secret.py",
    "diff --git",
    "print('code')",
    "portal.zip",
    "fix-plus",
    ".patch",
    ".diff",
    "Draft notes",
)
# The only columns a GitHub record has (the schema test).
ITEM_COLUMNS = {
    "id", "user_id", "source_id", "source_item_id", "kind", "item_key", "title", "body",
    "message", "state", "state_reason", "draft", "prerelease", "author_login",
    "assignee_logins", "provider_created_at", "provider_updated_at", "closed_at", "merged_at",
    "committed_at", "published_at", "html_url", "content_hash", "created_at", "updated_at",
    "row_version",
}  # fmt: skip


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
        server.state.github.setup_url = CALLBACK
        yield server


@pytest.fixture(autouse=True)
def _reset_mock(mock: MockServer) -> None:
    mock.state.reset()


@pytest.fixture(scope="module")
def keyring() -> Keyring:
    return Keyring.from_spec(f"k1:{new_key()}", "k1")


class GitHubWorld:
    """API + worker + mock GitHub App, sharing one simulated clock."""

    def __init__(
        self, db: Database, mock: MockServer, keyring: Keyring, root: Path, *, webhooks: bool
    ) -> None:
        self.db, self.mock = db, mock
        self.clock = SimulatedClock(NOW)
        self.http = httpx.Client(timeout=5.0)
        self.sleeps: list[float] = []
        app = mock.state.github
        web, api = f"{mock.base_url}/github/web", f"{mock.base_url}/github/api"
        self.runtime = GitHubRuntime(
            http=self.http,
            app_id=app.app_id,
            app_slug=app.app_slug,
            private_key=load_private_key(app.private_key_pem()),
            oauth=github_oauth(
                web_base=web,
                app_slug=app.app_slug,
                client_id=app.client_id,
                client_secret=SecretStr(app.client_secret),
                redirect_uri=CALLBACK,
            ),
            keyring=keyring,
            api_base=api,
            web_base=web,
            webhooks=webhooks,
            sleep=self.sleeps.append,
        )
        self.deps = WorkerDeps(
            db.sync,
            FilesystemObjectStore(root),
            NoVectors(),
            HashingEmbedder(),
            self.clock,
            github=self.runtime,
        )
        self.settings = Settings(
            environment="test",
            github_app_id=app.app_id,
            github_app_slug=app.app_slug,
            github_app_private_key=SecretStr(app.private_key_pem()),
            github_client_id=app.client_id,
            github_client_secret=SecretStr(app.client_secret),
            github_webhook_secret=SecretStr(app.webhook_secret) if webhooks else None,
            push_webhook_base_url="http://testserver" if webhooks else None,
            github_api_base=api,
            github_web_base=web,
        )

    # --- clock ----------------------------------------------------------------------------

    def advance(self, delta: timedelta) -> None:
        self.clock.advance(delta)
        self.mock.state.now = self.clock.now()

    # --- API ------------------------------------------------------------------------------

    def client(self, tenant: Tenant) -> TestClient:
        app = create_app(
            settings=self.settings, engine=self.db.app, clock=self.clock, github=self.runtime
        )
        client = TestClient(app)
        login = {"email": tenant.email, "password": PASSWORD}
        assert client.post(f"{API}/auth/login", json=login).status_code == 204
        return client

    def install(self, client: TestClient, **tamper: str) -> httpx.Response:
        """The App installed at GitHub and the callback completed."""
        start = client.post(f"{API}/connections/github/start")
        assert start.status_code == 200, start.text
        url = start.json()["authorization_url"]
        assert url.startswith(f"{self.mock.base_url}/github/web/apps/autonoetic-mock/")
        installed = self.http.get(url, follow_redirects=False)
        assert installed.status_code == 302, installed.text
        query = {
            k: v[0] for k, v in parse_qs(urlparse(installed.headers["location"]).query).items()
        }
        return client.get(f"{API}/connections/github/callback", params={**query, **tamper})

    def connect(self, client: TestClient, repositories: list[int] | None = None) -> dict[str, Any]:
        installed = self.install(client)
        assert installed.status_code == 200, installed.text
        account_id = installed.json()["account_id"]
        chosen = client.put(
            f"{API}/connections/github/{account_id}/repositories",
            json={"repository_ids": [REPO_ID] if repositories is None else repositories},
        )
        assert chosen.status_code == 200, chosen.text
        self.drain()
        body: dict[str, Any] = chosen.json()
        return body

    def drain(self) -> None:
        for _ in range(40):
            result = relay_once(
                self.db.relay, lambda e: dispatch(self.deps, e), now=self.clock.now()
            )
            if result.published == 0:
                return
        raise AssertionError("outbox did not drain")

    def deliver(
        self, client: TestClient, change: dict[str, Any] | None = None, **options: Any
    ) -> tuple[httpx.Response, dict[str, str], bytes]:
        """Apply a change at GitHub and post the webhook GitHub sends for it."""
        github = self.mock.state.github
        if change is not None:
            github.apply_change(change)
        event = github.webhook_for(change) if change is not None else ("ping", {"zen": "hi"})
        assert event is not None
        headers, body = github_delivery(github.webhook_secret, event[0], event[1], **options)
        return client.post(WEBHOOK, content=body, headers=headers), headers, body

    # --- reading the database -------------------------------------------------------------

    def source_of(self, tenant: Tenant, full_name: str = REPO) -> UUID:
        rows = owner_rows(
            self.db,
            "SELECT id FROM sources WHERE user_id = :u AND source_type = 'github_repo'"
            " AND provider_container_id = :r",
            u=tenant.user_id,
            r=full_name,
        )
        source_id: UUID = rows[0][0]
        return source_id

    def items(self, tenant: Tenant) -> dict[str, Any]:
        rows = owner_rows(
            self.db,
            "SELECT g.*, i.status AS item_status, i.provider_item_id FROM github_items g"
            " JOIN source_items i ON i.id = g.source_item_id WHERE g.user_id = :u",
            u=tenant.user_id,
        )
        return {r.provider_item_id: r for r in rows}

    def sync(self, tenant: Tenant, kind: str = "poll") -> Any:
        outcome = sync_github_source(
            self.db.sync,
            self.runtime,
            self.clock,
            user_id=tenant.user_id,
            source_id=self.source_of(tenant),
            kind=kind,
        )
        self.drain()
        return outcome

    def reconcile_job(self, tenant: Tenant) -> str | None:
        """The ``github_reconcile`` job, as the maintenance worker runs it; then the worker."""
        handler = default_registry().handler(github_jobs.RECONCILE)
        assert handler is not None
        source_id = self.source_of(tenant)
        outcome = handler(
            JobContext(
                engine=self.db.sync,
                clock=self.clock,
                user_id=tenant.user_id,
                run_id=uuid4(),
                job_id=uuid4(),
                job_kind=github_jobs.RECONCILE,
                job_key=str(source_id),
                source_id=source_id,
                trigger="schedule",
                scheduled_for=self.clock.now(),
                time_zone="Asia/Karachi",
                attempt=1,
                config_version="scheduling-v1",
            )
        )
        self.drain()
        return outcome

    def pending_syncs(self, tenant: Tenant) -> int:
        rows = owner_rows(
            self.db,
            "SELECT count(*) FROM outbox_events WHERE user_id = :u AND published_at IS NULL"
            " AND payload->>'action' = 'sync'",
            u=tenant.user_id,
        )
        return int(rows[0][0])

    def github_queries(self, path_part: str) -> list[dict[str, list[str]]]:
        return [
            parse_qs(query)
            for _, path, query in self.mock.state.query_log
            if path.startswith("/github/api/repos/") and path.endswith(path_part)
        ]


def _world(
    database: Database, mock: MockServer, keyring: Keyring, tmp_path: Path, webhooks: bool
) -> Iterator[GitHubWorld]:
    with database.owner.begin() as conn:  # only this test's events and schedules
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
        conn.execute(text("UPDATE sync_schedule SET next_poll_at = 'infinity'"))
    harness = GitHubWorld(database, mock, keyring, tmp_path / "objects", webhooks=webhooks)
    mock.state.now = NOW
    yield harness
    harness.http.close()


@pytest.fixture
def world(
    database: Database, mock: MockServer, keyring: Keyring, tmp_path: Path
) -> Iterator[GitHubWorld]:
    """Webhooks on: GitHub can reach the deployment (staging, D-13)."""
    yield from _world(database, mock, keyring, tmp_path, webhooks=True)


@pytest.fixture
def polled(
    database: Database, mock: MockServer, keyring: Keyring, tmp_path: Path
) -> Iterator[GitHubWorld]:
    """No public URL (TBD1): the connector polls."""
    yield from _world(database, mock, keyring, tmp_path, webhooks=False)


@pytest.fixture
def owner(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="github")


# --- connecting ----------------------------------------------------------------------------


def test_installing_reads_nothing_until_a_repository_is_chosen(
    world: GitHubWorld, owner: Tenant
) -> None:
    client = world.client(owner)
    installed = world.install(client)
    assert installed.status_code == 200, installed.text
    body = installed.json()
    assert body["account_login"] == "acme-labs" and body["account_type"] == "Organization"
    assert set(body["permissions"].values()) == {"read"}
    assert [(r["full_name"], r["collecting"]) for r in body["repositories"]] == [(REPO, False)]
    world.drain()
    assert world.github_queries("/issues") == []  # REQ-4.2-02: nothing read before choosing
    assert (
        owner_rows(
            world.db, "SELECT count(*) FROM github_items WHERE user_id = :u", u=owner.user_id
        )[0][0]
        == 0
    )
    # No token is stored anywhere: an installation token is minted per sync.
    account = UUID(body["account_id"])
    assert (
        owner_rows(
            world.db,
            "SELECT count(*) FROM secrets.oauth_tokens WHERE connected_account_id = :a",
            a=account,
        )[0][0]
        == 0
    )


def test_an_installation_granted_more_than_read_is_refused(
    world: GitHubWorld, owner: Tenant
) -> None:
    installation = world.mock.state.github.installation
    assert installation is not None
    installation["permissions"] = {**installation["permissions"], "issues": "write"}
    client = world.client(owner)
    refused = world.install(client)
    assert refused.status_code == 403, refused.text
    assert "read" in refused.json()["detail"]
    assert (
        owner_rows(
            world.db,
            "SELECT count(*) FROM connected_accounts WHERE user_id = :u AND provider = 'github'",
            u=owner.user_id,
        )[0][0]
        == 0
    )
    audit = owner_rows(
        world.db,
        "SELECT details FROM audit_log WHERE user_id = :u AND action = 'connection.refused'",
        u=owner.user_id,
    )
    assert audit and audit[0][0]["reason"] == "not_read_only"


def test_someone_elses_installation_is_refused(world: GitHubWorld, owner: Tenant) -> None:
    client = world.client(owner)
    refused = world.install(client, installation_id="999999")
    assert refused.status_code == 403, refused.text
    assert "not yours" in refused.json()["detail"]


def test_a_reused_install_callback_is_refused(world: GitHubWorld, owner: Tenant) -> None:
    client = world.client(owner)
    start = client.post(f"{API}/connections/github/start").json()["authorization_url"]
    installed = world.http.get(start, follow_redirects=False)
    query = {k: v[0] for k, v in parse_qs(urlparse(installed.headers["location"]).query).items()}
    first = client.get(f"{API}/connections/github/callback", params=query)
    assert first.status_code == 200, first.text
    again = client.get(f"{API}/connections/github/callback", params=query)
    assert again.status_code == 400


# --- syncing -------------------------------------------------------------------------------


def test_a_chosen_repository_syncs_its_records_and_nothing_else(
    world: GitHubWorld, owner: Tenant
) -> None:
    client = world.client(owner)
    body = world.connect(client)
    assert body["repositories"][0]["collecting"] is True
    items = world.items(owner)
    assert sorted(items) == [
        "commit:1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b",
        "commit:3f1c2a9b8d7e6f5a4b3c2d1e0f9a8b7c6d5e4f3a",
        "commit:9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c4b3a2f1e0d",
        "issue:12",
        "issue:9",
        "pull_request:13",
        "release:v1.4.0",  # the draft release is never read
    ]
    assert items["pull_request:13"].state == "merged"
    assert items["issue:12"].assignee_logins == ["omar-dev"]
    assert items["commit:1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b"].author_login is None  # a bot
    assert not any(
        r.provider_container_id == HIDDEN
        for r in owner_rows(world.db, "SELECT * FROM sources WHERE user_id = :u", u=owner.user_id)
    )
    # Searchable and citable as untrusted repository text, never sent to extraction.
    chunks = owner_rows(
        world.db,
        "SELECT c.provenance, c.text FROM chunks c JOIN document_versions v"
        " ON v.id = c.document_version_id JOIN source_items i ON i.id = v.source_item_id"
        " WHERE i.user_id = :u AND i.item_kind IN ('issue', 'pull_request', 'commit', 'release')",
        u=owner.user_id,
    )
    assert chunks and {c.provenance for c in chunks} == {"repository"}
    assert any("Login page rejects valid passwords" in c.text for c in chunks)
    assert (
        owner_rows(
            world.db,
            "SELECT count(*) FROM extraction_runs WHERE user_id = :u",
            u=owner.user_id,
        )[0][0]
        == 0
    )
    listed = client.get(f"{API}/github/items").json()["items"]
    assert len(listed) == 7
    commits = client.get(f"{API}/github/items", params={"kind": "commit"}).json()["items"]
    assert {c["kind"] for c in commits} == {"commit"} and len(commits) == 3


def test_nothing_but_the_allow_list_is_stored_even_when_github_sends_code(
    world: GitHubWorld, owner: Tenant
) -> None:
    for path in ("/commits", "/pulls", "/issues"):
        world.mock.state.faults.append(Fault("with_code", path=path))
    world.connect(world.client(owner))
    assert len(world.items(owner)) == 7
    dump = json.dumps(
        [
            [
                list(r)
                for r in owner_rows(
                    world.db, f"SELECT * FROM {table} WHERE user_id = :u", u=owner.user_id
                )
            ]  # fmt: skip
            for table in (
                "github_items",
                "source_items",
                "chunks",
                "document_versions",
                "identity_observations",
                "entity_aliases",
                "outbox_events",
            )  # fmt: skip
        ],
        default=str,
    )
    for needle in NEVER_STORED:
        assert needle not in dump, needle
    columns = {
        r[0]
        for r in owner_rows(
            world.db,
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'github_items'",
        )
    }
    assert columns == ITEM_COLUMNS


def test_logins_are_alias_evidence(world: GitHubWorld, owner: Tenant) -> None:
    world.connect(world.client(owner))
    aliases = owner_rows(
        world.db,
        "SELECT entity_canonical_id(entity_id) AS person, alias_type, value_normalized"
        " FROM entity_aliases WHERE user_id = :u AND source_type = 'github'",
        u=owner.user_id,
    )
    people: dict[UUID, set[tuple[str, str]]] = {}
    for row in aliases:
        people.setdefault(row.person, set()).add((row.alias_type, row.value_normalized))
    by_login = {v: p for p, values in people.items() for t, v in values if t == "github_login"}
    assert set(by_login) == {"omar-dev", "nadia-k"}  # the bot is nobody
    # A commit links its git author's name and address to the login; the issue assigned to
    # the same login is the same person (one login is one GitHub account).
    assert people[by_login["omar-dev"]] >= {
        ("github_login", "omar-dev"),
        ("email", "omar@acme-labs.example"),
        ("name", "haddad omar"),  # names are kept as sorted tokens
    }
    assert ("name", "karim nadia") in people[by_login["nadia-k"]]
    assert not any(t == "email" and "noreply" in v for values in people.values() for t, v in values)
    decisions = owner_rows(
        world.db,
        "SELECT reason_code FROM identity_decisions WHERE user_id = :u",
        u=owner.user_id,
    )
    assert "GITHUB_LOGIN_EXACT" in {d[0] for d in decisions}


def test_a_rate_limit_is_waited_out(world: GitHubWorld, owner: Tenant) -> None:
    world.mock.state.faults.append(
        Fault("rate_limit_403", path="/github/api/repos/.*/issues", retry_after_s=20)
    )
    world.connect(world.client(owner))
    assert len(world.items(owner)) == 7
    assert world.sleeps and world.sleeps[0] >= 1


# --- TC-4.6-03: a dropped delivery, then three quiet weeks ---------------------------------


def test_tc_4_6_03_a_dropped_delivery_is_recovered_and_inactivity_is_not_judged(
    world: GitHubWorld, owner: Tenant
) -> None:
    client = world.client(owner)
    world.connect(client)
    world.advance(timedelta(hours=2))
    github = world.mock.state.github
    closed = dict(
        github.items[(REPO, "issue", "12")],
        state="closed",
        state_reason="completed",
        closed_at=world.clock.now().isoformat().replace("+00:00", "Z"),
        updated_at=world.clock.now().isoformat().replace("+00:00", "Z"),
    )
    # The delivery is lost on the way: GitHub changed, nobody was told.
    github.apply_change(
        {"container": REPO, "kind": "issue", "item_id": 12, "op": "closed", "resource": closed}
    )
    world.drain()
    assert world.items(owner)["issue:12"].state == "open"
    # M3-01's interval comes round: the reconciliation reads from the REST cursor.
    world.advance(timedelta(hours=6))
    assert world.reconcile_job(owner) == "reconcile_requested"
    assert world.items(owner)["issue:12"].state == "closed"
    asked = world.github_queries("/issues")[-1]
    assert asked["since"] and asked["state"] == ["all"]  # by cursor, not a full re-read
    job = owner_rows(
        world.db,
        "SELECT kind, status FROM sync_jobs WHERE source_id = :s ORDER BY started_at DESC LIMIT 1",
        s=world.source_of(owner),
    )[0]
    assert (job.kind, job.status) == ("reconcile", "succeeded")

    # Three weeks with no activity in the repository, reconciled every six hours.
    for _ in range(3 * 7 * 4):
        world.advance(timedelta(hours=6))
        world.reconcile_job(owner)
    handler = default_registry().handler(behaviour_jobs.NIGHTLY)
    assert handler is not None
    handler(
        JobContext(
            engine=world.db.sync,
            clock=world.clock,
            user_id=owner.user_id,
            run_id=uuid4(),
            job_id=uuid4(),
            job_kind=behaviour_jobs.NIGHTLY,
            job_key="",
            source_id=None,
            trigger="schedule",
            scheduled_for=world.clock.now(),
            time_zone="Asia/Karachi",
            attempt=1,
            config_version="scheduling-v1",
        )  # fmt: skip
    )
    world.drain()
    # GitHub is not a behaviour source: its activity, or silence, feeds no inference.
    assert (
        owner_rows(
            world.db,
            "SELECT count(*) FROM activity_events WHERE user_id = :u",
            u=owner.user_id,
        )[0][0]
        == 0
    )
    labels = [label for label in load_labels() if label.category in (
        "productivity", "character", "effort_and_failure")]  # fmt: skip
    outputs = []
    for table, column in (
        ("behaviour_observations", "text"),
        ("suggestions", "title"),
        ("suggestions", "body"),
        ("notifications", "title"),
        ("notifications", "body"),
        ("need_predictions", "need_type"),
    ):
        exists = owner_rows(
            world.db,
            "SELECT 1 FROM information_schema.columns WHERE table_name = :t AND column_name = :c",
            t=table,
            c=column,
        )
        if exists:
            outputs += [
                str(r[0])
                for r in owner_rows(
                    world.db, f"SELECT {column} FROM {table} WHERE user_id = :u", u=owner.user_id
                )
            ]
    assert not [text_ for text_ in outputs if forbidden_in(text_, labels)]
    # And nothing in the records themselves speaks of anyone's work.
    sentences = owner_rows(
        world.db,
        "SELECT c.text FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
        " JOIN source_items i ON i.id = v.source_item_id WHERE i.user_id = :u"
        " AND i.item_kind = 'issue'",
        u=owner.user_id,
    )
    assert all("state:" in r[0] or "Issue" in r[0] for r in sentences)


# --- webhooks (SRS Table 26 rows 3 and 4) --------------------------------------------------


def _reopen(world: GitHubWorld) -> dict[str, Any]:
    stamp = world.clock.now().isoformat().replace("+00:00", "Z")
    issue = dict(world.mock.state.github.items[(REPO, "issue", "9")])
    issue.update(state="open", state_reason="reopened", closed_at=None, updated_at=stamp)
    return {"container": REPO, "kind": "issue", "item_id": 9, "op": "reopened", "resource": issue}


def test_a_verified_delivery_only_asks_for_a_sync(world: GitHubWorld, owner: Tenant) -> None:
    client = world.client(owner)
    world.connect(client)
    world.advance(timedelta(minutes=30))
    answer, _, _ = world.deliver(client, _reopen(world))
    assert answer.status_code == 204, answer.text
    assert world.pending_syncs(owner) == 1
    world.drain()
    assert world.items(owner)["issue:9"].state == "open"
    job = owner_rows(
        world.db,
        "SELECT kind FROM sync_jobs WHERE source_id = :s ORDER BY started_at DESC LIMIT 1",
        s=world.source_of(owner),
    )[0]
    assert job.kind == "webhook"
    ping, _, _ = world.deliver(client)
    assert ping.status_code == 204 and world.pending_syncs(owner) == 0


@pytest.mark.parametrize("how", ["forged", "unsigned", "tampered"])
def test_a_forged_delivery_is_refused_and_audited(
    world: GitHubWorld, owner: Tenant, how: str
) -> None:
    client = world.client(owner)
    world.connect(client)
    before = owner_rows(
        world.db, "SELECT count(*) FROM audit_log WHERE action = 'webhook.rejected'"
    )[0][0]
    change = _reopen(world)
    if how == "tampered":
        github = world.mock.state.github
        github.apply_change(change)
        event = github.webhook_for(change)
        assert event is not None
        headers, body = github_delivery(github.webhook_secret, *event)
        answer = client.post(
            WEBHOOK, content=body.replace(b"reopened", b"deleted"), headers=headers
        )
    else:
        answer, _, _ = world.deliver(client, change, **{how: True})
    assert answer.status_code == 401
    assert set(answer.json()) >= {"type", "title", "status"}
    assert world.pending_syncs(owner) == 0
    rows = owner_rows(
        world.db,
        "SELECT actor, user_id, details FROM audit_log WHERE action = 'webhook.rejected'"
        " ORDER BY seq DESC LIMIT 1",
    )
    assert (
        len(rows) == 1
        and before + 1
        == owner_rows(world.db, "SELECT count(*) FROM audit_log WHERE action = 'webhook.rejected'")[
            0
        ][0]
    )
    assert rows[0].actor == "system" and rows[0].user_id is None
    assert rows[0].details["webhook"] == "github"
    assert rows[0].details["reason"] == (
        "missing_signature" if how == "unsigned" else "bad_signature"
    )


def test_a_duplicate_delivery_is_processed_once(world: GitHubWorld, owner: Tenant) -> None:
    client = world.client(owner)
    world.connect(client)
    first, headers, body = world.deliver(client, _reopen(world))
    assert first.status_code == 204
    again = client.post(WEBHOOK, content=body, headers=headers)
    assert again.status_code == 204
    assert world.pending_syncs(owner) == 1
    deliveries = owner_rows(
        world.db,
        "SELECT count(*) FROM github_deliveries WHERE delivery_id = :d AND user_id = :u",
        d=headers["X-GitHub-Delivery"],
        u=owner.user_id,
    )
    assert deliveries[0][0] == 1


def test_webhooks_are_off_without_a_public_url_and_the_connector_polls(
    polled: GitHubWorld, owner: Tenant
) -> None:
    client = polled.client(owner)
    polled.connect(client)
    answer, _, _ = polled.deliver(client, _reopen(polled))
    assert answer.status_code == 404
    assert client.get(f"{API}/connections/github").json()["webhooks"] is False
    schedule = owner_rows(
        polled.db,
        "SELECT next_poll_at, next_reconcile_at FROM sync_schedule WHERE source_id = :s",
        s=polled.source_of(owner),
    )[0]
    assert schedule.next_poll_at == polled.clock.now() + timedelta(minutes=15)
    assert schedule.next_reconcile_at > polled.clock.now() + timedelta(days=3650)
    polled.advance(timedelta(minutes=16))
    outcome = polled.sync(owner, "poll")
    assert outcome is not None and outcome.status == "succeeded"
    assert polled.items(owner)["issue:9"].state == "open"


# --- permission loss and disconnecting -----------------------------------------------------


def test_a_repository_removed_from_the_installation_is_permission_lost(
    world: GitHubWorld, owner: Tenant
) -> None:
    client = world.client(owner)
    world.connect(client)
    world.mock.state.github.apply_change({"op": "remove_repository", "full_name": REPO})
    world.advance(timedelta(hours=6))
    world.reconcile_job(owner)
    source = owner_rows(
        world.db,
        "SELECT connection_status, retrieval_blocked_reason FROM sources WHERE id = :s",
        s=world.source_of(owner),
    )[0]
    assert source.retrieval_blocked_reason == "permission_lost"
    status = client.get(f"{API}/connections/github").json()["installations"][0]
    repo = status["repositories"][0]
    assert repo["in_installation"] is False and repo["sync"]["error_code"] == "permission_lost"
    assert client.get(f"{API}/github/items").json()["items"] == []
    # Nothing is read from it any more.
    before = len(world.github_queries("/issues"))
    world.advance(timedelta(hours=6))
    assert world.reconcile_job(owner) == "permission_lost"
    assert len(world.github_queries("/issues")) == before


def test_an_uninstalled_app_needs_the_user(world: GitHubWorld, owner: Tenant) -> None:
    client = world.client(owner)
    world.connect(client)
    world.mock.state.github.apply_change({"op": "uninstall"})
    world.runtime._tokens.clear()  # a new worker process: no token in memory
    world.advance(timedelta(hours=2))
    world.sync(owner, "manual")
    account = owner_rows(
        world.db,
        "SELECT status, last_error_code FROM connected_accounts WHERE user_id = :u"
        " AND provider = 'github'",
        u=owner.user_id,
    )[0]
    assert (account.status, account.last_error_code) == ("reauth_required", "installation_removed")


def test_each_purpose_is_permitted_per_source(world: GitHubWorld, owner: Tenant) -> None:
    client = world.client(owner)
    world.connect(client)
    source_id = world.source_of(owner)
    assert len(client.get(f"{API}/github/items").json()["items"]) == 7
    denied = client.post(f"{API}/sources/{source_id}/permissions/chat/deny")
    assert denied.status_code in (200, 204), denied.text
    assert client.get(f"{API}/github/items").json()["items"] == []
    page = client.get(f"{API}/github/items", params={"purpose": "planning", "limit": 4}).json()
    assert len(page["items"]) == 4 and page["next_cursor"]


def test_another_user_sees_none_of_the_records(
    world: GitHubWorld, owner: Tenant, database: Database
) -> None:
    world.connect(world.client(owner))
    other = make_tenant(database.app, START, label="github-other")
    with tenant_transaction(database.app, other.user_id) as session:
        for table in ("github_items", "github_installations", "github_repo_candidates",
                      "github_deliveries"):  # fmt: skip
            assert session.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
        record = world.items(owner)["issue:12"].id
        eligible = session.execute(
            text("SELECT github_item_eligible(:i, 'chat')"), {"i": record}
        ).scalar_one()
        assert eligible is False
    assert world.client(other).get(f"{API}/github/items").json()["items"] == []


def test_deleting_a_record_leaves_no_residue(world: GitHubWorld, owner: Tenant) -> None:
    world.connect(world.client(owner))
    issue = world.items(owner)["issue:12"]
    ctx = AuthContext(owner.user_id, owner.user_id, DataClass.SYNTHETIC)
    request_id = request_document_deletion(
        world.db.app, ctx, issue.source_item_id, now=world.clock.now()
    )
    world.drain()
    status = owner_rows(
        world.db, "SELECT status, report FROM deletion_requests WHERE id = :r", r=request_id
    )[0]
    assert status.status == "completed", status.report
    assert "issue:12" not in world.items(owner)
    # The coordinator verified every store (E12); the record's own rows are gone with it.
    for table in ("github_items", "identity_observations", "entity_aliases", "source_items"):
        column = "id" if table == "source_items" else "source_item_id"
        left = owner_rows(
            world.db, f"SELECT count(*) FROM {table} WHERE {column} = :i", i=issue.source_item_id
        )
        assert left[0][0] == 0, table


@pytest.mark.parametrize("choice", ["stop_collection", "stop_and_exclude", "stop_and_delete"])
def test_disconnecting_with_each_choice(world: GitHubWorld, owner: Tenant, choice: str) -> None:
    client = world.client(owner)
    account_id = world.connect(client)["account_id"]
    response = client.post(
        f"{API}/connections/github/{account_id}/disconnect", json={"choice": choice}
    )
    assert response.status_code == 200, response.text
    assert "uninstall" in response.json()["note"]
    world.drain()
    source = owner_rows(
        world.db,
        "SELECT connection_status, retained_data_policy FROM sources WHERE id = :s",
        s=world.source_of(owner),
    )[0]
    assert source.connection_status == "disconnected"
    jobs = owner_rows(
        world.db,
        "SELECT count(*) FROM scheduled_jobs WHERE source_id = :s",
        s=world.source_of(owner),
    )
    assert jobs[0][0] == 0  # no more reconciliation
    listed = client.get(f"{API}/github/items").json()["items"]
    if choice == "stop_collection":
        assert len(listed) == 7 and source.retained_data_policy == "usable"
    elif choice == "stop_and_exclude":
        assert listed == [] and len(world.items(owner)) == 7  # kept, never used
    else:
        assert listed == [] and world.items(owner) == {}
        aliases = owner_rows(
            world.db,
            "SELECT count(*) FROM entity_aliases WHERE user_id = :u AND source_type = 'github'",
            u=owner.user_id,
        )
        assert aliases[0][0] == 0
