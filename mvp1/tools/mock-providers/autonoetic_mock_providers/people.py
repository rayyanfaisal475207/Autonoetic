"""Mock Google People API v1: the subset the Contacts connector reads (MVP3 M3-03).

One endpoint, ``GET /v1/people/me/connections`` (``people.connections.list``), with Google's
parameters:

* ``personFields`` (required): only the person fields named are returned, besides
  ``resourceName``, ``etag`` and ``metadata``, which every person has. A fixture may hold more
  fields (phone numbers, addresses, birthdays) than a reader asks for, so a connector that asks
  for too much, or keeps what it did not ask for, is caught.
* ``pageSize`` (1 to 1000, default 100) and ``pageToken``.
* ``requestSyncToken``: the last page carries ``nextSyncToken``.
* ``syncToken``: only the contacts changed since the token was issued, a deleted one as a
  person with ``metadata.deleted: true`` and nothing else. A full listing never returns deleted
  contacts.

**Expired sync tokens.** Google lets a sync token live for 7 days. An older token, or one
issued before :meth:`PeopleState.invalidate_sync_tokens` (``POST
/_admin/people/invalidate-sync-tokens``), answers 400 ``FAILED_PRECONDITION`` with the
``EXPIRED_SYNC_TOKEN`` reason in its ``ErrorInfo`` detail, as the People API does. The reader
must then list everything again.

**Scopes.** ``contacts.readonly`` or ``contacts``; any other token gets 403
``PERMISSION_DENIED`` (``ACCESS_TOKEN_SCOPE_INSUFFICIENT``). The People API's errors are
``google.rpc.Status`` shaped (``status`` and ``details``), not the older ``errors`` list.

**Changes.** :meth:`PeopleState.apply_change` takes a row of a world's
``contacts/changes.jsonl`` (``item_id`` and the person's whole JSON after the change in
``resource``) or an explicit step ``{"op": ...}``: ``put`` (``person``: the whole person),
``patch`` (``resource_name``, ``fields``; a field set to null is removed), ``delete`` (Google
keeps reporting the deletion to sync readers) and ``invalidate_sync_tokens``. Every change gets
the next change number, which is what sync tokens count; a stamped change also gets a new
``etag`` and ``updateTime`` from the mock clock.
"""

import copy
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

CONTACTS_SCOPES = frozenset(
    {
        "https://www.googleapis.com/auth/contacts.readonly",
        "https://www.googleapis.com/auth/contacts",
    }
)
# Person fields a connections.list request may name (People API v1).
PERSON_FIELDS = frozenset(
    {
        "addresses",
        "ageRanges",
        "biographies",
        "birthdays",
        "calendarUrls",
        "clientData",
        "coverPhotos",
        "emailAddresses",
        "events",
        "externalIds",
        "genders",
        "imClients",
        "interests",
        "locales",
        "locations",
        "memberships",
        "metadata",
        "miscKeywords",
        "names",
        "nicknames",
        "occupations",
        "organizations",
        "phoneNumbers",
        "photos",
        "relations",
        "sipAddresses",
        "skills",
        "urls",
        "userDefined",
    }
)
ALWAYS = ("resourceName", "etag", "metadata")
MAX_PAGE = 1000
DEFAULT_PAGE = 100
SYNC_TOKEN_TTL = timedelta(days=7)  # Google: a sync token expires after 7 days


def rfc3339(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def status_error(code: int, status: str, message: str, reason: str | None = None) -> JSONResponse:
    """A ``google.rpc.Status`` error, as the People API sends it."""
    error: dict[str, Any] = {"code": code, "message": message, "status": status}
    if reason is not None:
        error["details"] = [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": reason,
                "domain": "googleapis.com",
            }
        ]
    return JSONResponse({"error": error}, status_code=code)


def _etag(person: dict[str, Any]) -> str:
    body = {k: v for k, v in person.items() if k != "etag"}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return f"%{digest[:16]}"


def _deleted(person: dict[str, Any]) -> bool:
    return bool((person.get("metadata") or {}).get("deleted"))


@dataclass
class SyncToken:
    epoch: int
    seq: int
    issued_at: datetime


@dataclass
class PeopleState:
    people: dict[str, dict[str, Any]] = field(default_factory=dict)  # resourceName -> person
    change_seq: dict[str, int] = field(default_factory=dict)
    seq: int = 0
    epoch: int = 0  # bumped to expire every sync token issued so far
    tokens: dict[str, SyncToken] = field(default_factory=dict)
    now: Callable[[], datetime] = field(default=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    _fixture: list[dict[str, Any]] | None = None

    # --- fixtures -----------------------------------------------------------------------

    @classmethod
    def from_world(cls, world_dir: Path) -> "PeopleState":
        """Load ``contacts/connections.json`` (a ``connections.list`` response). A world without
        a ``contacts`` folder has no contacts."""
        path = world_dir / "contacts" / "connections.json"
        state = cls()
        if path.is_file():
            state._fixture = json.loads(path.read_text(encoding="utf-8")).get("connections", [])
        state.reset()
        return state

    def reset(self) -> None:
        self.people, self.change_seq, self.tokens = {}, {}, {}
        self.seq = self.epoch = 0
        for person in self._fixture or []:
            self._store(copy.deepcopy(person), stamp=False)

    # --- changes ------------------------------------------------------------------------

    def _store(self, person: dict[str, Any], *, stamp: bool) -> None:
        self.seq += 1
        name = person["resourceName"]
        if stamp:
            moment = rfc3339(self.now())
            metadata = person.setdefault("metadata", {"objectType": "PERSON"})
            for source in metadata.setdefault("sources", [{"type": "CONTACT", "id": name}]):
                source["updateTime"] = moment
            person.pop("etag", None)
            person["etag"] = _etag(person)
            for source in metadata["sources"]:
                source["etag"] = "#" + person["etag"].lstrip("%")
        person.setdefault("etag", _etag(person))
        self.people[name] = person
        self.change_seq[name] = self.seq

    def apply_change(self, change: dict[str, Any]) -> None:
        if "resource" in change:  # a row of the world's contacts/changes.jsonl
            self._store(copy.deepcopy(change["resource"]), stamp=False)
            return
        op = change["op"]
        if op == "put":
            self._store(copy.deepcopy(change["person"]), stamp=True)
        elif op == "patch":
            current = copy.deepcopy(self.people[change["resource_name"]])
            for name, value in change["fields"].items():
                if value is None:
                    current.pop(name, None)  # a field set to null is removed
                else:
                    current[name] = copy.deepcopy(value)
            self._store(current, stamp=True)
        elif op == "delete":
            current = self.people[change["resource_name"]]
            metadata = copy.deepcopy(current.get("metadata") or {})
            metadata["deleted"] = True
            self._store({"resourceName": change["resource_name"], "metadata": metadata}, stamp=True)
        elif op == "invalidate_sync_tokens":
            self.invalidate_sync_tokens()
        else:
            raise ValueError(f"unknown Contacts change {op!r}")

    def invalidate_sync_tokens(self) -> None:
        self.epoch += 1

    # --- sync tokens --------------------------------------------------------------------

    def issue_token(self, seq: int) -> str:
        token = hashlib.sha256(f"{self.epoch}:{seq}:{len(self.tokens)}".encode()).hexdigest()
        self.tokens[token] = SyncToken(self.epoch, seq, self.now())
        return token

    def token_seq(self, token: str) -> int | None:
        """The change number a token stands for; None when it is unknown or expired."""
        found = self.tokens.get(token)
        if found is None or found.epoch != self.epoch:
            return None
        if self.now() - found.issued_at > SYNC_TOKEN_TTL:
            return None
        return found.seq

    def listing(self, since: int | None) -> list[dict[str, Any]]:
        """Contacts in a stable order: every live one, or those changed after ``since``."""
        names = sorted(self.people)
        if since is None:
            return [self.people[n] for n in names if not _deleted(self.people[n])]
        return [self.people[n] for n in names if self.change_seq[n] > since]


def _shown(person: dict[str, Any], fields: set[str]) -> dict[str, Any]:
    if _deleted(person):
        return {k: person[k] for k in ALWAYS if k in person}
    return {k: v for k, v in person.items() if k in ALWAYS or k in fields}


def add_people_routes(
    app: FastAPI,
    people: Callable[[], PeopleState],
    granted_scopes: Callable[[Request], str | None],
    take_fault: Callable[[str, str, frozenset[str]], Any],
) -> None:
    @app.get("/v1/people/me/connections")
    def connections_list(request: Request) -> Response:
        scopes = granted_scopes(request)
        if scopes is None:
            return status_error(401, "UNAUTHENTICATED", "Request had invalid credentials.")
        if not set(scopes.split()) & CONTACTS_SCOPES:
            return status_error(
                403,
                "PERMISSION_DENIED",
                "Request had insufficient authentication scopes.",
                "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
            )
        state = people()
        q = request.query_params
        fields = {f.strip() for f in (q.get("personFields") or "").split(",") if f.strip()}
        if not fields:
            return status_error(
                400, "INVALID_ARGUMENT", "personFields mask is required. Please specify one."
            )
        if fields - PERSON_FIELDS:
            return status_error(
                400, "INVALID_ARGUMENT", f"Invalid personFields mask path: {sorted(fields)[0]}"
            )
        try:
            size = int(q.get("pageSize") or DEFAULT_PAGE)
        except ValueError:
            return status_error(400, "INVALID_ARGUMENT", "Invalid value at 'page_size'")
        if not 1 <= size <= MAX_PAGE:
            return status_error(400, "INVALID_ARGUMENT", "pageSize must be between 1 and 1000")
        since: int | None = None
        if q.get("syncToken"):
            since = state.token_seq(q["syncToken"])
            if since is None:
                return status_error(
                    400,
                    "FAILED_PRECONDITION",
                    "Sync token is expired. Clear local cache and retry call without the sync"
                    " token.",
                    "EXPIRED_SYNC_TOKEN",
                )
        # A page token remembers where the listing started, so the sync token of its last
        # page covers every change made while it was paged.
        offset, started = 0, state.seq
        if q.get("pageToken"):
            try:
                raw_offset, raw_start = q["pageToken"].split(":", 1)
                offset, started = int(raw_offset), int(raw_start)
            except ValueError:
                return status_error(400, "INVALID_ARGUMENT", "Invalid page token")
        listed = state.listing(since)
        items = [_shown(p, fields) for p in listed[offset : offset + size]]
        if items and take_fault("GET", request.url.path, frozenset({"duplicate"})):
            items = [items[0], *items]
        if take_fault("GET", request.url.path, frozenset({"malformed_item"})):
            items = [{"etag": "%no-name", "names": [{"displayName": "No Resource"}]}, *items]
        body: dict[str, Any] = {"totalPeople": len(listed), "totalItems": len(listed)}
        if items:
            body["connections"] = items
        if offset + size < len(listed):
            body["nextPageToken"] = f"{offset + size}:{started}"
        elif (q.get("requestSyncToken") or "").lower() == "true":
            body["nextSyncToken"] = state.issue_token(started)
        return JSONResponse(body)
