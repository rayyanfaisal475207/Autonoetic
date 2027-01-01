"""Replay a generated world's timeline through the real API with a simulated clock.

A fresh synthetic user is registered for each replay (its email gets a tag, so replays never
collide). Each step runs at its own simulated time, through the same routes the web app uses,
and the workers then run until the outbox is empty:

* ``upload`` / ``replace`` / ``delete``: the document routes with the world's rendered file;
* ``connect_calendar``: the Google OAuth flow against the mock provider, then the calendars the
  world marks as selected;
* ``calendar_change``: the change is applied in the mock provider, then a manual sync;
* ``correct``: the correction route, on the fact whose current value is one the ledger states
  for that fact (with the stub model there are no facts, so this is recorded as ``no_fact``);
* ``goal_change``: not applicable in MVP 1 (goals are proposals only).

``digest()`` summarises the resulting state without IDs, emails or wall-clock times, so two
replays of the same world on the same configuration give the same digest.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import yaml
from autonoetic.db.engine import tenant_transaction
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic_eval.harness.stack import Stack

PASSWORD = "replay-Passphrase-2026!"  # noqa: S105 - a synthetic test user's password


def consent_version(client: TestClient) -> str:
    """The current product terms version, as the server holds it (REQ-4.1-01): registering with
    any other version is refused, so a replay never pins one."""
    response = client.get("/api/v1/terms/product")
    response.raise_for_status()
    return str(response.json()["version"])


MIME = {
    "pdf": "application/pdf",
    "txt": "text/plain",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@dataclass(frozen=True)
class StepResult:
    step: int
    kind: str
    outcome: str


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


class WorldReplay:
    def __init__(self, world: Path, stack: Stack, *, tag: str) -> None:
        self.world, self.stack, self.tag = world, stack, tag
        self.spec = yaml.safe_load((world / "spec" / "world.yaml").read_text(encoding="utf-8"))
        persona = yaml.safe_load((world / "spec" / "persona.yaml").read_text(encoding="utf-8"))
        self.me = next(p for p in persona["people"] if p.get("is_self"))
        self.timeline = _jsonl(world / "timeline" / "events.jsonl")
        self.changes = {c["change_id"]: c for c in _jsonl(world / "calendar" / "changes.jsonl")}
        self.selection: dict[str, bool] = json.loads(
            (world / "calendar" / "selection.json").read_text(encoding="utf-8")
        )
        self.ledger = {
            f["fact_id"]: f for f in _jsonl(world / "ledger" / "ledger.jsonl") if "fact_id" in f
        }
        self.items: dict[str, UUID] = {}  # world doc_id -> source item
        self.account_id: str | None = None
        self.user_id: UUID | None = None
        self.deletion_requests: list[str] = []
        self.results: list[StepResult] = []
        self.client: TestClient = stack.client()

    @property
    def world_id(self) -> str:
        return str(self.spec["world_id"])

    @property
    def email(self) -> str:
        local, domain = str(self.me["email"]).split("@", 1)
        return f"{local}+{self.tag}@{domain}"

    # --- setup ------------------------------------------------------------------------------------

    def start(self) -> UUID:
        first = datetime.fromisoformat(self.timeline[0]["at"])
        self.stack.move_to(first)
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": self.email,
                "password": PASSWORD,
                "display_name": self.me["name"],
                "timezone": self.spec["timezone"],
                "accept_product_consent": True,
                "product_consent_version": consent_version(self.client),
                "data_class": "synthetic",
            },
        )
        if response.status_code != 201:
            raise RuntimeError(f"registration failed: {response.status_code} {response.text}")
        self.user_id = UUID(response.json()["user_id"])
        self._sign_in()
        return self.user_id

    def _sign_in(self) -> None:
        login = self.client.post(
            "/api/v1/auth/login", json={"email": self.email, "password": PASSWORD}
        )
        if login.status_code != 204:
            raise RuntimeError(f"login failed: {login.status_code}")

    def ensure_session(self) -> None:
        """Simulated weeks pass between steps: sign in again when the session has expired,
        as a returning user would."""
        if self.client.get("/api/v1/me").status_code == 401:
            self._sign_in()

    # --- steps ----------------------------------------------------------------------------

    def apply(self, step: dict[str, Any]) -> StepResult:
        self.stack.move_to(datetime.fromisoformat(step["at"]))
        self.ensure_session()
        handler = getattr(self, f"_{step['kind']}", None)
        outcome = handler(step) if handler else "not_applicable"
        self.stack.drain()
        result = StepResult(int(step["step"]), str(step["kind"]), outcome)
        self.results.append(result)
        return result

    def _file(self, doc_id: str, version: int) -> tuple[str, bytes, str]:
        meta = json.loads(
            (self.world / "documents" / doc_id / "meta.json").read_text(encoding="utf-8")
        )
        name = next(v["file_name"] for v in meta["versions"] if v["version"] == version)
        ext = meta["format"]
        data = (self.world / "documents" / doc_id / f"v{version}.{ext}").read_bytes()
        return name, data, MIME[ext]

    def _upload(self, step: dict[str, Any]) -> str:
        name, data, mime = self._file(step["doc_id"], int(step["version"]))
        response = self.client.post("/api/v1/documents", files={"file": (name, data, mime)})
        if response.status_code != 201:
            return f"rejected_{response.status_code}"
        self.items[step["doc_id"]] = UUID(response.json()["item_id"])
        return "uploaded"

    def _replace(self, step: dict[str, Any]) -> str:
        item = self.items.get(step["doc_id"])
        if item is None:
            return "unknown_document"
        name, data, mime = self._file(step["doc_id"], int(step["version"]))
        response = self.client.post(
            f"/api/v1/documents/{item}/versions", files={"file": (name, data, mime)}
        )
        return "replaced" if response.status_code == 201 else f"rejected_{response.status_code}"

    def _delete(self, step: dict[str, Any]) -> str:
        item = self.items.get(step["doc_id"])
        if item is None:
            return "unknown_document"
        response = self.client.delete(f"/api/v1/documents/{item}")
        if response.status_code != 202:
            return f"rejected_{response.status_code}"
        self.deletion_requests.append(str(response.json()["deletion_request_id"]))
        return "deleted"

    def _connect_calendar(self, step: dict[str, Any]) -> str:
        start = self.client.post("/api/v1/connections/google/start")
        if start.status_code != 200:
            return f"rejected_{start.status_code}"
        consent = self.stack.http.get(start.json()["authorization_url"], follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        callback = self.client.get(
            "/api/v1/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )
        if callback.status_code != 200:
            return f"rejected_{callback.status_code}"
        self.account_id = str(callback.json()["id"])
        chosen = sorted(c for c, selected in self.selection.items() if selected)
        selected = self.client.put(
            f"/api/v1/connections/{self.account_id}/calendars", json={"calendar_ids": chosen}
        )
        return "connected" if selected.status_code == 200 else f"rejected_{selected.status_code}"

    def _calendar_change(self, step: dict[str, Any]) -> str:
        change = self.changes[step["calendar_change"]]
        self.stack.mock.state.apply_change(str(change["calendar_id"]), dict(change["event"]))
        if self.account_id is None:
            return "not_connected"
        sync = self.client.post(f"/api/v1/connections/{self.account_id}/sync")
        return "synced" if sync.status_code == 202 else f"rejected_{sync.status_code}"

    def _correct(self, step: dict[str, Any]) -> str:
        fact = self.ledger.get(str(step.get("fact_id")))
        if fact is None:
            return "unknown_fact"
        stated = {s["display"] for s in fact["statements"]}
        listing = self.client.get("/api/v1/memory/facts")
        if listing.status_code != 200:
            return f"rejected_{listing.status_code}"
        for candidate in listing.json():
            current = [v for v in candidate["versions"] if v["claim_status"] == "current"]
            if current and current[0]["value_display"] in stated:
                response = self.client.post(
                    f"/api/v1/memory/facts/{candidate['id']}/corrections",
                    json={"value": step["corrected_value"], "note": "world timeline correction"},
                )
                return (
                    "corrected"
                    if response.status_code == 200
                    else f"rejected_{response.status_code}"
                )
        return "no_fact"

    # --- state ----------------------------------------------------------------------------

    def deletion_residue(self) -> dict[str, Any]:
        """E12 over this replay's deletions: every request completed with zero residue."""
        total, completed = 0, 0
        for request_id in self.deletion_requests:
            body = self.client.get(f"/api/v1/deletions/{request_id}").json()
            completed += int(body["status"] == "completed")
            total += sum(int(v) for v in body.get("residue", {}).values())
        return {"requests": len(self.deletion_requests), "completed": completed, "residue": total}

    def delete_every_source(self) -> dict[str, Any]:
        """Source-scope deletion (REQ-4.21-01): delete every one of the user's sources' data
        ("delete this source's data"), then E12 over those requests. ``residue`` and
        ``items_left`` (the sources' items still in PostgreSQL, counted apart from the
        coordinator's own report) must be 0. Run after the timeline: it empties the user."""
        assert self.user_id is not None  # noqa: S101
        self.ensure_session()
        requests: list[str] = []
        sources = self.client.get("/api/v1/sources").json()
        for source in sources:
            response = self.client.post(f"/api/v1/sources/{source['id']}/deletion")
            if response.status_code != 202:
                raise RuntimeError(f"source deletion refused: {response.status_code}")
            requests.append(str(response.json()["id"]))
        self.stack.drain()
        total = completed = items = 0
        for request_id in requests:
            body = self.client.get(f"/api/v1/deletions/{request_id}").json()
            completed += int(body["status"] == "completed")
            total += sum(int(v) for v in body.get("residue", {}).values())
            items += int(body.get("items") or 0)
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:
            left = session.execute(text("SELECT count(*) FROM source_items")).scalar_one()
        return {
            "sources": len(requests),
            "completed": completed,
            "items": items,
            "residue": total,
            "items_left": int(left),
        }

    def digest(self) -> str:
        assert self.user_id is not None  # noqa: S101
        names = {item: doc for doc, item in self.items.items()}
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:
            documents = sorted(
                (names.get(r[0], "?"), r[1], r[2], r[3], r[4], r[5])
                for r in session.execute(
                    text(
                        "SELECT i.id, i.status, v.version_no, v.content_hash, v.parse_status,"
                        " (SELECT string_agg(c.text_hash, ',' ORDER BY c.ordinal) FROM chunks c"
                        "  WHERE c.document_version_id = v.id)"
                        " FROM source_items i JOIN document_versions v ON v.source_item_id = i.id"
                        " WHERE i.item_kind = 'upload'"
                    )
                )
            )
            facts = sorted(
                tuple(str(x) for x in r)
                for r in session.execute(
                    text(
                        "SELECT f.predicate, coalesce(f.qualifier_key, ''),"
                        " coalesce(v.value_display, ''),"
                        " v.claim_status, v.selection_reason_code FROM facts f"
                        " JOIN fact_versions v ON v.fact_id = f.id"
                    )
                )
            )
            events = sorted(
                tuple(str(x) for x in r)
                for r in session.execute(
                    text(
                        "SELECT provider_event_id, status, coalesce(title, ''),"
                        " coalesce(start_at::text, start_date::text, '') FROM calendar_events"
                    )
                )
            )
            runs = sorted(
                tuple(str(x) for x in r)
                for r in session.execute(
                    text("SELECT status, count(*) FROM extraction_runs GROUP BY status")
                )
            )
        state = {
            "world": self.world_id,
            "steps": [(r.step, r.kind, r.outcome) for r in self.results],
            "documents": documents,
            "facts": facts,
            "calendar_events": events,
            "extraction_runs": runs,
            "deletions": self.deletion_residue(),
        }
        raw = json.dumps(state, sort_keys=True, default=str)
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()
