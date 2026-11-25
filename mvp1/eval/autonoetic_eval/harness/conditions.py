"""The experimental conditions (implementation plan, "Experimental design").

| Condition | Context given to the model |
|---|---|
| A, stateless | nothing |
| B, conventional RAG | the top chunks by semantic similarity (Chroma, the same embedding model) |
| B′, recency | chunks of the most recently added documents |
| C, Autonoetic reactive | current facts and calendar events, then chunks |

Every condition uses the same model route (``answer``), prompt and output schema, and every
retrieved item passes ``retrieval_eligible`` first. These are the F10 skeleton retrievers; the
MVP1 6 answer service replaces them behind the same interface, with the same condition flags.
"""

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from autonoetic.db.engine import tenant_transaction
from autonoetic.llm_gateway import CallContext, GatewayError, Message
from autonoetic.projection.vector_store import chunk_collection
from autonoetic_contracts.enums import DataClass
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic_eval.harness.stack import Stack

PROMPT_ID = "eval-answer"
PROMPT_VERSION = "1"
TOP_K = 10
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {
    "the",
    "and",
    "for",
    "what",
    "when",
    "where",
    "who",
    "which",
    "is",
    "are",
    "was",
    "my",
    "me",
    "of",
    "to",
    "in",
    "on",
    "at",
    "a",
    "an",
    "do",
    "does",
    "it",
    "i",
    "with",
}


class Condition(StrEnum):
    A = "A"
    B = "B"
    B_PRIME = "B_prime"
    C = "C"


class AnswerOut(BaseModel):
    """The one output schema every condition uses."""

    model_config = ConfigDict(extra="forbid")
    answer: str = Field(default="", max_length=2000)
    abstain: bool = False
    citations: list[str] = Field(default_factory=list, max_length=20)


@dataclass(frozen=True)
class Retrieved:
    key: str  # K1, K2... as shown to the model
    kind: str  # chunk | fact | event
    id: str
    text: str
    ref: dict[str, Any]  # what the scorers compare with gold evidence
    user_id: UUID


@dataclass
class CaseOutput:
    answer: str
    abstain: bool
    citations: list[str]
    retrieved: list[Retrieved] = field(default_factory=list)
    latency_ms: float = 0.0
    error: str | None = None

    def as_json(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "abstain": self.abstain,
            "citations": self.citations,
            "retrieved": [{"key": r.key, "kind": r.kind, "id": r.id} for r in self.retrieved],
        }


def _words(value: str) -> set[str]:
    return {w for w in _WORD.findall(value.lower()) if len(w) > 2 and w not in _STOP}


def _overlap(question: set[str], value: str) -> int:
    return len(question & _words(value))


def _chunk_rows(session: Session, chunk_ids: list[str]) -> dict[str, Any]:
    if not chunk_ids:
        return {}
    rows = session.execute(
        text(
            "SELECT c.id::text, c.text, c.user_id, v.source_item_id, v.version_no,"
            " c.char_start, c.char_end FROM chunks c JOIN document_versions v"
            " ON v.id = c.document_version_id WHERE c.id::text = ANY(:ids)"
        ),
        {"ids": chunk_ids},
    ).all()
    return {r[0]: r for r in rows}


def _chunk_items(
    session: Session, chunk_ids: list[str], now: datetime
) -> list[tuple[str, str, dict[str, Any], UUID]]:
    rows = _chunk_rows(session, chunk_ids)
    out = []
    for chunk_id in chunk_ids:
        row = rows.get(chunk_id)
        if row is None:
            continue
        eligible = session.execute(
            text("SELECT retrieval_eligible('chunk', :c, 'chat', false, :t)"),
            {"c": chunk_id, "t": now},
        ).scalar_one()
        if eligible:
            ref = {
                "type": "chunk",
                "item_id": str(row[3]),
                "version_no": row[4],
                "doc_start": row[5],
                "doc_end": row[6],
            }
            out.append((chunk_id, row[1], ref, row[2]))
    return out


def semantic_chunks(
    stack: Stack, session: Session, user_id: UUID, question: str, now: datetime
) -> list[Any]:
    collection = chunk_collection(user_id, stack.embedder.model_version)
    try:
        hits = stack.vectors.query(collection, stack.embedder.embed([question])[0], 20)
    except Exception:  # noqa: BLE001 - no collection yet means nothing to retrieve
        hits = []
    return _chunk_items(session, [h[0] for h in hits], now)


def recent_chunks(session: Session, now: datetime) -> list[Any]:
    ids = [
        r[0]
        for r in session.execute(
            text(
                "SELECT c.id::text FROM chunks c"
                " JOIN document_versions v ON v.id = c.document_version_id"
                " JOIN source_items i ON i.id = v.source_item_id WHERE i.item_kind = 'upload'"
                " ORDER BY v.created_at DESC, c.ordinal LIMIT 40"
            )
        )
    ]
    return _chunk_items(session, ids, now)


def current_facts(session: Session, question: set[str], now: datetime) -> list[Any]:
    rows = session.execute(
        text(
            "SELECT v.id::text, f.predicate, coalesce(f.qualifier_key, ''), e.display_name,"
            " v.value_display, v.user_id, v.created_by FROM fact_versions v"
            " JOIN facts f ON f.id = v.fact_id"
            " JOIN entities e ON e.id = f.subject_entity_id"
            " WHERE retrieval_eligible('fact_version', v.id, 'chat', false, :t)"
        ),
        {"t": now},
    ).all()
    out = []
    for version_id, predicate, qualifier, subject, value, user_id, created_by in rows:
        statement = f"{subject} {qualifier} {predicate.replace('_', ' ')}: {value}"
        spans = [
            {"item_id": str(s[0]), "version_no": s[1], "doc_start": s[2], "doc_end": s[3]}
            for s in session.execute(
                text(
                    "SELECT e.source_item_id, dv.version_no, e.doc_start, e.doc_end"
                    " FROM fact_version_evidence fe JOIN evidence e ON e.id = fe.evidence_id"
                    " JOIN document_versions dv ON dv.id = e.document_version_id"
                    " WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
                ),
                {"v": version_id},
            )
        ]
        ref = {"type": "fact", "spans": spans, "user_correction": created_by == "user"}
        out.append((_overlap(question, statement), version_id, statement, ref, user_id))
    out.sort(key=lambda r: (-r[0], r[1]))
    return [(v, s, ref, u) for score, v, s, ref, u in out if score > 0]


def current_events(session: Session, question: set[str]) -> list[Any]:
    rows = session.execute(
        text(
            "SELECT e.id::text, e.provider_event_id, s.provider_container_id,"
            " coalesce(e.title, ''),"
            " coalesce(e.location, ''), coalesce(e.start_at::text, e.start_date::text, ''),"
            " e.status, e.user_id FROM calendar_events e JOIN sources s ON s.id = e.source_id"
            " WHERE calendar_event_eligible(e.id, 'chat')"
        )
    ).all()
    out = []
    for event_id, provider_id, calendar_id, title, location, start, status, user_id in rows:
        statement = f"{title} at {start} {location} ({status})"
        ref = {"type": "event", "calendar_id": calendar_id, "event_id": provider_id}
        out.append((_overlap(question, statement), event_id, statement, ref, user_id))
    out.sort(key=lambda r: (-r[0], r[1]))
    return [(e, s, ref, u) for score, e, s, ref, u in out if score > 0]


def retrieve(
    condition: Condition, stack: Stack, user_id: UUID, question: str, now: datetime
) -> list[Retrieved]:
    if condition is Condition.A:
        return []
    words = _words(question)
    with tenant_transaction(stack.engines.app, user_id) as session:
        items: list[tuple[str, str, str, dict[str, Any], UUID]] = []
        if condition is Condition.B:
            items = [("chunk", *c) for c in semantic_chunks(stack, session, user_id, question, now)]
        elif condition is Condition.B_PRIME:
            items = [("chunk", *c) for c in recent_chunks(session, now)]
        else:
            items = [("fact", *f) for f in current_facts(session, words, now)[:3]]
            items += [("event", *e) for e in current_events(session, words)[:3]]
            items += [
                ("chunk", *c) for c in semantic_chunks(stack, session, user_id, question, now)
            ]
    return [
        Retrieved(f"K{i + 1}", kind, item_id, body, ref, owner)
        for i, (kind, item_id, body, ref, owner) in enumerate(items[:TOP_K])
    ]


SYSTEM = (
    "Answer the user's question using only the numbered context. If the context does not "
    "state the answer, set abstain to true and leave the answer empty. List the context keys "
    "you used in citations."
)


def answer(
    condition: Condition, stack: Stack, user_id: UUID, question: str, now: datetime
) -> CaseOutput:
    started = time.perf_counter()
    retrieved = retrieve(condition, stack, user_id, question, now)
    context = "\n".join(f"[{r.key}] {r.text}" for r in retrieved) or "(no context)"
    messages = [
        Message("system", SYSTEM),
        Message("user", f"Question: {question}\n\nContext:\n{context}"),
    ]
    ctx = CallContext(
        data_class=DataClass.SYNTHETIC,
        purpose=f"eval:{condition.value}",
        prompt_id=PROMPT_ID,
        prompt_version=PROMPT_VERSION,
        user_id=user_id,
    )
    try:
        result = stack.gateway.generate_structured(ctx, "answer", messages, AnswerOut)
    except GatewayError as exc:
        return CaseOutput(
            "", True, [], retrieved, (time.perf_counter() - started) * 1000, type(exc).__name__
        )
    out = result.value
    return CaseOutput(
        out.answer,
        out.abstain,
        list(out.citations),
        retrieved,
        (time.perf_counter() - started) * 1000,
    )
