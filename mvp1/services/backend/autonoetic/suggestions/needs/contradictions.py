"""``contradiction_detected``: sources disagree about something an upcoming event or an active
goal depends on.

The disagreement is an open conflict group the user has to decide (MVP 2, ``world_state/
conflicts.py``). It matters when the fact's subject is a participant or a linked project of an
event in the next 7 days (``links.py``, read from the graph), or is linked to an active goal
(:func:`autonoetic.suggestions.needs.goals.register_goal_links`, filled by M3-09).

Each value still standing is a signal: values from two sources are independent; two values drawn
from one source are not.
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.proactive import NeedType, SubjectKind, SubjectRef
from sqlalchemy import text

from autonoetic.suggestions.needs.base import Finding, RuleContext, register, subject
from autonoetic.suggestions.needs.evidence import fact_signals, subject_confidence
from autonoetic.suggestions.needs.goals import goal_links
from autonoetic.suggestions.needs.links import upcoming

TYPE = NeedType.CONTRADICTION_DETECTED


def _affected(ctx: RuleContext) -> dict[UUID, tuple[float, datetime, SubjectRef]]:
    """Entity → (confidence of the link, when it matters, what depends on it). The surest link
    wins; then the soonest."""
    found: dict[UUID, tuple[float, datetime, SubjectRef]] = {}

    def add(entity_id: UUID, confidence: float, when: datetime, ref: SubjectRef) -> None:
        known = found.get(entity_id)
        if known is None or (-confidence, when) < (-known[0], known[1]):
            found[entity_id] = (confidence, when, ref)

    for event in upcoming(ctx, ctx.until(TYPE)):
        if event.status == "cancelled":
            continue
        ref = subject(SubjectKind.CALENDAR_EVENT, event.id)
        for entity_id, confidence in [*event.participants.items(), *event.projects.items()]:
            add(entity_id, confidence, event.start_at, ref)
    for link in goal_links(ctx):
        ref = subject(SubjectKind.GOAL, link.goal_id)
        add(link.entity_id, link.confidence, link.valid_until, ref)
    return found


def contradiction_detected(ctx: RuleContext) -> list[Finding]:
    groups = ctx.session.execute(
        text(
            "SELECT g.id, g.fact_id, entity_canonical_id(f.subject_entity_id),"
            " ARRAY(SELECT v.id FROM fact_versions v WHERE v.id = ANY(g.version_ids)"
            "  AND v.claim_status IN ('current', 'disputed', 'pending_verification')"
            "  ORDER BY v.created_at, v.id)"
            " FROM conflict_groups g JOIN facts f ON f.id = g.fact_id"
            " WHERE g.status = 'open' AND g.needs_review ORDER BY g.opened_at, g.id"
        )
    ).all()
    if not groups:
        return []
    affected = _affected(ctx)
    lead = ctx.spec(TYPE).lead
    out = []
    for group_id, fact_id, entity_id, version_ids in groups:
        if entity_id not in affected or len(version_ids) < 2:
            continue
        confidence, when, target = affected[entity_id]
        about_goal = target.kind is SubjectKind.GOAL
        out.append(
            Finding(
                need_type=TYPE,
                topic_key=f"{TYPE.value}:{fact_id}",
                state={"group": str(group_id), "versions": sorted(str(v) for v in version_ids)},
                subjects=[subject(SubjectKind.FACT, fact_id), target],
                signals=fact_signals(ctx, version_ids, history=True),
                entity_confidence=min(confidence, subject_confidence(ctx, entity_id)),
                reasons=[
                    "SOURCES_DISAGREE",
                    "AFFECTS_ACTIVE_GOAL" if about_goal else "AFFECTS_UPCOMING_EVENT",
                ],
                valid_until=when,
                beyond_lead=not about_goal and lead is not None and when > ctx.now + lead,
            )
        )
    return out


register(TYPE, "conflict_groups", contradiction_detected)
