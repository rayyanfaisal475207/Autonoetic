"""MVP 2 scorers (F13; mvp2/README.md §8, metrics E04–E21 and the
REQ-4.10-05 Why-not check).

Each scorer module has the same shape, so the model-free run (``autonoetic_eval.mvp2.run``)
treats them alike:

* ``METRIC``: the metric ID, ``GOLD``: what it reads from a world;
* ``gold(world)``: the gold rows from a built world;
* ``score(gold, outputs)``: the metrics, with a headline ``score`` in [0, 1];
* ``oracle(gold)``: the outputs a perfect system gives (it scores 1.0);
* ``stub(gold)``: the outputs of a system that produces nothing (it scores 0).

Outputs are plain JSON, keyed by the gold row's ID, so a real system's adapter only has to
write the same shape. A missing output is scored as wrong, never skipped: a system that
records nothing for a case scores 0 on it, even where the right behaviour is to abstain.
"""

from collections.abc import Iterable
from typing import Any


def norm(value: object) -> str:
    """Case-, comma- and whitespace-insensitive text, as the MVP 1 scorers compare answers."""
    return " ".join(str(value).casefold().replace(",", " ").split())


def contains(text: str | None, value: str | None) -> bool:
    return bool(text) and bool(value) and norm(value) in norm(text)


def ratio(part: float, whole: float) -> float:
    """``part / whole``, or 0.0 when there is nothing to divide (nothing found, nothing given)."""
    return round(part / whole, 4) if whole else 0.0


def f1(precision: float, recall: float) -> float:
    return round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0


def prf(true_positive: int, predicted: int, relevant: int) -> dict[str, float]:
    precision = ratio(true_positive, predicted)
    recall = ratio(true_positive, relevant)
    return {"precision": precision, "recall": recall, "f1": f1(precision, recall)}


def mean(values: Iterable[float | None]) -> float:
    kept = [v for v in values if v is not None]
    return round(sum(kept) / len(kept), 4) if kept else 0.0


def evidence_sources(evidence: Iterable[dict[str, Any]]) -> list[str]:
    """World source references of gold evidence rows; a user correction is
    ``correction:<step>``."""
    out: list[str] = []
    for row in evidence:
        if row.get("kind") == "user_correction":
            out.append(f"correction:{row['step']}")
        elif row.get("source"):
            out.append(str(row["source"]))
    return list(dict.fromkeys(out))
