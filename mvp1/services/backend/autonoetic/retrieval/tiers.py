"""The tier weight, applied after fusion and feedback reweighting (C16, implementation plan
"Retrieval plan" step 4; mvp2/README.md §8 MVP2 6).

Each candidate's score is multiplied by the weight of its information tier, and the package is
reordered by the result:

* ``durable`` 1.0, ``possible_interest`` 0.5, ``temporary`` 0.3 (the plan's values,
  provisional; also its "demoted information has reduced influence" check);
* the tier is the fact version's ``retention_tier`` (one of the four memory dimensions,
  ``fact_versions``), read from the database for the package's fact versions;
* a document passage or a calendar event has no tier (the dimension belongs to memory items,
  not to what a source states): weight 1.0. A passage is what the user's own source says, and
  the plan's tiers are about how strongly a learned item is retained, so discounting it would
  rank a source below the memory learned from it.

**The weight never changes eligibility or what is in the package.** It applies to the fused,
revalidated, already cut package and only reorders it: the output is the same set (checked,
:class:`TierChangedPackageError` otherwise). Ties keep the order they came in (fusion, then
feedback). Each candidate records its tier, the weight and the score before it in
``meta["tier"]``, so the trace and the Why show what the weight did.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from autonoetic_contracts.enums import RetentionTier
from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.retrieval.retrievers import Candidate

TIER_WEIGHTS: dict[str, float] = {
    RetentionTier.DURABLE.value: 1.0,
    RetentionTier.POSSIBLE_INTEREST.value: 0.5,
    RetentionTier.TEMPORARY.value: 0.3,
}
NO_TIER_WEIGHT = 1.0  # document passages and calendar events


class TierChangedPackageError(RuntimeError):
    """The tier weight's output is not the set it was given (it must only reorder)."""


@dataclass(frozen=True)
class TierInfo:
    """What the tier weight did for one question (counts only, for the trace)."""

    weighted: int = 0  # items whose weight is not 1.0
    moved: int = 0  # items whose position changed

    def trace(self) -> dict[str, Any]:
        return {"weights": dict(TIER_WEIGHTS), "weighted": self.weighted, "moved": self.moved}


def weight_of(tier: str | None) -> float:
    if tier is None:
        return NO_TIER_WEIGHT
    return TIER_WEIGHTS[tier]


def fact_tiers(session: Session, candidates: Sequence[Candidate]) -> dict[str, str]:
    """``retention_tier`` of the package's fact versions, by version ID (one read)."""
    ids = [c.id for c in candidates if c.kind == "fact_version"]
    if not ids:
        return {}
    rows = session.execute(
        text("SELECT id, retention_tier FROM fact_versions WHERE id = ANY(:ids)"), {"ids": ids}
    )
    return {str(version_id): tier for version_id, tier in rows}


def reorder(
    candidates: Sequence[Candidate], tiers: dict[str, str]
) -> tuple[list[Candidate], TierInfo]:
    """The candidates by ``score * tier weight`` (ties keep their order), renumbered."""
    scored = []
    for index, candidate in enumerate(candidates):
        tier = tiers.get(str(candidate.id)) if candidate.kind == "fact_version" else None
        weight = weight_of(tier)
        meta = {
            **candidate.meta,
            "tier": {"tier": tier, "weight": weight, "score_before": candidate.score},
        }
        scored.append((candidate.score * weight, index, candidate, meta))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))
    out = [
        replace(c, rank=position, score=round(score, 6), meta=meta)
        for position, (score, _, c, meta) in enumerate(scored, start=1)
    ]
    if sorted((c.kind, str(c.id)) for c in out) != sorted((c.kind, str(c.id)) for c in candidates):
        raise TierChangedPackageError("the tier weight changed which items are in the package")
    info = TierInfo(
        weighted=sum(1 for c in out if c.meta["tier"]["weight"] != NO_TIER_WEIGHT),
        moved=sum(1 for position, (_, index, _, _) in enumerate(scored) if position != index),
    )
    return out, info


def apply_tier_weight(
    session: Session, candidates: Sequence[Candidate]
) -> tuple[list[Candidate], TierInfo]:
    return reorder(candidates, fact_tiers(session, candidates))
