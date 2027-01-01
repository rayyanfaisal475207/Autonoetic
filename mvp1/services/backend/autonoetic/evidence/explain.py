"""Why and Why-not (MVP2 6; REQ-4.10-05 to -07; wireframes §15).

Both are read from what the answer run recorded and from PostgreSQL, in the user's tenant
transaction. Neither calls a model: this module has no gateway to call (a unit test checks it
never imports one), so the text a user sees here is recorded data, never model reasoning.

**Why** (:func:`explanation`): the evidence package v2 recorded with the answer, item by item,
each revalidated now (an item deleted or withheld since is counted, never shown); the graph
paths that connected them, each edge with its own citation and every edge's citation and
endpoint revalidated, or the path is dropped (REQ-4.10-06); the retrievers, the
``graph_unavailable`` flag, the disclosures and the blocked counts; and, for each cited item
with a recorded alternative, a Why-not link. Injection-flagged evidence is listed with a warning;
grounding never lets it be a claim's only support (REQ-4.10-07), and each claim says so.

**Why-not** (:func:`why_not`): the recorded alternatives to one item. For a fact version, the
fact's other versions (earlier values, the runner-ups of a conflict) with the recorded reason the
chosen value won and the eligible sources of each; for a chunk, the same passage in the
document's other versions. None when the item is no longer eligible or nothing was recorded, so
there is no Why-not link.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.db.models import ChatMessage, DecisionTrace, MessageCitation

MODEL_CALLS = 0  # Why and Why-not are rendered from recorded data only
MAX_ALTERNATIVES = 5
MAX_SOURCES = 3
ENTITY_LABELS = frozenset({"Person", "Organization", "Project", "Course", "Topic"})
NEWER_DOCUMENT_VERSION = "NEWER_DOCUMENT_VERSION"


def eligible(
    session: Session, kind: str, ref: UUID, *, include_history: bool, now: datetime
) -> bool:
    return bool(
        session.execute(
            text("SELECT retrieval_eligible(:k, :r, 'chat', :h, :t)"),
            {"k": kind, "r": ref, "h": include_history, "t": now},
        ).scalar_one()
    )


def titles(
    session: Session, items: Iterable[tuple[str, UUID]]
) -> dict[tuple[str, UUID], dict[str, Any]]:
    """What the user sees for each item: a document title and version, a fact statement, an event
    title. Callers have revalidated the items."""
    by_kind: dict[str, list[UUID]] = {}
    for kind, ref in items:
        by_kind.setdefault(kind, []).append(ref)
    out: dict[tuple[str, UUID], dict[str, Any]] = {}
    if by_kind.get("chunk"):
        for ref, title, version_no, current in session.execute(
            text(
                "SELECT c.id, i.title, v.version_no, document_version_is_current(v.id)"
                " FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
                " JOIN source_items i ON i.id = v.source_item_id WHERE c.id = ANY(:ids)"
            ),
            {"ids": by_kind["chunk"]},
        ):
            out[("chunk", ref)] = {
                "title": title,
                "version_no": version_no,
                "is_current_version": bool(current),
            }
    if by_kind.get("fact_version"):
        for ref, subject, qualifier, predicate, value in session.execute(
            text(
                "SELECT v.id, e.display_name, coalesce(f.qualifier_key, ''), f.predicate,"
                " v.value_display FROM fact_versions v JOIN facts f ON f.id = v.fact_id"
                " JOIN entities e ON e.id = entity_canonical_id(f.subject_entity_id)"
                " WHERE v.id = ANY(:ids)"
            ),
            {"ids": by_kind["fact_version"]},
        ):
            about = " ".join(p for p in (subject, qualifier, predicate.replace("_", " ")) if p)
            out[("fact_version", ref)] = {"title": f"{about}: {value}", "value": value}
    if by_kind.get("calendar_event"):
        for ref, title in session.execute(
            text("SELECT id, coalesce(title, '') FROM calendar_events WHERE id = ANY(:ids)"),
            {"ids": by_kind["calendar_event"]},
        ):
            out[("calendar_event", ref)] = {"title": title}
    if by_kind.get("commitment"):
        for ref, title in session.execute(
            text("SELECT id, description FROM commitments WHERE id = ANY(:ids)"),
            {"ids": by_kind["commitment"]},
        ):
            out[("commitment", ref)] = {"title": f"Commitment: {title}"}
    if by_kind.get("goal"):
        for ref, title in session.execute(
            text("SELECT id, title FROM goals WHERE id = ANY(:ids)"), {"ids": by_kind["goal"]}
        ):
            out[("goal", ref)] = {"title": f"Goal: {title}"}
    return out


def node_names(
    session: Session, nodes: Iterable[tuple[str, UUID]], now: datetime
) -> dict[tuple[str, UUID], str]:
    """Graph nodes the user may still see, with their names: active entities (the user is
    "You"), documents of eligible sources, eligible events, commitments. A node missing here
    ends its path."""
    by_label: dict[str, list[UUID]] = {}
    for label, ref in nodes:
        by_label.setdefault("Entity" if label in ENTITY_LABELS else label, []).append(ref)
    out: dict[tuple[str, UUID], str] = {}
    labels_of = {ref: label for label, ref in nodes}
    if by_label.get("Entity"):
        for ref, name, is_self in session.execute(
            text(
                "SELECT id, display_name, is_self FROM entities"
                " WHERE id = ANY(:ids) AND status = 'active'"
            ),
            {"ids": by_label["Entity"]},
        ):
            out[(labels_of[ref], ref)] = "You" if is_self else name
    if by_label.get("Document"):
        for ref, title in session.execute(
            text(
                "SELECT id, title FROM source_items WHERE id = ANY(:ids) AND status = 'active'"
                " AND source_eligible(source_id, 'chat')"
            ),
            {"ids": by_label["Document"]},
        ):
            out[("Document", ref)] = title
    if by_label.get("Event"):
        for ref, title in session.execute(
            text(
                "SELECT id, coalesce(title, '') FROM calendar_events WHERE id = ANY(:ids)"
                " AND retrieval_eligible('calendar_event', id, 'chat', true, :t)"
            ),
            {"ids": by_label["Event"], "t": now},
        ):
            out[("Event", ref)] = title
    if by_label.get("Commitment"):
        for ref, description in session.execute(
            text("SELECT id, description FROM commitments WHERE id = ANY(:ids)"),
            {"ids": by_label["Commitment"]},
        ):
            out[("Commitment", ref)] = description
    return out


def revalidate_paths(
    session: Session,
    paths: Sequence[dict[str, Any]],
    labels: dict[tuple[str, str], str],
    *,
    include_history: bool,
    now: datetime,
) -> tuple[list[dict[str, Any]], int]:
    """The recorded paths that still hold, with names: every edge keeps at least one citation
    that is eligible now and both its endpoints are visible. Returns the paths and how many
    were dropped."""
    nodes = {
        (end["label"], UUID(end["id"]))
        for path in paths
        for step in path["steps"]
        for end in (step["source"], step["target"])
    }
    names = node_names(session, nodes, now)
    checked: dict[tuple[str, str], bool] = {}

    def ok(kind: str, ref: str) -> bool:
        if (kind, ref) not in checked:
            checked[(kind, ref)] = eligible(
                session, kind, UUID(ref), include_history=include_history, now=now
            )
        return checked[(kind, ref)]

    kept, dropped = [], 0
    for path in paths:
        steps = []
        for step in path["steps"]:
            ends = [(e["label"], UUID(e["id"])) for e in (step["source"], step["target"])]
            cites = [
                {"kind": c["kind"], "ref": c["ref"], "label": labels.get((c["kind"], c["ref"]))}
                for c in step["evidence"]
                if ok(c["kind"], c["ref"])
            ]
            if not cites or any(end not in names for end in ends):
                break
            source, target = (
                {"label": label, "id": str(ref), "name": names[(label, ref)]} for label, ref in ends
            )
            steps.append(
                {
                    "rel": step["rel"],
                    "source": source,
                    "target": target,
                    "claim_status": step["claim_status"],
                    "citations": cites,
                }
            )
        if len(steps) != len(path["steps"]) or not steps:
            dropped += 1
            continue
        kept.append({"steps": steps, "via": path["via"]})
    return kept, dropped


def explanation(session: Session, message_id: UUID, now: datetime) -> dict[str, Any] | None:
    """Why this answer: None for no such answer of the user's (RLS)."""
    message = session.get(ChatMessage, message_id)
    if message is None or message.role != "assistant":
        return None
    stored = session.get(DecisionTrace, message.run_id) if message.run_id else None
    trace: dict[str, Any] = stored.trace if stored is not None else {}
    package: dict[str, Any] = trace.get("package") or {}
    include_history = bool((trace.get("plan") or {}).get("include_history"))
    citations = session.query(MessageCitation).filter(MessageCitation.message_id == message_id)
    cited_by_claim: dict[int, list[tuple[str, str]]] = {}
    for c in citations:
        cited_by_claim.setdefault(c.claim_index, []).append((c.evidence_kind, str(c.evidence_ref)))
    cited = {key for keys in cited_by_claim.values() for key in keys}

    items, withheld = [], 0
    for item in package.get("items") or []:
        key = (item["kind"], item["canonical_id"])
        if eligible(session, key[0], UUID(key[1]), include_history=include_history, now=now):
            items.append(item)
        else:
            withheld += 1
    shown = titles(session, [(i["kind"], UUID(i["canonical_id"])) for i in items])
    labels = {(i["kind"], i["canonical_id"]): i["evidence_id"] for i in items}
    evidence = []
    for item in items:
        key = (item["kind"], item["canonical_id"])
        evidence.append(
            {
                "label": item["evidence_id"],
                "kind": item["kind"],
                "ref": item["canonical_id"],
                "cited": key in cited,
                **shown.get((item["kind"], UUID(item["canonical_id"])), {"title": ""}),
                "source_type": item.get("source_type"),
                "authority": item.get("authority"),
                "freshness_state": item.get("freshness_state"),
                "info_type": item.get("info_type"),
                "retrievers": list(item.get("retriever") or []),
                "reasons": list(item.get("reasons") or []),
                "flagged": bool(item.get("flagged")),
                "untrusted": bool(item.get("untrusted")),
                # REQ-4.10-07: shown with a warning, never a claim's only support.
                "warning": "injection_flagged" if item.get("flagged") else None,
            }
        )
    flagged = {(e["kind"], e["ref"]) for e in evidence if e["flagged"]}
    claims = [
        {
            "index": index,
            "text": claim,
            "labels": [labels[k] for k in cited_by_claim.get(index, []) if k in labels],
            "flagged_only": bool(cited_by_claim.get(index))
            and all(k in flagged for k in cited_by_claim[index]),
        }
        for index, claim in enumerate(message.claims or [])
    ]
    recorded_paths: list[dict[str, Any]] = []  # every item's, withheld ones' too: revalidated below
    for item in package.get("items") or []:
        for path in item.get("graph_paths") or []:
            if path not in recorded_paths:
                recorded_paths.append(path)
    paths, paths_dropped = revalidate_paths(
        session, recorded_paths, labels, include_history=include_history, now=now
    )
    why_not_links = [
        {"label": e["label"], "kind": e["kind"], "ref": e["ref"]}
        for e in evidence
        if e["cited"] and has_why_not(session, e["kind"], UUID(e["ref"]), now)
    ]
    return {
        "message_id": str(message_id),
        "status": message.status,
        "claims": claims,
        "evidence": evidence,
        "withheld": withheld,
        "paths": paths,
        "paths_dropped": paths_dropped,
        "retrievers": list(package.get("retrievers") or trace.get("retrievers") or []),
        "flags": list(package.get("flags") or []),
        "disclosures": list(trace.get("disclosures") or []),
        "blocked": list(package.get("blocked") or []),
        "why_not": why_not_links,
        "model_calls": MODEL_CALLS,
    }


def _sources(session: Session, version_id: UUID, now: datetime) -> list[dict[str, Any]]:
    """The eligible chunks that support a fact version (earlier versions included)."""
    refs = [
        r[0]
        for r in session.execute(
            text(
                "SELECT e.chunk_id FROM fact_version_evidence fe JOIN evidence e"
                " ON e.id = fe.evidence_id WHERE fe.fact_version_id = :v AND fe.role = 'supports'"
                " AND e.chunk_id IS NOT NULL ORDER BY e.evidence_time, e.id"
            ),
            {"v": version_id},
        )
    ]
    kept = [
        r
        for r in dict.fromkeys(refs)
        if eligible(session, "chunk", r, include_history=True, now=now)
    ]
    shown = titles(session, [("chunk", r) for r in kept[:MAX_SOURCES]])
    return [{"kind": "chunk", "ref": str(r), **shown[("chunk", r)]} for r in kept[:MAX_SOURCES]]


def _fact_alternatives(
    session: Session, ref: UUID, now: datetime
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    chosen = session.execute(
        text(
            "SELECT fact_id, value_display, claim_status, selection_reason_code"
            " FROM fact_versions WHERE id = :r"
        ),
        {"r": ref},
    ).one()
    rows = session.execute(
        text(
            "SELECT v.id, v.value_display, v.claim_status, v.valid_from, v.valid_until,"
            " v.evidence_time, v.created_by, v.superseded_by_version_id,"
            " w.selection_reason_code FROM fact_versions v"
            " LEFT JOIN fact_versions w ON w.id = v.superseded_by_version_id"
            " WHERE v.fact_id = :f AND v.id <> :r AND v.claim_status <> 'deleted'"
            " ORDER BY v.evidence_time DESC, v.id LIMIT :n"
        ),
        {"f": chosen[0], "r": ref, "n": MAX_ALTERNATIVES},
    ).all()
    alternatives = []
    for alt, value, status, since, until, at, by, replaced_by, replaced_reason in rows:
        if not eligible(session, "fact_version", alt, include_history=True, now=now):
            continue
        if replaced_by is not None:
            relation, reason = "replaced", replaced_reason
        elif status == "current":
            relation, reason = "current", None
        else:
            relation, reason = "runner_up", chosen[3]
        alternatives.append(
            {
                "kind": "fact_version",
                "ref": str(alt),
                "value": value,
                "claim_status": status,
                "relation": relation,
                "reason_code": reason,
                "valid_from": since.isoformat() if since else None,
                "valid_until": until.isoformat() if until else None,
                "evidence_time": at.isoformat(),
                "by_you": by == "user",
                "sources": _sources(session, alt, now),
            }
        )
    head = {"value": chosen[1], "claim_status": chosen[2], "reason_code": chosen[3]}
    return head, alternatives


def _chunk_alternatives(
    session: Session, ref: UUID, now: datetime
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ordinal, item, version_no, added = session.execute(
        text(
            "SELECT c.ordinal, v.source_item_id, v.version_no, v.created_at FROM chunks c"
            " JOIN document_versions v ON v.id = c.document_version_id WHERE c.id = :r"
        ),
        {"r": ref},
    ).one()
    rows = session.execute(
        text(
            "SELECT v.version_no, v.created_at, (SELECT c.id FROM chunks c"
            "  WHERE c.document_version_id = v.id ORDER BY abs(c.ordinal - :o), c.ordinal LIMIT 1)"
            " FROM document_versions v WHERE v.source_item_id = :i AND v.version_no <> :n"
            " ORDER BY v.version_no DESC LIMIT :m"
        ),
        {"o": ordinal, "i": item, "n": version_no, "m": MAX_ALTERNATIVES},
    ).all()
    alternatives = []
    for number, created, chunk in rows:
        if chunk is None or not eligible(session, "chunk", chunk, include_history=True, now=now):
            continue
        earlier = number < version_no
        alternatives.append(
            {
                "kind": "chunk",
                "ref": str(chunk),
                **titles(session, [("chunk", chunk)])[("chunk", chunk)],
                "relation": "replaced" if earlier else "current",
                "reason_code": NEWER_DOCUMENT_VERSION if earlier else None,
                "added_at": created.isoformat(),
            }
        )
    head = {**titles(session, [("chunk", ref)])[("chunk", ref)], "added_at": added.isoformat()}
    return head, alternatives


def has_why_not(session: Session, kind: str, ref: UUID, now: datetime) -> bool:
    return why_not(session, kind, ref, now) is not None


def why_not(session: Session, kind: str, ref: UUID, now: datetime) -> dict[str, Any] | None:
    """The recorded alternatives to one item, or None: no Why-not (the item is not eligible,
    or nothing was recorded). Zero model calls."""
    if kind not in ("fact_version", "chunk"):
        return None
    if not eligible(session, kind, ref, include_history=True, now=now):
        return None
    if kind == "fact_version":
        chosen, found = _fact_alternatives(session, ref, now)
    else:
        chosen, found = _chunk_alternatives(session, ref, now)
    if not found:
        return None
    return {
        "kind": kind,
        "ref": str(ref),
        "chosen": chosen,
        "alternatives": found,
        "model_calls": MODEL_CALLS,
    }
