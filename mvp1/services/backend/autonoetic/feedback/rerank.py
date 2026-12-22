"""The feedback reranker, applied after retrieval's fusion (MVP2 10; REQ-4.17-08; PERF-11).

:func:`rerank` takes the fused, revalidated package (condition C) and the question's embedding
(the one semantic retrieval already made), finds the user's signatures one hop from the
question, reads their weights for the package's items and sources, and reorders the package by
``score_rrf * (1 + 0.3 s)`` (:mod:`autonoetic.feedback.model`).

**Feedback never affects eligibility.** The reranker only reorders the candidates it is given:
retrieval revalidated each of them with ``retrieval_eligible`` before fusion, and the output is
the same set (checked, :class:`EligibilityChangedError` otherwise). An item that was not eligible
is not in the input, whatever its weight; an item with a negative weight is demoted, never
dropped, so the only support for a required slot stays in the package.

Each reranked item keeps its fused score in ``meta["feedback"]`` with the weight, the signature
and its similarity: the Why says when feedback moved an item. At most three reads (signatures,
the items' sources, their weights), all in the answer's tenant transaction; with no signature
near the question, one.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.feedback.model import (
    CitedItem,
    Signature,
    Weight,
    WeightKey,
    effective,
    hops,
    item_key,
    multiplier,
    nearest,
    source_key,
)
from autonoetic.feedback.store import document_versions
from autonoetic.retrieval.retrievers import Candidate


class EligibilityChangedError(RuntimeError):
    """The reranker's output is not the set it was given (it must only reorder)."""


@dataclass(frozen=True)
class RerankInfo:
    """What the reranker did for one question (IDs and counts only, for the trace)."""

    signature_id: UUID | None = None  # the most similar signature one hop from the question
    similarity: float | None = None
    signatures: int = 0  # signatures one hop from the question
    adjusted: int = 0  # items whose score feedback changed
    ms: float = 0.0

    def trace(self) -> dict[str, Any]:
        return {
            "signature_id": str(self.signature_id) if self.signature_id else None,
            "similarity": round(self.similarity, 6) if self.similarity is not None else None,
            "signatures": self.signatures,
            "adjusted": self.adjusted,
        }


def cited_item(
    candidate: Candidate,
    sources: dict[UUID, tuple[UUID, str]],
    versions: dict[tuple[UUID, UUID], UUID] | None = None,
) -> CitedItem:
    """The candidate's canonical item and source, as citation feedback recorded them."""
    item = candidate.source_item_id
    source, source_type = sources.get(item, (None, None)) if item else (None, None)
    version = (versions or {}).get((candidate.id, item)) if item else None
    return CitedItem(
        item_key(candidate.kind, candidate.id, item, version), source_key(source, source_type)
    )


def reorder(
    candidates: Sequence[Candidate], items: Sequence[CitedItem], weights: dict[str, Weight]
) -> list[Candidate]:
    """The candidates by ``score * (1 + ALPHA * s)`` (ties keep their fused order), renumbered.
    The same set, always."""
    scored = []
    for index, (candidate, item) in enumerate(zip(candidates, items, strict=True)):
        weight = weights.get(item.item_key)
        if weight is None or weight.s == 0:
            scored.append((candidate.score, index, candidate, candidate.meta))
            continue
        factor = multiplier(weight.s)
        meta = {
            **candidate.meta,
            "feedback": {
                "weight": round(weight.s, 6),
                "multiplier": round(factor, 6),
                "fused_score": candidate.score,
                "signature_id": str(weight.signature_id),
                "similarity": round(weight.similarity, 6),
                "scope": weight.scope,
            },
        }
        scored.append((candidate.score * factor, index, candidate, meta))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))
    out = [
        replace(c, rank=position, score=round(score, 6), meta=meta)
        for position, (score, _, c, meta) in enumerate(scored, start=1)
    ]
    if sorted((c.kind, str(c.id)) for c in out) != sorted((c.kind, str(c.id)) for c in candidates):
        raise EligibilityChangedError("the reranker changed which items are in the package")
    return out


def _signatures(session: Session, user_id: UUID, model_version: str) -> dict[UUID, Signature]:
    return {
        sid: Signature(model_version, [float(v) for v in centroid], count)
        for sid, centroid, count in session.execute(
            text(
                "SELECT id, centroid, example_count FROM query_signatures"
                " WHERE user_id = :u AND model_version = :m"
            ),
            {"u": user_id, "m": model_version},
        )
    }


def rerank(
    session: Session,
    user_id: UUID,
    candidates: Sequence[Candidate],
    embedding: Sequence[float],
    model_version: str,
) -> tuple[list[Candidate], RerankInfo]:
    """Reorder the fused package by the user's relevance feedback for questions like this one."""
    started = time.perf_counter()

    def done(out: list[Candidate], **info: Any) -> tuple[list[Candidate], RerankInfo]:
        return out, RerankInfo(ms=round((time.perf_counter() - started) * 1000, 3), **info)

    if not candidates:
        return done([])
    near = hops(nearest(_signatures(session, user_id, model_version), embedding, model_version))
    if not near:
        return done(list(candidates))
    item_ids = list({c.source_item_id for c in candidates if c.source_item_id})
    sources: dict[UUID, tuple[UUID, str]] = (
        {
            item: (source, source_type)
            for item, source, source_type in session.execute(
                text(
                    "SELECT i.id, i.source_id, s.source_type FROM source_items i"
                    " JOIN sources s ON s.id = i.source_id WHERE i.id = ANY(:ids)"
                ),
                {"ids": item_ids},
            )
        }
        if item_ids
        else {}
    )
    versions = document_versions(
        session,
        [c.id for c in candidates if c.kind == "chunk" and c.source_item_id],
        [c.id for c in candidates if c.kind == "fact_version" and c.source_item_id],
    )
    items = [cited_item(c, sources, versions) for c in candidates]
    weights: dict[WeightKey, tuple[int, int]] = {
        (sid, scope, key): (pos, neg)
        for sid, scope, key, pos, neg in session.execute(
            text(
                "SELECT signature_id, scope, item_key, pos, neg FROM retrieval_feedback_weights"
                " WHERE user_id = :u AND signature_id = ANY(:s) AND ("
                " (scope = 'item' AND item_key = ANY(:i))"
                " OR (scope = 'source' AND item_key = ANY(:k)))"
            ),
            {
                "u": user_id,
                "s": [sid for _, sid in near],
                "i": list({i.item_key for i in items}),
                "k": list({i.source_key for i in items if i.source_key}),
            },
        )
    }
    found = effective(near, weights, items)
    out = reorder(candidates, items, found)
    adjusted = sum(1 for c in out if "feedback" in c.meta)
    return done(
        out,
        signature_id=near[0][1],
        similarity=near[0][0],
        signatures=len(near),
        adjusted=adjusted,
    )
