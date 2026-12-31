"""Read-only GitHub connector: one selected repository of a GitHub App installation (MVP3 M3-04).

REQ-4.6-05, -07; docs/connectors/github-checklist.md. A source is one repository
(``provider_container_id`` = ``owner/repo``, source type ``github_repo``); the installation
token comes from :mod:`autonoetic.connectors.github.app_auth` and can only read.

* **What is read.** ``/repos/{repo}/issues`` (``state=all``; the pull requests it also lists are
  skipped there and read from ``/pulls``, which says whether they were merged), ``/pulls``
  (``state=all``), ``/commits`` (the default branch) and ``/releases``. Nothing that returns a
  diff, a patch, a file or a tree is ever called, and :mod:`autonoetic.github.normalize` keeps
  an allow-list of each record's fields.
* **REST cursor** (``github_since``): per kind, the newest ``updated_at`` (issues, pull
  requests) or commit time seen. A poll, a webhook-requested sync and the reconciliation all ask
  GitHub for what changed since the cursor (minus :data:`OVERLAP`, so a change made while the
  last sync ran is not missed); releases have no ``since`` and are listed whole. A dropped
  webhook delivery is recovered this way by the next run (REQ-4.6-07).
* **Reconciliation** (:meth:`GitHubConnector.reconcile`, on M3-01's ``github_reconcile``
  interval): the repository is first looked up; GitHub answers 404 for one the installation no
  longer covers, which marks the source ``permission_lost`` and stops collection (Table 26,
  row 3). Commits are then asked for over :data:`RECONCILE_LOOKBACK`, since a commit's time is
  when it was made, not when it was pushed.
* **Pages** by ``page`` and ``per_page`` (100), until a page comes back short.

Errors: 429 and GitHub's rate-limit 403 (``x-ratelimit-remaining: 0``) are retried after
``Retry-After`` or ``x-ratelimit-reset``; any other 403 and a 404 are a permission loss; 401
mints a new token once, then the account needs the user (``reauth_required``).
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from autonoetic_contracts.connectors import (
    ItemKind,
    ParticipantObservation,
    ParticipantRole,
    Provider,
    SourceItemEnvelope,
)
from autonoetic_contracts.enums import SourceAuthority
from pydantic import ValidationError

from autonoetic.connectors.sdk.errors import (
    CursorInvalidError,
    MalformedResponseError,
    ProviderError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.types import (
    Capability,
    ChannelRequest,
    Cursor,
    DisconnectChoice,
    ItemFailure,
    OpenedChannel,
    SelectableSource,
    SourceRef,
    SyncBudget,
    SyncResult,
)
from autonoetic.github.normalize import RepoFormatError, RepoItem, minimize, parse_time

SOURCE_TYPE = "github_repo"
CURSOR_TYPE = "github_since"
PER_PAGE = 100
OVERLAP = timedelta(minutes=5)  # PROPOSED: as Google Tasks' cursor overlap
RECONCILE_LOOKBACK = timedelta(days=7)  # PROPOSED: commits pushed up to a week after made
CURSOR_KEYS = ("issue", "pull_request", "commit")
ITEM_KINDS = {
    "issue": ItemKind.ISSUE,
    "pull_request": ItemKind.PULL_REQUEST,
    "commit": ItemKind.COMMIT,
    "release": ItemKind.RELEASE,
}


@dataclass(frozen=True)
class GitHubConfig:
    api_base: str = "https://api.github.com"
    per_page: int = PER_PAGE


def classify_github(response: httpx.Response, body: Any) -> ProviderError | None:
    """GitHub's rate limits answer 403 with ``x-ratelimit-remaining: 0`` (primary) or 403/429
    naming a secondary limit: retried, never a permission loss."""
    if response.status_code not in (403, 429):
        return None
    message = body.get("message", "") if isinstance(body, dict) else ""
    exhausted = response.headers.get("x-ratelimit-remaining") == "0"
    if exhausted or "rate limit" in str(message).lower():
        wait: float | None = None
        retry_after = response.headers.get("retry-after")
        reset = response.headers.get("x-ratelimit-reset")
        if retry_after and retry_after.isdigit():
            wait = float(retry_after)
        elif reset and reset.isdigit():
            # The reset is epoch seconds; GitHub's own Date header is the clock to read it by.
            try:
                now = parsedate_to_datetime(response.headers.get("date", ""))
            except (TypeError, ValueError):
                now = None
            wait = max(float(reset) - now.timestamp(), 1.0) if now else None
        return RetryableProviderError("rate_limited", retry_after_s=wait)
    return None


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def read_cursor(cursor: Cursor | None) -> dict[str, datetime | None]:
    """The cursor's newest time per kind; an unreadable cursor forces a full listing."""
    if cursor is None:
        return dict.fromkeys(CURSOR_KEYS)
    if cursor.cursor_type != CURSOR_TYPE:
        raise CursorInvalidError("cursor_unreadable")
    try:
        raw = json.loads(cursor.value)
    except ValueError as exc:
        raise CursorInvalidError("cursor_unreadable") from exc
    if not isinstance(raw, dict) or raw.get("v") != 1:
        raise CursorInvalidError("cursor_unreadable")
    return {key: parse_time(raw.get(key)) for key in CURSOR_KEYS}


def write_cursor(times: Mapping[str, datetime | None]) -> Cursor:
    value = {"v": 1, **{k: _iso(t) if t else None for k, t in times.items()}}
    return Cursor(CURSOR_TYPE, json.dumps(value, sort_keys=True))


class GitHubConnector:
    provider = Provider.GITHUB
    cursor_type = CURSOR_TYPE

    def __init__(self, http: ProviderHttp, config: GitHubConfig | None = None) -> None:
        self._http = http
        self._config = config or GitHubConfig()

    def required_scopes(self, capability: Capability) -> list[str]:
        if capability is Capability.WRITE:
            raise NotImplementedError("the product never writes to GitHub")
        return [f"{name}:read" for name in ("metadata", "issues", "pull_requests", "contents")]

    def list_selectable_sources(self) -> list[SelectableSource]:
        """The installation's repositories (``GET /installation/repositories``)."""
        found: list[SelectableSource] = []
        for page in range(1, 51):
            body = self._http.get_json(
                f"{self._config.api_base}/installation/repositories",
                {"per_page": self._config.per_page, "page": page},
            )
            repos = body.get("repositories") if isinstance(body, dict) else None
            if not isinstance(repos, list):
                raise MalformedResponseError("malformed_body", "no repositories")
            for repo in repos:
                if isinstance(repo, dict) and isinstance(repo.get("full_name"), str):
                    found.append(
                        SelectableSource(
                            provider_container_id=repo["full_name"],
                            display_name=repo["full_name"],
                            source_type=SOURCE_TYPE,
                            access_role=str(repo.get("id", "")),
                        )
                    )
            if len(repos) < self._config.per_page:
                break
        return found

    def installation_repositories(self) -> list[dict[str, Any]]:
        """``id``, ``full_name`` and ``private`` of each repository the installation covers."""
        found: list[dict[str, Any]] = []
        for page in range(1, 51):
            body = self._http.get_json(
                f"{self._config.api_base}/installation/repositories",
                {"per_page": self._config.per_page, "page": page},
            )
            repos = body.get("repositories") if isinstance(body, dict) else None
            if not isinstance(repos, list):
                raise MalformedResponseError("malformed_body", "no repositories")
            for repo in repos:
                if (
                    isinstance(repo, dict)
                    and isinstance(repo.get("id"), int)
                    and isinstance(repo.get("full_name"), str)
                ):
                    found.append(
                        {
                            "id": repo["id"],
                            "full_name": repo["full_name"],
                            "private": bool(repo.get("private", True)),
                        }
                    )
            if len(repos) < self._config.per_page:
                break
        return found

    # --- sync -----------------------------------------------------------------------------

    def initial_sync(self, source: SourceRef, budget: SyncBudget) -> SyncResult:
        """Every issue, pull request, commit and release of the repository."""
        return self._read(source, dict.fromkeys(CURSOR_KEYS), budget)

    def incremental_sync(self, source: SourceRef, cursor: Cursor, budget: SyncBudget) -> SyncResult:
        """What changed since the REST cursor (a poll, or a sync a webhook asked for)."""
        return self._read(source, read_cursor(cursor), budget)

    def reconcile(self, source: SourceRef) -> SyncResult:
        return self.initial_sync(source, SyncBudget())

    def reconcile_from(
        self, source: SourceRef, cursor: Cursor | None, budget: SyncBudget
    ) -> SyncResult:
        """The scheduled reconciliation: the repository must still be covered (a 404 here is
        a permission loss), then everything changed since the cursor, commits over a week."""
        self.check_access(source)
        since = read_cursor(cursor)
        commit = since.get("commit")
        if commit is not None:
            since = {**since, "commit": commit - RECONCILE_LOOKBACK}
        return self._read(source, since, budget)

    def check_access(self, source: SourceRef) -> None:
        """``GET /repos/{repo}``: GitHub answers 404 once the installation no longer covers
        the repository, which the runner records as ``permission_lost``."""
        self._http.get_json(self._repo(source))

    def _repo(self, source: SourceRef) -> str:
        owner_repo = source.provider_container_id
        if owner_repo.count("/") != 1:
            raise MalformedResponseError("bad_repository_name")
        return f"{self._config.api_base}/repos/{owner_repo}"

    def _read(
        self, source: SourceRef, since: Mapping[str, datetime | None], budget: SyncBudget
    ) -> SyncResult:
        result = SyncResult()
        newest: dict[str, datetime | None] = dict(since)
        pages = [0]
        listings: list[tuple[str, str, dict[str, str | int | bool]]] = [
            ("issue", "issues", {"state": "all", "sort": "updated", "direction": "desc"}),
            ("pull_request", "pulls", {"state": "all", "sort": "updated", "direction": "desc"}),
            ("commit", "commits", {}),
            ("release", "releases", {}),
        ]
        for kind, path, params in listings:
            bound = since.get(kind)
            query = dict(params)
            if bound is not None and kind in ("issue", "commit"):
                query["since"] = _iso(bound - OVERLAP)
            complete = self._list(source, kind, path, query, bound, newest, result, budget, pages)
            if not complete:
                result.complete = False
                return result  # budget reached: the cursor stays where it was
        result.next_cursor = write_cursor(newest)
        return result

    def _list(
        self,
        source: SourceRef,
        kind: str,
        path: str,
        params: dict[str, str | int | bool],
        bound: datetime | None,
        newest: dict[str, datetime | None],
        result: SyncResult,
        budget: SyncBudget,
        pages: list[int],
    ) -> bool:
        url = f"{self._repo(source)}/{path}"
        for page in range(1, 10_000):
            if pages[0] >= budget.max_pages:
                return False
            pages[0] += 1
            query = {**params, "per_page": self._config.per_page, "page": page}
            body = self._http.get_json(url, query)
            if not isinstance(body, list):
                raise MalformedResponseError("malformed_body", f"{path} is not a list")
            older = False
            for raw in body:
                if not isinstance(raw, dict):
                    continue
                if kind == "issue" and "pull_request" in raw:
                    continue  # a pull request; read from /pulls
                try:
                    item = minimize(kind, raw)
                except RepoFormatError as exc:
                    if kind == "release" and str(exc) == "draft release":
                        continue
                    key = raw.get("number") or raw.get("sha") or raw.get("tag_name")
                    result.item_failures.append(
                        ItemFailure(
                            f"{kind}:{key}" if key is not None else None, "malformed", str(exc)
                        )
                    )
                    continue
                stamp = item.updated_at if kind != "commit" else item.committed_at
                if (
                    kind == "pull_request"
                    and bound is not None
                    and stamp is not None
                    and stamp < bound - OVERLAP
                ):
                    older = True  # sorted newest first: the rest is older still
                    continue
                if kind in newest and stamp is not None:
                    current = newest[kind]
                    newest[kind] = stamp if current is None or stamp > current else current
                result.items.append(self.envelope(item, source))
                if len(result.items) >= budget.max_items:
                    return False
            if older or len(body) < self._config.per_page:
                return True
        return True

    def normalize(self, raw: Mapping[str, Any], source: SourceRef) -> SourceItemEnvelope:
        """A raw record that names its kind in ``_kind`` (``issue``, ``pull_request``,
        ``commit`` or ``release``)."""
        kind = raw.get("_kind")
        if not isinstance(kind, str):
            raise MalformedResponseError("record_without_kind")
        try:
            item = minimize(kind, {k: v for k, v in raw.items() if k != "_kind"})
        except RepoFormatError as exc:
            raise MalformedResponseError("invalid_record", str(exc)) from exc
        return self.envelope(item, source)

    def envelope(self, item: RepoItem, source: SourceRef) -> SourceItemEnvelope:
        participants: list[ParticipantObservation] = []
        if item.author_login or item.author_name or item.author_email:
            participants.append(
                ParticipantObservation(
                    role=ParticipantRole.AUTHOR,
                    handle=item.author_login,
                    display_name=item.author_name,
                    email=item.author_email,
                )
            )
        participants += [
            ParticipantObservation(role=ParticipantRole.ASSIGNEE, handle=login)
            for login in item.assignee_logins
        ]
        try:
            return SourceItemEnvelope(
                provider=Provider.GITHUB,
                provider_item_id=item.provider_item_id,
                item_kind=ITEM_KINDS[item.kind],
                provider_version=item.content_hash,
                provider_modified_at=item.modified_at,
                structured=item.as_structured(),
                participants=participants,
                # GitHub is the system of record for a record's state and times.
                default_authority=SourceAuthority.SYSTEM_OF_RECORD,
                origin_fingerprint=(
                    f"github:{source.provider_container_id}:{item.provider_item_id}"
                )[:256],
            )
        except (ValidationError, ValueError) as exc:
            raise MalformedResponseError("invalid_record", str(exc)[:200]) from exc

    def open_push_channel(self, source: SourceRef, request: ChannelRequest) -> OpenedChannel:
        raise NotImplementedError("GitHub webhooks are configured on the App, not per source")

    def stop_push_channel(self, channel_id: str, resource_id: str | None) -> None:
        raise NotImplementedError("GitHub webhooks are configured on the App, not per source")

    def on_disconnect(self, source: SourceRef, choice: DisconnectChoice) -> None:
        return None  # the installation stays at GitHub; the user removes it there
