"""``commitment_due``: the user's own confirmed, open commitment due in the next 48 hours.

MVP 2's reminder gate (``commitments/views.py``) decides which commitments may remind: never an
unconfirmed one, one whose owner is unclear, or someone else's (REQ-4.19-05). The user's
confirmation is the authoritative signal; the entity confidence is the owner's.
"""

from uuid import UUID

from autonoetic_contracts.proactive import NeedType, SubjectKind
from sqlalchemy import text

from autonoetic.suggestions import detector as v0
from autonoetic.suggestions.needs.base import Finding, RuleContext, register, subject, subject_of
from autonoetic.suggestions.needs.evidence import chunk_signals

TYPE = NeedType.COMMITMENT_DUE


def _owner_confidence(ctx: RuleContext, ids: list[UUID]) -> dict[UUID, float]:
    rows = ctx.session.execute(
        text(
            "SELECT id, CASE WHEN owner_confirmed_at IS NOT NULL THEN 1.0"
            " ELSE owner_confidence END FROM commitments WHERE id = ANY(:ids)"
        ),
        {"ids": ids},
    ).all()
    return {commitment_id: float(confidence) for commitment_id, confidence in rows}


def commitment_due(ctx: RuleContext) -> list[Finding]:
    cards = v0.commitment_due(ctx.session, ctx.now, ctx.until(TYPE), ctx.timezone)
    owners = _owner_confidence(ctx, [subject_of(c) for c in cards])
    lead = ctx.spec(TYPE).lead
    return [
        Finding(
            need_type=TYPE,
            topic_key=card.topic_key,
            state=card.state,
            subjects=[subject(SubjectKind.COMMITMENT, subject_of(card))],
            signals=chunk_signals(ctx, [e.ref for e in card.evidence], confirmed=True),
            entity_confidence=owners[subject_of(card)],
            reasons=["DUE_IN_LEAD_WINDOW", "CONFIRMED_BY_USER"],
            valid_until=card.due_at,
            target_current=card.open,
            beyond_lead=lead is not None and card.due_at > ctx.now + lead,
            card=card,
        )
        for card in cards
    ]


register(TYPE, "commitments", commitment_due)
