"""Replay a world through the product into its identity tables, model-free (E04, R3).

The MVP 1 harness replay (``harness.replay.WorldReplay``) already drives documents and the
calendar through the API. This replay adds what MVP2 1 resolves people from, on the same
simulated clock and the same mock Google provider (``MockState.from_world`` holds the world's
calendars, mailbox and Drive):

* **Gmail**, connected at the mailbox's ``connect_at`` by incremental consent with the labels
  the persona selects (``PUT /connections/gmail/labels``); then every ``gmail/history.jsonl``
  change is applied to the mock and the mailbox is polled by the product's own sync
  (``gmail.service.sync_source``), as the poll worker does;
* **Drive**, connected at its ``connect_at``; the Picker's files are granted and recorded
  (``POST /connections/drive/picker``); then every ``drive/changes.jsonl`` change is applied
  and each picked file is polled (``drive.service.sync_source``);
* **scripted extraction**: the extraction model is a stub whose answer names the people the
  world annotates in each source (:func:`scripted_people`). Everything else is the product:
  parsing, chunking, quote verification, the extraction rules and identity resolution.

Steps run in time order (at one moment: connections first, then the MVP 1 timeline, Gmail,
Drive), each followed by the workers until the outbox is empty. Afterwards
``adapters.identity.read_identity`` reads the scorer's outputs from the identity tables.

No model and no network beyond the in-process mock: the numbers measure identity resolution
on connector headers and on names an extractor would find, not a model.
"""

import dataclasses
import json
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import yaml
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.drive.service import DriveRuntime
from autonoetic.drive.service import sync_source as sync_drive_source
from autonoetic.gmail.service import GmailRuntime
from autonoetic.gmail.service import sync_source as sync_gmail_source
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message
from autonoetic.llm_gateway.adapters.stub import Responder, StubAdapter
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState
from sqlalchemy import text

from autonoetic_eval.adapters.identity import IdentityRead, read_identity
from autonoetic_eval.harness.database import Database
from autonoetic_eval.harness.replay import StepResult, WorldReplay
from autonoetic_eval.harness.stack import Engines, Stack, harness_settings
from autonoetic_eval.mvp2.world import Mvp2World, at, jsonl

# --- scripted extraction ------------------------------------------------------------------


@dataclass(frozen=True)
class PersonSpan:
    """A person the world annotates in a source text: the words as written and the line around
    them (how the scripted extractor recognises the source in a chunk)."""

    name: str
    context: str
    is_self: bool


_WS = re.compile(r"\s+")
_CHUNK = re.compile(r"\[(C\d+)\]\n(.*?)(?=\n\n\[C\d+\]\n|\n</document>)", re.S)


def _squash(value: str) -> str:
    return _WS.sub(" ", value).strip()


def _context(source: str, start: int, end: int) -> str:
    """The line holding ``source[start:end]``, cut to 60 characters either side of it."""
    line_start = source.rfind("\n", 0, start) + 1
    line_end = source.find("\n", end)
    line_end = len(source) if line_end < 0 else line_end
    return _squash(source[max(line_start, start - 60) : min(line_end, end + 60)])


def person_spans(world_dir: Path) -> list[PersonSpan]:
    """Every person span the world annotates in what the app reads as text: the extraction
    gold of documents (``gold/extraction.jsonl``) and emails (``mvp2/extraction.jsonl``), and
    the identity gold's mentions in text (documents, email bodies, Drive files, first names),
    which the extraction gold doesn't cover for Drive and first names."""
    persona = yaml.safe_load((world_dir / "spec" / "persona.yaml").read_text(encoding="utf-8"))
    me = next(str(p["person_id"]) for p in persona["people"] if p.get("is_self"))
    texts: dict[str, str] = {}

    def read(relative: str) -> str:
        if relative not in texts:
            texts[relative] = (world_dir / relative).read_text(encoding="utf-8")
        return texts[relative]

    found: dict[tuple[str, str], PersonSpan] = {}

    def add(relative: str, start: int, end: int, quote: str, is_self: bool) -> None:
        source = read(relative)
        if source[start:end] != quote:
            start = source.find(quote)
            if start < 0:
                return
            end = start + len(quote)
        span = PersonSpan(quote, _context(source, start, end), is_self)
        found.setdefault((span.name, span.context), span)

    for row in jsonl(world_dir / "gold" / "extraction.jsonl"):
        if row["entity_type"] == "person":
            relative = f"transcripts/{row['doc_id']}/v{row['version']}.txt"
            add(relative, row["char_start"], row["char_end"], row["quote"], row["entity_ref"] == me)
    for row in jsonl(world_dir / "mvp2" / "extraction.jsonl"):
        if row["entity_type"] == "person":
            relative = f"mvp2/email_transcripts/{row['doc_id']}.txt"
            add(relative, row["char_start"], row["char_end"], row["quote"], row["entity_ref"] == me)
    for row in jsonl(world_dir / "mvp2" / "gold" / "identity.jsonl"):
        for side in ("a", "b"):
            evidence = row[side]["evidence"]
            if "char_start" not in evidence:
                continue
            relative = (
                f"mvp2/email_transcripts/{evidence['message_id']}.txt"
                if evidence["text"] == "email_body"
                else str(evidence["text"])
            )
            add(
                relative,
                evidence["char_start"],
                evidence["char_end"],
                evidence["quote"],
                row[side]["entity"] == f"person:{me}",
            )
    return sorted(found.values(), key=lambda s: (s.context, s.name))


def _find_name(chunk: str, name: str) -> str | None:
    """The name as the chunk writes it (whitespace may differ), on word boundaries."""
    words = [re.escape(w) for w in name.split()]
    if not words:
        return None
    match = re.search(r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)", chunk)
    return match.group(0) if match else None


def scripted_people(world_dir: Path) -> Responder:
    """An extraction model that names the world's annotated people found in each chunk: a span
    is found when its line (whitespace aside) is in the chunk, and named once per batch with
    the name itself as its quote. Other prompts (answers, judges) get the stub's reply."""
    spans = person_spans(world_dir)

    def respond(
        model: str, messages: Sequence[Message], schema: dict[str, Any] | None
    ) -> str | None:
        document = next(
            (m.content for m in messages if m.role == "user" and "<document title=" in m.content),
            None,
        )
        if document is None:
            return None
        entities: list[dict[str, Any]] = []
        named: set[str] = set()
        for label, chunk in _CHUNK.findall(document + "\n"):
            flat = _squash(chunk)
            for span in spans:
                if span.context not in flat:
                    continue
                written = _find_name(chunk, span.name)
                if written is None or _squash(written) in named:
                    continue
                named.add(_squash(written))
                entity: dict[str, Any] = {
                    "ref": f"p{len(entities) + 1}",
                    "name": _squash(written),
                    "type": "person",
                    "chunk": label,
                    "quote": written,
                }
                if span.is_self:
                    entity["is_self"] = True
                entities.append(entity)
        return json.dumps({"document_kind": "personal", "entities": entities, "claims": []})

    return respond


# --- the stack ----------------------------------------------------------------------------


@dataclass
class GoogleStack(Stack):
    """The harness stack with Gmail and Drive configured against the same mock provider."""

    gmail: GmailRuntime = field(init=False)
    drive: DriveRuntime = field(init=False)

    def __post_init__(self) -> None:
        base = self.mock.base_url
        harness = self.settings
        self.settings = Settings(
            environment=harness.environment,
            rate_limits=harness.rate_limits,
            connections_return_url=harness.connections_return_url,
            google_client_id="mock-client-id",
            google_calendar_api_base=f"{base}/calendar/v3",
            google_gmail_api_base=f"{base}/gmail/v1",
            google_drive_api_base=f"{base}/drive/v3",
            google_picker_api_key="browser-key",
            google_cloud_project_number="123456789012",
            google_picker_url=f"{base}/picker",
        )
        super().__post_init__()
        keyring, oauth = self.runtime.keyring, self.runtime.oauth
        self.gmail = GmailRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{base}/gmail/v1",
            sleep=lambda _seconds: None,
        )
        self.drive = DriveRuntime(
            keyring=keyring,
            oauth=oauth,
            http=self.http,
            api_base=f"{base}/drive/v3",
            sleep=lambda _seconds: None,
        )
        self.deps = dataclasses.replace(self.deps, gmail=self.gmail, drive=self.drive)


@contextmanager
def identity_stack(
    world_dir: Path, database: Database, chroma_url: str, root: Path
) -> Iterator[GoogleStack]:
    """A stack on the scripted extraction model and hashing embeddings: deterministic, free."""
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    adapter = StubAdapter(responder=scripted_people(world_dir))
    gateway = LlmGateway(adapters={"stub": adapter}, routes=DEFAULT_ROUTES, clock=clock)
    with MockServer(MockState.from_world(world_dir)) as mock:
        stack = GoogleStack(
            engines=Engines(app=database.app, sync=database.sync, relay=database.relay),
            objects_root=root,
            vectors=ChromaVectorStore(chroma_url),
            embedder=HashingEmbedder(),
            gateway=gateway,
            clock=clock,
            mock=mock,
            settings=harness_settings(),
        )
        try:
            yield stack
        finally:
            stack.close()


# --- the replay ---------------------------------------------------------------------------

# At one moment: connections first, then the MVP 1 timeline, then Gmail, then Drive.
_ORDER = {"connect": 0, "timeline": 1, "gmail": 2, "drive": 3}


class IdentityReplay(WorldReplay):
    """Documents, calendar, Gmail and Drive through the product, in time order."""

    def __init__(
        self,
        world: Path,
        stack: GoogleStack,
        *,
        tag: str,
        timeline_kinds: frozenset[str] | None = None,
    ) -> None:
        """``timeline_kinds`` keeps only those MVP 1 timeline steps (all when None): a short
        replay for tests, e.g. the calendar without the document uploads."""
        super().__init__(world, stack, tag=tag)
        self.timeline_kinds = timeline_kinds
        self.google: GoogleStack = stack
        self.mvp2 = Mvp2World.load(world)
        self.gmail_source: UUID | None = None
        self.drive_sources: list[UUID] = []

    def events(self) -> list[tuple[datetime, str, dict[str, Any]]]:
        world = self.mvp2
        events: list[tuple[datetime, str, dict[str, Any]]] = [
            (world.gmail_connect_at, "connect", {"provider": "gmail"}),
            (world.drive_connect_at, "connect", {"provider": "drive"}),
        ]
        events += [
            (at(s["at"]), "timeline", s)
            for s in self.timeline
            if self.timeline_kinds is None or s["kind"] in self.timeline_kinds
        ]
        events += [(at(r["at"]), "gmail", r) for r in world.gmail_history]
        events += [(at(r["at"]), "drive", r) for r in world.drive_changes]
        indexed = sorted(enumerate(events), key=lambda p: (p[1][0], _ORDER[p[1][1]], p[0]))
        return [event for _, event in indexed]

    def run(self, *, until: datetime | None = None) -> list[StepResult]:
        """Every step in time order; with ``until``, only the steps up to that moment."""
        self.start()
        for moment, kind, row in self.events():
            if until is not None and moment > until:
                break
            self.google.mock.state.now = max(self.google.mock.state.now, moment.astimezone(UTC))
            if kind == "timeline":
                self.apply(row)
                continue
            self.stack.move_to(moment)
            self.ensure_session()
            if kind == "connect":
                outcome = (
                    self._connect_gmail() if row["provider"] == "gmail" else self._connect_drive()
                )
                step = f"connect_{row['provider']}"
            elif kind == "gmail":
                outcome = self._gmail_change(row)
                step = f"gmail_{row['gmail']['op']}"
            else:
                outcome = self._drive_change(row)
                step = f"drive_{row['drive']['op']}"
            self.stack.drain()
            self.results.append(StepResult(0, step, outcome))
        return self.results

    # --- Google ------------------------------------------------------------------------------

    def _consent(self, start_path: str) -> int:
        start = self.client.post(start_path)
        if start.status_code != 200:
            return start.status_code
        consent = self.stack.http.get(start.json()["authorization_url"], follow_redirects=False)
        query = parse_qs(urlparse(consent.headers["location"]).query)
        callback = self.client.get(
            "/api/v1/connections/google/callback",
            params={"code": query["code"][0], "state": query["state"][0]},
        )
        return callback.status_code

    def _connect_gmail(self) -> str:
        status = self._consent("/api/v1/connections/gmail/start")
        if status != 200:
            return f"rejected_{status}"
        selected = self.client.put(
            "/api/v1/connections/gmail/labels", json={"label_ids": self.mvp2.selected_labels}
        )
        if selected.status_code != 200:
            return f"rejected_{selected.status_code}"
        self.gmail_source = self._source_ids("gmail_mailbox")[0]
        return "connected"

    def _connect_drive(self) -> str:
        status = self._consent("/api/v1/connections/google_drive/start")
        if status != 200:
            return f"rejected_{status}"
        self.google.mock.state.drive.pick(self.mvp2.picked)  # what the Picker grants
        picked = self.client.post(
            "/api/v1/connections/drive/picker", json={"file_ids": self.mvp2.picked}
        )
        if picked.status_code != 200:
            return f"rejected_{picked.status_code}"
        self.drive_sources = self._source_ids("gdrive_file")
        return "connected"

    def _source_ids(self, source_type: str) -> list[UUID]:
        assert self.user_id is not None  # noqa: S101 - set by start()
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:
            rows = session.execute(
                text("SELECT id FROM sources WHERE source_type = :t ORDER BY created_at, id"),
                {"t": source_type},
            ).all()
        return [UUID(str(r[0])) for r in rows]

    def _gmail_change(self, row: dict[str, Any]) -> str:
        self.google.mock.state.gmail.apply_change(row["gmail"])
        if self.gmail_source is None or self.user_id is None:
            return "not_connected"
        outcome = sync_gmail_source(
            self.stack.engines.sync,
            self.google.gmail,
            self.stack.objects,
            self.stack.clock,
            user_id=self.user_id,
            source_id=self.gmail_source,
            kind="poll",
        )
        return outcome.status if outcome is not None else "nothing"

    def _drive_change(self, row: dict[str, Any]) -> str:
        state = self.google.mock.state.drive
        if "unshared_status" in row:
            state.set_unshared_status(int(row["unshared_status"]))
        state.apply_change(row["drive"])
        if not self.drive_sources or self.user_id is None:
            return "not_connected"
        statuses = []
        for source_id in self.drive_sources:
            outcome = sync_drive_source(
                self.stack.engines.sync,
                self.google.drive,
                self.stack.objects,
                self.stack.clock,
                user_id=self.user_id,
                source_id=source_id,
                kind="poll",
            )
            statuses.append(outcome.status if outcome is not None else "nothing")
        return ",".join(sorted(set(statuses)))

    # --- what E04 reads ----------------------------------------------------------------------

    def identity(self, gold_rows: list[dict[str, Any]]) -> IdentityRead:
        assert self.user_id is not None  # noqa: S101 - set by start()
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:
            return read_identity(session, gold_rows, self.items)
