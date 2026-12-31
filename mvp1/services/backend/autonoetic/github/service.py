"""GitHub App: connecting an installation, choosing repositories, and syncing them (MVP3 M3-04).

docs/connectors/github-checklist.md. Runs in the API (connect, choose) and the sync worker
(sync, reconcile). No token is ever stored: an installation token is minted from the App's
private key when a sync needs one and lives at most an hour, in memory.

**Connecting.** The user installs the App on GitHub (choosing the repositories GitHub lets
it see) and GitHub returns to the callback with the installation ID and an OAuth code. The
code proves who installed it: it is exchanged for a user token, used once to list the user's
installations (``GET /user/installations``), and dropped. An installation that is not the
user's, or that was granted anything above read, is refused (REQ-4.6-05). Connecting reads
no repository content: the user then chooses which of the installation's repositories to
collect from (REQ-4.2-02), and each becomes a ``github_repo`` source.

**Syncing** (``sync_github_source``): ``initial`` lists the repository whole; ``poll``,
``push`` (a webhook asked for it) and ``manual`` ask for what changed since the REST cursor;
``reconcile`` (the ``github_reconcile`` job, M3-01's interval) first checks GitHub still lets
the installation read the repository (a removed one is ``permission_lost``, Table 26 row 3),
then catches up from the cursor. Without a public webhook URL (TBD1, D-13) every source polls
every 15 minutes; with one, webhooks ask for syncs and reconciliation recovers a dropped one.
"""

import hashlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from autonoetic_contracts.ids import uuid7
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from autonoetic.calendar.schedule import request_sync
from autonoetic.clock import Clock
from autonoetic.connectors.github.app_auth import (
    InstallationTokens,
    check_read_only,
    github_headers,
)
from autonoetic.connectors.github.connector import (
    CURSOR_TYPE,
    SOURCE_TYPE,
    GitHubConfig,
    GitHubConnector,
    classify_github,
)
from autonoetic.connectors.sdk.crypto import Keyring
from autonoetic.connectors.sdk.errors import (
    AuthProviderError,
    MalformedResponseError,
    ProviderError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.connectors.sdk.runner import (
    SourceNotSyncableError,
    SyncOutcome,
    mark_push_job,
    run_sync,
)
from autonoetic.connectors.sdk.types import Cursor, SourceRef, SyncBudget, SyncResult
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ConnectedAccount,
    GitHubInstallation,
    GitHubRepoCandidate,
    Source,
    SourceItem,
    SyncCursor,
    SyncJob,
    SyncSchedule,
    User,
)
from autonoetic.github.sink import GitHubSink, remove

SYNC_KINDS = frozenset({"initial", "poll", "push", "reconcile", "manual"})
POLL_INTERVAL = timedelta(minutes=15)  # A5, as every polled connector
# A GitHub source's sync_schedule row only polls: its reconciliation is the github_reconcile
# job (M3-01), so the schedule's own hourly reconcile is put out of reach.
NO_SCHEDULE_RECONCILE = timedelta(days=36500)
PROVIDER = "github"


class InstallationRefusedError(Exception):
    """The installation is not the user's, or was granted more than read (``code`` says)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass
class GitHubRuntime:
    """Everything needed to talk to GitHub as the App, for one deployment."""

    http: httpx.Client
    app_id: int
    app_slug: str
    private_key: rsa.RSAPrivateKey
    oauth: OAuthClientConfig
    keyring: Keyring  # the PKCE verifier of the install flow is kept encrypted
    api_base: str = "https://api.github.com"
    web_base: str = "https://github.com"
    webhooks: bool = False  # True only with a public URL and a webhook secret
    per_page: int = 100
    sleep: Callable[[float], None] = field(default=time.sleep)
    _tokens: dict[int, InstallationTokens] = field(default_factory=dict, repr=False)

    def tokens(self, installation_id: int, clock: Clock) -> InstallationTokens:
        """The installation's token source; tokens are kept in memory, never stored."""
        found = self._tokens.get(installation_id)
        if found is None:
            found = InstallationTokens(
                http=self.http,
                api_base=self.api_base,
                app_id=str(self.app_id),
                key=self.private_key,
                installation_id=installation_id,
                now=clock.now,
            )
            self._tokens[installation_id] = found
        return found

    def connector(self, installation_id: int, clock: Clock) -> GitHubConnector:
        http = ProviderHttp(
            self.http,
            self.tokens(installation_id, clock),
            now=clock.now,
            sleep=self.sleep,
            classify=classify_github,
        )
        return GitHubConnector(http, GitHubConfig(api_base=self.api_base, per_page=self.per_page))


def github_oauth(
    *, web_base: str, app_slug: str, client_id: str, client_secret: Any, redirect_uri: str
) -> OAuthClientConfig:
    """The install flow as an OAuth attempt: GitHub's install page takes the ``state`` and
    returns it, with the installation ID and a code, to the App's callback URL."""
    return OAuthClientConfig(
        provider=PROVIDER,
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=f"{web_base}/apps/{app_slug}/installations/new",
        token_url=f"{web_base}/login/oauth/access_token",
        revoke_url=None,
        redirect_uri=redirect_uri,
        extra_authorize_params=(),
    )


def account_hash(installation_id: int) -> str:
    """``connected_accounts.provider_account_hash`` of an installation (no GitHub name)."""
    return hashlib.sha256(f"github-installation:{installation_id}".encode()).hexdigest()


# --- connecting ----------------------------------------------------------------------------


@dataclass(frozen=True)
class InstallationInfo:
    installation_id: int
    account_login: str
    account_type: str
    repository_selection: str
    permissions: dict[str, str]
    suspended: bool


def user_installation(
    runtime: GitHubRuntime, user_token: str, installation_id: int
) -> InstallationInfo:
    """The installation as GitHub lists it for the user who installed it. Raises
    ``InstallationRefusedError`` when it isn't theirs or can do more than read."""
    found: dict[str, Any] | None = None
    for page in range(1, 11):
        try:
            response = runtime.http.get(
                f"{runtime.api_base}/user/installations",
                params={"per_page": 100, "page": page},
                headers=github_headers(user_token),
            )
        except httpx.HTTPError as exc:
            raise RetryableProviderError("transport_error", type(exc).__name__) from exc
        if response.status_code == 401:
            raise AuthProviderError("user_token_rejected")
        if response.status_code == 429 or response.status_code >= 500:
            raise RetryableProviderError(f"http_{response.status_code}")
        try:
            body = response.json()
        except ValueError as exc:
            raise MalformedResponseError("malformed_body") from exc
        rows = body.get("installations") if isinstance(body, dict) else None
        if response.status_code != 200 or not isinstance(rows, list):
            raise MalformedResponseError("malformed_body", "no installations")
        found = next(
            (r for r in rows if isinstance(r, dict) and r.get("id") == installation_id), None
        )
        if found is not None or len(rows) < 100:
            break
    if not isinstance(found, dict):
        raise InstallationRefusedError("installation_not_yours")
    account_raw = found.get("account")
    account: dict[str, Any] = account_raw if isinstance(account_raw, dict) else {}
    permissions = {str(k): str(v) for k, v in (found.get("permissions") or {}).items()}
    problems = check_read_only(permissions)
    if problems:
        raise InstallationRefusedError("not_read_only", ", ".join(problems))
    login = account.get("login")
    if not isinstance(login, str) or not login:
        raise MalformedResponseError("malformed_body", "installation without an account")
    return InstallationInfo(
        installation_id=installation_id,
        account_login=login,
        account_type="Organization" if account.get("type") == "Organization" else "User",
        repository_selection="all" if found.get("repository_selection") == "all" else "selected",
        permissions=permissions,
        suspended=found.get("suspended_at") is not None,
    )


def save_installation(
    session: Session,
    *,
    user_id: UUID,
    info: InstallationInfo,
    repositories: list[dict[str, Any]],
    now: datetime,
) -> tuple[ConnectedAccount, GitHubInstallation]:
    """The account, installation and repository candidates; nothing is collected yet."""
    digest = account_hash(info.installation_id)
    account = session.scalar(
        select(ConnectedAccount).where(
            ConnectedAccount.provider == PROVIDER,
            ConnectedAccount.provider_account_hash == digest,
        )
    )
    scopes = sorted(f"{name}:{level}" for name, level in info.permissions.items())
    if account is None:
        account = ConnectedAccount(
            id=uuid7(now),
            user_id=user_id,
            provider=PROVIDER,
            provider_account_hash=digest,
            display_email=None,  # a GitHub installation has no address of the user's
            scopes_granted=scopes,
            status="connected",
            oauth_mode="production",
            last_error_code=None,
            reauth_by=None,
            created_at=now,
            row_version=1,
        )
        session.add(account)
        session.flush()
    else:
        account.scopes_granted = scopes
        account.status = "connected"
        account.last_error_code = None
        account.row_version += 1
    installation = session.scalar(
        select(GitHubInstallation).where(GitHubInstallation.account_id == account.id)
    )
    if installation is None:
        installation = GitHubInstallation(
            id=uuid7(now),
            user_id=user_id,
            account_id=account.id,
            installation_id=info.installation_id,
            account_login=info.account_login,
            account_type=info.account_type,
            repository_selection=info.repository_selection,
            permissions=dict(info.permissions),
            suspended=info.suspended,
            created_at=now,
            updated_at=now,
            row_version=1,
        )
        session.add(installation)
        session.flush()
    else:
        installation.account_login = info.account_login
        installation.account_type = info.account_type
        installation.repository_selection = info.repository_selection
        installation.permissions = dict(info.permissions)
        installation.suspended = info.suspended
        installation.updated_at = max(now, installation.created_at)
        installation.row_version += 1
    save_candidates(session, installation, repositories, now)
    return account, installation


def save_candidates(
    session: Session,
    installation: GitHubInstallation,
    repositories: list[dict[str, Any]],
    now: datetime,
) -> set[str]:
    """The installation's repositories as last listed; returns the full names no longer
    covered (their sources lose permission)."""
    listed = {int(r["id"]): r for r in repositories}
    rows = {
        row.repository_id: row
        for row in session.scalars(
            select(GitHubRepoCandidate).where(
                GitHubRepoCandidate.installation_row_id == installation.id
            )
        )
    }
    dropped: set[str] = set()
    for repo_id, repo in listed.items():
        row = rows.get(repo_id)
        if row is None:
            session.add(
                GitHubRepoCandidate(
                    installation_row_id=installation.id,
                    repository_id=repo_id,
                    user_id=installation.user_id,
                    full_name=str(repo["full_name"]),
                    private=bool(repo.get("private", True)),
                    in_installation=True,
                    listed_at=now,
                )
            )
        else:
            row.full_name = str(repo["full_name"])
            row.private = bool(repo.get("private", True))
            row.in_installation = True
            row.listed_at = now
    for repo_id, row in rows.items():
        if repo_id not in listed and row.in_installation:
            row.in_installation = False
            row.listed_at = now
            dropped.add(row.full_name)
    session.flush()
    return dropped


def lose_permission(session: Session, account_id: UUID, full_names: set[str]) -> list[UUID]:
    """Repositories the installation no longer covers: their sources stop (Table 26 row 3);
    what was read stays until the user decides, like any lost permission."""
    if not full_names:
        return []
    sources = session.scalars(
        select(Source).where(
            Source.connected_account_id == account_id,
            Source.source_type == SOURCE_TYPE,
            Source.provider_container_id.in_(sorted(full_names)),
            Source.retrieval_blocked_reason != "permission_lost",
        )
    ).all()
    for source in sources:
        source.retrieval_blocked_reason = "permission_lost"
        source.row_version += 1
    return [s.id for s in sources]


def ensure_poll_schedule(
    session: Session, runtime_webhooks: bool, user_id: UUID, source_id: UUID, now: datetime
) -> None:
    """Without webhooks the source polls every 15 minutes; with them it has no poll."""
    row = session.get(SyncSchedule, source_id)
    if runtime_webhooks:
        if row is not None:
            session.delete(row)
        return
    if row is None:
        session.add(
            SyncSchedule(
                source_id=source_id,
                user_id=user_id,
                next_poll_at=now + POLL_INTERVAL,
                next_reconcile_at=now + NO_SCHEDULE_RECONCILE,
            )
        )
    else:
        row.next_poll_at = min(row.next_poll_at, now + POLL_INTERVAL)
        row.next_reconcile_at = now + NO_SCHEDULE_RECONCILE


def repo_source(session: Session, account_id: UUID, full_name: str) -> Source | None:
    return session.scalar(
        select(Source).where(
            Source.connected_account_id == account_id,
            Source.source_type == SOURCE_TYPE,
            Source.provider_container_id == full_name,
        )
    )


def new_repo_source(
    session: Session, *, user_id: UUID, account_id: UUID, full_name: str, now: datetime
) -> Source:
    source = Source(
        id=uuid7(now),
        user_id=user_id,
        connected_account_id=account_id,
        source_type=SOURCE_TYPE,
        provider_container_id=full_name,
        display_name=full_name,
        connection_status="connected",
        retained_data_policy="usable",
        retrieval_blocked_reason="none",
        collection_started_at=now,
        # The repository is the system of record of its issues' and pull requests' states.
        default_authority="system_of_record",
        default_reliability=0.9,
        default_sensitivity="normal",
        created_at=now,
        row_version=1,
    )
    session.add(source)
    session.flush()
    return source


def restart_repo_source(session: Session, source: Source, now: datetime) -> None:
    """A repository collected again after a stop: listed afresh from a full sync."""
    source.connection_status = "connected"
    source.collection_started_at, source.collection_stopped_at = now, None
    if source.retained_data_policy != "usable":
        source.retained_data_policy = "usable"
    source.retrieval_blocked_reason = "none"
    source.row_version += 1
    cursor = session.get(SyncCursor, source.id)
    if cursor is None:
        session.add(
            SyncCursor(
                source_id=source.id,
                user_id=source.user_id,
                cursor_type=CURSOR_TYPE,
                full_sync_required=True,
            )
        )
    else:
        cursor.cursor_type, cursor.value, cursor.full_sync_required = CURSOR_TYPE, None, True


def request_installation_syncs(
    session: Session, user_id: UUID, installation: GitHubInstallation, kind: str, now: datetime
) -> int:
    """A sync of every collected repository of the installation (a webhook about it)."""
    sources = session.scalars(
        select(Source.id).where(
            Source.connected_account_id == installation.account_id,
            Source.source_type == SOURCE_TYPE,
            Source.connection_status == "connected",
        )
    ).all()
    for source_id in sources:
        request_sync(session, user_id, source_id, kind, now)
    return len(sources)


# --- syncing -------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Plan:
    account_id: UUID
    installation_id: int
    installation_row_id: UUID
    repository: str
    data_class: str
    sensitivity: str
    suspended: bool


def _plan(session: Session, user_id: UUID, source_id: UUID) -> _Plan | None:
    source = session.get(Source, source_id)
    if source is None or source.source_type != SOURCE_TYPE or source.connected_account_id is None:
        return None
    installation = session.scalar(
        select(GitHubInstallation).where(
            GitHubInstallation.account_id == source.connected_account_id
        )
    )
    if installation is None:
        return None
    user = session.get(User, user_id)
    return _Plan(
        account_id=source.connected_account_id,
        installation_id=installation.installation_id,
        installation_row_id=installation.id,
        repository=source.provider_container_id,
        data_class=user.data_class if user is not None else "synthetic",
        sensitivity=source.default_sensitivity,
        suspended=installation.suspended,
    )


class _Reconciling:
    """The connector as the runner sees it for a reconciliation: the incremental step is
    :meth:`GitHubConnector.reconcile_from` (access check, wider commit lookback)."""

    def __init__(self, inner: GitHubConnector) -> None:
        self._inner = inner
        self.provider = inner.provider
        self.cursor_type = inner.cursor_type

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def initial_sync(self, source: SourceRef, budget: SyncBudget) -> SyncResult:
        self._inner.check_access(source)
        return self._inner.initial_sync(source, budget)

    def incremental_sync(self, source: SourceRef, cursor: Cursor, budget: SyncBudget) -> SyncResult:
        return self._inner.reconcile_from(source, cursor, budget)


def sync_github_source(
    engine: Engine,
    runtime: GitHubRuntime,
    clock: Clock,
    *,
    user_id: UUID,
    source_id: UUID,
    kind: str = "poll",
) -> SyncOutcome | None:
    """One sync run of a repository. None when the source can't be synced."""
    if kind not in SYNC_KINDS:
        raise ValueError(f"unknown sync kind {kind!r}")
    now = clock.now()
    with tenant_transaction(engine, user_id) as session:
        plan = _plan(session, user_id, source_id)
        if plan is None or plan.suspended:
            return None
        source = session.get(Source, source_id)
        if source is not None and source.retrieval_blocked_reason == "permission_lost":
            return None  # the repository left the installation; nothing is read until re-added
        if kind == "initial":
            cursor = session.get(SyncCursor, source_id)
            if cursor is not None:
                cursor.full_sync_required = True
    connector = runtime.connector(plan.installation_id, clock)
    sink = GitHubSink(
        user_id=user_id,
        source_id=source_id,
        repository=plan.repository,
        data_class=plan.data_class,
        sensitivity=plan.sensitivity,
        now=now,
    )
    if kind == "reconcile":
        refresh_repositories(engine, runtime, clock, user_id=user_id, source_id=source_id)
    try:
        outcome = run_sync(
            engine,
            _Reconciling(connector) if kind == "reconcile" else connector,
            user_id=user_id,
            source_id=source_id,
            sink=sink,
            clock=clock,
        )
    except SourceNotSyncableError:
        return None
    if kind == "push":
        mark_push_job(engine, user_id, outcome.job_id)
    if outcome.status != "succeeded":
        return outcome
    with tenant_transaction(engine, user_id) as session:
        job = session.get(SyncJob, outcome.job_id)
        listed_whole = job is not None and (job.kind == "initial" or outcome.resynced)
        if job is not None and kind == "reconcile":
            job.kind = "reconcile"
    if not listed_whole:
        return outcome
    # Only a complete full listing shows what GitHub no longer has.
    missing = remove_missing(engine, user_id, source_id, sink.seen, clock.now())
    if missing:
        with tenant_transaction(engine, user_id) as session:
            job = session.get(SyncJob, outcome.job_id)
            if job is not None:
                job.items_deleted += missing
    return replace(outcome, items_deleted=outcome.items_deleted + missing)


def refresh_repositories(
    engine: Engine, runtime: GitHubRuntime, clock: Clock, *, user_id: UUID, source_id: UUID
) -> list[UUID]:
    """List the installation's repositories again; sources of repositories it no longer
    covers lose permission. Best effort: a failure here leaves the run's own access check."""
    with tenant_transaction(engine, user_id) as session:
        plan = _plan(session, user_id, source_id)
    if plan is None:
        return []
    try:
        repositories = runtime.connector(plan.installation_id, clock).installation_repositories()
    except ProviderError:
        return []
    with tenant_transaction(engine, user_id) as session:
        installation = session.get(GitHubInstallation, plan.installation_row_id)
        if installation is None:
            return []
        dropped = save_candidates(session, installation, repositories, clock.now())
        return lose_permission(session, plan.account_id, dropped)


def remove_missing(
    engine: Engine, user_id: UUID, source_id: UUID, seen: set[str], now: datetime
) -> int:
    """After a full listing: active records GitHub no longer returns were deleted there."""
    removed = 0
    with tenant_transaction(engine, user_id) as session:
        rows = session.scalars(
            select(SourceItem).where(
                SourceItem.source_id == source_id, SourceItem.status == "active"
            )
        ).all()
        for row in rows:
            if row.provider_item_id not in seen and remove(session, row, now):
                removed += 1
    return removed


def installation_of(session: Session, account_id: UUID) -> GitHubInstallation | None:
    return session.scalar(
        select(GitHubInstallation).where(GitHubInstallation.account_id == account_id)
    )


def repositories_of(
    session: Session, installation: GitHubInstallation
) -> Mapping[int, GitHubRepoCandidate]:
    return {
        row.repository_id: row
        for row in session.scalars(
            select(GitHubRepoCandidate)
            .where(GitHubRepoCandidate.installation_row_id == installation.id)
            .order_by(GitHubRepoCandidate.full_name)
        )
    }
