"""E15 adapter: the product's feedback reranker -> ``scorers.rerank`` outputs (MVP2 10, R9).

Each DS6e pair is the same question asked before and after a fact changed. Pairs are taken in
time order for one simulated user, whose feedback accumulates as a real user's would:

1. **First ranking**: the items as retrieval ranked them for the first question
   (``retrieve(row, "first")``: item IDs with their fused scores).
2. **Feedback on the first answer**: the simulated user, who now knows the new value, rates
   each item shown in the first answer's top :data:`SHOWN`: "not relevant" if it no longer
   states the current value (its graded relevance in the second state is below 2), "relevant"
   if it still does, as a real user rates both ways (team decision of 2026-12-23: before it,
   feedback could only demote) (:func:`gold_feedback`; another policy can be passed). Each
   rating goes through the product's rules (``assign_signature`` and ``apply_relevance`` in
   :mod:`autonoetic.feedback.model`): the first question's signature, Beta-smoothed counts
   per item.
3. **Second ranking**: the second question's fused list (``retrieve(row, "second")``) reordered by
   the product's reranker (:func:`autonoetic.feedback.rerank.reorder` with the one-hop weights of
   :func:`~autonoetic.feedback.model.effective`): ``score * (1 + 0.3 s)``. The reranker only
   reorders: every second ranking has exactly the items retrieval gave it.

Model-free by default: ``retrieve`` is the E15 no-feedback baseline (``scorers.rerank.no_feedback``)
with reciprocal-rank scores ``1 / (60 + rank)``, and questions are embedded with the stub
embedder. On the real stack (Z4) ``retrieve`` returns the product's fused lists for each question
(its items mapped to the gold's item IDs) and ``embedder`` is the product's.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from autonoetic.feedback.model import (
    CitedItem,
    Embed,
    FeedbackState,
    apply_relevance,
    assign_signature,
    effective,
    hops,
    nearest,
)
from autonoetic.feedback.rerank import reorder
from autonoetic.projection.embeddings import Embedder, HashingEmbedder
from autonoetic.retrieval.retrievers import RRF_K, Candidate

from autonoetic_eval.scorers import rerank as scorer

SHOWN = 5  # the items of an answer a user sees and rates (relevance@5's window)
USER = uuid5(NAMESPACE_URL, "urn:autonoetic:eval:e15-user")

Ranked = list[tuple[str, float]]  # (gold item ID, fused score), best first
Retrieve = Callable[[Mapping[str, Any], str], Ranked]
Policy = Callable[[Mapping[str, Any], Sequence[str]], dict[str, str]]  # row, shown -> labels


def baseline_retrieve(rows: Sequence[Mapping[str, Any]]) -> Retrieve:
    """The no-feedback baseline's lists, scored by reciprocal rank (model-free)."""
    lists = scorer.no_feedback([dict(r) for r in rows])["rankings"]

    def retrieve(row: Mapping[str, Any], state: str) -> Ranked:
        items = lists[str(row["pair_id"])][state]
        return [(item, round(1.0 / (RRF_K + rank), 6)) for rank, item in enumerate(items, 1)]

    return retrieve


def gold_feedback(row: Mapping[str, Any], shown: Sequence[str]) -> dict[str, str]:
    """Each shown item rated: "relevant" if it states the current value now, else "not
    relevant"."""
    now = {str(i["item_id"]): int(i["relevance"]) for i in row["second"]["items"]}
    return {item: label(now.get(item, 0)) for item in shown}


def label(relevance_now: int) -> str:
    """The simulated user's rating of an item graded ``relevance_now`` in the second state."""
    return "relevant" if relevance_now >= 2 else "not_relevant"


def _candidates(ranked: Ranked) -> list[Candidate]:
    return [
        Candidate("chunk", uuid5(NAMESPACE_URL, item), "fused", rank, score, meta={"item": item})
        for rank, (item, score) in enumerate(ranked, start=1)
    ]


def _embedded(vector: Sequence[float], model_version: str) -> Embed:
    return lambda: (vector, model_version)


def _item(candidate: Candidate) -> CitedItem:
    return CitedItem(f"item:{candidate.meta['item']}")


@dataclass
class RerankRead:
    """The scorer's outputs and what the feedback did."""

    rankings: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    ratings: int = 0
    adjusted: int = 0
    signatures: int = 0

    def outputs(self) -> dict[str, Any]:
        return {"rankings": {k: dict(v) for k, v in self.rankings.items()}}

    def diagnostics(self) -> dict[str, Any]:
        return {
            "pairs": len(self.rankings),
            "ratings": self.ratings,
            "items_moved_by_feedback": self.adjusted,
            "signatures": self.signatures,
        }


def read_rerank(
    rows: Sequence[Mapping[str, Any]],
    *,
    retrieve: Retrieve | None = None,
    policy: Policy = gold_feedback,
    embedder: Embedder | None = None,
) -> RerankRead:
    """Run the E15 protocol through the product's feedback rules; see the module docstring."""
    retrieve = retrieve or baseline_retrieve(rows)
    embedder = embedder or HashingEmbedder()
    state = FeedbackState()
    read = RerankRead()
    for row in sorted(rows, key=lambda r: (str(r["first"]["at"]), str(r["pair_id"]))):
        pair = str(row["pair_id"])
        question = str(row["query"])
        vector = embedder.embed([question])[0]
        first = retrieve(row, "first")
        shown = [item for item, _ in first[:SHOWN]]
        answer = uuid5(NAMESPACE_URL, f"urn:autonoetic:eval:e15:{pair}:first")
        labels = policy(row, shown)
        if labels:
            sid = assign_signature(state, USER, answer, _embedded(vector, embedder.model_version))
            for item, label in labels.items():
                ref = uuid5(NAMESPACE_URL, item)
                apply_relevance(state, sid, answer, ref, label, CitedItem(f"item:{item}"))
                read.ratings += 1
        candidates = _candidates(retrieve(row, "second"))
        items = [_item(c) for c in candidates]
        near = hops(nearest(state.signatures, vector, embedder.model_version))
        reordered = reorder(candidates, items, effective(near, state.weights, items))
        read.adjusted += sum(1 for c in reordered if "feedback" in c.meta)
        read.rankings[pair] = {
            "first": shown + [item for item, _ in first[SHOWN:]],
            "second": [str(c.meta["item"]) for c in reordered],
        }
    read.signatures = len(state.signatures)
    return read


def score_rerank(rows: Sequence[Mapping[str, Any]], read: RerankRead) -> dict[str, Any]:
    """E15 on the adapter's outputs, with what the feedback did."""
    return {**scorer.score([dict(r) for r in rows], read.outputs()), **read.diagnostics()}
