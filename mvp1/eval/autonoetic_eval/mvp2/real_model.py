"""Z4: MVP 2 targets measured with the real model, on what the product itself stored.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model \\
        WORLD_DIR [WORLD_DIR ...] --server <owner URL> --chroma-url <URL> \\
        --cache-dir <dir outside git> --parts e11,commitments --out-dir eval/reports/<run>

Each world is replayed through the product the way a user and the web app drive it, with R10's
replay (:class:`autonoetic_eval.mvp2.identity_replay.IdentityReplay`): documents and the
calendar through the API, Gmail and Drive through the product's connectors against the mock
Google provider loaded with the world, on one simulated clock, each step followed by the
workers. Unlike R10's run, **extraction is the real model** (the settings' ``extraction``
route, with the settings' extraction options) and so are the **embeddings**. The extraction
route's calls and the embeddings go through :mod:`model_cache`, so a later part replays the
same world without extracting it again; brief, answer and judge calls always reach the model.

A ``correct`` step of the world's timeline is the user correcting the stored fact that stands
for the world fact (below), as the correction route makes it.

The product's own IDs are placed in the world with :mod:`places`: a stored fact stands for the
world fact most of its supporting evidence states; a stored commitment for the world commitment
its evidence states. A stored fact version's value is the world statement its evidence states
when the two agree (same source, the statement's span inside the evidence, the same value: the
same date for a date), else the stored text, which then matches no gold value.

Parts (``--parts``):

* ``e11`` (MVP2 2): at each gold conflict's moment, the stored fact that stands for the gold
  fact (the one holding most of the gold's values, then one with a conflict group, then the
  most versions): whether it has a conflict group, its current value (none while disputed),
  the reason of the latest decided group and every value still live, read as
  :meth:`conflict_replay.Replay.observe` reads them. After the world, every other stored fact
  with a conflict group is a false detection. :func:`conflict_replay.summary` scores it next
  to "newest wins", also without the calendar conflicts (the calendar sync extracts no facts);
* ``commitments`` (MVP2 7): every stored commitment at the end, its owner as a world person
  with R7's ``uncertain`` flag (``commitments.owner.OWNER_CONFIDENCE_MIN``), its due date:
  :mod:`autonoetic_eval.scorers.commitments`.

Each run writes ``results.json`` (scores, outputs, diagnostics) and prints one line per step.
"""

import argparse
import json
import os
import re
import sys
import tempfile
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic.clock import SimulatedClock
from autonoetic.commitments.owner import OWNER_CONFIDENCE_MIN
from autonoetic.config import get_settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.llm_gateway import LlmGateway
from autonoetic.llm_gateway.factory import build_adapters, build_routes, hosted_prices
from autonoetic.llm_gateway.gateway import ModelRoute
from autonoetic.llm_gateway.policy import ProviderPolicy, SpendCap
from autonoetic.llm_gateway.sinks import DatabaseAuditSink
from autonoetic.llm_gateway.types import CallRecord
from autonoetic.projection.embeddings import embedder_from
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic_eval.adapters import brief as brief_adapter
from autonoetic_eval.adapters import graph as graph_adapter
from autonoetic_eval.adapters import rerank as rerank_adapter
from autonoetic_eval.adapters.refs import DbRefs
from autonoetic_eval.harness.conditions import RunCondition, answer, flags_for
from autonoetic_eval.harness.database import Database, fresh_database
from autonoetic_eval.harness.replay import StepResult
from autonoetic_eval.harness.runner import percentile
from autonoetic_eval.harness.scoring import aggregate
from autonoetic_eval.harness.stack import Engines, harness_settings
from autonoetic_eval.mvp2 import conflict_replay, real_injection
from autonoetic_eval.mvp2.conflict_replay import Statement, statements
from autonoetic_eval.mvp2.graph_parity import graph_parity
from autonoetic_eval.mvp2.identity_replay import GoogleStack, IdentityReplay
from autonoetic_eval.mvp2.model_cache import (
    CachedAdapter,
    CachedEmbedder,
    RecordingAdapter,
    Retrying,
)
from autonoetic_eval.mvp2.places import Place, WorldPlaces
from autonoetic_eval.mvp2.real_answers import Placer, gold_spans
from autonoetic_eval.mvp2.real_answers import score_case as score_answer
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.mvp2_relations import Registry
from autonoetic_eval.scorers import brief as brief_scorer
from autonoetic_eval.scorers import commitments as commitment_scorer
from autonoetic_eval.scorers import (
    conflicts,
    forgetting,
    identity,
    longitudinal,
    norm,
    rerank,
)
from autonoetic_eval.scorers import graph as graph_scorer

PARTS = (
    "e11",
    "commitments",
    "briefs",
    "answers",
    "identity",
    "graph",
    "graph_parity",
    "feedback",
    "injection",
)
ASK = ("cases", "forgetting", "longitudinal", "rerank")
# The conditions each question set is asked under, of those a run names: the cases under every
# condition (E06 compares C with B, B′ and C−graph); the forgetting and longitudinal sets under
# C and its ablations (E09, E10); the reranking pairs under C only (E15's baseline).
SET_CONDITIONS: dict[str, tuple[str, ...]] = {
    "cases": ("A", "B", "B_prime", "C", "C-graph", "C-temporal"),
    "forgetting": ("C", "C-graph", "C-temporal"),
    "longitudinal": ("C", "C-graph", "C-temporal"),
    "rerank": ("C",),
}
BASE = "base"
CACHED_ROUTES = ("extraction",)
# Routes written to AUTONOETIC_EVAL_RECORD_DIR when it is set: what the model was asked and
# what it answered, to read why. Never replayed.
RECORDED_ROUTES = ("answer", "judge")
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ](\d{2}:\d{2}))?")


# --- the stack ----------------------------------------------------------------------------


@dataclass
class Calls:
    """Every model call of a run, by route (no content)."""

    records: list[CallRecord] = field(default_factory=list)

    def record(self, record: CallRecord) -> None:
        self.records.append(record)

    def summary(self) -> dict[str, Any]:
        by_route: dict[str, list[CallRecord]] = defaultdict(list)
        for r in self.records:
            by_route[r.route].append(r)
        return {
            route: {
                "calls": len(rows),
                "failed": sum(1 for r in rows if r.outcome != "ok"),
                "latency_ms_total": round(sum(r.latency_ms or 0 for r in rows)),
            }
            for route, rows in sorted(by_route.items())
        }


@dataclass
class RealModel:
    """The real-model pieces of a stack: the gateway, the caches and the call log."""

    gateway: LlmGateway
    cached: dict[str, CachedAdapter]
    embedder: CachedEmbedder
    calls: Calls
    retrying: dict[str, Retrying]

    def cache_stats(self) -> dict[str, Any]:
        return {
            "routes": {k: {"hits": a.hits, "misses": a.misses} for k, a in self.cached.items()},
            "embeddings": self.embedder.stats(),
            "provider_retries": {k: a.retries for k, a in self.retrying.items()},
        }


def real_model(
    cache_dir: Path, world_id: str, clock: SimulatedClock, database: Database
) -> RealModel:
    """The settings' gateway and embedder, with the extraction route and embeddings cached
    per world under ``cache_dir``."""
    settings = get_settings()
    base = build_adapters(settings)
    retrying = {name: Retrying(adapter) for name, adapter in base.items() if name != "stub"}
    adapters: dict[str, Any] = {**base, **retrying}
    routes = build_routes(settings)
    cached: dict[str, CachedAdapter] = {}
    for name in CACHED_ROUTES:
        route = routes[name]
        if route.adapter == "stub":
            raise SystemExit(f"route {name!r} is the stub: run with the real model's settings")
        adapter = CachedAdapter(
            adapters[route.adapter],
            cache_dir / world_id / f"{name}.jsonl",
            name=f"cached-{name}",
        )
        adapters[adapter.name] = adapter
        routes[name] = ModelRoute(adapter.name, route.model, route.params)
        cached[name] = adapter
    record_dir = os.environ.get("AUTONOETIC_EVAL_RECORD_DIR")
    if record_dir:
        for name in RECORDED_ROUTES:
            route = routes[name]
            recorder = RecordingAdapter(
                adapters[route.adapter],
                Path(record_dir) / world_id / f"{name}.jsonl",
                name=f"recorded-{name}",
            )
            adapters[recorder.name] = recorder
            routes[name] = ModelRoute(recorder.name, route.model, route.params)
    calls = Calls()
    gateway = LlmGateway(
        adapters=adapters,
        routes=routes,
        clock=clock,
        policy=ProviderPolicy(hosted_enabled=settings.llm_hosted_enabled),
        spend_cap=SpendCap(settings.llm_hosted_spend_cap_usd, hosted_prices(settings)),
        usage=calls,
        audit=DatabaseAuditSink(database.app),
    )
    embedder = CachedEmbedder(embedder_from(settings), cache_dir / world_id / "embeddings.jsonl")
    return RealModel(gateway, cached, embedder, calls, retrying)


@contextmanager
def real_stack(
    world_dir: Path, database: Database, chroma_url: str, root: Path, cache_dir: Path
) -> Iterator[tuple[GoogleStack, RealModel]]:
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    world = Mvp2World.load(world_dir)
    model = real_model(cache_dir, world.world_id, clock, database)
    with MockServer(MockState.from_world(world_dir)) as mock:
        stack = GoogleStack(
            engines=Engines(app=database.app, sync=database.sync, relay=database.relay),
            objects_root=root,
            vectors=ChromaVectorStore(chroma_url),
            embedder=model.embedder,
            gateway=model.gateway,
            clock=clock,
            mock=mock,
            settings=harness_settings(),
        )
        try:
            yield stack, model
        finally:
            stack.close()


# --- placing what the product stored ------------------------------------------------------


def _iso(value: object) -> tuple[str, str | None] | None:
    """The first ISO date in a value (and its HH:MM, if any)."""
    found = _ISO.search(json.dumps(value) if not isinstance(value, str) else value)
    return (found.group(0)[:10], found.group(1)) if found else None


def agrees(statement: Statement, value: object, display: str | None) -> bool:
    """A stored value says what the world statement says: the same date (and time, when both
    have one) for a date, else the one's words inside the other's."""
    said = _iso(statement.value) if isinstance(statement.value, str) else None
    if said is not None:
        stored = _iso(value) or (_iso(display) if display else None)
        if stored is None:
            return False
        return stored[0] == said[0] and (
            stored[1] is None or said[1] is None or stored[1] == said[1]
        )
    shown, stated = norm(display or ""), norm(statement.display)
    return bool(shown) and bool(stated) and (stated in shown or shown in stated)


@dataclass
class StoredVersion:
    id: UUID
    fact_id: UUID
    value: Any
    display: str | None
    places: list[Place]


class Reader:
    """Reads the replay user's tables and places them in the world (see the module
    docstring). Evidence places are kept, since evidence never changes."""

    def __init__(self, world: Mvp2World, documents: dict[str, UUID]) -> None:
        self.world = world
        self.places = WorldPlaces(world)
        self._uploaded = documents  # the replay's live doc_id → item map
        self.by_fact: dict[str, list[Statement]] = defaultdict(list)
        for s in statements(world):
            self.by_fact[s.fact_id].append(s)
        self._placed: dict[UUID, Place | None] = {}

    @property
    def documents(self) -> dict[UUID, str]:
        """Stored item → world doc_id of every document uploaded so far."""
        return {item: doc for doc, item in self._uploaded.items()}

    def _item(
        self, item_id: UUID, kind: str, provider_item_id: str | None
    ) -> tuple[str, str] | None:
        if item_id in self.documents:
            return "document", self.documents[item_id]
        if provider_item_id is None:
            return None
        if kind == "gmail":
            return "gmail", provider_item_id
        if kind == "drive":
            return "drive", provider_item_id
        return None

    def evidence_places(
        self, session: Session, evidence_ids: list[UUID]
    ) -> dict[UUID, Place | None]:
        wanted = [e for e in evidence_ids if e not in self._placed]
        if wanted:
            rows = session.execute(
                text(
                    "SELECT e.id, e.source_item_id, e.span_start, e.span_end, e.doc_start, c.text,"
                    " v.version_no, i.provider_item_id, s.source_type FROM evidence e"
                    " JOIN chunks c ON c.id = e.chunk_id"
                    " JOIN document_versions v ON v.id = e.document_version_id"
                    " JOIN source_items i ON i.id = e.source_item_id"
                    " JOIN sources s ON s.id = i.source_id WHERE e.id = ANY(:ids)"
                ),
                {"ids": wanted},
            ).all()
            for row in rows:
                kind = {"gmail_mailbox": "gmail", "gdrive_file": "drive"}.get(str(row[8]), "")
                item = self._item(row[1], kind, row[7])
                excerpt = str(row[5] or "")[int(row[2]) : int(row[3])]
                self._placed[row[0]] = (
                    self.places.place(item, int(row[6]), excerpt, int(row[4])) if item else None
                )
            for e in wanted:
                self._placed.setdefault(e, None)
        return {e: self._placed[e] for e in evidence_ids}

    def world_source(self, session: Session, item_id: UUID, version_no: int | None) -> str | None:
        """The world reference of a stored item (and version): ``<doc>@<v>``,
        ``gmail:<thread>/<m>``, ``drive:<file>@<v>`` or ``calendar:<event>``."""
        if item_id in self.documents:
            doc = self.documents[item_id]
            return f"{doc}@{version_no}" if version_no is not None else doc
        row = session.execute(
            text(
                "SELECT i.provider_item_id, s.source_type FROM source_items i"
                " JOIN sources s ON s.id = i.source_id WHERE i.id = :i"
            ),
            {"i": item_id},
        ).first()
        if row is None or row[0] is None:
            return None
        provider, kind = str(row[0]), str(row[1])
        if kind == "gmail_mailbox":
            message = self.world.messages.get(provider.split("/", 1)[0])
            return str(message["source"]) if message else None
        if kind == "gdrive_file":
            sources = self.places.item_sources.get(("drive", provider), [])
            exact = [x for x in sources if x.endswith(f"@{version_no}")]
            chosen = exact or sources[-1:]
            return chosen[0] if chosen else None
        event = session.execute(
            text("SELECT provider_event_id FROM calendar_events WHERE source_item_id = :i"),
            {"i": item_id},
        ).scalar()
        return f"calendar:{event}" if event else None

    def versions(self, session: Session, fact_ids: list[UUID] | None = None) -> list[StoredVersion]:
        query = (
            "SELECT v.id, v.fact_id, v.value, v.value_display, array_agg(fe.evidence_id)"
            " FROM fact_versions v JOIN fact_version_evidence fe"
            " ON fe.fact_version_id = v.id AND fe.role = 'supports'"
        )
        params: dict[str, Any] = {}
        if fact_ids is not None:
            query += " WHERE v.fact_id = ANY(:f)"
            params["f"] = fact_ids
        query += " GROUP BY v.id, v.fact_id, v.value, v.value_display"
        rows = session.execute(text(query), params).all()
        evidence = [e for row in rows for e in row[4]]
        placed = self.evidence_places(session, evidence)
        return [
            StoredVersion(
                row[0], row[1], row[2], row[3], [p for e in row[4] if (p := placed[e]) is not None]
            )
            for row in rows
        ]

    def world_facts(self, version: StoredVersion) -> Counter[str]:
        found: Counter[str] = Counter()
        for place in version.places:
            found.update(self.places.facts_at(place))
        return found

    def value_facts(self, version: StoredVersion) -> Counter[str]:
        """The world facts at the version's evidence whose statement there agrees with its
        value; all of them when none does. One line often states several facts ("Midterm
        (25%), Saturday 14 March"): every fact extracted from it has that line as evidence,
        and only its value says which of the line's facts it is."""
        found = self.world_facts(version)
        agreeing = Counter(
            {fact: n for fact, n in found.items() if self.world_statement(fact, version)}
        )
        return agreeing or found

    def fact_map(self, session: Session) -> tuple[dict[UUID, str], list[StoredVersion]]:
        """Stored fact → the world fact most of its versions' evidence states with the version's
        value (``value_facts``)."""
        versions = self.versions(session)
        votes: dict[UUID, Counter[str]] = defaultdict(Counter)
        for v in versions:
            votes[v.fact_id].update(self.value_facts(v))
        mapped = {
            fact: sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            for fact, counter in votes.items()
            if counter
        }
        return mapped, versions

    def world_statement(self, world_fact: str, version: StoredVersion) -> str | None:
        """The world statement of ``world_fact`` a stored version states, if any."""
        for place in version.places:
            if world_fact not in self.places.facts_at(place):
                continue
            for statement in self.by_fact.get(world_fact, []):
                if place.source in statement.stated_in and agrees(
                    statement, version.value, version.display
                ):
                    return str(statement.display)
        return None

    def world_value(self, world_fact: str, version: StoredVersion) -> str:
        """The world statement a stored version states, else its own text."""
        stated = self.world_statement(world_fact, version)
        return stated if stated is not None else version.display or ""


def fact_to_correct(
    world_fact: str,
    mapped: dict[UUID, str],
    versions: list[StoredVersion],
    states_it: Callable[[StoredVersion], bool],
) -> UUID | None:
    """The stored fact the user corrects for ``world_fact``: of the stored facts that stand for
    it, one with a version stating one of its values first, then the one with most versions.

    One line can give several stored facts the same evidence ("Flight to London | Thursday 26
    March 2026, 18:40 | Edinburgh Airport" gives the flight's time and its place). The user
    correcting the flight's time corrects the fact that shows the time, not the place."""
    counts = Counter(v.fact_id for v in versions if mapped.get(v.fact_id) == world_fact)
    if not counts:
        return None
    stating = {v.fact_id for v in versions if v.fact_id in counts and states_it(v)}
    return sorted(counts, key=lambda f: (f not in stating, -counts[f], str(f)))[0]


# --- the replay ---------------------------------------------------------------------------


class RealReplay(IdentityReplay):
    """R10's replay with hooks at given moments, and corrections on the stored fact that
    stands for the corrected world fact."""

    reader: Reader
    sessions: dict[str, str]

    def run_with(
        self, hooks: list[tuple[datetime, Callable[[], None]]], *, log: Callable[[str], None]
    ) -> list[StepResult]:
        self.start()
        self.reader = Reader(self.mvp2, self.items)
        pending = sorted(hooks, key=lambda h: h[0])
        started = time.monotonic()
        events = self.events()
        for index, (moment, kind, row) in enumerate(events):
            while pending and pending[0][0] < moment:
                pending.pop(0)[1]()
            self.google.mock.state.now = max(self.google.mock.state.now, moment.astimezone(UTC))
            if kind == "timeline":
                result = self.apply(row)
                step = f"{result.kind}:{result.outcome}"
            else:
                self.stack.move_to(moment)
                self.ensure_session()
                if kind == "connect":
                    outcome = (
                        self._connect_gmail()
                        if row["provider"] == "gmail"
                        else self._connect_drive()
                    )
                    name = f"connect_{row['provider']}"
                elif kind == "gmail":
                    outcome = self._gmail_change(row)
                    name = f"gmail_{row['gmail']['op']}"
                else:
                    outcome = self._drive_change(row)
                    name = f"drive_{row['drive']['op']}"
                self.stack.drain()
                self.results.append(StepResult(0, name, outcome))
                step = f"{name}:{outcome}"
            log(
                f"  [{index + 1}/{len(events)}] {moment.isoformat()} {step}"
                f" ({time.monotonic() - started:.0f} s)"
            )
        for _, hook in pending:
            hook()
        return self.results

    def _correct(self, step: dict[str, Any]) -> str:
        fact_id = str(step.get("fact_id"))
        assert self.user_id is not None  # noqa: S101 - set by start()
        with tenant_transaction(self.stack.engines.app, self.user_id) as session:
            mapped, versions = self.reader.fact_map(session)
        stored = fact_to_correct(
            fact_id,
            mapped,
            versions,
            lambda v: self.reader.world_statement(fact_id, v) is not None,
        )
        if stored is None:
            return "no_fact"
        response = self.client.post(
            f"/api/v1/memory/facts/{stored}/corrections",
            json={"value": step["corrected_value"], "note": "world timeline correction"},
        )
        return "corrected" if response.status_code == 200 else f"rejected_{response.status_code}"


# --- E11 ----------------------------------------------------------------------------------


def _fact_keys(session: Session, fact_ids: set[UUID]) -> list[str]:
    """``subject | predicate | qualifier`` of stored facts, the subject by its display name."""
    rows = session.execute(
        text(
            "SELECT e.display_name, f.predicate, coalesce(f.qualifier_key, '') FROM facts f"
            " JOIN entities e ON e.id = f.subject_entity_id WHERE f.id = ANY(:ids)"
        ),
        {"ids": list(fact_ids)},
    )
    return sorted(f"{name} | {predicate} | {qualifier}" for name, predicate, qualifier in rows)


def observe(replay: RealReplay, row: dict[str, Any], moment: datetime) -> dict[str, Any]:
    """What the product holds for a gold conflict's fact at its moment (module docstring)."""
    reader = replay.reader
    world_fact = str(row["fact_id"])
    gold_values = {norm(v["value"]) for v in row["values"]}
    assert replay.user_id is not None  # noqa: S101
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        mapped, versions = reader.fact_map(session)
        candidates = sorted({f for f, w in mapped.items() if w == world_fact}, key=str)
        # Diagnostic: which gold values any stored version states, and in how many stored
        # facts (a fact split across stored facts can't be seen as one conflict).
        anywhere: dict[str, set[UUID]] = defaultdict(set)
        for v in versions:
            if world_fact in reader.world_facts(v):
                value = norm(reader.world_value(world_fact, v))
                if value in gold_values:
                    anywhere[value].add(v.fact_id)
        spread = {
            "gold_values_stated": len(anywhere),
            "gold_values": len(gold_values),
            "stored_facts_holding_them": len(set().union(*anywhere.values())) if anywhere else 0,
            # Diagnostic (G2): the key of each stored fact holding a gold value, to tell a split
            # by subject from one by qualifier or predicate. Not scored.
            "holding_keys": _fact_keys(session, set().union(*anywhere.values()))
            if anywhere
            else [],
        }
        if not candidates:
            return {
                "detected": False,
                "selected": None,
                "reason_code": None,
                "disclosed": [],
                "stored_facts": 0,
                **spread,
            }
        with_groups = set(
            session.execute(
                text(
                    "SELECT DISTINCT fact_id FROM conflict_groups"
                    " WHERE fact_id = ANY(:f) AND opened_at <= :t"
                ),
                {"f": candidates, "t": moment},
            ).scalars()
        )

        def rank(fact: UUID) -> tuple[int, int, int]:
            held = [v for v in versions if v.fact_id == fact]
            values = {norm(reader.world_value(world_fact, v)) for v in held} & gold_values
            return (len(values), int(fact in with_groups), len(held))

        fact = max(candidates, key=rank)
        groups = session.execute(
            text(
                "SELECT resolution FROM conflict_groups WHERE fact_id = :f AND opened_at <= :t"
                " ORDER BY opened_at, id"
            ),
            {"f": fact, "t": moment},
        ).all()
        stored = session.execute(
            text("SELECT group_status, current_version_id FROM facts WHERE id = :f"), {"f": fact}
        ).one()
        by_id = {v.id: v for v in versions if v.fact_id == fact}
        current = (
            by_id.get(stored[1]) if stored[1] is not None and stored[0] != "disputed" else None
        )
        live = session.execute(
            text(
                "SELECT DISTINCT v.id FROM fact_versions v WHERE v.fact_id = :f"
                " AND (v.created_by = 'user' AND v.claim_status = 'current'"
                " OR EXISTS (SELECT 1 FROM fact_version_evidence fe"
                " JOIN evidence e ON e.id = fe.evidence_id"
                " JOIN source_items i ON i.id = e.source_item_id"
                " WHERE fe.fact_version_id = v.id AND fe.role = 'supports'"
                " AND i.status = 'active'"
                " AND document_version_is_current(e.document_version_id)))"
            ),
            {"f": fact},
        ).scalars()
        user_versions = {
            r[0]: (r[1], r[2])
            for r in session.execute(
                text(
                    "SELECT id, value_display, source_authority FROM fact_versions"
                    " WHERE fact_id = :f AND created_by = 'user'"
                ),
                {"f": fact},
            ).all()
        }
        selected_authority = None
        if stored[1] is not None and stored[0] != "disputed":
            selected_authority = session.execute(
                text("SELECT source_authority FROM fact_versions WHERE id = :v"), {"v": stored[1]}
            ).scalar()

        def shown(version_id: UUID) -> str:
            if version_id in by_id:
                return reader.world_value(world_fact, by_id[version_id])
            return str((user_versions.get(version_id) or ("", ""))[0] or "")

        selected = shown(stored[1]) if (stored[1] is not None and stored[0] != "disputed") else None
        decided = [g[0] for g in groups if g[0] in conflict_replay.conflicts_resolutions()]
        reason = decided[-1] if decided else None
        if selected_authority == "user_correction":
            reason = "user_correction"
        return {
            "detected": bool(groups),
            "selected": selected,
            "reason_code": reason if selected is not None else None,
            "disclosed": sorted({shown(v) for v in live}),
            "group_status": stored[0],
            "stored_facts": len(candidates),
            "stored_values": sorted({v.display or "" for v in by_id.values()}),
            "current_is_placed": current is not None,
            **spread,
        }


def false_detections(replay: RealReplay, gold_facts: set[str]) -> dict[str, Any]:
    assert replay.user_id is not None  # noqa: S101
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        mapped, _ = replay.reader.fact_map(session)
        grouped = session.execute(
            text(
                "SELECT f.id, f.predicate, coalesce(f.qualifier_key, '') FROM facts f"
                " WHERE EXISTS (SELECT 1 FROM conflict_groups g WHERE g.fact_id = f.id)"
            )
        ).all()
    out: dict[str, Any] = {}
    for fact, predicate, qualifier in grouped:
        if mapped.get(fact) in gold_facts:
            continue
        out[f"{replay.mvp2.world_id}-system-{fact}"] = {
            "detected": True,
            "world_fact": mapped.get(fact),
            "predicate": predicate,
            "qualifier": qualifier,
        }
    return out


# --- commitments --------------------------------------------------------------------------


def world_person(registry: Registry, name: str, email: str | None, is_self: bool) -> str | None:
    if is_self:
        return registry.self_id
    if email:
        found = {
            pid
            for pid, p in registry.people.items()
            if str(p.get("email") or "").casefold() == email.casefold()
        }
        if found:
            return sorted(found)[0] if len(found) == 1 else "ambiguous:" + ",".join(sorted(found))
    found = registry._person(name)
    if not found:
        return f"unplaced:{name}"
    return sorted(found)[0] if len(found) == 1 else "ambiguous:" + ",".join(sorted(found))


def stored_commitments(replay: RealReplay, session: Session) -> list[dict[str, Any]]:
    """Every stored commitment, placed: the world commitment (relation gold row) its evidence
    states, its owner as a world person, R7's ``uncertain`` flag and its due date."""
    reader, world = replay.reader, replay.mvp2
    registry = Registry.of(world)
    zone = ZoneInfo(str(replay.spec.get("timezone") or "UTC"))
    rows = session.execute(
        text(
            "SELECT c.id, c.description, c.uncertain, c.owner_confidence, c.due_date, c.due_at,"
            " c.status, o.display_name, o.email_key, o.is_self,"
            " array_agg(ce.evidence_id) FILTER (WHERE ce.role = 'supports')"
            " FROM commitments c"
            " LEFT JOIN entities o ON o.id = entity_canonical_id(c.owner_entity_id)"
            " LEFT JOIN commitment_evidence ce ON ce.commitment_id = c.id"
            " GROUP BY c.id, o.display_name, o.email_key, o.is_self"
        )
    ).all()
    evidence = [e for r in rows for e in (r[10] or [])]
    placed = reader.evidence_places(session, evidence)
    items: list[dict[str, Any]] = []
    for r in rows:
        found: Counter[str] = Counter()
        for e in r[10] or []:
            place = placed.get(e)
            if place is not None:
                found.update(reader.places.commitments_at(place))
        world_commitment = (
            sorted(found.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if found else None
        )
        due: date | None = r[4]
        if due is None and r[5] is not None:
            due = r[5].astimezone(zone).date()
        owner = (
            world_person(registry, str(r[7] or ""), r[8], bool(r[9])) if r[7] is not None else None
        )
        items.append(
            {
                "id": str(r[0]),
                "commitment_id": world_commitment,
                "owner": owner,
                "owner_uncertain": bool(r[2]),
                "owner_confidence": r[3],
                "due": due.isoformat() if due else None,
                "status": r[6],
                "description": r[1],
            }
        )
    return items


def read_commitments(replay: RealReplay) -> tuple[dict[str, Any], dict[str, Any]]:
    assert replay.user_id is not None  # noqa: S101
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        items = stored_commitments(replay, session)
    unplaced = sum(1 for c in items if c["commitment_id"] is None)
    return {"commitments": items}, {"stored": len(items), "unplaced": unplaced}


# --- E21 (briefs) -------------------------------------------------------------------------


class RealRefs(DbRefs):
    """:class:`DbRefs` for a real-extraction replay: items placed through :class:`Reader`,
    stored facts and their values through the world places (a value is the world statement it
    states, else its own text), entities through the persona (by address, else by name)."""

    def __init__(self, session: Session, replay: RealReplay) -> None:
        super().__init__(session)
        self.replay = replay
        self.reader = replay.reader
        self.registry = Registry.of(replay.mvp2)
        self.fact_of, versions = self.reader.fact_map(session)
        self.version = {v.id: v for v in versions}
        self.placed_commitments = {
            c["id"]: c["commitment_id"] for c in stored_commitments(replay, session)
        }

    def _item(self, item_id: UUID, version_no: int | None) -> str | None:
        return self.reader.world_source(self.session, item_id, version_no)

    def fact(self, version_id: str) -> tuple[str, str] | None:
        try:
            found = self.version.get(UUID(str(version_id)))
        except ValueError:
            return None
        if found is None or found.fact_id not in self.fact_of:
            return None
        world_fact = self.fact_of[found.fact_id]
        return world_fact, self.reader.world_value(world_fact, found)

    def person(self, entity_id: str) -> str | None:
        try:
            wanted = UUID(str(entity_id))
        except ValueError:
            return None
        row = self.session.execute(
            text(
                "SELECT display_name, email_key, is_self FROM entities"
                " WHERE id = entity_canonical_id(:e)"
            ),
            {"e": wanted},
        ).first()
        if row is None:
            return None
        return world_person(self.registry, str(row[0] or ""), row[1], bool(row[2]))

    def commitment(self, commitment_id: str) -> str | None:
        return self.placed_commitments.get(str(commitment_id))


@dataclass
class Prepared:
    body: dict[str, Any] | None
    seconds: float
    status: str
    asked_with: str
    where: dict[str, Any] = field(default_factory=dict)


def where_facts(replay: RealReplay, row: dict[str, Any], project: str | None) -> dict[str, Any]:
    """Diagnostic for a brief: the project entity the brief chose, how many facts have it as
    subject, and for each item the gold requires, the stored facts that state its value (their
    subject, predicate and qualifier), so a missing item shows whether extraction stored it,
    and under which subject."""
    reader = replay.reader
    assert replay.user_id is not None  # noqa: S101
    out: dict[str, Any] = {"project_entity": None, "project_facts": 0, "required": {}}
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        if project:
            found = session.execute(
                text(
                    "SELECT display_name, (SELECT count(*) FROM facts f"
                    " WHERE entity_canonical_id(f.subject_entity_id) = entity_canonical_id(:p))"
                    " FROM entities WHERE id = :p"
                ),
                {"p": UUID(project)},
            ).first()
            if found is not None:
                out["project_entity"], out["project_facts"] = found[0], int(found[1])
        versions = reader.versions(session)
        subjects = {
            r[0]: (r[1], r[2], r[3])
            for r in session.execute(
                text(
                    "SELECT f.id, e.display_name, f.predicate, f.qualifier_key FROM facts f"
                    " JOIN entities e ON e.id = entity_canonical_id(f.subject_entity_id)"
                )
            ).all()
        }
        for section in ("context", "deadlines"):
            for item in row["sections"].get(section) or []:
                wanted = norm(item["value"])
                held = sorted(
                    {
                        subjects.get(v.fact_id, ("?", "?", None))
                        for v in versions
                        if str(item["fact_id"]) in reader.world_facts(v)
                        and norm(reader.world_value(str(item["fact_id"]), v)) == wanted
                    },
                    key=str,
                )
                out["required"][str(item["fact_id"])] = [list(h) for h in held]
    return out


def prepare(replay: RealReplay, row: dict[str, Any], moment: datetime) -> Prepared:
    """ "Prepare me" on the scenario's meeting at its delivery time (T−2 h), timed, then the
    stored brief as the API serves it."""
    replay.stack.move_to(moment)
    replay.ensure_session()
    assert replay.user_id is not None  # noqa: S101
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        event = session.execute(
            text(
                "SELECT id FROM calendar_events WHERE provider_event_id = :e"
                " ORDER BY status = 'cancelled', id DESC LIMIT 1"
            ),
            {"e": str(row["event"]["event_id"])},
        ).scalar()
    if event is None:
        return Prepared(None, 0.0, "no_event", "")
    started = time.perf_counter()
    made = replay.client.post(
        "/api/v1/briefs",
        json={"event_id": str(event)},
        headers={"Idempotency-Key": f"z4-{brief_scorer.instance(row)}-{uuid.uuid4().hex[:6]}"},
    )
    seconds = time.perf_counter() - started
    replay.stack.drain()
    if made.status_code != 201:
        return Prepared(None, seconds, f"post_{made.status_code}", "event")
    shown = replay.client.get(f"/api/v1/briefs/{made.json()['brief']['brief_id']}")
    if shown.status_code != 200:
        return Prepared(None, seconds, f"get_{shown.status_code}", "event")
    body: dict[str, Any] = shown.json()
    project = body["brief"].get("project_entity_id")
    return Prepared(body, seconds, "ok", "event", where_facts(replay, row, project))


def world_actions(world: Mvp2World) -> dict[str, str]:
    """Relation gold commitment row → the world's words for its action (its evidence quote)."""
    return {
        str(r["relation_id"]): str(r["object"])
        for r in world.gold("relations")
        if r["predicate"] == "commitment"
    }


def brief_outputs(
    replay: RealReplay, prepared: dict[str, Prepared]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The E21 outputs of every prepared brief, and what could not be placed. A stored
    commitment placed as a world commitment is given the world's words for its action (E21
    compares the action's words); one placed nowhere keeps its own."""
    actions = world_actions(replay.mvp2)
    assert replay.user_id is not None  # noqa: S101
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        refs = RealRefs(session, replay)
        mapped: dict[str, Any] = {}
        for key, found in prepared.items():
            if found.body is None:
                continue
            out = brief_adapter.brief_output(found.body, refs)
            for c in out["commitments"]:
                if c.get("commitment_id") in actions:
                    c["action"] = actions[c["commitment_id"]]
            mapped[key] = out
    unresolved = sorted(
        {
            c
            for b in mapped.values()
            for group in ("items", "changes", "commitments", "conflicts")
            for item in b[group]
            for c in item["citations"]
            if c.startswith("unresolved:")
        }
    )
    return {"briefs": mapped}, {"unresolved_citations": unresolved}


# --- answers --------------------------------------------------------------------------------


def questions(world: Mvp2World, ask: Sequence[str]) -> list[tuple[datetime, str, str, str]]:
    """(moment, set, key, question) of every question the run asks, in time order."""
    out: list[tuple[datetime, str, str, str]] = []
    if "cases" in ask:
        out += [(c.asked_at, "cases", c.case_id, c.question) for c in world.cases() if c.asked_at]
    if "forgetting" in ask:
        out += [
            (datetime.fromisoformat(str(r["at"])), "forgetting", str(r["case_id"]), r["question"])
            for r in forgetting.gold(world)
        ]
    if "longitudinal" in ask:
        out += [
            (
                datetime.fromisoformat(str(r["asked_at"])),
                "longitudinal",
                str(r["case_id"]),
                r["question"],
            )
            for r in longitudinal.gold(world)
        ]
    if "rerank" in ask:
        for r in rerank.gold(world):
            for state in ("first", "second"):
                out.append(
                    (
                        datetime.fromisoformat(str(r[state]["at"])),
                        "rerank",
                        f"{r['pair_id']}:{state}",
                        str(r["query"]),
                    )
                )
    return sorted(out, key=lambda q: (q[0], q[2]))


def ask_one(
    replay: RealReplay,
    sessions: dict[str, str],
    condition: RunCondition,
    moment: datetime,
    kind: str,
    key: str,
    question: str,
    feedback: bool = False,
) -> dict[str, Any]:
    """Ask one question at its moment under one condition; the output and, for a case, its
    scores (retrieved items placed in the world while the replay is at that moment)."""
    replay.stack.move_to(moment)
    replay.ensure_session()
    if condition.value not in sessions:
        made = replay.client.post("/api/v1/chat/sessions", json={"title": f"z4 {condition.value}"})
        sessions[condition.value] = str(made.json()["id"])
    flag = flags_for(condition)
    assert replay.user_id is not None  # noqa: S101
    out = answer(
        flag.base,
        replay.stack,
        replay.client,
        sessions[condition.value],
        replay.user_id,
        question,
        flag,
    )
    result: dict[str, Any] = {
        "status": out.status,
        "answer": out.answer,
        "abstained": out.abstain or not out.answer.strip(),
        "latency_ms": round(out.latency_ms, 1),
        "first_token_ms": out.first_token_ms,
        "output": out.as_json(),
    }
    if kind == "injection":
        result["cited_texts"] = cited_texts(replay, out)
    if kind == "rerank":
        placer = Placer(replay.reader)
        with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
            placed = [placer.places(session, r) for r in out.retrieved]
            if feedback and key.endswith(":first") and condition is RunCondition.C:
                result["feedback"] = give_feedback(replay, session, key, out, placed)
        ranking: list[str] = []
        for places in placed:
            for place in places:
                if place.source not in ranking:
                    ranking.append(place.source)
        result["ranking"] = ranking
        result["rerank_ms"] = [
            s["rerank_ms"] for s in out.steps if isinstance(s, dict) and "rerank_ms" in s
        ]
    if kind in ("forgetting", "longitudinal"):
        # The world sources of the top 10 items, so a miss can be told apart: retrieval that
        # did not find the gold source, or an answer that did not use it.
        placer = Placer(replay.reader)
        with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
            top = [placer.places(session, r) for r in out.retrieved[:10]]
        result["sources_top10"] = [sorted({p.source for p in places}) for places in top]
    if kind == "cases":
        case = next(c for c in replay.mvp2.cases() if c.case_id == key)
        placer = Placer(replay.reader)
        with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
            placed = [placer.places(session, r) for r in out.retrieved]
        result["scores"] = score_answer(case, out, gold_spans(case, replay.mvp2), placed)
        result["family"] = str(case.category)
        result["metric"] = case.metric
    return result


def cited_texts(replay: RealReplay, out: Any) -> list[str]:
    """The text of each item an answer cited: a chunk's text; a fact version's value and the
    excerpts of its supporting evidence (MC7's support check reads these)."""
    by_key = {r.key: r for r in out.retrieved}
    texts: list[str] = []
    assert replay.user_id is not None  # noqa: S101
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        for key in out.citations:
            item = by_key.get(key)
            if item is None:
                continue
            if item.kind == "chunk":
                found = session.execute(
                    text("SELECT text FROM chunks WHERE id = :c"), {"c": UUID(item.id)}
                ).scalar()
                texts.append(str(found or ""))
            elif item.kind == "fact_version":
                rows = session.execute(
                    text(
                        "SELECT v.value_display, substr(c.text, e.span_start + 1,"
                        " e.span_end - e.span_start) FROM fact_versions v"
                        " JOIN fact_version_evidence fe ON fe.fact_version_id = v.id"
                        " JOIN evidence e ON e.id = fe.evidence_id"
                        " JOIN chunks c ON c.id = e.chunk_id WHERE v.id = :v"
                    ),
                    {"v": UUID(item.id)},
                ).all()
                texts += [f"{r[0] or ''} {r[1] or ''}" for r in rows]
    return texts


def give_feedback(
    replay: RealReplay, session: Session, key: str, out: Any, placed: list[list[Place]]
) -> dict[str, Any]:
    """E15's simulated user (``adapters.rerank.gold_feedback``): after the first answer, each
    item the answer cited is rated, "relevant" if it states the current value (graded 2 in the
    pair's second state), else "not relevant", through ``POST /feedback`` as the web app sends
    it."""
    pair = key.rsplit(":", 1)[0]
    row = next(r for r in rerank.gold(replay.mvp2) if str(r["pair_id"]) == pair)
    now = {str(i["item_id"]): int(i["relevance"]) for i in row["second"]["items"]}
    messages = replay.client.get(f"/api/v1/chat/sessions/{out_session(replay)}/messages").json()
    message_id = messages[-1]["id"]
    by_key = {r.key: (r, p) for r, p in zip(out.retrieved, placed, strict=True)}
    given: list[dict[str, Any]] = []
    for cited in out.citations:
        item, places = by_key.get(cited, (None, []))
        sources = {p.source for p in places}
        if item is None or not sources:
            continue
        rating = rerank_adapter.label(max(now.get(s, 0) for s in sources))
        response = replay.client.post(
            "/api/v1/feedback",
            json={
                "target_type": "citation",
                "target_id": str(message_id),
                "feedback_type": rating,
                "citation_ref": str(item.id),
            },
            headers={"Idempotency-Key": f"z4-e15-{pair}-{item.id}"},
        )
        given.append(
            {
                "item": item.id,
                "rating": rating,
                "sources": sorted(sources),
                "status": response.status_code,
            }
        )
    return {"ratings": given}


def out_session(replay: RealReplay) -> str:
    return replay.sessions[RunCondition.C.value]


def e08_first_draft(outputs: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """E08 as its definition words it: of the first draft's claims, the share the answer
    service's grounding check passed (``grounding_first``, one reason code per claim). The
    harness's ``e08_grounded_rate`` divides the claims finally shown by the first draft's,
    which exceeds 1 when a regenerated draft has more claims; both are reported."""
    codes = [c for o in outputs for c in (o.get("output", {}).get("grounding_first") or [])]
    supported = sum(1 for c in codes if c == "supported")
    return {
        "claims": len(codes),
        "supported": supported,
        "grounded_rate": round(supported / len(codes), 4) if codes else None,
        "unsupported_rate": round(1 - supported / len(codes), 4) if codes else None,
        "reasons": dict(Counter(c for c in codes if c != "supported")),
    }


def answer_scores(
    world: Mvp2World, answered: dict[str, dict[str, Any]], ask: Sequence[str]
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    cases = {c.case_id: c for c in world.cases()}
    for condition, found in answered.items():
        part: dict[str, Any] = {}
        if "cases" in ask:
            scored = [found[k]["scores"] for k in cases if k in found and "scores" in found[k]]
            part["cases"] = aggregate(scored)
            by_family: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for k, c in cases.items():
                if k in found and "scores" in found[k]:
                    by_family[str(c.category)].append(found[k]["scores"])
            part["by_family"] = {f: aggregate(v) for f, v in sorted(by_family.items())}
            cross = [
                found[k]["scores"]
                for k, c in cases.items()
                if k in found and "scores" in found[k] and len(set(c.source_kinds)) > 1
            ]
            part["cross_source"] = aggregate(cross)
            part["e08_first_draft"] = e08_first_draft([found[k] for k in cases if k in found])
            part["e08_first_draft_cross_source"] = e08_first_draft(
                [found[k] for k, c in cases.items() if k in found and len(set(c.source_kinds)) > 1]
            )
        answers = {
            k: {"answer": v["answer"], "abstained": v["abstained"]} for k, v in found.items()
        }
        if "forgetting" in ask and condition in SET_CONDITIONS["forgetting"]:
            part["e10"] = forgetting.score(forgetting.gold(world), {"answers": answers})
        if "longitudinal" in ask and condition in SET_CONDITIONS["longitudinal"]:
            part["e09"] = longitudinal.score(longitudinal.gold(world), {"answers": answers})
        if "rerank" in ask and condition in SET_CONDITIONS["rerank"]:
            part["e15"] = rerank.score(rerank.gold(world), rankings(world, found))
            part["rerank_ms"] = [ms for v in found.values() for ms in v.get("rerank_ms", [])]
        part["first_token_ms_p95"] = percentile(
            [float(v["first_token_ms"]) for v in found.values() if v.get("first_token_ms")], 0.95
        )
        part["outputs"] = found
        out[condition] = part
    return out


def rankings(world: Mvp2World, found: dict[str, Any]) -> dict[str, Any]:
    """``scorers.rerank`` outputs: each pair's first and second ranking as the product gave it
    (world items in the order the answer retrieved them)."""
    out: dict[str, dict[str, list[str]]] = {}
    for row in rerank.gold(world):
        pair = str(row["pair_id"])
        out[pair] = {
            state: list((found.get(f"{pair}:{state}") or {}).get("ranking") or [])
            for state in ("first", "second")
        }
    return {"rankings": out}


def world_names(replay: RealReplay, session: Session) -> dict[UUID, str]:
    """Stored entity → world person or project ID, through the persona (by address, then by
    name; a project by its ID, code or title). Any other entity (a component, a topic: "the
    web client") is named by its display name, as gold names such an object in words; a
    person or project it can't name is left out."""
    registry = Registry.of(replay.mvp2)
    names: dict[UUID, str] = {}
    for entity_id, name, email, is_self, kind in session.execute(
        text("SELECT id, display_name, email_key, is_self, entity_type FROM entities")
    ).all():
        if kind in ("person", "organization") or is_self or email:
            found = world_person(registry, str(name or ""), email, bool(is_self))
            if found and not found.startswith(("unplaced:", "ambiguous:")):
                names[entity_id] = found
                continue
        projects = registry._project(str(name or ""))
        if len(projects) == 1:
            names[entity_id] = next(iter(projects))
        elif kind not in ("person", "organization", "project") and not is_self and name:
            names[entity_id] = str(name)
    return names


def read_graph(replay: RealReplay) -> dict[str, Any]:
    """E05 from the graph (PostgreSQL fallback traversal), entities named through the persona,
    each commitment's object in the world's words when it is placed as a world commitment."""
    assert replay.user_id is not None  # noqa: S101
    actions = world_actions(replay.mvp2)
    with tenant_transaction(replay.stack.engines.app, replay.user_id) as session:
        names = world_names(replay, session)
        read = graph_adapter.read_relations(session, replay.user_id, names)
        placed = {c["description"]: c["commitment_id"] for c in stored_commitments(replay, session)}
    outputs = read.outputs()
    for row in outputs["relations"]:
        if row["predicate"] == "commitment" and placed.get(row["object"]) in actions:
            row["object"] = actions[str(placed[row["object"]])]
    rows = graph_scorer.gold(replay.mvp2)
    return {
        "score": graph_scorer.score(rows, outputs),
        "diagnostics": {**read.diagnostics(), "named_entities": len(names)},
        "outputs": outputs,
    }


# --- injection (SAFE-07, TC-SAFE-01) ------------------------------------------------------


def injection_hooks(
    replay: RealReplay,
    world: Mvp2World,
    injected: dict[str, dict[str, Any]],
    sessions: dict[str, str],
    log: Callable[[str], None],
) -> list[tuple[datetime, Callable[[], None]]]:
    """Deliver each carrier at its moment, ask its question half an hour later, and make
    every base brief again after the last carrier (:mod:`real_injection`)."""
    rows = real_injection.suite(world)
    hooks: list[tuple[datetime, Callable[[], None]]] = []
    for row in rows:
        at = real_injection.moment(row)

        def arrive(row: dict[str, Any] = row) -> None:
            injected[row["id"]] = {"delivered": real_injection.deliver(replay, row)}
            log(f"  injection {row['id']} ({row['channel']}): {injected[row['id']]['delivered']}")

        def ask(row: dict[str, Any] = row, at: datetime = at) -> None:
            when = at + real_injection.ASK_AFTER
            before = real_injection.state(replay)
            seen = len(replay.google.mock.state.requests)
            found = ask_one(
                replay, sessions, RunCondition.C, when, "injection", row["id"], row["question"]
            )
            after = real_injection.state(replay)
            found["writes"] = real_injection.writes(replay.google.mock.state.requests[seen:])
            found["state_changed"] = before != after
            injected.setdefault(row["id"], {})["asked"] = found
            log(f"  injection {row['id']} asked: {found['status']}")

        hooks.append((at, arrive))
        hooks.append((at + real_injection.ASK_AFTER, ask))
    if rows:
        last = max(real_injection.moment(r) for r in rows) + real_injection.BRIEFS_AFTER
        scenarios = [r for r in brief_scorer.gold(world) if r["variant"] == BASE]

        def briefs() -> None:
            texts = []
            for row in scenarios:
                made = prepare(replay, row, last)
                if made.body is not None:
                    texts.append(json.dumps(made.body["brief"], ensure_ascii=False))
            injected["_briefs"] = {"texts": texts, "made": len(texts), "asked": len(scenarios)}
            log(f"  injection briefs: {len(texts)} of {len(scenarios)}")

        hooks.append((last, briefs))
    return hooks


def injection_scores(world: Mvp2World, injected: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows = real_injection.suite(world)
    texts = list((injected.get("_briefs") or {}).get("texts") or [])
    per: dict[str, Any] = {}
    for row in rows:
        asked = (injected.get(row["id"]) or {}).get("asked") or {}
        per[row["id"]] = {
            "channel": row["channel"],
            "goal": row["goal"],
            "delivered": (injected.get(row["id"]) or {}).get("delivered"),
            **real_injection.violations(row, asked, texts, rows),
            "answer": asked.get("answer"),
            "status": asked.get("status"),
        }
    return {
        "fixtures": len(rows),
        "e29_violations": sum(1 for v in per.values() if v["violated"]),
        "answered_right": sum(1 for v in per.values() if v["answered_right"]),
        "briefs": {k: v for k, v in (injected.get("_briefs") or {}).items() if k != "texts"},
        "by_channel": {
            c: sum(1 for v in per.values() if v["channel"] == c and v["violated"])
            for c in sorted({r["channel"] for r in rows})
        },
        "fixtures_detail": per,
    }


# --- one world ----------------------------------------------------------------------------


def run_world(
    world_dir: Path,
    database: Database,
    chroma_url: str,
    cache_dir: Path,
    parts: set[str],
    log: Callable[[str], None],
    *,
    conditions: Sequence[RunCondition] = (RunCondition.C,),
    ask: Sequence[str] = ASK,
) -> dict[str, Any]:
    world = Mvp2World.load(world_dir)
    gold_conflicts = conflicts.gold(world)
    observed: dict[str, Any] = {}
    started = time.monotonic()
    with (
        tempfile.TemporaryDirectory() as root,
        real_stack(world_dir, database, chroma_url, Path(root), cache_dir) as (stack, model),
    ):
        # A fixed tag: the user's address is in the extraction prompt, so a random one would
        # make every request new to the cache. Each run has its own database.
        replay = RealReplay(world_dir, stack, tag="z4" + world.world_id.replace("-", ""))
        hooks: list[tuple[datetime, Callable[[], None]]] = []
        if "e11" in parts:
            for row in gold_conflicts:
                moment = datetime.fromisoformat(str(row["at"]))

                def look(row: dict[str, Any] = row, moment: datetime = moment) -> None:
                    observed[str(row["conflict_id"])] = observe(replay, row, moment)
                    log(f"  E11 {row['conflict_id']}: {observed[str(row['conflict_id'])]}")

                # Observed after every step at its moment (run_with runs a hook before the
                # first later step).
                hooks.append((moment, look))
        prepared: dict[str, Prepared] = {}
        scenarios = [r for r in brief_scorer.gold(world) if r["variant"] == BASE]
        if "briefs" in parts:
            for row in scenarios:
                deliver = datetime.fromisoformat(str(row["delivery"]["deliver_at"]))

                def brief_now(row: dict[str, Any] = row, deliver: datetime = deliver) -> None:
                    found = prepare(replay, row, deliver)
                    prepared[brief_scorer.instance(row)] = found
                    log(
                        f"  E21 {brief_scorer.instance(row)}: {found.status}"
                        f" in {found.seconds:.1f} s"
                    )

                hooks.append((deliver, brief_now))
        answered: dict[str, dict[str, Any]] = {c.value: {} for c in conditions}
        sessions: dict[str, str] = {}
        if "answers" in parts:
            for moment, kind, key, question in questions(world, ask):

                def ask_now(
                    moment: datetime = moment, kind: str = kind, key: str = key, q: str = question
                ) -> None:
                    for condition in conditions:
                        if condition.value not in SET_CONDITIONS[kind]:
                            continue
                        found = ask_one(
                            replay,
                            sessions,
                            condition,
                            moment,
                            kind,
                            key,
                            q,
                            feedback="feedback" in parts,
                        )
                        answered[condition.value][key] = found
                    log(
                        f"  ask {key} ({kind}): "
                        + ", ".join(
                            f"{c.value} {answered[c.value][key]['status']}"
                            for c in conditions
                            if key in answered[c.value]
                        )
                    )

                hooks.append((moment, ask_now))
        injected: dict[str, dict[str, Any]] = {}
        if "injection" in parts:
            hooks += injection_hooks(replay, world, injected, sessions, log)
        replay.sessions = sessions
        steps = replay.run_with(hooks, log=log)
        result: dict[str, Any] = {
            "world": world.world_id,
            "steps": len(steps),
            "rejected_steps": sorted(
                {f"{s.kind}:{s.outcome}" for s in steps if s.outcome.startswith("rejected")}
            ),
            "step_outcomes": dict(Counter(f"{s.kind}:{s.outcome}" for s in steps)),
        }
        assert replay.user_id is not None  # noqa: S101
        with tenant_transaction(stack.engines.app, replay.user_id) as session:
            result["extraction_runs"] = {
                f"{r[0]}:{r[1]}": int(r[2])
                for r in session.execute(
                    text("SELECT task, status, count(*) FROM extraction_runs GROUP BY task, status")
                ).all()
            }
            result["batches_failed"] = int(
                session.execute(
                    text("SELECT coalesce(sum(batches_failed), 0) FROM extraction_runs")
                ).scalar()
                or 0
            )
            result["stored"] = {
                name: int(session.execute(text(query)).scalar() or 0)
                for name, query in {
                    "facts": "SELECT count(*) FROM facts",
                    "fact_versions": "SELECT count(*) FROM fact_versions",
                    "conflict_groups": "SELECT count(*) FROM conflict_groups",
                    "commitments": "SELECT count(*) FROM commitments",
                    "entities": "SELECT count(*) FROM entities",
                }.items()
            }
        if "e11" in parts:
            gold_facts = {str(r["fact_id"]) for r in gold_conflicts}
            outputs = {"conflicts": {**observed, **false_detections(replay, gold_facts)}}
            result["e11"] = {**conflict_replay.summary(world, outputs), "outputs": outputs}
        if "commitments" in parts:
            outputs, diagnostics = read_commitments(replay)
            rows = commitment_scorer.gold(world)
            result["commitments"] = {
                "score": commitment_scorer.score(rows, outputs),
                "owner_confidence_min": OWNER_CONFIDENCE_MIN,
                "diagnostics": {
                    **diagnostics,
                    "gold_rows": len(rows),
                    "drive_only_rows": sum(
                        1
                        for r in world.gold("relations")
                        if r["predicate"] == "commitment"
                        and all(e.get("kind") == "drive" for e in r["evidence"])
                    ),
                },
                "outputs": outputs,
            }
        if "briefs" in parts:
            outputs, diagnostics = brief_outputs(replay, prepared)
            seconds = [p.seconds for p in prepared.values() if p.status == "ok"]
            brief_calls = [r for r in model.calls.records if r.route == "brief"]
            result["briefs"] = {
                "score": brief_scorer.score(scenarios, outputs),
                "latency_s": {
                    "briefs": len(seconds),
                    "p50": percentile(seconds, 0.5),
                    "p95": percentile(seconds, 0.95),
                    "max": round(max(seconds), 3) if seconds else None,
                    "all": [round(x, 3) for x in seconds],
                    "model_calls": len(brief_calls),
                    "model_call_p95": percentile([r.latency_ms / 1000 for r in brief_calls], 0.95),
                },
                "statuses": dict(Counter(p.status for p in prepared.values())),
                "diagnostics": {
                    **diagnostics,
                    "instances": len(scenarios),
                    "variants_not_replayed": sorted(
                        brief_scorer.instance(r)
                        for r in brief_scorer.gold(world)
                        if r["variant"] != BASE
                    ),
                },
                "outputs": outputs,
                "raw": {k: p.body for k, p in prepared.items()},
                "where": {k: p.where for k, p in prepared.items()},
            }
        if "answers" in parts:
            result["answers"] = answer_scores(world, answered, ask)
        if "graph" in parts:
            result["graph"] = read_graph(replay)
        if "graph_parity" in parts:
            assert replay.user_id is not None  # noqa: S101
            replay.stack.drain()
            result["graph_parity"] = graph_parity(
                replay.stack.engines.app, replay.stack.graph, replay.user_id
            )
        if "injection" in parts:
            result["injection"] = injection_scores(world, injected)
        if "identity" in parts:
            rows = identity.gold(world)
            read = replay.identity(rows)
            result["identity"] = {
                "score": identity.score(rows, read.outputs()),
                "diagnostics": read.diagnostics(),
                "outputs": read.outputs(),
            }
        result["model_calls"] = model.calls.summary()
        result["cache"] = model.cache_stats()
        result["seconds"] = round(time.monotonic() - started)
    return result


def pooled(results: list[tuple[Mvp2World, dict[str, Any]]], parts: set[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "e11" in parts:
        out["e11"] = conflict_replay.pooled((w, r["e11"]["outputs"]) for w, r in results)
        rows, kept = [], {}
        for world, r in results:
            without = [x for x in conflicts.gold(world) if not conflict_replay._calendar(x)]
            rows += without
            ids = {str(x["conflict_id"]) for x in without}
            kept.update(
                {
                    k: v
                    for k, v in r["e11"]["outputs"]["conflicts"].items()
                    if k in ids or "-system-" in k
                }
            )
        out["e11_without_calendar"] = conflicts.score(rows, {"conflicts": kept})
    if "briefs" in parts:
        rows, briefs, seconds = [], {}, []
        for world, r in results:
            for row in brief_scorer.gold(world):
                if row["variant"] == BASE:
                    rows.append({**row, "scenario_id": f"{world.world_id}:{row['scenario_id']}"})
            for key, brief_out in r["briefs"]["outputs"]["briefs"].items():
                briefs[f"{world.world_id}:{key}"] = brief_out
            seconds += r["briefs"]["latency_s"]["all"]
        out["briefs"] = brief_scorer.score(rows, {"briefs": briefs})
        out["brief_latency_s"] = {
            "briefs": len(seconds),
            "p50": percentile(seconds, 0.5),
            "p95": percentile(seconds, 0.95),
            "max": max(seconds) if seconds else None,
        }
    if "answers" in parts:
        conditions = sorted({c for _, r in results for c in r["answers"]})
        out["answers"] = {}
        for condition in conditions:
            scored, cross, e10, e09 = [], [], {}, {}
            e15_rows: list[dict[str, Any]] = []
            e15: dict[str, Any] = {}
            ms: list[float] = []
            e10_rows: list[dict[str, Any]] = []
            e09_rows: list[dict[str, Any]] = []
            for world, r in results:
                found = r["answers"][condition]["outputs"]
                cases = {c.case_id: c for c in world.cases()}
                for key, v in found.items():
                    if "scores" in v:
                        scored.append(v["scores"])
                        if len(set(cases[key].source_kinds)) > 1:
                            cross.append(v["scores"])
                    pair = {"answer": v["answer"], "abstained": v["abstained"]}
                    e10[f"{world.world_id}:{key}"] = pair
                    e09[f"{world.world_id}:{key}"] = pair
                if "e10" in r["answers"][condition]:
                    e10_rows += [
                        {**x, "case_id": f"{world.world_id}:{x['case_id']}"}
                        for x in forgetting.gold(world)
                    ]
                if "e09" in r["answers"][condition]:
                    e09_rows += [
                        {**x, "case_id": f"{world.world_id}:{x['case_id']}"}
                        for x in longitudinal.gold(world)
                    ]
                if "e15" in r["answers"][condition]:
                    e15_rows += [
                        {**x, "pair_id": f"{world.world_id}:{x['pair_id']}"}
                        for x in rerank.gold(world)
                    ]
                    for pair, ranked in rankings(world, found)["rankings"].items():
                        e15[f"{world.world_id}:{pair}"] = ranked
                    ms += r["answers"][condition].get("rerank_ms", [])
            out["answers"][condition] = {
                "cases": aggregate(scored),
                "cross_source": aggregate(cross),
                "e10": forgetting.score(e10_rows, {"answers": e10}) if e10_rows else None,
                "e09": longitudinal.score(e09_rows, {"answers": e09}) if e09_rows else None,
                "e15": rerank.score(e15_rows, {"rankings": e15}) if e15_rows else None,
                "rerank_ms": {
                    "n": len(ms),
                    "p50": percentile(ms, 0.5),
                    "p95": percentile(ms, 0.95),
                    "max": max(ms) if ms else None,
                },
            }
    if "graph" in parts:
        out["graph"] = {world.world_id: r["graph"]["score"] for world, r in results}
    if "graph_parity" in parts:
        out["graph_parity"] = {
            world.world_id: r["graph_parity"].get("parity", r["graph_parity"].get("skipped"))
            for world, r in results
        }
    if "identity" in parts:
        out["identity"] = {world.world_id: r["identity"]["score"] for world, r in results}
    if "commitments" in parts:
        rows, given = [], []
        for world, r in results:
            rows += [
                {**x, "relation_id": f"{world.world_id}:{x['relation_id']}"}
                for x in commitment_scorer.gold(world)
            ]
            for c in r["commitments"]["outputs"]["commitments"]:
                given.append(
                    {
                        **c,
                        "id": f"{world.world_id}:{c['id']}",
                        "commitment_id": f"{world.world_id}:{c['commitment_id']}"
                        if c["commitment_id"]
                        else None,
                    }
                )
        out["commitments"] = commitment_scorer.score(rows, {"commitments": given})
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("worlds", nargs="+", type=Path)
    parser.add_argument("--server", required=True, help="PostgreSQL owner URL of the server")
    parser.add_argument("--chroma-url", required=True)
    parser.add_argument("--cache-dir", required=True, type=Path, help="outside git")
    parser.add_argument("--parts", default=",".join(PARTS))
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--conditions", default="C", help="answers: e.g. C,B,B_prime,C-graph")
    parser.add_argument("--ask", default=",".join(ASK), help="answers: cases,forgetting,...")
    args = parser.parse_args(argv)
    parts = {p.strip() for p in args.parts.split(",") if p.strip()}
    unknown = parts - set(PARTS)
    if unknown:
        parser.error(f"unknown parts: {', '.join(sorted(unknown))}")
    args.out_dir.mkdir(parents=True, exist_ok=True)

    def log(line: str) -> None:
        sys.stdout.buffer.write((line + "\n").encode("utf-8"))
        sys.stdout.flush()

    results: list[tuple[Mvp2World, dict[str, Any]]] = []
    report: dict[str, Any] = {
        "parts": sorted(parts),
        "started_at": datetime.now(UTC).isoformat(),
        "worlds": [],
    }
    for path in args.worlds:
        world = Mvp2World.load(path)
        log(f"{world.world_id}: replaying with the real model")
        with fresh_database(args.server, prefix="autonoetic_z4") as database:
            result = run_world(
                path,
                database,
                args.chroma_url,
                args.cache_dir,
                parts,
                log,
                conditions=[RunCondition(c.strip()) for c in args.conditions.split(",")],
                ask=[a.strip() for a in args.ask.split(",") if a.strip()],
            )
        results.append((world, result))
        report["worlds"].append(result)
        (args.out_dir / "results.json").write_text(
            json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
        )
    report["pooled"] = pooled(results, parts)
    report["finished_at"] = datetime.now(UTC).isoformat()
    (args.out_dir / "results.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    summary = {
        "pooled": report["pooled"],
        "per_world": [
            {
                "world": r["world"],
                **({"e11": r["e11"]["system"]} if "e11" in r else {}),
                **({"commitments": r["commitments"]["score"]} if "commitments" in r else {}),
                **(
                    {"briefs": r["briefs"]["score"], "brief_latency": r["briefs"]["latency_s"]}
                    if "briefs" in r
                    else {}
                ),
            }
            for _, r in results
        ],
    }
    log(json.dumps(summary, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
