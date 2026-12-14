"""Seed a synthetic Google test account with a world's emails and Drive files (F12, A27).

The product never asks for write access to Gmail or Drive. Loading a world into the synthetic
test accounts used for the staging proofs therefore needs a separate tool with its **own OAuth
client**, whose scopes never appear on the product's consent screen:

* Gmail: ``gmail.modify`` (create labels, ``messages.import``, label changes, trash);
* Drive: ``drive.file`` (only the files this tool creates).

It refuses to run unless every guard holds, before any write:

1. **Synthetic data only.** The world is a development or validation world (the locked test
   partition is refused), its MVP 2 package is built and verifies against its manifest, and the
   manifest says no model wrote it. Only files that manifest lists are read and sent.
2. **Allow-list.** The account is listed, with this world, in a local allow-list file
   (``seeding-allowlist.txt``, git-ignored; ``seeding-allowlist.example.txt`` shows the format).
3. **Its own client.** The OAuth client file (``seeding-client.json``, git-ignored; Google's
   "Desktop app" JSON, ``seeding-client.example.json``) is not the product's client
   (``AUTONOETIC_GOOGLE_CLIENT_ID`` in the environment or ``mvp1/.env``).
4. **The signed-in account is the listed one.** After consent, Gmail's profile and Drive's
   ``about`` must both name the requested account; otherwise nothing is written.

``plan`` shows what would be loaded, without signing in. ``seed`` creates the labels, imports
the messages that are in the mailbox when the persona connects Gmail, and uploads version 1 of
every Drive file (picked and unpicked: the unpicked ones must exist in the account and never
be read). ``advance --until <time>`` replays the world's Gmail and Drive timeline up to that
time. Progress is kept in ``.seeding/<world>/<account>.json`` (git-ignored), so a run can be
repeated or resumed without duplicates. Tokens are never written to disk.

What one account can't reproduce is reported, not faked: a Drive export over 10 MB (the copy is
small), a file another user unshares (it needs a second owner), and Gmail's history reset.

This module only talks to Google when a person runs it. Its tests run against the mock
providers only (``tests/test_seeding.py``).
"""

import argparse
import base64
import hashlib
import json
import os
import secrets
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from autonoetic_worldgen.google_build import refuse_locked, verify_google
from autonoetic_worldgen.layout import LockedPartitionError

TOOL_DIR = Path(__file__).resolve().parents[1]
MVP1_DIR = TOOL_DIR.parents[1]
DEFAULT_CLIENT = TOOL_DIR / "seeding-client.json"
DEFAULT_ALLOW_LIST = TOOL_DIR / "seeding-allowlist.txt"
DEFAULT_STATE_DIR = TOOL_DIR / ".seeding"
SEEDING_SCOPES = (
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/drive.file",
)
PRODUCT_CLIENT_ENV = "AUTONOETIC_GOOGLE_CLIENT_ID"
SYSTEM_LABELS = {"INBOX", "SENT", "UNREAD", "IMPORTANT", "TRASH", "SPAM", "STARRED", "DRAFT"}
MEDIA_TYPES = {
    "doc": "text/plain",
    "sheet": "text/csv",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class SeedingRefusedError(Exception):
    """A guard failed: nothing was written."""


class SeedingError(Exception):
    """A provider call failed."""


@dataclass(frozen=True)
class Endpoints:
    gmail: str = "https://gmail.googleapis.com/gmail/v1/users/me"
    drive: str = "https://www.googleapis.com/drive/v3"
    upload: str = "https://www.googleapis.com/upload/drive/v3"

    @classmethod
    def at(cls, base: str) -> "Endpoints":
        """The mock providers' layout under one base URL (tests and local runs only)."""
        host = urllib.parse.urlsplit(base).hostname or ""
        if host not in LOOPBACK_HOSTS:
            raise SeedingRefusedError(f"--api-base must be a local mock, not {base}")
        base = base.rstrip("/")
        return cls(f"{base}/gmail/v1/users/me", f"{base}/drive/v3", f"{base}/upload/drive/v3")


# --- guards -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Client:
    client_id: str
    client_secret: str
    auth_uri: str
    token_uri: str


def _product_client_id(env: dict[str, str], dotenv: Path | None) -> str | None:
    if env.get(PRODUCT_CLIENT_ENV):
        return env[PRODUCT_CLIENT_ENV].strip()
    if dotenv is not None and dotenv.is_file():
        for line in dotenv.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == PRODUCT_CLIENT_ENV:
                return value.strip().strip("\"'") or None
    return None


def _project_number(client_id: str) -> str | None:
    """Google's client IDs start with their Cloud project's number: ``<number>-<id>.apps…``."""
    number = client_id.split("-", 1)[0]
    return number if number.isdigit() else None


def load_client(
    path: Path, env: dict[str, str] | None = None, dotenv: Path | None = MVP1_DIR / ".env"
) -> Client:
    """The seeding tool's own OAuth client (Google's "Desktop app" JSON)."""
    if not path.is_file():
        raise SeedingRefusedError(
            f"no OAuth client file at {path}: create the seeding tool's own Desktop-app client "
            "and save its JSON there (see seeding-client.example.json)"
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    installed = data.get("installed")
    if not isinstance(installed, dict):
        raise SeedingRefusedError(
            f"{path.name}: expected a Desktop-app client ({{'installed': …}})"
        )
    try:
        client = Client(
            installed["client_id"],
            installed["client_secret"],
            installed["auth_uri"],
            installed["token_uri"],
        )
    except KeyError as exc:
        raise SeedingRefusedError(f"{path.name}: missing {exc.args[0]}") from exc
    product = _product_client_id(dict(os.environ) if env is None else env, dotenv)
    if product and product == client.client_id:
        raise SeedingRefusedError(
            "the seeding client is the product's OAuth client: the seeding tool needs its own, "
            "so its write scopes never appear on the product's consent screen"
        )
    project = _project_number(client.client_id)
    if product and project and project == _project_number(product):
        # Google merges a user's grants across every client of one project, and the product asks
        # with include_granted_scopes: its token would carry gmail.modify, and drive.file would
        # let it read every seeded file, picked or not (Drive staging proof, 2026-12-13).
        raise SeedingRefusedError(
            "the seeding client is in the product's Google Cloud project: create it in a "
            "separate project, because Google shares a user's grants between the clients of "
            "one project and the product's token would gain the seeding tool's write scopes"
        )
    return client


def load_allow_list(path: Path) -> dict[str, set[str]]:
    """``<account> <world id> [<world id> …]`` per line; ``#`` starts a comment."""
    if not path.is_file():
        raise SeedingRefusedError(
            f"no allow-list at {path}: list each synthetic test account and its worlds there "
            "(see seeding-allowlist.example.txt)"
        )
    allowed: dict[str, set[str]] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        if len(words) < 2 or "@" not in words[0]:
            raise SeedingRefusedError(f"{path.name}:{number}: expected '<account> <world id> …'")
        allowed.setdefault(words[0].lower(), set()).update(words[1:])
    return allowed


def check_account(allowed: dict[str, set[str]], account: str, world_id: str) -> None:
    worlds = allowed.get(account.lower())
    if worlds is None:
        raise SeedingRefusedError(f"{account} is not in the seeding allow-list")
    if world_id not in worlds:
        raise SeedingRefusedError(f"{account} is not allowed to receive {world_id}")


def check_world(world_dir: Path) -> dict[str, Any]:
    """Synthetic data only: a development or validation world whose MVP 2 package verifies."""
    try:
        refuse_locked(world_dir)
    except LockedPartitionError as exc:
        raise SeedingRefusedError(str(exc)) from exc
    manifest_path = world_dir / "mvp2" / "manifest.json"
    if not manifest_path.is_file():
        raise SeedingRefusedError(f"{world_dir.name}: build the MVP 2 parts first (build-google)")
    problems = verify_google(world_dir)
    if problems:
        raise SeedingRefusedError(
            f"{world_dir.name}: the package does not match its manifest ({problems[0]} …)"
        )
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("generation", {}).get("model") is not None:
        raise SeedingRefusedError(
            f"{world_dir.name}: only generator-made synthetic worlds are seeded"
        )
    return manifest


# --- OAuth (installed app, PKCE, loopback redirect) --------------------------------------------


def _post_form(url: str, fields: dict[str, str]) -> dict[str, Any]:
    data = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(url, data=data, method="POST")  # noqa: S310
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            body: dict[str, Any] = json.loads(response.read())
            return body
    except urllib.error.HTTPError as exc:
        raise SeedingError(f"token request failed: {exc.code} {exc.read()[:200]!r}") from exc


def authorize(
    client: Client,
    account: str,
    open_url: Callable[[str], object] | None = None,
    timeout_s: float = 300.0,
) -> str:
    """An access token for the seeding scopes, from the person's consent in a browser."""
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    expected_state = secrets.token_urlsafe(16)
    received: dict[str, str] = {}
    done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server's name
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            received.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Seeding tool authorized. You can close this tab.")
            done.set()

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_address[1]}/"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = (
            client.auth_uri
            + "?"
            + urllib.parse.urlencode(
                {
                    "client_id": client.client_id,
                    "redirect_uri": redirect,
                    "response_type": "code",
                    "scope": " ".join(SEEDING_SCOPES),
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "state": expected_state,
                    "login_hint": account,
                    "access_type": "online",
                    "prompt": "consent",
                }
            )
        )
        if open_url is None:
            print(f"Sign in as {account} to authorize the seeding tool:\n{url}", file=sys.stderr)
            webbrowser.open(url)
        else:
            open_url(url)
        if not done.wait(timeout_s):
            raise SeedingError("no authorization arrived in time")
    finally:
        server.shutdown()
        server.server_close()
    if received.get("state") != expected_state or "code" not in received:
        raise SeedingError(f"authorization failed: {received.get('error', 'no code')}")
    tokens = _post_form(
        client.token_uri,
        {
            "grant_type": "authorization_code",
            "code": received["code"],
            "client_id": client.client_id,
            "client_secret": client.client_secret,
            "redirect_uri": redirect,
            "code_verifier": verifier,
        },
    )
    return str(tokens["access_token"])


# --- provider calls ---------------------------------------------------------------------------


class Http:
    def __init__(self, token: str) -> None:
        self.token = token

    def call(
        self,
        method: str,
        url: str,
        payload: Any = None,
        data: bytes | None = None,
        content_type: str | None = None,
    ) -> dict[str, Any]:
        if payload is not None:
            data, content_type = json.dumps(payload).encode(), "application/json"
        request = urllib.request.Request(url, data=data, method=method)  # noqa: S310
        request.add_header("Authorization", f"Bearer {self.token}")
        if content_type:
            request.add_header("Content-Type", content_type)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
                body = response.read()
        except urllib.error.HTTPError as exc:
            raise SeedingError(f"{method} {url}: {exc.code} {exc.read()[:300]!r}") from exc
        parsed: dict[str, Any] = json.loads(body) if body.strip() else {}
        return parsed


# --- the world package ------------------------------------------------------------------------


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@dataclass
class Plan:
    world_id: str
    labels: list[dict[str, Any]]  # the world's user labels (id, name)
    initial: list[dict[str, Any]]  # message resources in the mailbox at connection, in order
    gmail_steps: list[dict[str, Any]]  # gmail/history.jsonl
    files: list[dict[str, Any]]  # mvp2/drive_files.jsonl
    drive_steps: list[dict[str, Any]]  # drive/changes.jsonl
    limitations: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"{self.world_id}: {len(self.labels)} labels, {len(self.initial)} messages at "
            f"connection, {len(self.gmail_steps)} Gmail timeline steps, {len(self.files)} Drive "
            f"files ({sum(len(f['versions']) for f in self.files)} versions), "
            f"{len(self.drive_steps)} Drive timeline steps"
        )


def make_plan(world_dir: Path) -> Plan:
    manifest = check_world(world_dir)
    labels = json.loads((world_dir / "gmail" / "labels.json").read_text(encoding="utf-8"))
    initial = sorted(
        (
            json.loads(p.read_text(encoding="utf-8"))
            for p in (world_dir / "gmail" / "messages").glob("*.json")
        ),
        key=lambda m: (int(m["internalDate"]), m["id"]),
    )
    files = _jsonl(world_dir / "mvp2" / "drive_files.jsonl")
    gmail_steps = _jsonl(world_dir / "gmail" / "history.jsonl")
    drive_steps = _jsonl(world_dir / "drive" / "changes.jsonl")
    limitations = [
        f"{f['name']}: Drive's 10 MB export limit can't be reproduced; the uploaded copy is small"
        for f in files
        if f["export_too_large"]
    ]
    limitations += [
        f"Drive step {s['seq']} ({s['drive']['op']} {s.get('file')}): needs a second account "
        "that owns the file; skipped"
        for s in drive_steps
        if s["drive"]["op"] in ("unshare", "reshare")
    ]
    limitations += [
        f"Gmail step {s['seq']} (invalidate_history): Gmail resets history itself; skipped"
        for s in gmail_steps
        if s["gmail"]["op"] == "invalidate_history"
    ]
    return Plan(
        manifest["world_id"],
        [label for label in labels["labels"] if label.get("type") == "user"],
        initial,
        gmail_steps,
        files,
        drive_steps,
        limitations,
    )


# --- seeding ----------------------------------------------------------------------------------


class Seeder:
    """Loads one world into one allow-listed account. Every guard has run before it exists."""

    def __init__(
        self,
        world_dir: Path,
        plan: Plan,
        http: Http,
        endpoints: Endpoints,
        state_path: Path,
        account: str,
    ) -> None:
        self.world_dir, self.plan, self.http, self.api = world_dir, plan, http, endpoints
        self.state_path, self.account = state_path, account
        self.state: dict[str, Any] = (
            json.loads(state_path.read_text(encoding="utf-8"))
            if state_path.is_file()
            else {"labels": {}, "messages": {}, "files": {}, "steps": [], "seeded": False}
        )

    def _save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state, indent=2, sort_keys=True), "utf-8")

    def verify_identity(self) -> None:
        """Both providers must name the allow-listed account, before anything is written."""
        profile = self.http.call("GET", f"{self.api.gmail}/profile")
        about = self.http.call("GET", f"{self.api.drive}/about?fields=user")
        found = {
            str(profile.get("emailAddress", "")).lower(),
            str(about.get("user", {}).get("emailAddress", "")).lower(),
        }
        if found != {self.account.lower()}:
            raise SeedingRefusedError(
                f"signed in as {sorted(found)}, not {self.account}: nothing was written"
            )

    # Gmail ----------------------------------------------------------------------------------

    def _labels(self) -> None:
        existing = {
            label["name"].lower(): label["id"]
            for label in self.http.call("GET", f"{self.api.gmail}/labels").get("labels", [])
        }
        for label in self.plan.labels:
            if label["id"] in self.state["labels"]:
                continue
            real = existing.get(label["name"].lower())
            if real is None:
                created = self.http.call(
                    "POST",
                    f"{self.api.gmail}/labels",
                    {
                        "name": label["name"],
                        "labelListVisibility": "labelShow",
                        "messageListVisibility": "show",
                    },
                )
                real = created["id"]
            self.state["labels"][label["id"]] = real
            self._save()

    def _label_ids(self, world_ids: list[str]) -> list[str]:
        return [
            label if label in SYSTEM_LABELS else self.state["labels"][label] for label in world_ids
        ]

    def _import(self, message: dict[str, Any]) -> None:
        if message["id"] in self.state["messages"]:
            return
        raw = (self.world_dir / "gmail" / "eml" / f"{message['id']}.eml").read_bytes()
        imported = self.http.call(
            "POST",
            f"{self.api.gmail}/messages/import?internalDateSource=dateHeader&neverMarkSpam=true",
            {
                "raw": base64.urlsafe_b64encode(raw).decode().rstrip("="),
                "labelIds": self._label_ids(message["labelIds"]),
            },
        )
        self.state["messages"][message["id"]] = imported["id"]
        self._save()

    # Drive ----------------------------------------------------------------------------------

    def _upload(self, file: dict[str, Any]) -> None:
        if file["file_id"] in self.state["files"]:
            return
        version = file["versions"][0]
        media = (self.world_dir / version["content"]).read_bytes()
        boundary = "seeding" + secrets.token_hex(12)
        metadata = json.dumps({"name": file["name"], "mimeType": file["mimeType"]})
        body = (
            (
                f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                f"{metadata}\r\n"
                f"--{boundary}\r\nContent-Type: {MEDIA_TYPES[file['kind']]}\r\n\r\n"
            ).encode()
            + media
            + f"\r\n--{boundary}--\r\n".encode()
        )
        created = self.http.call(
            "POST",
            f"{self.api.upload}/files?uploadType=multipart",
            data=body,
            content_type=f"multipart/related; boundary={boundary}",
        )
        self.state["files"][file["file_id"]] = created["id"]
        self._save()

    def _drive_step(self, step: dict[str, Any]) -> None:
        change = step["drive"]
        real = self.state["files"][change["file_id"]]
        op = change["op"]
        if op == "edit":
            file = next(f for f in self.plan.files if f["file_id"] == change["file_id"])
            version = file["versions"][int(change["version"]) - 1]
            self.http.call(
                "PATCH",
                f"{self.api.upload}/files/{real}?uploadType=media",
                data=(self.world_dir / version["content"]).read_bytes(),
                content_type=MEDIA_TYPES[file["kind"]],
            )
        elif op in ("trash", "restore"):
            self.http.call("PATCH", f"{self.api.drive}/files/{real}", {"trashed": op == "trash"})
        elif op == "rename":
            self.http.call("PATCH", f"{self.api.drive}/files/{real}", {"name": change["name"]})
        elif op == "delete":
            self.http.call("DELETE", f"{self.api.drive}/files/{real}")
        # unshare / reshare: a second owner is needed (a limitation in the plan)

    def _gmail_step(self, step: dict[str, Any]) -> None:
        change = step["gmail"]
        op = change["op"]
        if op == "add":
            self._import(change["message"])
            return
        if op == "invalidate_history":
            return  # Gmail does this itself (a limitation in the plan)
        real = self.state["messages"][change["message_id"]]
        if op == "delete":  # trash: deleting for good needs full mail access
            self.http.call("POST", f"{self.api.gmail}/messages/{real}/trash")
        else:
            key = "addLabelIds" if op == "label_add" else "removeLabelIds"
            self.http.call(
                "POST",
                f"{self.api.gmail}/messages/{real}/modify",
                {key: self._label_ids(change["label_ids"])},
            )

    # runs -----------------------------------------------------------------------------------

    def seed(self) -> dict[str, int]:
        """The account as it is when the persona connects Gmail and Drive."""
        self.verify_identity()
        self._labels()
        for message in self.plan.initial:
            self._import(message)
        for file in self.plan.files:
            self._upload(file)
        self.state["seeded"] = True
        self._save()
        return {
            "labels": len(self.state["labels"]),
            "messages": len(self.state["messages"]),
            "files": len(self.state["files"]),
        }

    def advance(self, until: datetime) -> int:
        """Replay the Gmail and Drive timeline up to ``until``; returns the steps applied."""
        if not self.state["seeded"]:
            raise SeedingRefusedError("run seed first")
        self.verify_identity()
        steps = [("gmail", s) for s in self.plan.gmail_steps]
        steps += [("drive", s) for s in self.plan.drive_steps]
        steps.sort(
            key=lambda item: (datetime.fromisoformat(item[1]["at"]), item[0], item[1]["seq"])
        )
        applied = 0
        for provider, step in steps:
            key = f"{provider}:{step['seq']}"
            if key in self.state["steps"] or datetime.fromisoformat(step["at"]) > until:
                continue
            if provider == "gmail":
                self._gmail_step(step)
            else:
                self._drive_step(step)
            self.state["steps"].append(key)
            self._save()
            applied += 1
        return applied


def open_seeder(
    world_dir: Path,
    account: str,
    *,
    client_file: Path = DEFAULT_CLIENT,
    allow_list: Path = DEFAULT_ALLOW_LIST,
    state_dir: Path = DEFAULT_STATE_DIR,
    endpoints: Endpoints | None = None,
    open_url: Callable[[str], object] | None = None,
    env: dict[str, str] | None = None,
    dotenv: Path | None = MVP1_DIR / ".env",
) -> Seeder:
    """Run every guard that needs no sign-in, then sign in and return the seeder."""
    plan = make_plan(world_dir)  # synthetic data only (refuses before anything else)
    check_account(load_allow_list(allow_list), account, plan.world_id)
    client = load_client(client_file, env, dotenv)
    token = authorize(client, account, open_url)
    state_path = state_dir / plan.world_id / f"{account.lower()}.json"
    return Seeder(world_dir, plan, Http(token), endpoints or Endpoints(), state_path, account)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m autonoetic_worldgen.seeding",
        description="Load a synthetic world into an allow-listed synthetic Google test account.",
    )
    parser.add_argument("command", choices=["plan", "seed", "advance"])
    parser.add_argument("world_dir", type=Path)
    parser.add_argument("--account", help="the synthetic test account (must be allow-listed)")
    parser.add_argument("--until", help="advance: replay the timeline up to this ISO time")
    parser.add_argument("--client", type=Path, default=DEFAULT_CLIENT)
    parser.add_argument("--allow-list", type=Path, default=DEFAULT_ALLOW_LIST)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    parser.add_argument("--api-base", help="a local mock provider's base URL (tests only)")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    try:
        if args.command == "plan":
            plan = make_plan(args.world_dir)
            print(plan.summary())
            for note in plan.limitations:
                print(f"- not reproduced: {note}")
            return 0
        if not args.account:
            raise SeedingRefusedError("--account is required")
        endpoints = Endpoints.at(args.api_base) if args.api_base else None
        seeder = open_seeder(
            args.world_dir,
            args.account,
            client_file=args.client,
            allow_list=args.allow_list,
            state_dir=args.state_dir,
            endpoints=endpoints,
        )
        if args.command == "seed":
            counts = seeder.seed()
            print(", ".join(f"{v} {k}" for k, v in counts.items()))
        else:
            if not args.until:
                raise SeedingRefusedError("advance needs --until")
            print(f"{seeder.advance(datetime.fromisoformat(args.until))} timeline steps applied")
        return 0
    except SeedingRefusedError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except SeedingError as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
