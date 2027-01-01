"""The GitHub App connection and the repository records read (MVP3 M3-04, SRS 4.6).

docs/connectors/github-checklist.md. Read only, end to end: the App asks GitHub for read
permissions alone, an installation granted more is refused, and the product never writes to
GitHub.

* ``GET /connections/github``: whether the App is configured here, whether webhooks are on
  (otherwise repositories are polled), the consent text, and each connected installation with
  its repositories, which are collected, and their sync status.
* ``POST /connections/github/start``: the GitHub page where the user installs the App and
  picks the repositories it may see. Nothing is read yet.
* ``GET /connections/github/callback``: GitHub returns here with the installation ID and a
  code. The code proves the installation is the signed-in user's (it is exchanged for a user
  token, used once to list their installations, and dropped). The installation and its
  repositories are recorded; no repository content is read (REQ-4.2-02).
* ``PUT /connections/github/{account_id}/repositories``: the repositories to collect from.
  Each chosen one becomes a ``github_repo`` source with its source consent, its first full
  sync, its reconciliation job and, without webhooks, a 15-minute poll. A repository left out
  stops collection; what was read stays usable (the MVP 1 default). Per-purpose permissions
  (REQ-4.2-03) are the usual ``/sources/{id}/permissions/{purpose}``.
* ``POST /connections/github/{account_id}/sync``: sync every collected repository now.
* ``POST /connections/github/{account_id}/disconnect``: stop with one of the three choices
  (stop collection, stop and exclude, stop and delete through the deletion coordinator). The
  App stays installed at GitHub until the user uninstalls it there; nothing is read meanwhile.
* ``GET /github/items``: issues, pull requests, commits and releases usable for a purpose
  (default ``chat``): titles, bodies, states, commit messages and times, and logins. Never a
  diff or code.

The routes never store a token. Only the callback calls GitHub.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from autonoetic_contracts.enums import SourcePurpose
from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autonoetic.api.deps import (
    ClockDep,
    ConsentedDep,
    EngineDep,
    SettingsDep,
    require_auth,
    require_product_consent,
)
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.routes_connections import (
    ConsentTextOut,
    DisconnectChoiceIn,
    StartOut,
    SyncStatusOut,
    _same_site_bounce,
    _sync_status,
)
from autonoetic.calendar.schedule import request_sync
from autonoetic.connectors.github.connector import SOURCE_TYPE
from autonoetic.connectors.sdk.errors import AuthProviderError, ProviderError
from autonoetic.connectors.sdk.oauth import (
    OAuthStateError,
    begin_authorization,
    complete_authorization,
)
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ConnectedAccount,
    GitHubInstallation,
    GitHubItemRow,
    Source,
    SourceItem,
    SyncSchedule,
)
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.deletion.service import queue_source_deletion
from autonoetic.github.jobs import ensure_reconcile_job
from autonoetic.github.service import (
    GitHubRuntime,
    InstallationRefusedError,
    ensure_poll_schedule,
    installation_of,
    new_repo_source,
    repo_source,
    repositories_of,
    restart_repo_source,
    save_installation,
    user_installation,
)
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext
from autonoetic.scheduling.jobs import remove_source_jobs

router = APIRouter(prefix="/api/v1")

GITHUB_CONSENT_VERSION = "github-v1"
GITHUB_CONSENT_TEXT = (
    "Autonoetic reads, from the GitHub repositories you choose, only issues, pull request "
    "titles, descriptions and states, commit messages and times, and releases, with the "
    "GitHub usernames of their authors and assignees. It never reads or stores code, diffs or "
    "files. It uses them to answer your questions and to recognise the people you work with, "
    "and never to judge anyone's productivity, effort or performance. It never writes to "
    "GitHub. You can stop collection or disconnect at any time."
)
UNINSTALL_HINT = "To remove the app from GitHub as well, uninstall it in your GitHub settings."


def get_github_runtime(request: Request) -> GitHubRuntime:
    runtime: GitHubRuntime | None = request.app.state.github()
    if runtime is None:
        raise ProblemError(
            503, ErrorCode.SERVICE_UNAVAILABLE, "GitHub isn't set up on this server yet."
        )
    return runtime


GitHubRuntimeDep = Annotated[GitHubRuntime, Depends(get_github_runtime)]


# --- models --------------------------------------------------------------------------------


class GitHubRepositoryOut(BaseModel):
    repository_id: int
    full_name: str
    private: bool
    in_installation: bool  # False: GitHub no longer lets the App see it
    source_id: UUID | None
    collecting: bool
    retained_data: str | None  # usable | excluded | delete_requested | deleted
    items: int  # records kept from it
    sync: SyncStatusOut | None


class GitHubInstallationOut(BaseModel):
    account_id: UUID
    account_login: str  # the user or organization the App is installed on
    account_type: str  # User | Organization
    repository_selection: str  # all | selected (chosen at GitHub)
    permissions: dict[str, str]  # what GitHub granted: read only
    suspended: bool
    status: str  # connected | reauth_required | disconnected
    error_code: str | None
    repositories: list[GitHubRepositoryOut]


class GitHubConnectionOut(BaseModel):
    configured: bool  # the GitHub App is set up in this deployment
    webhooks: bool  # GitHub notifies us of changes; otherwise every 15 minutes
    consent: ConsentTextOut
    installations: list[GitHubInstallationOut]


class SelectRepositories(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Optional so that an unknown or foreign account is a 404 before the body is checked.
    repository_ids: Annotated[list[int], Field(max_length=200)] | None = None


class GitHubDisconnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: DisconnectChoiceIn = DisconnectChoiceIn.STOP_COLLECTION


class GitHubDisconnectOut(BaseModel):
    installation: GitHubInstallationOut
    note: str


class GitHubItemKind(StrEnum):
    ISSUE = "issue"
    PULL_REQUEST = "pull_request"
    COMMIT = "commit"
    RELEASE = "release"


class GitHubItemOut(BaseModel):
    """An issue, pull request, commit or release as read: no diff or code (REQ-4.6-05)."""

    id: UUID
    source_id: UUID
    repository: str
    kind: GitHubItemKind
    key: str  # number, SHA or tag
    title: str | None
    body: str | None
    message: str | None
    state: str  # open | closed | merged | committed | published
    state_reason: str | None
    draft: bool
    prerelease: bool
    author_login: str | None
    assignee_logins: list[str]
    created_at: datetime | None
    updated_at: datetime | None
    closed_at: datetime | None
    merged_at: datetime | None
    committed_at: datetime | None
    published_at: datetime | None
    html_url: str | None


class GitHubItemPage(BaseModel):
    items: list[GitHubItemOut]
    next_cursor: str | None


# --- reading -------------------------------------------------------------------------------


def _installation_out(session: Session, account: ConnectedAccount) -> GitHubInstallationOut:
    installation = installation_of(session, account.id)
    if installation is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    sources = {
        s.provider_container_id: s
        for s in session.scalars(
            select(Source).where(
                Source.connected_account_id == account.id, Source.source_type == SOURCE_TYPE
            )
        )
    }
    counts = dict(
        session.execute(
            select(GitHubItemRow.source_id, func.count())
            .join(SourceItem, SourceItem.id == GitHubItemRow.source_item_id)
            .where(
                GitHubItemRow.source_id.in_([s.id for s in sources.values()]),
                SourceItem.status == "active",
            )
            .group_by(GitHubItemRow.source_id)
        ).all()
    )
    repositories = []
    for candidate in repositories_of(session, installation).values():
        source = sources.get(candidate.full_name)
        repositories.append(
            GitHubRepositoryOut(
                repository_id=candidate.repository_id,
                full_name=candidate.full_name,
                private=candidate.private,
                in_installation=candidate.in_installation,
                source_id=source.id if source is not None else None,
                collecting=source is not None
                and source.connection_status in ("connected", "reauth_required"),
                retained_data=source.retained_data_policy if source is not None else None,
                items=int(counts.get(source.id, 0)) if source is not None else 0,
                sync=_sync_status(session, account, source) if source is not None else None,
            )  # fmt: skip
        )
    return GitHubInstallationOut(
        account_id=account.id,
        account_login=installation.account_login,
        account_type=installation.account_type,
        repository_selection=installation.repository_selection,
        permissions=dict(installation.permissions),
        suspended=installation.suspended,
        status=account.status,
        error_code=account.last_error_code,
        repositories=repositories,
    )


def _github_account(session: Session, account_id: UUID) -> ConnectedAccount:
    account = session.get(ConnectedAccount, account_id)  # RLS: another user's account is None
    if account is None or account.provider != "github":
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    return account


@router.get("/connections/github")
def get_github_connection(
    request: Request, ctx: ConsentedDep, engine: EngineDep, settings: SettingsDep
) -> GitHubConnectionOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        accounts = session.scalars(
            select(ConnectedAccount)
            .where(ConnectedAccount.provider == "github")
            .order_by(ConnectedAccount.created_at)
        ).all()
        installations = [
            _installation_out(session, a)
            for a in accounts
            if installation_of(session, a.id) is not None
        ]
    return GitHubConnectionOut(
        configured=request.app.state.github() is not None,
        webhooks=settings.github_webhooks_enabled,
        consent=ConsentTextOut(version=GITHUB_CONSENT_VERSION, text=GITHUB_CONSENT_TEXT),
        installations=installations,
    )


# --- connecting ----------------------------------------------------------------------------


@router.post("/connections/github/start", dependencies=[IdempotentDep])
def start_github(
    ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, runtime: GitHubRuntimeDep
) -> StartOut:
    """The GitHub page that installs the App (read permissions only) on the repositories the
    user picks there."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        redirect = begin_authorization(
            session, ctx, runtime.oauth, ["github_app_install"], keyring=runtime.keyring, now=now
        )
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.authorization_started",
            user_id=ctx.user_id,
            details={"provider": "github"},
        )
    return StartOut(authorization_url=redirect.url)


@router.get("/connections/github/callback", response_model=None)
def github_callback(
    request: Request,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
    runtime: GitHubRuntimeDep,
    installation_id: Annotated[int | None, Query(ge=1)] = None,
    setup_action: Annotated[str | None, Query(max_length=32)] = None,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    state: Annotated[str | None, Query(max_length=512)] = None,
    same_site: Annotated[str | None, Query(max_length=1, include_in_schema=False)] = None,
) -> GitHubInstallationOut | Response:
    """Completes the install. With ``connections_return_url`` set, the browser always goes
    back to the web app: ``?github_account_id=…`` on success, ``?provider=github&error=<problem
    code>`` otherwise. ``setup_action=update`` (the user changed the repositories at GitHub) is
    handled like an install: the repository list is read again."""
    if same_site is None and settings.session_cookie_name not in request.cookies:
        return _same_site_bounce(request)
    try:
        ctx = require_product_consent(
            require_auth(request, Response(), settings, clock, engine), engine
        )
        out = _complete(ctx, engine, clock, runtime, installation_id, setup_action, code, state)
    except ProblemError as exc:
        if not settings.connections_return_url:
            raise
        return RedirectResponse(
            f"{settings.connections_return_url}?provider=github&error={exc.code.value}",
            status_code=303,
        )
    if settings.connections_return_url:
        return RedirectResponse(
            f"{settings.connections_return_url}?github_account_id={out.account_id}",
            status_code=303,
        )
    return out


def _complete(
    ctx: AuthContext,
    engine: EngineDep,
    clock: ClockDep,
    runtime: GitHubRuntime,
    installation_id: int | None,
    setup_action: str | None,
    code: str | None,
    state: str | None,
) -> GitHubInstallationOut:
    if setup_action not in (None, "install", "update"):
        raise ProblemError(
            400,
            ErrorCode.VALIDATION_FAILED,
            "The GitHub installation didn't finish. Install the app again.",
        )
    if installation_id is None or not code or not state:
        raise ProblemError(
            400,
            ErrorCode.VALIDATION_FAILED,
            "The link back from GitHub was incomplete. Install the app again.",
        )
    now = clock.now()
    user_token = _exchange(engine, ctx, runtime, code, state, now)
    try:
        info = user_installation(runtime, user_token, installation_id)
    except InstallationRefusedError as exc:
        with tenant_transaction(engine, ctx.user_id) as session:
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="connection.refused",
                user_id=ctx.user_id,
                details={"provider": "github", "reason": exc.code},
            )
        if exc.code == "not_read_only":
            raise ProblemError(
                403,
                ErrorCode.PRECONDITION_FAILED,
                "the GitHub app may only read; install it again with read permissions only",
            ) from exc
        raise ProblemError(
            403, ErrorCode.PRECONDITION_FAILED, "this GitHub installation is not yours"
        ) from exc
    except ProviderError as exc:
        raise ProblemError(
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            "Autonoetic can't reach GitHub right now. Try again in a few minutes.",
        ) from exc
    del user_token  # used once to prove the installation is the user's; never stored
    try:
        repositories = runtime.connector(installation_id, clock).installation_repositories()
    except ProviderError as exc:
        raise ProblemError(
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            "Autonoetic couldn't get your repositories from GitHub. Try again in a few minutes.",
        ) from exc
    with tenant_transaction(engine, ctx.user_id) as session:
        existing = session.scalar(
            select(GitHubInstallation).where(GitHubInstallation.installation_id == installation_id)
        )
        account, installation = save_installation(
            session, user_id=ctx.user_id, info=info, repositories=repositories, now=now
        )
        _restore(session, account, now)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.reauthorized" if existing is not None else "connection.connected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={
                "provider": "github",
                "permissions": sorted(f"{k}:{v}" for k, v in info.permissions.items()),
                "repositories": len(repositories),
            },
        )
        return _installation_out(session, account)


def _exchange(
    engine: EngineDep,
    ctx: AuthContext,
    runtime: GitHubRuntime,
    code: str,
    state: str,
    now: datetime,
) -> str:
    """Own transaction, so the attempt stays consumed even if the exchange fails."""
    failure: ProblemError | None = None
    token: str | None = None
    with tenant_transaction(engine, ctx.user_id) as session:
        try:
            token = complete_authorization(
                session,
                runtime.oauth,
                code=code,
                state=state,
                keyring=runtime.keyring,
                http=runtime.http,
                now=now,
            ).access_token
        except OAuthStateError as exc:
            failure = ProblemError(400, ErrorCode.VALIDATION_FAILED, str(exc))
        except AuthProviderError:
            failure = ProblemError(
                400,
                ErrorCode.VALIDATION_FAILED,
                "GitHub didn't accept the request. Install the app again.",
            )
        except ProviderError:
            failure = ProblemError(
                400,
                ErrorCode.VALIDATION_FAILED,
                "GitHub didn't accept the sign-in link. Install the app again.",
            )
    if failure is not None:
        raise failure
    if token is None:
        raise ProblemError(
            400,
            ErrorCode.VALIDATION_FAILED,
            "GitHub didn't accept the sign-in link. Install the app again.",
        )
    return token


def _restore(session: Session, account: ConnectedAccount, now: datetime) -> None:
    """A reinstall after a lost token (suspended, uninstalled): collected repositories that
    the installation covers again resume."""
    for source in session.scalars(
        select(Source).where(
            Source.connected_account_id == account.id,
            Source.source_type == SOURCE_TYPE,
            Source.connection_status == "reauth_required",
        )
    ):
        source.connection_status = "connected"
        source.row_version += 1
        request_sync(session, account.user_id, source.id, "manual", now)


# --- choosing repositories -----------------------------------------------------------------


@router.put("/connections/github/{account_id}/repositories", dependencies=[IdempotentDep])
def select_repositories(
    account_id: UUID,
    body: SelectRepositories,
    request: Request,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> GitHubInstallationOut:
    """Collect from exactly these repositories of the installation (REQ-4.2-02)."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _github_account(session, account_id)
        if body.repository_ids is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose at least one repository.")
        wanted = set(body.repository_ids)
        if account.status != "connected":
            raise ProblemError(
                409, ErrorCode.CONFLICT, "reconnect GitHub before choosing repositories"
            )
        installation = installation_of(session, account.id)
        if installation is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        candidates = repositories_of(session, installation)
        unknown = wanted - set(candidates)
        if unknown or any(not candidates[r].in_installation for r in wanted):
            raise ProblemError(
                422,
                ErrorCode.VALIDATION_FAILED,
                "The app can't read one of these repositories. "
                "Add it to the installation on GitHub, then try again.",
            )
        started, stopped = [], []
        for repo_id, candidate in candidates.items():
            source = repo_source(session, account.id, candidate.full_name)
            if repo_id in wanted:
                if source is not None and source.connection_status == "connected":
                    continue
                if source is not None and source.retained_data_policy == "delete_requested":
                    raise ProblemError(
                        409, ErrorCode.CONFLICT, "that repository is still being deleted"
                    )
                if source is None:
                    source = new_repo_source(
                        session,
                        user_id=ctx.user_id,
                        account_id=account.id,
                        full_name=candidate.full_name,
                        now=now,
                    )
                else:
                    restart_repo_source(session, source, now)
                grant_consent(
                    session,
                    ctx,
                    consent_type=f"source:{source.id}",
                    version=GITHUB_CONSENT_VERSION,
                    consent_text=GITHUB_CONSENT_TEXT,
                    at=now,
                )
                ensure_poll_schedule(
                    session, settings.github_webhooks_enabled, ctx.user_id, source.id, now
                )
                ensure_reconcile_job(session, user_id=ctx.user_id, source_id=source.id, now=now)
                request_sync(session, ctx.user_id, source.id, "initial", now)
                started.append(str(source.id))
            elif source is not None and source.connection_status == "connected":
                _stop(session, source, now)
                stopped.append(str(source.id))
        if started or stopped:
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="connection.github_repositories_selected",
                user_id=ctx.user_id,
                target_type="connected_account",
                target_id=str(account.id),
                details={"started": started, "stopped": stopped},
            )
        return _installation_out(session, account)


def _stop(session: Session, source: Source, now: datetime) -> None:
    """Stop collection: no more syncs or reconciliations; what was read stays as chosen."""
    source.connection_status = "disconnected"
    source.collection_stopped_at = source.collection_stopped_at or now
    source.row_version += 1
    schedule = session.get(SyncSchedule, source.id)
    if schedule is not None:
        session.delete(schedule)
    remove_source_jobs(session, source.id)


@router.post("/connections/github/{account_id}/sync", status_code=202)
def sync_github_now(
    account_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> GitHubInstallationOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _github_account(session, account_id)
        if account.status != "connected":
            raise ProblemError(409, ErrorCode.CONFLICT, "reconnect GitHub first")
        for source in session.scalars(
            select(Source).where(
                Source.connected_account_id == account.id,
                Source.source_type == SOURCE_TYPE,
                Source.connection_status == "connected",
            )
        ):
            request_sync(session, ctx.user_id, source.id, "manual", now)
        return _installation_out(session, account)


# --- disconnecting -------------------------------------------------------------------------


@router.post("/connections/github/{account_id}/disconnect", dependencies=[IdempotentDep])
def disconnect_github(
    account_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: GitHubDisconnectIn | None = None,
) -> GitHubDisconnectOut:
    choice, now = (body or GitHubDisconnectIn()).choice, clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _github_account(session, account_id)
        sources = session.scalars(
            select(Source).where(
                Source.connected_account_id == account.id, Source.source_type == SOURCE_TYPE
            )
        ).all()
        for source in sources:
            if source.connection_status != "disconnected":
                _stop(session, source, now)
            else:
                remove_source_jobs(session, source.id)
            if choice is DisconnectChoiceIn.STOP_AND_EXCLUDE:
                source.retained_data_policy = "excluded"
                source.retrieval_blocked_reason = "excluded"
            elif choice is DisconnectChoiceIn.STOP_AND_DELETE:
                queue_source_deletion(session, ctx.user_id, source, now=now)
        account.status = "disconnected"
        account.row_version += 1
        if choice is not DisconnectChoiceIn.STOP_COLLECTION:
            forget_stored_responses(session, ctx.user_id)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.disconnected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"provider": "github", "choice": choice.value, "sources": len(sources)},
        )
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _github_account(session, account_id)
        return GitHubDisconnectOut(
            installation=_installation_out(session, account), note=UNINSTALL_HINT
        )


# --- records -------------------------------------------------------------------------------


@router.get("/github/items")
def list_github_items(
    ctx: ConsentedDep,
    engine: EngineDep,
    purpose: SourcePurpose = SourcePurpose.CHAT,
    kind: GitHubItemKind | None = None,
    source_id: UUID | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> GitHubItemPage:
    """Records usable for ``purpose`` now (REQ-4.2-04: eligibility is computed here, never by
    the client), in a stable order. ``cursor`` is the last ID of the previous page."""
    after: UUID | None = None
    if cursor:
        try:
            after = UUID(cursor)
        except ValueError as exc:
            raise ProblemError(
                422,
                ErrorCode.VALIDATION_FAILED,
                "This list changed while you were viewing it. Reload the page.",
            ) from exc
    with tenant_transaction(engine, ctx.user_id) as session:
        query = select(GitHubItemRow, Source.provider_container_id).join(
            Source, Source.id == GitHubItemRow.source_id
        )
        query = query.where(func.github_item_eligible(GitHubItemRow.id, purpose.value))
        if kind is not None:
            query = query.where(GitHubItemRow.kind == kind.value)
        if source_id is not None:
            query = query.where(GitHubItemRow.source_id == source_id)
        if after is not None:
            query = query.where(GitHubItemRow.id > after)
        rows = session.execute(query.order_by(GitHubItemRow.id).limit(limit + 1)).all()
        page = rows[:limit]
        items = [
            GitHubItemOut(
                id=row.id,
                source_id=row.source_id,
                repository=repository,
                kind=GitHubItemKind(row.kind),
                key=row.item_key,
                title=row.title,
                body=row.body,
                message=row.message,
                state=row.state,
                state_reason=row.state_reason,
                draft=row.draft,
                prerelease=row.prerelease,
                author_login=row.author_login,
                assignee_logins=list(row.assignee_logins),
                created_at=row.provider_created_at,
                updated_at=row.provider_updated_at,
                closed_at=row.closed_at,
                merged_at=row.merged_at,
                committed_at=row.committed_at,
                published_at=row.published_at,
                html_url=row.html_url,
            )
            for row, repository in page
        ]
        more = len(rows) > limit
        return GitHubItemPage(
            items=items, next_cursor=str(page[-1][0].id) if more and page else None
        )
