"""The world model's real outputs on a replayed world, read through the product (R10).

E11's replay (:mod:`autonoetic_eval.mvp2.conflict_replay`) puts a world into a fresh database
through the product's own world-state code, in time order, with oracle extraction and no model.
This module adds what the remaining world-model scorers read, and reads every output the way the
product shows it, never from the gold:

* **commitments**: each ledger commitment is proposed the way extraction proposes it
  (``upsert_commitment``) when its first source arrives, cited to that source's stored chunk,
  with the ledger's owner (the owner's confidence is the oracle part: low when the ledger marks
  the owner uncertain, as in :mod:`contradiction_review`);
* **E11** at each gold conflict's moment: what the product holds for the fact
  (``Replay.observe``), plus any conflict the product raised that the gold doesn't have;
* **Why-not** (REQ-4.10-05) at each settled conflict's moment: ``GET /why-not/fact_version/{id}``
  about the version the product chose, through the API as the signed-in user
  (:mod:`autonoetic_eval.adapters.why_not`);
* **E21** at each base meeting scenario's delivery time (T−2 h): "Prepare me" for the
  scenario's project (``POST /briefs``) with the scripted brief model
  (``autonoetic.briefs.scripted``), then ``GET /briefs/{id}`` (``MeetingBrief`` v1), mapped
  by :mod:`autonoetic_eval.adapters.brief` through :class:`autonoetic_eval.adapters.refs.DbRefs`;
* **E05** after the last step: the relations and commitments in the graph, through the
  PostgreSQL fallback traversal, or Neo4j when a ``GraphRepository`` is given
  (:mod:`autonoetic_eval.adapters.graph`).

Limits of this replay, reported with its results rather than hidden: no connector is connected
(sources are written by the replay), so a brief discloses Gmail, Drive and the calendar as not
connected, and E21's counterfactual variants (which change what is connected) are not replayed:
only the base instance of each scenario is briefed.
"""

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from autonoetic.api.app import create_app
from autonoetic.api.csrf import attach_csrf_header
from autonoetic.briefs.scripted import ScriptedBriefModel
from autonoetic.clock import SimulatedClock
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ChunkRow, DocumentVersion, Entity, Evidence
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.memory.commitments import upsert_commitment
from autonoetic.memory.entities import self_entity
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic_eval.adapters import brief as brief_adapter
from autonoetic_eval.adapters import graph as graph_adapter
from autonoetic_eval.adapters import why_not as why_not_adapter
from autonoetic_eval.adapters.refs import DbRefs
from autonoetic_eval.harness.database import Database
from autonoetic_eval.harness.stack import harness_settings
from autonoetic_eval.mvp2.conflict_replay import PASSWORD, Replay, Statement, Step, timeline
from autonoetic_eval.mvp2.contradiction_review import (
    SURE_OWNER,
    UNSURE_OWNER,
    _due,
    ledger_commitments,
    self_id,
)
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import brief, conflicts, why_not
from autonoetic_eval.scorers import graph as graph_scorer

BASE = "base"


def _sha(textual: str) -> str:
    return "sha256:" + hashlib.sha256(textual.encode("utf-8")).hexdigest()


def base_scenarios(world: Mvp2World) -> list[dict[str, Any]]:
    """The E21 gold rows this replay can brief: each scenario's base instance."""
    return [r for r in brief.gold(world) if r["variant"] == BASE]


class WorldModelReplay(Replay):
    """E11's replay, with each ledger commitment proposed when its first source arrives."""

    def __init__(self, world: Mvp2World, engine: Any) -> None:
        super().__init__(world, engine)
        self.me = self_id(world)
        self.pending = ledger_commitments(world)
        self.commitments: dict[UUID, str] = {}  # stored commitment → world commitment

    def _source(self, session: Session, step: Step) -> None:
        super()._source(session, step)
        arrived = [c for c in self.pending if step.source in (c.get("stated_in") or [])]
        if not arrived:
            return
        self.pending = [c for c in self.pending if c not in arrived]
        chunk = session.execute(
            select(ChunkRow.id, DocumentVersion.id)
            .join(DocumentVersion, DocumentVersion.id == ChunkRow.document_version_id)
            .where(
                DocumentVersion.source_item_id == self.items[step.key],
                DocumentVersion.version_no == step.version,
            )
            .order_by(ChunkRow.ordinal)
        ).first()
        if chunk is None:
            return
        for row in arrived:
            self._commitment(session, row, step, chunk[0], chunk[1])

    def _person(self, session: Session, world_id: str | None, now: datetime) -> UUID | None:
        if not world_id:
            return None
        if world_id == self.me:
            return self_entity(session, self.user_id, now).id  # type: ignore[arg-type]
        return self._entity(session, "person", world_id, now)

    def _commitment(
        self, session: Session, row: dict[str, Any], step: Step, chunk_id: UUID, version_id: UUID
    ) -> None:
        now = step.moment
        body = str(row["description"])
        evidence_id = uuid7(now)
        taken = {
            (int(a), int(b))
            for a, b in session.execute(
                select(Evidence.span_start, Evidence.span_end).where(Evidence.chunk_id == chunk_id)
            )
        }
        start = next(i for i in range(len(taken) + 1) if (i, i + 1) not in taken)
        session.add(
            Evidence(
                id=evidence_id,
                user_id=self.user_id,
                source_item_id=self.items[step.key],
                document_version_id=version_id,
                chunk_id=chunk_id,
                span_start=start,
                span_end=start + 1,
                doc_start=start,
                doc_end=start + 1,
                excerpt_hash=_sha(body),
                evidence_time=now,
                observed_at=now,
                source_authority="user_explicit",
                source_reliability=0.9,
                origin_fingerprint=_sha(f"origin:{step.key}"),
                sensitivity="normal",
                data_class="synthetic",
            )
        )
        session.flush()
        stored = upsert_commitment(
            session,
            user_id=self.user_id,  # type: ignore[arg-type]
            description=body,
            owner_entity_id=self._person(session, row.get("owner"), now),
            counterparty_entity_id=self._person(session, row.get("counterparty"), now),
            due=_due(row, now),
            confidence=0.9,
            owner_confidence=UNSURE_OWNER if row.get("owner_uncertain") else SURE_OWNER,
            evidence_id=evidence_id,
            extraction_run_id=None,
            now=now,
        )
        self.commitments.setdefault(stored.id, str(row["commitment_id"]))

    # --- the replay's own names for what it stored --------------------------------------

    def _value_entity(self, session: Session, statement: Statement, now: datetime) -> UUID:
        """A relation's object by its world ID (the ledger's display is sometimes the
        subject's name: "Hira Siddiqui" states both "hira member_of fyp" and "society
        supervised_by hira"); the user is the user's own entity, a known project is that
        project."""
        value = str(statement.value)
        if value == self.me:
            return self_entity(session, self.user_id, now).id  # type: ignore[arg-type]
        if ("project", value) in self.entities:
            return self.entities[("project", value)]
        return self._entity(session, "person", value, now)

    def names(self, session: Session) -> dict[UUID, str]:
        """Entity → world ID: every entity this replay made is named by its world ID (a fact
        subject, a relation's object, a commitment party); the user's own entity is the
        persona's self."""
        out = {entity_id: name for (_kind, name), entity_id in self.entities.items()}
        mine = session.scalar(select(Entity.id).where(Entity.is_self))
        if mine is not None:
            out[mine] = self.me
        return out

    def facts(self, session: Session) -> dict[UUID, str]:
        """Stored fact → world fact (two ledger facts on one subject, predicate and qualifier
        are one stored fact: the first ledger ID names it)."""
        out: dict[UUID, str] = {}
        for fact_id in sorted({s.fact_id for v in self.by_source.values() for s in v}):
            statement = self._statement(fact_id)
            fact = self.fact(session, statement) if statement is not None else None
            if fact is not None:
                out.setdefault(fact.id, fact_id)
        return out


@dataclass
class ApiUser:
    """The replay's user, signed in to the API on the replay's simulated clock."""

    client: TestClient
    email: str
    keys: int = 0

    def ensure(self) -> None:
        if self.client.get("/api/v1/me").status_code == 401:
            login = self.client.post(
                "/api/v1/auth/login", json={"email": self.email, "password": PASSWORD}
            )
            if login.status_code != 204:
                raise RuntimeError(f"login failed: {login.status_code}")

    def key(self) -> str:
        self.keys += 1
        return f"r10-{self.keys}"


@contextmanager
def api_user(database: Database, replay: Replay, clock: SimulatedClock) -> Iterator[ApiUser]:
    """The API on the replay's database, with the scripted brief model on the brief route."""
    gateway = LlmGateway(
        adapters={"stub": StubAdapter(responder=ScriptedBriefModel())},
        routes=DEFAULT_ROUTES,
        clock=clock,
    )
    settings = harness_settings()
    app = create_app(settings=settings, engine=database.app, clock=clock, brief_gateway=gateway)
    with TestClient(app) as client:
        attach_csrf_header(client, settings.csrf_cookie_name)
        yield ApiUser(client, replay.email)


@dataclass
class WorldModelRun:
    """The scorers' outputs from one replay, and what was read on the way."""

    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    gold: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def scores(self) -> dict[str, dict[str, Any]]:
        return {
            name: SCORERS[name].score(self.gold[name], self.outputs[name]) for name in self.outputs
        }


SCORERS: dict[str, Any] = {
    "conflicts": conflicts,
    "graph": graph_scorer,
    "why_not": why_not,
    "brief": brief,
}


def run_world(
    world: Mvp2World, database: Database, *, graph: GraphRepository | None = None
) -> WorldModelRun:
    """Replay ``world`` into ``database`` and read E05, E11, E21 (base) and the Why-not check
    from the product (see the module docstring)."""
    steps = timeline(world)
    gold_conflicts = conflicts.gold(world)
    settled = {str(r["conflict_id"]) for r in why_not.gold(world)}
    scenarios = base_scenarios(world)
    events: list[tuple[datetime, int, str, dict[str, Any]]] = [
        (datetime.fromisoformat(str(r["at"])), 0, "conflict", r) for r in gold_conflicts
    ] + [
        (datetime.fromisoformat(str(r["delivery"]["deliver_at"])), 1, "brief", r) for r in scenarios
    ]
    events.sort(key=lambda e: (e[0], e[1], str(e[3].get("conflict_id") or brief.instance(e[3]))))
    first = min([s.moment for s in steps] + [e[0] for e in events])
    replay = WorldModelReplay(world, database.app)
    replay.start(first)
    clock = SimulatedClock(first.astimezone(UTC))
    e11: dict[str, Any] = {}
    asked: dict[str, dict[str, Any] | None] = {}
    briefs: dict[str, dict[str, Any]] = {}
    statuses: dict[str, int] = {}
    with api_user(database, replay, clock) as api:
        index = 0
        for moment, _order, kind, row in events:
            while index < len(steps) and steps[index].moment <= moment:
                replay.apply(steps[index])
                index += 1
            if moment.astimezone(UTC) > clock.now():
                clock.set(moment.astimezone(UTC))
            if kind == "conflict":
                conflict_id = str(row["conflict_id"])
                e11[conflict_id] = replay.observe(row, moment)
                if conflict_id in settled:
                    asked[conflict_id] = _ask_why_not(replay, api, row, statuses)
            else:
                found = _prepare(replay, api, row, statuses)
                if found is not None:
                    briefs[brief.instance(row)] = found
        for step in steps[index:]:
            replay.apply(step)
    gold_facts = {str(r["fact_id"]) for r in gold_conflicts}
    for ledger_ids in replay.disagreed():
        if not gold_facts & set(ledger_ids):
            e11[f"{world.world_id}-system-{'+'.join(ledger_ids)}"] = {"detected": True}

    assert replay.user_id is not None  # noqa: S101 - set by start()
    with tenant_transaction(database.app, replay.user_id) as session:
        names = replay.names(session)
        refs = DbRefs(
            session,
            facts=replay.facts(session),
            people=names,
            commitments=replay.commitments,
        )
        why_nots = {
            key: (why_not_adapter.why_not_output(body, refs.chunk) if body is not None else None)
            for key, body in asked.items()
        }
        mapped = {key: brief_adapter.brief_output(out, refs) for key, out in briefs.items()}
        relations = graph_adapter.read_relations(session, replay.user_id, names, graph=graph)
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
    run = WorldModelRun()
    run.outputs = {
        "conflicts": {"conflicts": e11},
        "graph": relations.outputs(),
        "why_not": why_not_adapter.outputs(why_nots),
        "brief": {"briefs": mapped},
    }
    run.gold = {
        "conflicts": gold_conflicts,
        "graph": graph_scorer.gold(world),
        "why_not": why_not.gold(world),
        "brief": scenarios,
    }
    run.diagnostics = {
        "steps": len(steps),
        "api_status": statuses,
        "commitments_proposed": len(replay.commitments),
        "commitments_never_stated": len(replay.pending),
        "graph": relations.diagnostics(),
        "why_not_asked": len(asked),
        "why_not_found": sum(1 for v in why_nots.values() if v is not None),
        "briefs": len(mapped),
        "brief_instances_not_replayed": sorted(
            brief.instance(r) for r in brief.gold(world) if r["variant"] != BASE
        ),
        "brief_unresolved_citations": unresolved,
    }
    return run


def _count(statuses: dict[str, int], key: str) -> None:
    statuses[key] = statuses.get(key, 0) + 1


def _ask_why_not(
    replay: WorldModelReplay, api: ApiUser, row: dict[str, Any], statuses: dict[str, int]
) -> dict[str, Any] | None:
    """``GET /why-not/fact_version/{chosen}`` for a settled conflict, or None (no Why-not)."""
    assert replay.user_id is not None  # noqa: S101 - set by start()
    statement = replay._statement(str(row["fact_id"]))
    with tenant_transaction(replay.engine, replay.user_id) as session:
        fact = replay.fact(session, statement) if statement is not None else None
        chosen = (
            fact.current_version_id
            if fact is not None and fact.group_status != "disputed"
            else None
        )
    if chosen is None:
        _count(statuses, "why_not:no_choice")
        return None
    api.ensure()
    response = api.client.get(f"/api/v1/why-not/fact_version/{chosen}")
    _count(statuses, f"why_not:{response.status_code}")
    if response.status_code != 200:
        return None
    body: dict[str, Any] = response.json()
    return body


def _prepare(
    replay: WorldModelReplay, api: ApiUser, row: dict[str, Any], statuses: dict[str, int]
) -> dict[str, Any] | None:
    """ "Prepare me" for the scenario's project, then the stored brief as the API serves it."""
    project = replay.entities.get(("project", str(row["project"])))
    if project is None:
        _count(statuses, "brief:no_project")
        return None
    api.ensure()
    made = api.client.post(
        "/api/v1/briefs", json={"project_id": str(project)}, headers={"Idempotency-Key": api.key()}
    )
    _count(statuses, f"brief_post:{made.status_code}")
    if made.status_code != 201:
        return None
    shown = api.client.get(f"/api/v1/briefs/{made.json()['brief']['brief_id']}")
    _count(statuses, f"brief_get:{shown.status_code}")
    if shown.status_code != 200:
        return None
    body: dict[str, Any] = shown.json()
    return body
