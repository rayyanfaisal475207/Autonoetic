"""Evidence package v2 (MVP2 6; main plan "Evidence package schema"; mvp2/README.md §8 MVP2 6).

The answer pipeline's package (``autonoetic.answers.evidence.EvidencePackage``) keeps its
labelled items for the model. This module adds what v2 records about them and about the
retrieval, all read from PostgreSQL in the answer's tenant transaction:

* per item: ``source_type`` (upload, calendar, drive, gmail, user), authority, reliability,
  evidence time, freshness, the **independence group**
  (:func:`autonoetic.retrieval.independence.annotate`), the retrievers that found it and its
  rank in each, and its graph paths;
* ``conflicts``: disputed facts, by claim;
* ``blocked``: the user's sources withheld from retrieval and candidates revalidation
  refused, counted by access reason (never their content; :func:`blocked_counts`);
* ``flags``: ``graph_unavailable`` when the graph retriever ran on the PostgreSQL fallback.

:func:`disclosures` turns these into what an answer must say: some sources could not be used
(``missing_access``), cited evidence may be out of date (``stale``), sources disagree
(``conflicting``), or something the question asked is stated by nothing found
(``missing_<slot>``, R5). The v2 document (:func:`package_v2`) holds IDs, codes and scores only, so
the decision trace can keep it (REQ-4.9-14).
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.answers.evidence import EvidencePackage, is_flagged, is_untrusted
from autonoetic.retrieval.retrievers import Candidate

# Reasons that mean the user's own data was withheld by a permission or a choice they made:
# an answer discloses them as missing access. "not_current" is ordinary currency, not access.
ACCESS_REASONS = frozenset(
    {
        "permission_lost",
        "excluded",
        "deleting",
        "consent_withdrawn",
        "sensitivity",
        "removed",
        "not_permitted",
    }
)
DISCLOSURES = ("missing_access", "stale", "conflicting")


def _source_reason(blocked: str | None, policy: str | None, status: str | None) -> str | None:
    if blocked and blocked != "none":
        return blocked
    if policy and policy != "usable":
        return "excluded" if policy == "excluded" else "deleting"
    if status and status != "active":
        return "excluded" if status == "excluded" else "removed"
    return None


def block_reason(
    session: Session, kind: str, ref: UUID, *, include_history: bool, now: datetime
) -> str | None:
    """Why ``retrieval_eligible`` refused this item, as a reason code (None: not visible)."""
    if kind == "chunk":
        row = session.execute(
            text(
                "SELECT s.retrieval_blocked_reason, s.retained_data_policy, i.status,"
                " document_version_is_current(v.id), v.searchable FROM chunks c"
                " JOIN document_versions v ON v.id = c.document_version_id"
                " JOIN source_items i ON i.id = v.source_item_id"
                " JOIN sources s ON s.id = i.source_id WHERE c.id = :r"
            ),
            {"r": ref},
        ).first()
        if row is None:
            return None
        reason = _source_reason(row[0], row[1], row[2])
        if reason:
            return reason
        if not include_history and not row[3]:
            return "not_current"
        return "not_permitted" if row[4] else "not_searchable"
    if kind == "fact_version":
        row = session.execute(
            text("SELECT claim_status, valid_until, created_by FROM fact_versions WHERE id = :r"),
            {"r": ref},
        ).first()
        if row is None:
            return None
        status, until, by = row
        if status == "deleted":
            return "removed"
        if status != "current" and not include_history:
            return "not_current"
        if until is not None and until <= now and not include_history:
            return "not_current"
        if by == "user":
            return "not_permitted"
        for source in session.execute(
            text(
                "SELECT s.retrieval_blocked_reason, s.retained_data_policy, i.status"
                " FROM fact_version_evidence fe JOIN evidence e ON e.id = fe.evidence_id"
                " JOIN source_items i ON i.id = e.source_item_id"
                " JOIN sources s ON s.id = i.source_id"
                " WHERE fe.fact_version_id = :r AND fe.role = 'supports'"
                " ORDER BY e.evidence_time"
            ),
            {"r": ref},
        ):
            reason = _source_reason(*source)
            if reason:
                return reason
        return "not_current" if not include_history else "not_permitted"
    if kind == "calendar_event":
        row = session.execute(
            text(
                "SELECT s.retrieval_blocked_reason, s.retained_data_policy, i.status"
                " FROM calendar_events e JOIN sources s ON s.id = e.source_id"
                " JOIN source_items i ON i.id = e.source_item_id WHERE e.id = :r"
            ),
            {"r": ref},
        ).first()
        if row is None:
            return None
        return _source_reason(*row) or "not_permitted"
    return "not_permitted"


def blocked_counts(
    session: Session,
    dropped: Iterable[tuple[str, UUID]],
    *,
    include_history: bool,
    now: datetime,
) -> list[dict[str, Any]]:
    """What of the user's own data the answer could not use, by access reason: never IDs or
    content. ``unit`` "source": the user's sources withheld from retrieval (disconnected,
    excluded, being deleted, permission lost; RLS keeps it to the user's own), whether or not
    the question touched them. ``unit`` "item": candidates a retriever returned that
    ``retrieval_eligible`` then refused for one of those reasons."""
    counts: Counter[tuple[str, str]] = Counter()
    for blocked, policy in session.execute(
        text(
            "SELECT retrieval_blocked_reason, retained_data_policy FROM sources"
            " WHERE retrieval_blocked_reason <> 'none' OR retained_data_policy <> 'usable'"
        )
    ):
        reason = _source_reason(blocked, policy, None)
        if reason in ACCESS_REASONS:
            counts[(reason, "source")] += 1
    for kind, ref in sorted(set(dropped), key=lambda d: (d[0], str(d[1]))):
        reason = block_reason(session, kind, ref, include_history=include_history, now=now)
        if reason in ACCESS_REASONS:
            counts[(reason, "item")] += 1
    return [
        {"reason": reason, "unit": unit, "count": n} for (reason, unit), n in sorted(counts.items())
    ]


def _freshness(candidate: Candidate) -> str:
    return "stale" if candidate.meta.get("stale") else "fresh"


def item_reasons(candidate: Candidate) -> list[str]:
    """Selection reason codes for one item (the Why): how it was found and what it is."""
    meta = candidate.meta
    reasons = [f"retrieved_by_{r}" for r in meta.get("retrievers", [candidate.retriever])]
    if len(meta.get("retrievers", [])) > 1:
        reasons.append("found_by_several_retrievers")
    if meta.get("graph_paths"):
        reasons.append("connected_by_graph_path")
    if candidate.kind == "fact_version":
        status = meta.get("claim_status")
        reasons.append(
            {"current": "current_value", "superseded": "earlier_value", "disputed": "disputed"}.get(
                str(status), "fact"
            )
        )
        if meta.get("created_by") == "user":
            reasons.append("your_correction")
        if meta.get("verification") == "user_confirmed":
            reasons.append("confirmed_by_you")
    if meta.get("authority") in ("authoritative_issuer", "system_of_record", "user_correction"):
        reasons.append("authoritative_source")
    if int(meta.get("origins") or 0) > 1:
        reasons.append("independently_corroborated")
    weight = (meta.get("feedback") or {}).get("weight", 0)
    if weight > 0:
        reasons.append("promoted_by_your_feedback")  # MVP2 10: relevance feedback reranking
    elif weight < 0:
        reasons.append("demoted_by_your_feedback")
    if meta.get("stale"):
        reasons.append("may_be_out_of_date")
    if is_flagged(candidate):
        reasons.append("injection_flagged")
    if is_untrusted(candidate):
        reasons.append("untrusted_email_content")
    return reasons


def conflicts(package: EvidencePackage) -> list[dict[str, Any]]:
    """Disputed facts in the package, by claim."""
    by_claim: dict[str, dict[str, Any]] = {}
    for item in package.items:
        meta = item.candidate.meta
        if item.candidate.kind != "fact_version":
            continue
        if "disputed" not in (meta.get("claim_status"), meta.get("group_status")):
            continue
        claim = str(meta.get("claim_key") or meta.get("fact_id") or item.candidate.id)
        entry = by_claim.setdefault(
            claim, {"claim_key": claim, "version_ids": [], "labels": [], "status": "disputed"}
        )
        entry["version_ids"].append(str(item.candidate.id))
        entry["labels"].append(item.label)
    return list(by_claim.values())


def package_v2(
    package: EvidencePackage,
    *,
    package_id: UUID,
    time_point: datetime,
    retrievers: Sequence[str],
    blocked: list[dict[str, Any]],
    flags: Sequence[str],
    graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The v2 document: IDs, codes and scores only (it is stored in the decision trace)."""
    items = []
    for item in package.items:
        c, meta = item.candidate, item.candidate.meta
        items.append(
            {
                "evidence_id": item.label,
                "kind": c.kind,
                "canonical_id": str(c.id),
                "excerpt_ref": str(c.source_item_id) if c.source_item_id else None,
                "source_type": meta.get("source_type", "unknown"),
                "authority": meta.get("authority"),
                "reliability": meta.get("reliability"),
                "evidence_time": meta.get("evidence_time"),
                "freshness_state": _freshness(c),
                "claim_status": meta.get("claim_status"),
                "independence_group": meta.get("independence_group"),
                "origins": meta.get("origins", 0),
                "retriever": list(meta.get("retrievers", [c.retriever])),
                "ranks": dict(meta.get("ranks", {})),
                "score": c.score,
                "flagged": is_flagged(c),
                "untrusted": is_untrusted(c),
                "reasons": item_reasons(c),
                "graph_paths": list(meta.get("graph_paths", [])),
            }
        )
    return {
        "version": 2,
        "package_id": str(package_id),
        "time_point": time_point.isoformat(),
        "items": items,
        "conflicts": conflicts(package),
        "sufficiency": {
            "status": package.status,
            "method": "judge" if package.judged else "rules",
            "reason": package.reason,
            "slots": {slot: label for slot, label in package.slots.items()},
            "missing_slots": package.missing_slots,
        },
        "blocked": blocked,
        "flags": list(flags),
        "retrievers": list(retrievers),
        "graph": graph,
    }


def disclosures(
    package: EvidencePackage, cited: Iterable[str], blocked: list[dict[str, Any]]
) -> list[str]:
    """What the answer must disclose: missing access (any blocked access), and for the items
    the answer cites, stale or conflicting evidence."""
    labels = set(cited)
    used = [i for i in package.items if i.label in labels]
    out = []
    if any(b["count"] for b in blocked):
        out.append("missing_access")
    if any(i.candidate.meta.get("stale") for i in used):
        out.append("stale")
    disputed = {label for c in conflicts(package) for label in c["labels"]}
    if labels & disputed:
        out.append("conflicting")
    if labels:
        # A partial package: what the question asked that no evidence states (REQ-4.9-07).
        out.extend(f"missing_{slot}" for slot in package.missing_slots)
    return out
