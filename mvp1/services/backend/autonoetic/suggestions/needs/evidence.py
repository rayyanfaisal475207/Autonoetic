"""Read the signals behind evidence references: authority, reliability, staleness, origins.

Only sources the user permits for ``proactive`` count as origins, so a denied source never adds
an independent signal. Origins are ``origin_fingerprint`` values: a forwarded email, a second
upload of a file and every passage of one document share theirs (MVP2 6).
"""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import text

from autonoetic.suggestions.needs.base import PURPOSE, RuleContext
from autonoetic.suggestions.needs.confidence import EvidenceKind, Signal
from autonoetic.world_state.authority import authority_map


def fact_signals(
    ctx: RuleContext, version_ids: Iterable[UUID], *, history: bool = False, actionable: bool = True
) -> list[Signal]:
    ids = list(dict.fromkeys(version_ids))
    if not ids:
        return []
    rows = ctx.session.execute(
        text(
            "SELECT v.id, v.source_authority, v.source_reliability, v.verification,"
            " v.created_by, v.stale_after,"
            " array_remove(array_agg(DISTINCT e.origin_fingerprint), NULL),"
            " (array_agg(e.source_item_id ORDER BY e.evidence_time DESC, e.id)"
            "  FILTER (WHERE e.id IS NOT NULL))[1]"
            " FROM fact_versions v"
            " LEFT JOIN (SELECT fe.fact_version_id, ev.* FROM fact_version_evidence fe"
            "   JOIN evidence ev ON ev.id = fe.evidence_id"
            "   JOIN source_items i ON i.id = ev.source_item_id"
            "   WHERE fe.role = 'supports' AND i.status = 'active'"
            "   AND source_eligible(i.source_id, :p)) e ON e.fact_version_id = v.id"
            " WHERE v.id = ANY(:ids) GROUP BY v.id"
        ),
        {"ids": ids, "p": PURPOSE},
    ).all()
    found = {}
    for ref, authority, reliability, verification, by, stale_after, origins, item in rows:
        confirmed = verification == "user_confirmed" or by == "user"
        found[ref] = Signal(
            kind="fact_version",
            ref=ref,
            origins=frozenset([*origins, *([f"user:{ref}"] if by == "user" else [])]),
            authority="user_confirmed" if confirmed else authority,
            reliability=1.0 if confirmed else float(reliability),
            actionable=actionable,
            stale=stale_after is not None and stale_after <= ctx.now,
            source_item_id=item,
            history=history,
        )
    return [found[i] for i in ids if i in found]


def chunk_signals(
    ctx: RuleContext, chunk_ids: Iterable[UUID], *, confirmed: bool = False
) -> list[Signal]:
    """Passages. ``confirmed``: the user confirmed what they state (a commitment); otherwise
    they are related material, which supports a need but does not call for anything itself."""
    ids = list(dict.fromkeys(chunk_ids))
    if not ids:
        return []
    rows = ctx.session.execute(
        text(
            "SELECT c.id, i.origin_fingerprint, i.id, s.default_reliability,"
            " coalesce(CASE WHEN i.authority_tag = 'authoritative'"
            " THEN 'authoritative_issuer' END, s.default_authority)"
            " FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
            " JOIN source_items i ON i.id = v.source_item_id"
            " JOIN sources s ON s.id = i.source_id WHERE c.id = ANY(:ids)"
        ),
        {"ids": ids},
    ).all()
    found = {
        ref: Signal(
            kind="chunk",
            ref=ref,
            origins=frozenset({origin}),
            authority="user_confirmed" if confirmed else authority,
            reliability=1.0 if confirmed else float(reliability),
            actionable=confirmed,
            source_item_id=item,
        )
        for ref, origin, item, reliability, authority in rows
    }
    return [found[i] for i in ids if i in found]


def event_signal(event_id: UUID, source_item_id: UUID, origin: str) -> Signal:
    """A meeting in the user's own calendar: the system of record for their time, whoever
    organizes it."""
    grant = authority_map().sources["google_calendar"]
    kind: EvidenceKind = "calendar_event"
    return Signal(
        kind=kind,
        ref=event_id,
        origins=frozenset({origin}),
        authority=grant.authority,
        reliability=grant.reliability,
        source_item_id=source_item_id,
    )


def subject_confidence(ctx: RuleContext, entity_id: UUID) -> float:
    """How surely a fact's subject was resolved: lower while the user has been asked whether
    it is the same as another entity and has not answered."""
    open_question = ctx.session.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM identity_candidates WHERE status = 'needs_review'"
            " AND :e IN (entity_canonical_id(entity_id),"
            " entity_canonical_id(candidate_entity_id)))"
        ),
        {"e": entity_id},
    ).scalar_one()
    return ctx.config.under_review if open_question else ctx.config.fact_subject
