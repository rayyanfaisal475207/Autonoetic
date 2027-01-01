"""``catchup_due``: at least 3 days without an app session (REQ-4.19-02).

Due once the user has been away 3 days, so the catch-up is ready for the first session back,
and on that first session itself; whether or not anything changed: the SRS has it say "Nothing
important changed" rather than pad, so a quiet absence is still a catch-up, with no changes in
it. While the user stays away the need is renewed for each validity window (24 hours); once
they are back it is about the session that ended the gap. Detected and recorded only: the
catch-up summary is MVP 4 (decision D-01), so the need has no card.

The signal is the app's own session record. A gap is measured between sign-in sessions (a
session's ``last_seen_at`` moves with every request, so a pause inside one session leaves no
trace). Only sources the user permits for suggestions are looked at, and only active ones, so
nothing from a source deleted during the gap. The subjects are the sources that changed after
the checkpoint (the last session before the gap), at most ``MAX_CHANGES``; with none, the
sources the catch-up looked at, and its state names the ``catchup_shell`` template
("Nothing important changed."). A user with
no permitted source has nothing to catch up on, so no need is recorded.
"""

from datetime import datetime, timedelta
from uuid import UUID

from autonoetic_contracts.proactive import NeedType, SubjectKind
from sqlalchemy import text

from autonoetic.model_templates import default_templates
from autonoetic.suggestions.needs.base import (
    PURPOSE,
    Finding,
    RuleContext,
    register,
    subject,
)
from autonoetic.suggestions.needs.confidence import Signal

TYPE = NeedType.CATCHUP_DUE
MAX_CHANGES = 7  # REQ-4.19-02: at most 7 material changes
# With no change the catch-up says "Nothing important changed" (REQ-4.19-02): the fixed
# template in config/models/template-replies-v1.json, recorded by ID for the MVP 4 summary to show.
NOTHING_CHANGED = "catchup_shell"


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


def _away(ctx: RuleContext) -> tuple[UUID, datetime] | None:
    """The last session, when the user has had none for at least the gap."""
    spec = ctx.spec(TYPE)
    row = ctx.session.execute(
        text(
            "SELECT id, last_seen_at FROM sessions WHERE created_at <= :now"
            " ORDER BY last_seen_at DESC, id LIMIT 1"
        ),
        {"now": ctx.now},
    ).first()
    if row is None or ctx.now - row[1] < timedelta(days=spec.threshold or 0):
        return None
    return row[0], row[1]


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
            {"p": PURPOSE, "since": since, "until": until, "n": MAX_CHANGES},
        )
    )


def _looked_at(ctx: RuleContext) -> list[UUID]:
    """The permitted sources a catch-up with no changes covers."""
    return list(
        ctx.session.scalars(
            text(
                "SELECT DISTINCT i.source_id FROM source_items i"
                " WHERE i.status = 'active' AND source_eligible(i.source_id, :p)"
                " ORDER BY i.source_id LIMIT :n"
            ),
            {"p": PURPOSE, "n": MAX_CHANGES},
        )
    )


def _nothing_changed() -> dict[str, str]:
    templates = default_templates()
    return {
        "template": templates.get(NOTHING_CHANGED).template_id,
        "template_version": templates.version,
    }


def catchup_due(ctx: RuleContext) -> list[Finding]:
    found = _return(ctx)
    if found is not None:
        session_id, returned_at, previous_id, last_seen = found
        return _finding(
            ctx,
            last_seen,
            returned_at,
            (session_id, previous_id),
            topic=str(session_id),
            state={"session": str(session_id)},
            reason="RETURNED_AFTER_ABSENCE",
            valid_until=returned_at + ctx.valid(TYPE),
            margin=(returned_at - last_seen).total_seconds() / 86400,
        )
    away = _away(ctx)
    if away is None:
        return []
    previous_id, last_seen = away
    # One need per validity window while the user stays away, so each pass agrees on it.
    due_at = last_seen + timedelta(days=ctx.spec(TYPE).threshold or 0)
    window = int((ctx.now - due_at) / ctx.valid(TYPE))
    opened = due_at + window * ctx.valid(TYPE)
    return _finding(
        ctx,
        last_seen,
        ctx.now,
        (previous_id,),
        topic=f"away:{window}:{previous_id}",
        state={"last_session": str(previous_id)},
        reason="AWAY_3_DAYS",
        valid_until=opened + ctx.valid(TYPE),
        margin=(opened - last_seen).total_seconds() / 86400,
    )


def _finding(
    ctx: RuleContext,
    last_seen: datetime,
    until: datetime,
    sessions: tuple[UUID, ...],
    *,
    topic: str,
    state: dict[str, object],
    reason: str,
    valid_until: datetime,
    margin: float,
) -> list[Finding]:
    changed = _changed_sources(ctx, last_seen, until)
    sources = changed or _looked_at(ctx)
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
        for ref in sessions
    ]
    return [
        Finding(
            need_type=TYPE,
            topic_key=f"{TYPE.value}:{topic}",
            state={**state, "changes": len(changed), **({} if changed else _nothing_changed())},
            subjects=[subject(SubjectKind.SOURCE, s) for s in sources],
            signals=signals,
            entity_confidence=1.0,
            reasons=[reason, "SOURCES_CHANGED" if changed else "NOTHING_IMPORTANT_CHANGED"],
            valid_until=valid_until,
            margin=margin,
        )
    ]


register(TYPE, "app_sessions", catchup_due)
