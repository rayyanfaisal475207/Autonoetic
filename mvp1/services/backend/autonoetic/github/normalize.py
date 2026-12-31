"""GitHub records → the few fields the product keeps (MVP3 M3-04; REQ-4.6-05).

Everything GitHub returns passes through :func:`minimize`, which copies an allow-list and
nothing else:

* **issue** and **pull request**: number, title, body, state (a merged pull request is
  ``merged``), the state reason, draft, the author's and assignees' logins, and the created,
  updated, closed and merged times;
* **commit**: SHA, message, commit time, the author's login, and the git author's name and
  address (identity evidence only: they go to ``identity_observations``, never to
  ``github_items``);
* **release**: tag, name, notes, prerelease, the author's login and the publication time.

Diffs, patches, file lists, file contents, line counts (``stats``), diff and patch URLs, labels,
reactions, milestones and every other field are dropped here, so no later step can store them.
A draft release is never kept (a read-only installation can't see one anyway). Bots (a login
GitHub marks ``Bot``, or ``name[bot]``) are not people: their logins are dropped.
"""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

KINDS = ("issue", "pull_request", "commit", "release")
LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
SHA = re.compile(r"^[0-9a-f]{40}$")
TITLE_MAX = 1024
TEXT_MAX = 65536
NAME_MAX = 200
EMAIL_MAX = 320
MAX_ASSIGNEES = 10
STATE_REASONS = frozenset({"completed", "not_planned", "reopened", "duplicate"})


class RepoFormatError(ValueError):
    """A record without what every record of its kind has (number, SHA, tag, times)."""


@dataclass(frozen=True)
class RepoItem:
    kind: str  # issue | pull_request | commit | release
    key: str  # issue or pull request number, commit SHA, release tag
    state: str  # open | closed | merged | committed | published
    title: str | None = None
    body: str | None = None
    message: str | None = None
    state_reason: str | None = None
    draft: bool = False
    prerelease: bool = False
    author_login: str | None = None
    assignee_logins: tuple[str, ...] = ()
    created_at: datetime | None = None
    updated_at: datetime | None = None
    closed_at: datetime | None = None
    merged_at: datetime | None = None
    committed_at: datetime | None = None
    published_at: datetime | None = None
    html_url: str | None = None
    # Identity evidence of a commit (the git author): observations only, never github_items.
    author_name: str | None = None
    author_email: str | None = None
    # GitHub linked the commit to the author's account (the address is verified on it).
    author_linked: bool = False

    @property
    def provider_item_id(self) -> str:
        return f"{self.kind}:{self.key}"

    @property
    def modified_at(self) -> datetime | None:
        return self.updated_at or self.committed_at or self.published_at or self.created_at

    def as_structured(self) -> dict[str, Any]:
        """The envelope's ``structured`` part: the kept fields, times as ISO strings."""
        out: dict[str, Any] = {}
        for name, value in asdict(self).items():
            if isinstance(value, datetime):
                out[name] = value.isoformat()
            elif isinstance(value, tuple):
                out[name] = list(value)
            else:
                out[name] = value
        return out

    @property
    def content_hash(self) -> str:
        """``sha256:`` over the kept fields: the item's version (GitHub has no etag here)."""
        body = json.dumps(self.as_structured(), sort_keys=True, ensure_ascii=False)
        return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


STRUCTURED_KEYS = frozenset(RepoItem.__dataclass_fields__)


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    clean = value.replace("\x00", "").strip()
    return clean[:limit] or None


def login_of(user: Any) -> str | None:
    """A person's login; None for a bot, a missing user or a malformed login."""
    if not isinstance(user, Mapping):
        return None
    login = user.get("login")
    if not isinstance(login, str) or user.get("type") == "Bot" or not LOGIN.match(login):
        return None
    return login


def _assignees(raw: Mapping[str, Any]) -> tuple[str, ...]:
    found: list[str] = []
    users = raw.get("assignees")
    if not isinstance(users, list):
        users = [raw.get("assignee")] if raw.get("assignee") else []
    for user in users:
        login = login_of(user)
        if login and login not in found:
            found.append(login)
    return tuple(found[:MAX_ASSIGNEES])


def _url(value: Any) -> str | None:
    return value if isinstance(value, str) and value.startswith("https://") else None


def _number(raw: Mapping[str, Any]) -> str:
    number = raw.get("number")
    if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
        raise RepoFormatError("no number")
    return str(number)


def minimize(kind: str, raw: Mapping[str, Any]) -> RepoItem:
    """The kept fields of one GitHub record of ``kind``. Raises ``RepoFormatError``."""
    if kind in ("issue", "pull_request"):
        return _issue_or_pull(kind, raw)
    if kind == "commit":
        return _commit(raw)
    if kind == "release":
        return _release(raw)
    raise RepoFormatError(f"unknown kind {kind!r}")


def _issue_or_pull(kind: str, raw: Mapping[str, Any]) -> RepoItem:
    key = _number(raw)
    created, updated = parse_time(raw.get("created_at")), parse_time(raw.get("updated_at"))
    if updated is None:
        raise RepoFormatError("no updated_at")
    state = raw.get("state")
    if state not in ("open", "closed"):
        raise RepoFormatError("unknown state")
    merged = parse_time(raw.get("merged_at")) if kind == "pull_request" else None
    reason = raw.get("state_reason") if kind == "issue" else None
    return RepoItem(
        kind=kind,
        key=key,
        state="merged" if merged is not None else str(state),
        title=_text(raw.get("title"), TITLE_MAX),
        body=_text(raw.get("body"), TEXT_MAX),
        state_reason=reason if reason in STATE_REASONS else None,
        draft=bool(raw.get("draft")) if kind == "pull_request" else False,
        author_login=login_of(raw.get("user")),
        assignee_logins=_assignees(raw),
        created_at=created,
        updated_at=updated,
        closed_at=parse_time(raw.get("closed_at")),
        merged_at=merged,
        html_url=_url(raw.get("html_url")),
    )


def _commit(raw: Mapping[str, Any]) -> RepoItem:
    sha = raw.get("sha")
    if not isinstance(sha, str) or not SHA.match(sha):
        raise RepoFormatError("no sha")
    commit = raw.get("commit")
    if not isinstance(commit, Mapping):
        raise RepoFormatError("no commit")
    author_raw, committer_raw = commit.get("author"), commit.get("committer")
    git_author: Mapping[str, Any] = author_raw if isinstance(author_raw, Mapping) else {}
    git_committer: Mapping[str, Any] = committer_raw if isinstance(committer_raw, Mapping) else {}
    committed = parse_time(git_committer.get("date")) or parse_time(git_author.get("date"))
    if committed is None:
        raise RepoFormatError("no commit date")
    login = login_of(raw.get("author"))
    email = _text(git_author.get("email"), EMAIL_MAX)
    if email and (email.endswith("@users.noreply.github.com") or "@" not in email):
        email = None  # GitHub's private relay address names nobody
    return RepoItem(
        kind="commit",
        key=sha,
        state="committed",
        message=_text(commit.get("message"), TEXT_MAX),
        author_login=login,
        committed_at=committed,
        html_url=_url(raw.get("html_url")),
        author_name=_text(git_author.get("name"), NAME_MAX),
        author_email=email,
        author_linked=login is not None,
    )


def _release(raw: Mapping[str, Any]) -> RepoItem:
    tag = raw.get("tag_name")
    if not isinstance(tag, str) or not tag.strip() or len(tag) > 255:
        raise RepoFormatError("no tag")
    published = parse_time(raw.get("published_at"))
    if raw.get("draft") or published is None:
        raise RepoFormatError("draft release")
    return RepoItem(
        kind="release",
        key=tag,
        state="published",
        title=_text(raw.get("name"), TITLE_MAX) or tag,
        body=_text(raw.get("body"), TEXT_MAX),
        prerelease=bool(raw.get("prerelease")),
        author_login=login_of(raw.get("author")),
        created_at=parse_time(raw.get("created_at")),
        published_at=published,
        html_url=_url(raw.get("html_url")),
    )


def from_structured(data: Mapping[str, Any]) -> RepoItem:
    """The envelope's ``structured`` part back to a :class:`RepoItem`."""
    if set(data) - STRUCTURED_KEYS:
        raise RepoFormatError("unexpected fields")
    values: dict[str, Any] = {}
    for name in STRUCTURED_KEYS:
        if name not in data:
            continue
        value = data[name]
        if name.endswith("_at"):
            value = parse_time(value)
        elif name == "assignee_logins":
            value = tuple(value or ())
        values[name] = value
    if values.get("kind") not in KINDS or not values.get("key") or not values.get("state"):
        raise RepoFormatError("incomplete record")
    return RepoItem(**values)
