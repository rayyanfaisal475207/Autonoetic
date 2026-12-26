"""``catchup_due``: the user is back after at least 3 days without an app session, and something
from their sources changed meanwhile.

Detected and recorded only: the catch-up summary is MVP 4 (decision D-01), so the need has no
card. The signal is the app's own session record. A gap is measured between sign-in sessions (a
session's ``last_seen_at`` moves with every request, so a pause inside one session leaves no
trace). The subjects are the sources that changed, and only sources the user permits for
suggestions are looked at.
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.proactive import NeedType, SubjectKind
from sqlalchemy import text

from autonoetic.suggestions.needs.base import (
    PURPOSE,
    Finding,
    RuleContext,
    register,
    subject,
)
from autonoetic.suggestions.needs.confidence import Signal

TYPE = NeedType.CATCHUP_DUE
MAX_SOURCES = 20  # the contract's limit on subjects


def _return(ctx: RuleContext) -> tuple[UUID, datetime, UUID, datetime] | None:
    """The newest session still inside the validity period that began after a gap, and the
    session last seen before it."""
    spec = ctx.spec(TYPE)
    row = ctx.session.execute(
        text(
            "SELECT s.id, s.created_at, p.id, p.last_seen_at FROM sessions s"
            " JOIN LATERAL (SELECT o.id, o.last_seen_at FROM sessions o"
            "   WHERE o.created_at < s.created_at"
            "   ORDER BY o.last_seen_at DESC, o.id LIMIT 1) p ON true"
            " WHERE s.created_at <= :now AND s.created_at > :since"
            " AND s.created_at - p.last_seen_at >= make_interval(secs => :gap)"
            " ORDER BY s.created_at DESC, s.id LIMIT 1"
        ),
        {
            "now": ctx.now,
            "since": ctx.now - ctx.valid(TYPE),
            "gap": (spec.threshold or 0) * 86400,
        },
    ).first()
    return None if row is None else (row[0], row[1], row[2], row[3])


def _changed_sources(ctx: RuleContext, since: datetime, until: datetime) -> list[UUID]:
    return list(
        ctx.session.scalars(
            text(
                "SELECT DISTINCT i.source_id FROM source_items i"
                " WHERE i.status = 'active' AND source_eligible(i.source_id, :p) AND ("
                " EXISTS (SELECT 1 FROM document_versions v WHERE v.source_item_id = i.id"
                "         AND v.created_at > :since AND v.created_at <= :until)"
                " OR EXISTS (SELECT 1 FROM calendar_events e WHERE e.source_item_id = i.id"
                "            AND e.updated_at > :since AND e.updated_at <= :until))"
                " ORDER BY i.source_id LIMIT :n"
            ),
            {"p": PURPOSE, "since": since, "until": until, "n": MAX_SOURCES},
        )
    )


def catchup_due(ctx: RuleContext) -> list[Finding]:
    found = _return(ctx)
    if found is None:
        return []
    session_id, returned_at, previous_id, last_seen = found
    sources = _changed_sources(ctx, last_seen, returned_at)
    if not sources:
        return []
    signals = [
        Signal(
            kind="app_session",
            ref=ref,
            origins=frozenset({"app_sessions"}),
            authority="system_of_record",
            reliability=1.0,
        )
        for ref in (session_id, previous_id)
    ]
    return [
        Finding(
            need_type=TYPE,
            topic_key=f"{TYPE.value}:{session_id}",
            state={"session": str(session_id)},
            subjects=[subject(SubjectKind.SOURCE, s) for s in sources],
            signals=signals,
            entity_confidence=1.0,
            reasons=["RETURNED_AFTER_ABSENCE", "SOURCES_CHANGED"],
            valid_until=returned_at + ctx.valid(TYPE),
            margin=(returned_at - last_seen).total_seconds() / 86400,
        )
    ]


register(TYPE, "app_sessions", catchup_due)
