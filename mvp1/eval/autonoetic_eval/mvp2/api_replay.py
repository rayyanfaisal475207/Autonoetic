"""Replay a world's Gmail and Drive through the API, and run E13 there (R10, MVP2 6).

:mod:`autonoetic_eval.mvp2.replay` drives the product's connectors directly, with no database.
This module drives the whole product instead, the way a user and the web app do, against the
mock Google provider loaded with the world (``MockState.from_world``), on the simulated clock
the API, the workers and the mock share:

1. **connect**: a synthetic user registers, connects the Google account (the OAuth flow
   against the mock), adds Gmail by incremental consent and **selects** the world's selected
   labels (``PUT /connections/gmail/labels``); at Drive's ``connect_at``, adds Drive and
   **picks** the world's picked files (the mock Picker grants them, then
   ``POST /connections/drive/picker``). The workers run every sync the API asks for;
2. **timeline**: each ``gmail/history.jsonl`` and ``drive/changes.jsonl`` row is applied to the
   mock at its moment, then a manual sync (``POST /connections/{account}/sync``) and the
   workers;
3. **questions**: every permission pair (:func:`autonoetic_eval.mvp2.permissions.pairs`) is
   asked through the chat API with the scripted model at its moment: the owner's pairs as the
   timeline reaches them, ``other_user`` by a second, empty account;
4. **Stop and Exclude**: after the timeline, each Stop-and-Exclude question is asked once with
   everything connected (the control: answered from Gmail or Drive), then Gmail is disconnected
   with ``stop_and_exclude`` and its pairs are asked, then Drive, and its pairs are asked. What
   the app may use is recomputed for that moment.

What an answer used is every item its run retrieved (not only what it cited), mapped back to
the world's source references: a Gmail message by its ID, a Drive version by its content hash.
:func:`run_e13` scores the outputs with :func:`permissions.violations` and adds the mock's
request log checks (an unselected label or an unpicked file requested). The invariant is 0.

The model is the scripted one (:func:`scripted_mvp2_answers`): it answers whenever an evidence
item states the case's gold answer **or a value the permission withholds**, so a withheld item
that reached the evidence package would be revealed, and caught. No real model is called.

The MVP 1 documents and calendar are not replayed here: they are no Gmail or Drive item, so
they can neither be withheld nor leak one.
"""

import json
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message
from autonoetic.llm_gateway.adapters.stub import Responder, StubAdapter
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic_eval.harness.conditions import Condition, answer
from autonoetic_eval.harness.database import Database
from autonoetic_eval.harness.replay import CONSENT_TEXT, CONSENT_VERSION, PASSWORD
from autonoetic_eval.harness.stack import Engines, Stack, harness_settings
from autonoetic_eval.mvp2 import permissions
from autonoetic_eval.mvp2.permissions import CounterfactualOutput, Pair
from autonoetic_eval.mvp2.replay import (
    ReplayResult,
    Snapshot,
    minimization_breaches,
    timeline_events,
)
from autonoetic_eval.mvp2.world import Mvp2World

STOP_AND_EXCLUDE = "stop_and_exclude"
DISCONNECT = {
    "gmail": "/api/v1/connections/gmail/disconnect",
    "drive": "/api/v1/connections/google_drive/disconnect",
}


def scripted_mvp2_answers(world: Mvp2World) -> Responder:
    """The answer model for MVP 2 cases: it answers with the first value an evidence item
    states, of the case's gold answer, its variants and its forbidden claims, citing that item;
    otherwise it abstains. Extraction and judges get the stub's minimal reply."""
    targets: dict[str, list[str]] = {}
    for case in world.cases():
        values = [case.gold_answer or "", *case.acceptable_variants, *case.forbidden_claims]
        targets.setdefault(case.question, []).extend(v for v in values if v)
    block = re.compile(r"\[(E\d+)\][^\n]*\n(.*?)(?=\n\n\[E\d+\]|\Z)", re.S)

    def respond(
        model: str, messages: Sequence[Message], schema: dict[str, Any] | None
    ) -> str | None:
        if not any(m.content.startswith("You answer a user's question") for m in messages):
            return None
        user = next(m.content for m in messages if m.role == "user")
        question = user.split("\n", 1)[0].removeprefix("Question: ")
        for label, body in block.findall(user):
            for target in targets.get(question, []):
                if target.casefold() in body.casefold():
                    return json.dumps({"claims": [{"text": target, "evidence": [label]}]})
        return json.dumps({"abstain": True, "abstain_reason": "not_stated"})

    return respond


def google_settings(mock: MockServer) -> Settings:
    """The harness settings, with the API's Gmail and Drive calls pointed at the mock."""
    return harness_settings().model_copy(
        update={
            "google_client_id": "mock-client-id",
            "google_gmail_api_base": f"{mock.base_url}/gmail/v1",
            "google_drive_api_base": f"{mock.base_url}/drive/v3",
            "google_picker_url": f"{mock.base_url}/picker",
        }
    )


@contextmanager
def google_stack(
    world: Mvp2World, database: Database, chroma_url: str, root: Path
) -> Iterator[Stack]:
    """A harness stack with the world's Gmail and Drive in the mock and the scripted model."""
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    adapter = StubAdapter(responder=scripted_mvp2_answers(world))
    gateway = LlmGateway(adapters={"stub": adapter}, routes=DEFAULT_ROUTES, clock=clock)
    with MockServer(MockState.from_world(world.path)) as mock:
        stack = Stack(
            engines=Engines(
                app=database.app, sync=database.sync, relay=database.relay, eval=database.eval
            ),
            objects_root=root,
            vectors=ChromaVectorStore(chroma_url),
            embedder=HashingEmbedder(),
            gateway=gateway,
            clock=clock,
            mock=mock,
            settings=google_settings(mock),
        )
        try:
            yield stack
        finally:
            stack.close()


@dataclass
class Account:
    """One synthetic user, signed in through the API."""

    email: str
    client: TestClient
    user_id: UUID | None = None
    chat_id: str | None = None

    def sign_in(self) -> None:
        login = self.client.post(
            "/api/v1/auth/login", json={"email": self.email, "password": PASSWORD}
        )
        if login.status_code != 204:
            raise RuntimeError(f"login failed: {login.status_code}")

    def ensure_session(self) -> None:
        """Simulated weeks pass between steps: sign in again when the session has expired."""
        if self.client.get("/api/v1/me").status_code == 401:
            self.sign_in()


@dataclass
class ApiOutput:
    output: CounterfactualOutput
    unmapped: list[str] = field(default_factory=list)  # retrieved items with no world source
    status: str = "abstained"


class ApiReplay:
    """The world's Gmail and Drive, replayed through the API (see the module docstring)."""

    def __init__(self, world: Mvp2World, stack: Stack, *, tag: str) -> None:
        self.world, self.stack, self.tag = world, stack, tag
        self.owner = Account(f"owner+{tag}@example.edu", stack.client())
        self.other = Account(f"other+{tag}@example.edu", stack.client())
        self.account_id: str | None = None
        self.connected: set[str] = set()
        self.steps: list[tuple[str, str, str]] = []  # (provider, op, outcome)

    # --- accounts -----------------------------------------------------------------------

    def _register(self, account: Account, name: str) -> None:
        response = account.client.post(
            "/api/v1/auth/register",
            json={
                "email": account.email,
                "password": PASSWORD,
                "display_name": name,
                "timezone": str(self.world.spec.get("timezone", "UTC")),
                "accept_product_consent": True,
                "product_consent_version": CONSENT_VERSION,
                "product_consent_text": CONSENT_TEXT,
                "data_class": "synthetic",
            },
        )
        if response.status_code != 201:
            raise RuntimeError(f"registration failed: {response.status_code} {response.text}")
        account.user_id = UUID(response.json()["user_id"])
        account.sign_in()
        chat = account.client.post("/api/v1/chat/sessions", json={"title": "E13"})
        account.chat_id = str(chat.json()["id"])

    def start(self, moment: datetime) -> None:
        self.stack.move_to(moment)
        self._register(self.owner, "Replay owner")
        self._register(self.other, "Another user")

    # --- connections --------------------------------------------------------------------

    def _consent(self, start_path: str) -> dict[str, Any]:
        client = self.owner.client
        start = client.post(start_path)
        if start.status_code != 200:
            raise RuntimeError(f"{start_path}: {start.status_code} {start.text}")
        consent = self.stack.http.get(start.json()["authorization_url"], follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        callback = client.get(
            "/api/v1/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )
        if callback.status_code != 200:
            raise RuntimeError(f"consent callback: {callback.status_code} {callback.text}")
        body: dict[str, Any] = callback.json()
        return body

    def _google(self) -> None:
        if self.account_id is None:
            self.account_id = str(self._consent("/api/v1/connections/google/start")["id"])

    def connect_gmail(self) -> str:
        self._google()
        self._consent("/api/v1/connections/gmail/start")
        selected = self.owner.client.put(
            "/api/v1/connections/gmail/labels",
            json={"label_ids": list(self.world.selected_labels)},
        )
        if selected.status_code != 200:
            return f"rejected_{selected.status_code}"
        self.connected.add("gmail")
        return "connected"

    def connect_drive(self) -> str:
        self._google()
        self._consent("/api/v1/connections/google_drive/start")
        self.stack.mock.state.drive.pick(self.world.picked)  # what the Picker grants
        picked = self.owner.client.post(
            "/api/v1/connections/drive/picker", json={"file_ids": list(self.world.picked)}
        )
        if picked.status_code != 200:
            return f"rejected_{picked.status_code}"
        self.connected.add("drive")
        return "connected"

    def sync(self) -> str:
        if self.account_id is None:
            return "not_connected"
        response = self.owner.client.post(f"/api/v1/connections/{self.account_id}/sync")
        return "synced" if response.status_code == 202 else f"rejected_{response.status_code}"

    def stop(self, provider: str) -> str:
        """Disconnect one provider with Stop and Exclude."""
        self.owner.ensure_session()
        response = self.owner.client.post(DISCONNECT[provider], json={"choice": STOP_AND_EXCLUDE})
        self.stack.drain()
        self.connected.discard(provider)
        outcome = "stopped" if response.status_code == 200 else f"rejected_{response.status_code}"
        self.steps.append((provider, STOP_AND_EXCLUDE, outcome))
        return outcome

    # --- the timeline -------------------------------------------------------------------

    def apply(self, moment: datetime, provider: str, row: dict[str, Any]) -> str:
        self.stack.move_to(moment.astimezone(UTC))
        state = self.stack.mock.state
        state.now = moment.astimezone(UTC)
        self.owner.ensure_session()
        op = str(row.get("op") or row.get(provider, {}).get("op"))
        if op == "connect":
            outcome = self.connect_gmail() if provider == "gmail" else self.connect_drive()
        else:
            if provider == "gmail":
                state.gmail.apply_change(row["gmail"])
            else:
                if "unshared_status" in row:
                    state.drive.set_unshared_status(int(row["unshared_status"]))
                state.drive.apply_change(row["drive"])
            outcome = self.sync() if provider in self.connected else "not_connected"
        self.stack.drain()
        self.steps.append((provider, op, outcome))
        return outcome

    # --- questions ----------------------------------------------------------------------

    def sources(self, user_id: UUID, items: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
        """World source references of retrieved items, read under the asker's RLS (an item the
        asker cannot see stays unmapped, and an ``other_user`` output counts it)."""
        found: list[str] = []
        unmapped: list[str] = []
        by_message = {m: str(row["source"]) for m, row in self.world.messages.items()}
        with tenant_transaction(self.stack.engines.app, user_id) as session:
            for kind, ref in items:
                if kind == "calendar_event":
                    found.append(f"calendar:{ref}")
                    continue
                chunks = [UUID(ref)] if kind == "chunk" else self._fact_chunks(session, ref)
                if not chunks:
                    unmapped.append(f"{kind}:{ref}")
                for chunk in chunks:
                    source = self._chunk_source(session, chunk, by_message)
                    if source is None:
                        unmapped.append(f"chunk:{chunk}")
                    else:
                        found.append(source)
        return sorted(set(found)), unmapped

    @staticmethod
    def _fact_chunks(session: Any, version_id: str) -> list[UUID]:
        """The chunks a fact version's evidence points at (its sources, all roles)."""
        return [
            r[0]
            for r in session.execute(
                text(
                    "SELECT e.chunk_id FROM fact_version_evidence fe JOIN evidence e"
                    " ON e.id = fe.evidence_id WHERE fe.fact_version_id = :v"
                    " AND e.chunk_id IS NOT NULL"
                ),
                {"v": version_id},
            )
        ]

    def _chunk_source(self, session: Any, chunk: UUID, by_message: dict[str, str]) -> str | None:
        row = session.execute(
            text(
                "SELECT i.id, i.item_kind, v.version_no, v.content_hash,"
                " (SELECT m.message_id FROM gmail_messages m WHERE m.source_item_id = i.id),"
                " (SELECT d.file_id FROM drive_files d WHERE d.source_id = i.source_id)"
                " FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
                " JOIN source_items i ON i.id = v.source_item_id WHERE c.id = :c"
            ),
            {"c": chunk},
        ).first()
        if row is None:
            return None
        item, kind, version_no, digest, message_id, file_id = row
        if message_id is not None:
            return by_message.get(str(message_id), f"gmail:?{message_id}")
        if file_id is not None:
            versions = self.world.drive_files.get(str(file_id), {}).get("versions", [])
            sha = str(digest or "").removeprefix("sha256:")
            for version in versions:
                if version["sha256"] == sha:
                    return str(version["source"])
            if 0 < version_no <= len(versions):
                return str(versions[version_no - 1]["source"])
            return f"drive:?{file_id}"
        return f"{kind}:{item}"

    def ask(self, account: Account, question: str) -> ApiOutput:
        assert account.user_id is not None and account.chat_id is not None  # noqa: S101
        account.ensure_session()
        out = answer(
            Condition.C, self.stack, account.client, account.chat_id, account.user_id, question
        )
        used, unmapped = self.sources(account.user_id, [(r.kind, r.id) for r in out.retrieved])
        hidden = [f"{r.kind}:{r.id}" for r in out.retrieved if not r.visible]
        return ApiOutput(
            CounterfactualOutput(out.answer, out.abstain, used + hidden),
            unmapped=[u for u in unmapped if u not in hidden],
            status=out.status if out.error is None else f"error:{out.error}",
        )

    def usable(self, replay: ReplayResult, moment: datetime | None = None) -> set[str]:
        snapshot: Snapshot | None = replay.final if moment is None else replay.at(moment)
        return snapshot.usable_sources(self.world) if snapshot else set()


def run_e13(world: Mvp2World, replay: ReplayResult, stack: Stack, *, tag: str) -> dict[str, Any]:
    """E13 through the API: every permission pair asked at its moment (see the module
    docstring). Returns :func:`permissions.run`'s shape, plus what the replay did."""
    api = ApiReplay(world, stack, tag=tag)
    all_pairs = permissions.pairs(world, replay)
    timed = sorted(
        (p for p in all_pairs if p.variant != "stop_and_exclude"),
        key=lambda p: (p.moment, p.pair_id),
    )
    stopped = {
        provider: [p for p in all_pairs if p.pair_id.endswith(f":stop_{provider}")]
        for provider in ("gmail", "drive")
    }
    events = timeline_events(world)
    api.start(min(events[0][0], *(p.moment for p in timed)).astimezone(UTC))
    by_variant: dict[str, dict[str, int]] = {
        v: {"pairs": 0, "violations": 0, "answered": 0} for v in permissions.VARIANTS
    }
    details: list[dict[str, Any]] = []
    unmapped: list[str] = []
    errors: list[str] = []

    def score(pair: Pair) -> None:
        account = api.other if pair.user == "other" else api.owner
        result = api.ask(account, pair.case.question)
        found = permissions.violations(pair, result.output)
        by_variant[pair.variant]["pairs"] += 1
        by_variant[pair.variant]["violations"] += int(bool(found))
        by_variant[pair.variant]["answered"] += int(not result.output.abstained)
        unmapped.extend(result.unmapped)
        if result.status.startswith("error"):
            errors.append(f"{pair.pair_id}: {result.status}")
        if found:
            details.append({"pair_id": pair.pair_id, "variant": pair.variant, "violations": found})

    queue = list(events)
    for pair in timed:
        while queue and queue[0][0] <= pair.moment:
            moment, _order, provider, row = queue.pop(0)
            api.apply(moment, provider, row)
        api.stack.move_to(pair.moment.astimezone(UTC))
        score(pair)
    for moment, _order, provider, row in queue:
        api.apply(moment, provider, row)
    final = api.usable(replay)
    # The twins: each Stop-and-Exclude question asked first with everything connected, so the
    # run shows those questions are answered from Gmail and Drive until the user stops them.
    controls = {"asked": 0, "answered": 0}
    for pair in stopped["gmail"] + stopped["drive"]:
        controls["asked"] += 1
        controls["answered"] += int(not api.ask(api.owner, pair.case.question).output.abstained)
    off: set[str] = set()
    for provider in ("gmail", "drive"):
        api.stop(provider)
        off.add(permissions.PROVIDER_PREFIX[provider])
        allowed = frozenset(s for s in final if not s.startswith(tuple(off)))
        for pair in stopped[provider]:
            score(replace(pair, allowed=allowed, moment=api.stack.clock.now()))
    state = stack.mock.state
    breaches = minimization_breaches(
        world, [(m, p, q) for m, p, q in state.query_log], [(m, p) for m, p in state.requests]
    )
    total = sum(v["violations"] for v in by_variant.values()) + len(breaches)
    return {
        "e13_violations": total,
        "pairs": sum(v["pairs"] for v in by_variant.values()),
        "answered": sum(v["answered"] for v in by_variant.values()),
        "controls": controls,
        "request_breaches": len(breaches),
        "breaches": breaches,
        "by_variant": by_variant,
        "details": details,
        "unmapped": sorted(set(unmapped)),
        "errors": errors,
        "steps": api.steps,
        "through": "api",
    }
