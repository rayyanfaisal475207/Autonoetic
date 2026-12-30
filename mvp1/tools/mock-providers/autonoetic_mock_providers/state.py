"""In-memory provider state for one synthetic world.

Deterministic: event versions come from a change sequence number, not the wall clock, so the
same fixture and the same steps always produce the same responses.
"""

import copy
import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from autonoetic_mock_providers.drive import DriveState
from autonoetic_mock_providers.github import GitHubState
from autonoetic_mock_providers.gmail import GmailState
from autonoetic_mock_providers.oidc import OidcState
from autonoetic_mock_providers.people import PeopleState
from autonoetic_mock_providers.push import Post, http_post
from autonoetic_mock_providers.signing import Signer
from autonoetic_mock_providers.tasks import TasksState

BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)

FAULT_KINDS = frozenset(
    {
        "rate_limit_429",  # 429 with Retry-After
        "rate_limit_403",  # 403 usageLimits/rateLimitExceeded (retryable)
        "server_error",  # 503
        "unauthorized",  # 401
        "forbidden",  # 403 that is not a rate limit (permission loss)
        "not_found",  # 404
        "gone",  # 410 (sync token invalid)
        "timeout",  # respond only after delay_s
        "malformed_body",  # 200 with a non-JSON body
        "malformed_item",  # an event without an id inside an otherwise valid page
        "duplicate",  # the first event of the page appears twice
        "invalid_grant",  # token endpoint refuses the grant
        "export_too_large",  # Drive files.export: 403 exportSizeLimitExceeded
        "with_code",  # GitHub listings carry diffs and code a reader must drop (M3-04)
    }
)


@dataclass
class Fault:
    kind: str
    path: str = ".*"  # regex matched against the request path
    method: str = "GET"
    times: int = 1
    retry_after_s: int | None = None
    delay_s: float = 0.0

    def __post_init__(self) -> None:
        if self.kind not in FAULT_KINDS:
            raise ValueError(f"unknown fault kind {self.kind!r}")
        self._pattern = re.compile(self.path)

    def matches(self, method: str, path: str) -> bool:
        return self.times > 0 and self.method == method and bool(self._pattern.search(path))


@dataclass
class OAuthClient:
    client_id: str = "mock-client-id"
    client_secret: str = "mock-client-secret"
    access_token_ttl_s: int = 3600
    # Granular consent: the scopes the "user" ticks. None grants everything requested.
    granted_scopes: str | None = None


@dataclass
class MockState:
    oauth: OAuthClient = field(default_factory=OAuthClient)
    calendars: list[dict[str, Any]] = field(default_factory=list)
    events: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    change_seq: dict[tuple[str, str], int] = field(default_factory=dict)
    seq: int = 0
    sync_epoch: int = 0  # bumped to invalidate every sync token issued so far
    deleted_calendars: set[str] = field(default_factory=set)
    # Calendar watch channels (events.watch), by channel ID, with their address.
    calendar_channels: dict[str, dict[str, Any]] = field(default_factory=dict)
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)
    access_tokens: dict[str, datetime] = field(default_factory=dict)
    refresh_tokens: set[str] = field(default_factory=set)
    token_scopes: dict[str, str] = field(default_factory=dict)  # access or refresh token -> scopes
    faults: list[Fault] = field(default_factory=list)
    requests: list[tuple[str, str]] = field(default_factory=list)
    # (method, path, query string): lets tests assert which labels or files were asked for.
    query_log: list[tuple[str, str, str]] = field(default_factory=list)
    gmail: GmailState = field(default_factory=GmailState)
    drive: DriveState = field(default_factory=DriveState)
    tasks: TasksState = field(default_factory=TasksState)  # Google Tasks (MVP3 M3-02)
    people: PeopleState = field(default_factory=PeopleState)  # Google Contacts (MVP3 M3-03)
    github: GitHubState = field(default_factory=GitHubState)  # the GitHub App (MVP3 M3-04)
    # Google Sign-In (AU1): its own OAuth client, separate from the connector client above.
    oidc: OidcState = field(default_factory=OidcState)
    push_post: Post = http_post  # how push deliveries are sent; tests may capture them
    push_count: int = 0  # Pub/Sub message ids and channel message numbers
    _signer: Signer | None = None
    now: datetime = BASE_TIME
    _fixture: tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]] | None = None

    def __post_init__(self) -> None:
        self.tasks.now = lambda: self.now  # the mock's clock stamps Tasks changes
        self.people.now = lambda: self.now  # and Contacts changes and sync-token ages
        self.github.now = lambda: self.now  # and GitHub token and App JWT lifetimes

    # --- fixtures -----------------------------------------------------------------------

    @classmethod
    def from_world(cls, world_dir: Path) -> "MockState":
        """Load ``calendar/calendar_list.json`` and ``calendar/events/<calendar id>.json``, and
        the world's ``gmail/``, ``drive/``, ``tasks/``, ``contacts/`` and ``github/`` folders
        when it has them."""
        calendar_dir = world_dir / "calendar"
        listing = json.loads((calendar_dir / "calendar_list.json").read_text(encoding="utf-8"))
        events: dict[str, list[dict[str, Any]]] = {}
        for path in sorted((calendar_dir / "events").glob("*.json")):
            events[path.stem] = json.loads(path.read_text(encoding="utf-8"))
        state = cls(
            gmail=GmailState.from_world(world_dir),
            drive=DriveState.from_world(world_dir),
            tasks=TasksState.from_world(world_dir),
            people=PeopleState.from_world(world_dir),
            github=GitHubState.from_world(world_dir),
        )
        state.drive.account = state.gmail.address  # one Google account
        state._fixture = (listing["items"], events)
        state.reset()
        return state

    def reset(self) -> None:
        """Back to the fixture's initial state, with no tokens, faults or request log."""
        calendars, events = self._fixture or ([], {})
        self.calendars = copy.deepcopy(calendars)
        self.events, self.change_seq = {}, {}
        self.seq = self.sync_epoch = 0
        self.deleted_calendars = set()
        self.calendar_channels = {}
        self.codes, self.access_tokens, self.refresh_tokens = {}, {}, set()
        self.token_scopes = {}
        self.faults, self.requests, self.query_log = [], [], []
        self.gmail.reset()
        self.drive.reset()
        self.tasks.reset()
        self.people.reset()
        self.github.reset()
        self.oidc.reset()
        self.oauth.granted_scopes = None
        for calendar_id, items in events.items():
            self.events[calendar_id] = {}
            for event in items:
                self._store(calendar_id, copy.deepcopy(event))

    # --- changes ------------------------------------------------------------------------

    def _store(self, calendar_id: str, event: dict[str, Any]) -> None:
        self.seq += 1
        event["etag"] = f'"{self.seq}"'
        event["updated"] = (
            (BASE_TIME + timedelta(minutes=self.seq)).isoformat().replace("+00:00", "Z")
        )
        event.setdefault("status", "confirmed")
        self.events.setdefault(calendar_id, {})[event["id"]] = event
        self.change_seq[(calendar_id, event["id"])] = self.seq

    def apply_change(self, calendar_id: str, event: dict[str, Any]) -> None:
        """Create, update or cancel (``status: cancelled``) one event."""
        current = self.events.get(calendar_id, {}).get(event["id"], {})
        self._store(calendar_id, {**copy.deepcopy(current), **copy.deepcopy(event)})

    def invalidate_sync_tokens(self) -> None:
        self.sync_epoch += 1

    # --- tokens -------------------------------------------------------------------------

    def issue_tokens(self, scopes: str, *, include_granted: bool = False) -> dict[str, Any]:
        """Tokens for the scopes the "user" ticked. With ``include_granted_scopes=true``
        (incremental authorization), the grant also covers every scope granted before and not
        revoked, as at Google: the mock has one account, so that is every live refresh token's
        scopes."""
        access, refresh = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        granted = self.oauth.granted_scopes if self.oauth.granted_scopes is not None else scopes
        if include_granted:
            earlier = {s for r in self.refresh_tokens for s in self.token_scopes.get(r, "").split()}
            granted = " ".join(sorted(set(granted.split()) | earlier))
        self.access_tokens[access] = self.now + timedelta(seconds=self.oauth.access_token_ttl_s)
        self.refresh_tokens.add(refresh)
        self.token_scopes[access] = self.token_scopes[refresh] = granted
        return {
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": self.oauth.access_token_ttl_s,
            "scope": granted,
            "token_type": "Bearer",
        }

    def refresh(self, refresh_token: str) -> dict[str, Any] | None:
        if refresh_token not in self.refresh_tokens:
            return None
        access = secrets.token_urlsafe(24)
        self.access_tokens[access] = self.now + timedelta(seconds=self.oauth.access_token_ttl_s)
        self.token_scopes[access] = self.token_scopes.get(refresh_token, "")
        return {
            "access_token": access,
            "expires_in": self.oauth.access_token_ttl_s,
            "token_type": "Bearer",
        }

    def token_valid(self, token: str) -> bool:
        expiry = self.access_tokens.get(token)
        return expiry is not None and expiry > self.now

    def signer(self) -> Signer:
        """The RSA keys for push and sign-in tokens, made on first use (key generation is slow,
        and most tests never need it)."""
        if self._signer is None:
            self._signer = Signer()
        return self._signer

    def granted_scopes(self, token: str) -> str | None:
        """The scopes of a valid access token; None when the token is unknown or expired."""
        return self.token_scopes.get(token, "") if self.token_valid(token) else None

    def expire_access_tokens(self) -> None:
        self.access_tokens = {}

    def revoke_refresh_tokens(self) -> None:
        self.refresh_tokens = set()

    # --- faults -------------------------------------------------------------------------

    def take_fault(self, method: str, path: str, kinds: frozenset[str]) -> Fault | None:
        """Consume the first matching fault of one of ``kinds`` (in the order they were added)."""
        for fault in self.faults:
            if fault.kind in kinds and fault.matches(method, path):
                fault.times -= 1
                return fault
        return None
