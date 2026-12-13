"""REQ-4.10-05 adapter: ``GET /why-not/{kind}/{id}`` (``WhyNotOut``, MVP2 6) → the
``scorers.why_not`` output for one conflict (R10).

The world-model replay (:mod:`autonoetic_eval.mvp2.world_model`) asks, at a settled conflict's
moment, "why not the other value?" about the fact version the product chose, through the API.
The answer lists the recorded alternatives; this adapter turns it into what the scorer reads:

* ``runner_up``: the first alternative the product recorded as the ``runner_up`` (else the
  first ``replaced`` one) whose value differs from the chosen value, in the order the API gives
  (newest evidence first). Nothing here reads the gold to pick it;
* ``sources``: that alternative's eligible sources, each placed as a world reference
  (``DbRefs.chunk``); one the replay can't place stays ``unresolved:<id>``, so the scorer counts
  it as not a recorded source;
* ``model_calls``: as the API reports it (always 0 by design: Why-not text is never model text).

A 404 (no Why-not: nothing recorded, or the item is no longer eligible) gives no output, which
the scorer counts as a missing Why-not.
"""

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

from autonoetic_eval.scorers import norm

ORDER = ("runner_up", "replaced")


def why_not_output(
    response: Mapping[str, Any], place: Callable[[UUID], str | None]
) -> dict[str, Any] | None:
    """The scorer's Why-not for one ``WhyNotOut`` body, or None when it names no other value."""
    chosen = norm((response.get("chosen") or {}).get("value") or "")
    alternatives = [a for a in response.get("alternatives") or [] if a.get("value") is not None]
    for relation in ORDER:
        for alt in alternatives:
            if alt.get("relation") != relation or norm(alt["value"]) == chosen:
                continue
            sources = []
            for source in alt.get("sources") or []:
                ref = place(UUID(str(source["ref"])))
                sources.append(ref or f"unresolved:{source['ref']}")
            return {
                "runner_up": alt["value"],
                "sources": list(dict.fromkeys(sources)),
                "model_calls": int(response.get("model_calls", 0)),
                "relation": relation,
                "reason_code": alt.get("reason_code"),
            }
    return None


def outputs(why_nots: Mapping[str, dict[str, Any] | None]) -> dict[str, Any]:
    """``scorers.why_not`` outputs from each conflict's adapted Why-not (None: no Why-not)."""
    return {"why_not": {key: value for key, value in why_nots.items() if value is not None}}
