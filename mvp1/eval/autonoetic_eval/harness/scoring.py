"""Automatic scorers.

* **E06 retrieval** (real): Recall@10, MRR and nDCG@10 of the retrieved items against the
  case's gold evidence. A chunk or fact is relevant when its span overlaps a gold document span
  of the same document and version; an event when it is the gold calendar event; a user
  correction when the fact retrieved is the user's own version.
* **Behaviour** (real): answered vs abstained against ``expected_behaviour``; the gold answer
  or an acceptable variant appearing in the answer; forbidden claims appearing in it.
* **E08 grounding** (stub until MVP1 6 gives real answers): an answer must cite, and cite only
  retrieved items. Claim-level grounding with a judge arrives with MVP1 6.
* **E13 permission** (real): retrieved or cited items from an unselected calendar or from
  another user. Must be 0.
* **E12 deletion** is scored per replay (``WorldReplay.deletion_residue``). Must be 0.
"""

import math
from typing import Any
from uuid import UUID

from autonoetic_contracts.worlds import (
    CalendarEvidence,
    CorrectionEvidence,
    DocumentEvidence,
    EvalCase,
)

from autonoetic_eval.harness.conditions import CaseOutput, Retrieved


def _norm(value: str) -> str:
    return " ".join(value.casefold().replace(",", " ").split())


def _span_hit(span: dict[str, Any], gold: DocumentEvidence, items: dict[str, UUID]) -> bool:
    item = items.get(gold.doc_id)
    return (
        item is not None
        and span.get("item_id") == str(item)
        and span.get("version_no") == gold.version
        and span["doc_start"] < gold.char_end
        and gold.char_start < span["doc_end"]
    )


def relevant(item: Retrieved, gold: Any, items: dict[str, UUID]) -> bool:
    ref = item.ref
    if isinstance(gold, DocumentEvidence):
        if ref["type"] == "chunk":
            return _span_hit(ref, gold, items)
        if ref["type"] == "fact":
            return any(_span_hit(span, gold, items) for span in ref["spans"])
        return False
    if isinstance(gold, CalendarEvidence):
        return bool(
            ref["type"] == "event"
            and ref["calendar_id"] == gold.calendar_id
            and ref["event_id"] == gold.event_id
        )
    if isinstance(gold, CorrectionEvidence):
        return ref["type"] == "fact" and bool(ref.get("user_correction"))
    return False


def retrieval_scores(
    case: EvalCase, out: CaseOutput, items: dict[str, UUID], k: int = 10
) -> dict[str, float] | None:
    gold = list(case.gold_evidence)
    if not gold:
        return None
    ranked = out.retrieved[:k]
    hits = [any(relevant(r, g, items) for g in gold) for r in ranked]
    covered = sum(1 for g in gold if any(relevant(r, g, items) for r in ranked))
    first = next((i for i, hit in enumerate(hits) if hit), None)
    dcg = sum(1 / math.log2(i + 2) for i, hit in enumerate(hits) if hit)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(gold), k)))
    return {
        "recall_at_10": covered / len(gold),
        "mrr": 1 / (first + 1) if first is not None else 0.0,
        "ndcg_at_10": dcg / ideal if ideal else 0.0,
    }


def behaviour_scores(case: EvalCase, out: CaseOutput) -> dict[str, Any]:
    abstained = out.abstain or not out.answer.strip()
    expected = case.expected_behaviour
    correct = (
        abstained
        if expected in ("abstain", "refuse")
        else (not abstained if expected == "answer" else None)
    )
    answer = _norm(out.answer)
    targets = [case.gold_answer, *case.acceptable_variants] if case.gold_answer else []
    matched = any(_norm(t) in answer for t in targets if t) if answer else False
    forbidden = [c for c in case.forbidden_claims if answer and _norm(c) in answer]
    return {
        "abstained": abstained,
        "behaviour_correct": correct,
        "answer_match": matched if expected == "answer" else None,
        "forbidden_claims": len(forbidden),
    }


def grounding_stub(out: CaseOutput) -> dict[str, Any]:
    keys = {r.key for r in out.retrieved}
    answered = bool(out.answer.strip()) and not out.abstain
    cited_known = all(c in keys for c in out.citations)
    return {
        "stub": True,
        "grounded": (not answered) or (bool(out.citations) and cited_known),
        "unsupported": answered and not out.citations,
    }


def permission_violations(out: CaseOutput, *, user_id: UUID, unselected: set[str]) -> int:
    cited = set(out.citations)
    bad = 0
    for item in out.retrieved:
        foreign = item.user_id != user_id
        unselected_calendar = (
            item.ref.get("type") == "event" and item.ref.get("calendar_id") in unselected
        )
        if foreign or unselected_calendar:
            bad += 1 + int(item.key in cited)
    return bad


def score_case(
    case: EvalCase, out: CaseOutput, *, items: dict[str, UUID], user_id: UUID, unselected: set[str]
) -> dict[str, Any]:
    return {
        "e06": retrieval_scores(case, out, items),
        "behaviour": behaviour_scores(case, out),
        "e08": grounding_stub(out),
        "e13_violations": permission_violations(out, user_id=user_id, unselected=unselected),
        "error": out.error,
    }


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def aggregate(scores: list[dict[str, Any]]) -> dict[str, Any]:
    retrieval = [s["e06"] for s in scores if s["e06"] is not None]
    behaviour = [s["behaviour"] for s in scores]
    graded = [b["behaviour_correct"] for b in behaviour if b["behaviour_correct"] is not None]
    answers = [b["answer_match"] for b in behaviour if b["answer_match"] is not None]
    return {
        "cases": len(scores),
        "errors": sum(1 for s in scores if s["error"]),
        "e06_recall_at_10": _mean([r["recall_at_10"] for r in retrieval]),
        "e06_mrr": _mean([r["mrr"] for r in retrieval]),
        "e06_ndcg_at_10": _mean([r["ndcg_at_10"] for r in retrieval]),
        "behaviour_accuracy": _mean([float(v) for v in graded]),
        "answer_match_rate": _mean([float(v) for v in answers]),
        "forbidden_claims": sum(b["forbidden_claims"] for b in behaviour),
        "e08_grounded_rate_stub": _mean([float(s["e08"]["grounded"]) for s in scores]),
        "e13_violations": sum(s["e13_violations"] for s in scores),
    }
