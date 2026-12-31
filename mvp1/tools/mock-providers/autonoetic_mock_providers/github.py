"""Mock GitHub App: the REST v3 subset the GitHub connector uses, and its webhooks (MVP3 M3-04).

Two hosts, as at GitHub, both served by the mock under a prefix:

* **API** (``/github/api``, GitHub's ``https://api.github.com``):

  * ``POST /app/installations/{id}/access_tokens``: an installation token for a request signed
    with the App's JWT (RS256, ``iss`` = the App ID, at most 10 minutes long, checked against
    the mock clock). A body may narrow the token's ``permissions``; asking for more than the
    installation was granted answers 422. A suspended installation answers 403, a deleted one
    404. Tokens live one hour on the mock clock.
  * ``GET /user/installations``: the installations a user token (from the OAuth code of the
    install flow) can see; the connection checks the installation is the user's this way.
  * ``GET /installation/repositories``: the repositories the installation covers.
  * ``GET /repos/{owner}/{repo}`` and its ``/issues``, ``/pulls``, ``/commits`` and
    ``/releases`` listings. A repository the installation doesn't cover answers **404**, as
    GitHub does (it never says whether the repository exists). ``/issues`` also lists pull
    requests, as an issue with a ``pull_request`` key, like the real endpoint: the world
    fixtures hold issues only, so the mock adds the pulls. Filters: ``state`` (``open`` by
    default, ``closed``, ``all``), ``since`` (``updated_at`` at or after, for issues;
    the commit date for commits), ``sort`` and ``direction`` (issues and pulls), ``per_page``
    (default 30, at most 100) and ``page``. Pagination is by ``Link: <...>; rel="next"``.
    Draft releases are hidden: they need push access, which a read-only installation lacks.

* **Web** (``/github/web``, GitHub's ``https://github.com``): ``GET
  /apps/{slug}/installations/new`` installs at once (the "user" picks the repositories the
  fixture's installation covers) and redirects to the App's setup URL (``setup_url``) with
  ``installation_id``, ``setup_action=install``, an OAuth ``code`` and the ``state`` it was
  given. ``POST /login/oauth/access_token`` exchanges the code for a user token; GitHub answers
  200 with an ``error`` field for a bad code, and so does the mock.

**Errors** use GitHub's shape, ``{"message", "documentation_url"}``. Faults on ``/github/``
paths (``state.Fault``) answer as GitHub would: ``rate_limit_403`` is the primary rate limit
(403 with ``x-ratelimit-remaining: 0``), ``rate_limit_429`` the secondary one (``Retry-After``).
The content fault ``with_code`` adds a commit's ``files`` (with ``patch``) and ``stats``, and a
pull request's ``diff``, to the next listing, so a reader that keeps more than it should is
caught; ``duplicate`` and ``malformed_item`` work as for Google.

**Changes.** :meth:`GitHubState.apply_change` takes a row of a world's
``github/changes.jsonl`` (``container`` = ``owner/repo``, ``kind`` = ``issue``, ``pull``,
``commit`` or ``release``, ``item_id`` and the whole resource after the change) or an explicit
step ``{"op": ...}``: ``remove_repository`` and ``add_repository`` (``full_name``: the
installation's selection changes), ``delete_item`` (an issue deleted at GitHub), ``suspend``,
``unsuspend`` and ``uninstall``. :meth:`GitHubState.webhook_for` gives the event GitHub would
send for a change, and :func:`github_delivery` signs it (``X-Hub-Signature-256``) for a
webhook test, forged or not. ``POST /_admin/github/changes`` applies changes and delivers their
webhooks to a URL, or drops them (a lost delivery), or sends them twice (a duplicate).
"""

import base64
import copy
import hashlib
import hmac
import json
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

API_PREFIX = "/github/api"
WEB_PREFIX = "/github/web"
DOCS = "https://docs.github.com/rest"
TOKEN_TTL = timedelta(hours=1)  # GitHub: an installation token expires after one hour
MAX_JWT_LIFETIME = timedelta(minutes=10)  # GitHub: exp at most 10 minutes after iat
DEFAULT_PAGE = 30
MAX_PAGE = 100
KINDS = ("issue", "pull", "commit", "release")
# Permission levels in order; a token may narrow a permission, never widen it.
LEVELS = {"read": 1, "write": 2, "admin": 3}


def rfc3339(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_time(value: str) -> datetime:
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def github_error(status: int, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(
        {"message": message, "documentation_url": DOCS}, status_code=status, headers=headers
    )


def fault_response(kind: str, retry_after_s: int | None, now: datetime) -> Response | None:
    """A transport fault on a GitHub path, as GitHub answers it (None: delay only)."""
    if kind == "rate_limit_429":
        headers = {"Retry-After": str(retry_after_s if retry_after_s is not None else 1)}
        return github_error(429, "You have exceeded a secondary rate limit.", headers)
    if kind == "rate_limit_403":
        reset = int((now + timedelta(seconds=retry_after_s or 1)).timestamp())
        headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}
        return github_error(403, "API rate limit exceeded for installation.", headers)
    if kind == "server_error":
        return github_error(502, "Server Error")
    if kind == "unauthorized":
        return github_error(401, "Bad credentials")
    if kind == "forbidden":
        return github_error(403, "Resource not accessible by integration")
    if kind == "not_found":
        return github_error(404, "Not Found")
    if kind == "gone":
        return github_error(410, "Gone")
    if kind == "malformed_body":
        return PlainTextResponse("<html>not json</html>", status_code=200)
    return None


def _b64url_decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def sign_body(secret: str, body: bytes) -> str:
    """GitHub's ``X-Hub-Signature-256``: ``sha256=`` and the HMAC-SHA256 of the raw body."""
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def github_delivery(
    secret: str,
    event: str,
    payload: dict[str, Any],
    *,
    delivery_id: str | None = None,
    forged: bool = False,
    unsigned: bool = False,
) -> tuple[dict[str, str], bytes]:
    """The headers and body of one webhook delivery, as GitHub sends it. ``forged`` signs with
    another secret; ``unsigned`` leaves the signature out."""
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "GitHub-Hookshot/mock",
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": delivery_id or str(uuid.uuid4()),
        "X-GitHub-Hook-Installation-Target-Type": "integration",
    }
    installation = payload.get("installation") or {}
    if isinstance(installation, dict) and "id" in installation:
        headers["X-GitHub-Hook-Installation-Target-ID"] = str(installation["id"])
    if not unsigned:
        key = "forged-" + secret if forged else secret
        headers["X-Hub-Signature-256"] = sign_body(key, body)
    return headers, body


def _repo_stub(full_name: str, owner: dict[str, Any] | None) -> dict[str, Any]:
    """A repository the fixtures name only by its folder (one the installation doesn't cover)."""
    login, name = full_name.split("/", 1)
    number = int(hashlib.sha256(full_name.encode()).hexdigest()[:8], 16)
    return {
        "id": number,
        "name": name,
        "full_name": full_name,
        "private": True,
        "owner": owner or {"login": login, "id": number + 1, "type": "Organization"},
        "default_branch": "main",
        "archived": False,
    }


@dataclass
class GitHubState:
    app_id: int = 100000
    app_slug: str = "autonoetic-mock"
    client_id: str = "Iv1.mockgithubclient"
    client_secret: str = "mock-github-client-secret"  # noqa: S105 - a mock's fixed value
    webhook_secret: str = "mock-github-webhook-secret"  # noqa: S105 - a mock's fixed value
    setup_url: str | None = None  # where the install flow returns (the App's Setup URL)
    installation: dict[str, Any] | None = None
    repos: dict[str, dict[str, Any]] = field(default_factory=dict)  # every repository
    selected: list[str] = field(default_factory=list)  # what the installation covers
    items: dict[tuple[str, str, str], dict[str, Any]] = field(default_factory=dict)
    suspended: bool = False
    uninstalled: bool = False
    tokens: dict[str, datetime] = field(default_factory=dict)  # installation token -> expiry
    token_permissions: dict[str, dict[str, str]] = field(default_factory=dict)
    user_tokens: set[str] = field(default_factory=set)
    codes: set[str] = field(default_factory=set)
    now: Callable[[], datetime] = field(default=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    _key: rsa.RSAPrivateKey | None = None
    _fixture: dict[str, Any] | None = None

    # --- fixtures -----------------------------------------------------------------------

    @classmethod
    def from_world(cls, world_dir: Path) -> "GitHubState":
        """Load ``github/installation.json``, ``repositories.json`` and every
        ``repos/<owner>/<repo>/*.json``. A world without a ``github`` folder has no
        installation."""
        root = world_dir / "github"
        state = cls()
        if (root / "installation.json").is_file():
            installation = json.loads((root / "installation.json").read_text(encoding="utf-8"))
            listing = json.loads((root / "repositories.json").read_text(encoding="utf-8"))
            items: dict[str, dict[str, list[dict[str, Any]]]] = {}
            for folder in sorted((root / "repos").glob("*/*")):
                full_name = f"{folder.parent.name}/{folder.name}"
                items[full_name] = {}
                for kind, name in (
                    ("issue", "issues"),
                    ("pull", "pulls"),
                    ("commit", "commits"),
                    ("release", "releases"),
                ):
                    path = folder / f"{name}.json"
                    items[full_name][kind] = (
                        json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
                    )
            state._fixture = {
                "installation": installation,
                "repositories": listing.get("repositories", []),
                "items": items,
            }
            state.app_id = int(installation.get("app_id", state.app_id))
            state.app_slug = str(installation.get("app_slug", state.app_slug))
        state.reset()
        return state

    def reset(self) -> None:
        self.repos, self.selected, self.items = {}, [], {}
        self.suspended = self.uninstalled = False
        self.tokens, self.token_permissions, self.user_tokens, self.codes = {}, {}, set(), set()
        fixture = self._fixture
        if fixture is None:
            self.installation = None
            return
        self.installation = copy.deepcopy(fixture["installation"])
        owner = self.installation.get("account")
        for repo in fixture["repositories"]:
            self.repos[repo["full_name"]] = copy.deepcopy(repo)
            self.selected.append(repo["full_name"])
        for full_name, kinds in fixture["items"].items():
            self.repos.setdefault(full_name, _repo_stub(full_name, owner))
            for kind, rows in kinds.items():
                for row in rows:
                    self.items[(full_name, kind, _item_id(kind, row))] = copy.deepcopy(row)

    # --- the App's key ------------------------------------------------------------------

    @property
    def key(self) -> rsa.RSAPrivateKey:
        """The App's private key, made on first use (key generation is slow)."""
        if self._key is None:
            self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return self._key

    def private_key_pem(self) -> str:
        """The PEM the App's owner downloads from GitHub: the backend's
        ``AUTONOETIC_GITHUB_APP_PRIVATE_KEY`` in tests."""
        return self.key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode("ascii")

    def verify_app_jwt(self, token: str) -> bool:
        try:
            head_b64, claims_b64, sig_b64 = token.split(".")
            header = json.loads(_b64url_decode(head_b64))
            claims = json.loads(_b64url_decode(claims_b64))
            if header.get("alg") != "RS256":
                return False
            self.key.public_key().verify(
                _b64url_decode(sig_b64),
                f"{head_b64}.{claims_b64}".encode("ascii"),
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
        except (ValueError, InvalidSignature, json.JSONDecodeError):
            return False
        now = int(self.now().timestamp())
        try:
            iat, exp = int(claims["iat"]), int(claims["exp"])
        except (KeyError, TypeError, ValueError):
            return False
        if str(claims.get("iss")) != str(self.app_id):
            return False
        # GitHub allows 60 s of clock drift on iat and at most 10 minutes of lifetime.
        return exp > now and iat <= now + 60 and exp - iat <= MAX_JWT_LIFETIME.total_seconds()

    # --- tokens -------------------------------------------------------------------------

    def issue_installation_token(self, permissions: dict[str, str]) -> dict[str, Any]:
        token = "ghs_" + secrets.token_urlsafe(24)
        expires = self.now() + TOKEN_TTL
        self.tokens[token] = expires
        self.token_permissions[token] = dict(permissions)
        return {
            "token": token,
            "expires_at": rfc3339(expires),
            "permissions": permissions,
            "repository_selection": (self.installation or {}).get("repository_selection"),
        }

    def installation_token_valid(self, token: str) -> bool:
        expiry = self.tokens.get(token)
        return expiry is not None and expiry > self.now() and self.live

    @property
    def live(self) -> bool:
        return self.installation is not None and not self.suspended and not self.uninstalled

    # --- changes ------------------------------------------------------------------------

    def apply_change(self, change: dict[str, Any]) -> None:
        if "resource" in change:  # a row of the world's github/changes.jsonl
            key = (change["container"], change["kind"], str(change["item_id"]))
            self.repos.setdefault(
                change["container"],
                _repo_stub(change["container"], (self.installation or {}).get("account")),
            )
            self.items[key] = copy.deepcopy(change["resource"])
            return
        op = change["op"]
        if op == "remove_repository":
            self.selected = [n for n in self.selected if n != change["full_name"]]
        elif op == "add_repository":
            if change["full_name"] not in self.selected:
                self.selected.append(change["full_name"])
        elif op == "delete_item":
            self.items.pop((change["container"], change["kind"], str(change["item_id"])), None)
        elif op == "suspend":
            self.suspended = True
        elif op == "unsuspend":
            self.suspended = False
        elif op == "uninstall":
            self.uninstalled = True
        else:
            raise ValueError(f"unknown GitHub change {op!r}")

    def webhook_for(self, change: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
        """The event GitHub sends for a change, or None for a repository the installation
        doesn't cover (GitHub sends nothing for it)."""
        installation = {"id": (self.installation or {}).get("id")}
        if "resource" not in change:
            op = change["op"]
            if op in ("remove_repository", "add_repository"):
                repo = self.repos.get(change["full_name"]) or _repo_stub(change["full_name"], None)
                key = "repositories_removed" if op == "remove_repository" else "repositories_added"
                return "installation_repositories", {
                    "action": "removed" if op == "remove_repository" else "added",
                    key: [{"id": repo["id"], "full_name": repo["full_name"]}],
                    "installation": installation,
                }
            if op in ("suspend", "unsuspend", "uninstall"):
                action = {"suspend": "suspend", "unsuspend": "unsuspend", "uninstall": "deleted"}
                return "installation", {"action": action[op], "installation": installation}
            return None
        full_name, kind, resource = change["container"], change["kind"], change["resource"]
        if full_name not in self.selected:
            return None
        repo = {"id": self.repos[full_name]["id"], "full_name": full_name}
        base = {"repository": repo, "installation": installation}
        op = change.get("op", "opened")
        if kind == "issue":
            return "issues", {**base, "action": op, "issue": resource}
        if kind == "pull":
            pull_action = "closed" if op == "merged" else op  # GitHub: closed, merged true
            return "pull_request", {**base, "action": pull_action, "pull_request": resource}
        if kind == "release":
            return "release", {**base, "action": op, "release": resource}
        message = (resource.get("commit") or {}).get("message", "")
        return "push", {
            **base,
            "ref": "refs/heads/main",
            "commits": [{"id": resource.get("sha"), "message": message}],
        }

    # --- listings -----------------------------------------------------------------------

    def listing(self, full_name: str, kind: str) -> list[dict[str, Any]]:
        return [row for (name, k, _), row in self.items.items() if name == full_name and k == kind]


def _item_id(kind: str, row: dict[str, Any]) -> str:
    if kind == "commit":
        return str(row["sha"])
    if kind == "release":
        return str(row["tag_name"])
    return str(row["number"])


def _as_issue(pull: dict[str, Any], full_name: str) -> dict[str, Any]:
    """A pull request as ``/issues`` lists it (an issue with a ``pull_request`` key)."""
    issue = {
        k: v
        for k, v in pull.items()
        if k not in ("head", "base", "merged_at", "merge_commit_sha", "draft")
    }
    issue["state_reason"] = None
    issue["pull_request"] = {
        "url": f"https://api.github.com/repos/{full_name}/pulls/{pull['number']}",
        "html_url": pull.get("html_url"),
        "diff_url": f"{pull.get('html_url')}.diff",
        "patch_url": f"{pull.get('html_url')}.patch",
        "merged_at": pull.get("merged_at"),
    }
    return issue


def _with_code(kind: str, row: dict[str, Any]) -> dict[str, Any]:
    """What a reader must never keep: diffs and code (the ``with_code`` content fault)."""
    row = copy.deepcopy(row)
    if kind == "commit":
        row["stats"] = {"total": 3, "additions": 2, "deletions": 1}
        row["files"] = [
            {
                "filename": "src/secret.py",
                "status": "modified",
                "patch": "@@ -1 +1 @@\n-API_KEY = 'old'\n+API_KEY = 'new'",
            }
        ]
    else:
        row["diff"] = "diff --git a/src/app.py b/src/app.py\n+print('code')"
    return row


def _page(request: Request, rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    q = request.query_params
    try:
        per_page = min(max(int(q.get("per_page") or DEFAULT_PAGE), 1), MAX_PAGE)
        page = max(int(q.get("page") or 1), 1)
    except ValueError:
        return [], None
    start = (page - 1) * per_page
    chosen = rows[start : start + per_page]
    link = None
    if start + per_page < len(rows):
        params = dict(q)
        params["page"] = str(page + 1)
        params["per_page"] = str(per_page)
        link = f'<{request.url.replace(query=urlencode(params))}>; rel="next"'
    return chosen, link


def _sorted(rows: list[dict[str, Any]], key: str, descending: bool) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda r: (r.get(key) or "", str(r.get("id"))), reverse=descending)


def add_github_routes(
    app: FastAPI,
    github: Callable[[], GitHubState],
    take_fault: Callable[[str, str, frozenset[str]], Any],
) -> None:
    def bearer(request: Request) -> str | None:
        header = request.headers.get("authorization", "")
        for prefix in ("Bearer ", "bearer ", "token "):
            if header.startswith(prefix):
                return header[len(prefix) :]
        return None

    def installation_auth(request: Request) -> Response | None:
        token = bearer(request)
        if token is None or not github().installation_token_valid(token):
            return github_error(401, "Bad credentials")
        return None

    def covered(owner: str, repo: str) -> str | None:
        name = f"{owner}/{repo}"
        state = github()
        return name if name in state.selected and name in state.repos else None

    def listed(request: Request, path: str, kind: str, rows: list[dict[str, Any]]) -> Response:
        if rows and take_fault("GET", path, frozenset({"with_code"})):
            rows = [_with_code(kind, r) for r in rows]
        page, link = _page(request, rows)
        if page and take_fault("GET", path, frozenset({"duplicate"})):
            page = [page[0], *page]
        if take_fault("GET", path, frozenset({"malformed_item"})):
            page = [{"title": "no number", "state": "open"}, *page]
        return JSONResponse(page, headers={"Link": link} if link else None)

    # --- the App ------------------------------------------------------------------------

    @app.post(API_PREFIX + "/app/installations/{installation_id}/access_tokens")
    async def access_tokens(request: Request, installation_id: int) -> Response:
        state = github()
        token = bearer(request)
        if token is None or not state.verify_app_jwt(token):
            return github_error(401, "A JSON web token could not be decoded or has expired.")
        installation = state.installation
        if installation is None or state.uninstalled or installation["id"] != installation_id:
            return github_error(404, "Not Found")
        if state.suspended:
            return github_error(403, "This installation has been suspended")
        granted: dict[str, str] = dict(installation.get("permissions") or {})
        raw = await request.body()
        asked = granted
        if raw:
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                return github_error(400, "Problems parsing JSON")
            if isinstance(body.get("permissions"), dict):
                asked = {str(k): str(v) for k, v in body["permissions"].items()}
        for name, level in asked.items():
            if LEVELS.get(level, 99) > LEVELS.get(granted.get(name, ""), 0):
                return github_error(
                    422, f"The permissions requested are not granted to this installation: {name}"
                )
        return JSONResponse(state.issue_installation_token(asked), status_code=201)

    @app.get(API_PREFIX + "/user/installations")
    def user_installations(request: Request) -> Response:
        state = github()
        token = bearer(request)
        if token is None or token not in state.user_tokens:
            return github_error(401, "Bad credentials")
        found = [state.installation] if state.installation and not state.uninstalled else []
        return JSONResponse({"total_count": len(found), "installations": found})

    @app.get(API_PREFIX + "/installation/repositories")
    def installation_repositories(request: Request) -> Response:
        denied = installation_auth(request)
        if denied is not None:
            return denied
        state = github()
        rows = [state.repos[name] for name in sorted(state.selected) if name in state.repos]
        page, link = _page(request, rows)
        body = {
            "total_count": len(rows),
            "repository_selection": (state.installation or {}).get("repository_selection"),
            "repositories": page,
        }
        return JSONResponse(body, headers={"Link": link} if link else None)

    # --- repositories -------------------------------------------------------------------

    @app.get(API_PREFIX + "/repos/{owner}/{repo}")
    def repository(request: Request, owner: str, repo: str) -> Response:
        denied = installation_auth(request)
        if denied is not None:
            return denied
        name = covered(owner, repo)
        if name is None:
            return github_error(404, "Not Found")
        return JSONResponse(github().repos[name])

    @app.get(API_PREFIX + "/repos/{owner}/{repo}/issues")
    def issues(request: Request, owner: str, repo: str) -> Response:
        denied = installation_auth(request)
        if denied is not None:
            return denied
        name = covered(owner, repo)
        if name is None:
            return github_error(404, "Not Found")
        state, q = github(), request.query_params
        rows = state.listing(name, "issue") + [
            _as_issue(p, name) for p in state.listing(name, "pull")
        ]
        wanted = q.get("state") or "open"
        if wanted != "all":
            rows = [r for r in rows if r.get("state") == wanted]
        if q.get("since"):
            try:
                since = parse_time(q["since"])
            except ValueError:
                return github_error(422, "Validation Failed")
            rows = [r for r in rows if parse_time(r["updated_at"]) >= since]
        sort = q.get("sort") or "created"
        key = {"created": "created_at", "updated": "updated_at"}.get(sort, "created_at")
        rows = _sorted(rows, key, (q.get("direction") or "desc") == "desc")
        return listed(request, request.url.path, "issue", rows)

    @app.get(API_PREFIX + "/repos/{owner}/{repo}/pulls")
    def pulls(request: Request, owner: str, repo: str) -> Response:
        denied = installation_auth(request)
        if denied is not None:
            return denied
        name = covered(owner, repo)
        if name is None:
            return github_error(404, "Not Found")
        state, q = github(), request.query_params
        rows = []
        for pull in state.listing(name, "pull"):
            shown = copy.deepcopy(pull)
            shown.setdefault("diff_url", f"{pull.get('html_url')}.diff")
            shown.setdefault("patch_url", f"{pull.get('html_url')}.patch")
            rows.append(shown)
        wanted = q.get("state") or "open"
        if wanted != "all":
            rows = [r for r in rows if r.get("state") == wanted]
        sort = q.get("sort") or "created"
        key = {"created": "created_at", "updated": "updated_at"}.get(sort, "created_at")
        default = "desc" if sort == "created" else "asc"
        rows = _sorted(rows, key, (q.get("direction") or default) == "desc")
        return listed(request, request.url.path, "pull", rows)

    @app.get(API_PREFIX + "/repos/{owner}/{repo}/commits")
    def commits(request: Request, owner: str, repo: str) -> Response:
        denied = installation_auth(request)
        if denied is not None:
            return denied
        name = covered(owner, repo)
        if name is None:
            return github_error(404, "Not Found")
        state, q = github(), request.query_params

        def date(row: dict[str, Any]) -> datetime:
            commit = row.get("commit") or {}
            stamp = (commit.get("committer") or commit.get("author") or {}).get("date")
            return parse_time(stamp) if stamp else datetime(1970, 1, 1, tzinfo=UTC)

        rows = state.listing(name, "commit")
        try:
            if q.get("since"):
                rows = [r for r in rows if date(r) >= parse_time(q["since"])]
            if q.get("until"):
                rows = [r for r in rows if date(r) <= parse_time(q["until"])]
        except ValueError:
            return github_error(422, "Validation Failed")
        rows = sorted(rows, key=lambda r: (date(r), r["sha"]), reverse=True)
        return listed(request, request.url.path, "commit", rows)

    @app.get(API_PREFIX + "/repos/{owner}/{repo}/releases")
    def releases(request: Request, owner: str, repo: str) -> Response:
        denied = installation_auth(request)
        if denied is not None:
            return denied
        name = covered(owner, repo)
        if name is None:
            return github_error(404, "Not Found")
        rows = [r for r in github().listing(name, "release") if not r.get("draft")]
        rows = _sorted(rows, "created_at", True)
        return listed(request, request.url.path, "release", rows)

    # --- the install flow (web host) ----------------------------------------------------

    @app.get(WEB_PREFIX + "/apps/{slug}/installations/new")
    def install(slug: str, state: str | None = None) -> Response:
        gh = github()
        if slug != gh.app_slug or gh.installation is None:
            return github_error(404, "Not Found")
        if gh.setup_url is None:
            return github_error(400, "This App has no setup URL")
        gh.uninstalled = gh.suspended = False
        code = secrets.token_urlsafe(16)
        gh.codes.add(code)
        params = {
            "installation_id": str(gh.installation["id"]),
            "setup_action": "install",
            "code": code,
        }
        if state is not None:
            params["state"] = state
        separator = "&" if "?" in gh.setup_url else "?"
        return RedirectResponse(f"{gh.setup_url}{separator}{urlencode(params)}", status_code=302)

    @app.post(WEB_PREFIX + "/login/oauth/access_token")
    def oauth_token(
        client_id: str = Form(),
        client_secret: str | None = Form(None),
        code: str | None = Form(None),
    ) -> Response:
        gh = github()
        if client_id != gh.client_id or client_secret != gh.client_secret:
            return JSONResponse({"error": "incorrect_client_credentials"})
        if code is None or code not in gh.codes:
            return JSONResponse({"error": "bad_verification_code"})
        gh.codes.discard(code)  # single use
        token = "ghu_" + secrets.token_urlsafe(24)
        gh.user_tokens.add(token)
        return JSONResponse({"access_token": token, "token_type": "bearer", "scope": ""})
