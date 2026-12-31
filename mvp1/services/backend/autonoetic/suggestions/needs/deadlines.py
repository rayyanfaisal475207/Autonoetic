"""``deadline_at_risk`` for stated deadlines, and ``deadline_changed``.

* ``deadline_at_risk`` carries MVP 1's rule over: a current ``has_deadline`` or ``due_date``
  fact due inside the lead window (72 h). A stated deadline has no effort estimate, so the rule
  has no margin; a goal's slack (available minus remaining hours) is M3-09's rule for the type
  (``goal_needs.py``). A deadline of a project that only changed or abandoned goals rest on is
  check-in only (REQ-4.15-11).
* ``deadline_changed``: the current value replaced one that differs by at least a day, came from
  an authoritative source, not from the user, and is still ahead. It holds for a week, or until
  the new deadline if that is sooner. Its evidence is the current version only; the earlier
  version and both dates are its state (``previous``, ``previous_date``, ``date``). The dated
  predicates are the ones a brief lists as deadlines (``briefs.slots.DEADLINES``): a moved exam
  or review (``event_time``) is a changed date the user plans around, like a moved due date.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.proactive import NeedType, SubjectKind
from sqlalchemy import text

from autonoetic.briefs.slots import DEADLINES as DATED
from autonoetic.suggestions import detector as v0
from autonoetic.suggestions.needs.base import Finding, RuleContext, register, subject, subject_of
from autonoetic.suggestions.needs.evidence import fact_signals, subject_confidence

AT_RISK, CHANGED = NeedType.DEADLINE_AT_RISK, NeedType.DEADLINE_CHANGED


def _subjects(ctx: RuleContext, fact_ids: list[UUID]) -> dict[UUID, UUID]:
    rows = ctx.session.execute(
        text("SELECT id, entity_canonical_id(subject_entity_id) FROM facts WHERE id = ANY(:ids)"),
        {"ids": fact_ids},
    ).all()
    return {fact_id: entity_id for fact_id, entity_id in rows}


def _awaiting_decision(ctx: RuleContext, entity_ids: set[UUID]) -> set[UUID]:
    """Projects only goals that are changed or abandoned rest on (no active, paused or draft
    goal does): their deadlines give check-ins only, never a deadline-risk nudge (REQ-4.15-11;
    M3-09)."""
    if not entity_ids:
        return set()
    rows = ctx.session.execute(
        text(
            "SELECT entity_canonical_id(project_entity_id) AS p FROM goals"
            " WHERE project_entity_id IS NOT NULL"
            " GROUP BY 1 HAVING bool_and(status IN ('changed', 'abandoned'))"
        )
    ).all()
    return {p for (p,) in rows} & entity_ids


def deadline_at_risk(ctx: RuleContext) -> list[Finding]:
    cards = v0.deadline_at_risk(ctx.session, ctx.now, ctx.until(AT_RISK), ctx.timezone)
    owners = _subjects(ctx, [subject_of(c) for c in cards])
    waiting = _awaiting_decision(ctx, set(owners.values()))
    lead = ctx.spec(AT_RISK).lead
    out = []
    for card in cards:
        fact_id = subject_of(card)
        reasons = ["DUE_IN_LEAD_WINDOW", "NO_ESTIMATE"]
        out.append(
            Finding(
                need_type=AT_RISK,
                topic_key=card.topic_key,
                state=card.state,
                subjects=[subject(SubjectKind.FACT, fact_id)],
                signals=fact_signals(ctx, [e.ref for e in card.evidence]),
                entity_confidence=subject_confidence(ctx, owners[fact_id]),
                reasons=reasons,
                valid_until=card.due_at,
                target_current=card.open,
                disputed=card.conflict,
                check_in_only=owners[fact_id] in waiting,
                beyond_lead=lead is not None and card.due_at > ctx.now + lead,
                card=card,
            )
        )
    return out


def day_of(value: dict[str, Any] | None, timezone: str) -> date | None:
    """The calendar day a stored date or time falls on for the user."""
    if not value or value.get("type") != "temporal" or not value.get("value"):
        return None
    try:
        moment = datetime.fromisoformat(str(value["value"]))
    except ValueError:
        return None
    return (moment.astimezone(ZoneInfo(timezone)) if moment.tzinfo else moment).date()


def deadline_changed(ctx: RuleContext) -> list[Finding]:
    spec, valid = ctx.spec(CHANGED), ctx.valid(CHANGED)
    rows = ctx.session.execute(
        text(
            "SELECT f.id, entity_canonical_id(f.subject_entity_id), v.id, p.id, v.value, p.value,"
            " v.valid_until, v.created_at FROM facts f"
            " JOIN fact_versions v ON v.id = f.current_version_id"
            " JOIN fact_versions p ON p.id = v.supersedes_version_id"
            " WHERE f.predicate = ANY(:dated) AND v.claim_status = 'current'"
            " AND v.created_by <> 'user' AND p.claim_status <> 'deleted'"
            " AND f.group_status = 'resolved' AND v.valid_until > :now AND v.created_at > :since"
            " ORDER BY v.created_at, f.id"
        ),
        {"now": ctx.now, "since": ctx.now - valid, "dated": list(DATED)},
    ).all()
    out = []
    for fact_id, owner, version_id, previous_id, value, previous, due, created_at in rows:
        new, old = day_of(value, ctx.timezone), day_of(previous, ctx.timezone)
        if new is None or old is None:
            continue
        moved = (new - old).days
        if abs(moved) < (spec.threshold or 0) or moved == 0:
            continue
        signals = fact_signals(ctx, [version_id])
        if not signals or signals[0].authority not in ctx.config.authorities:
            continue  # the rule itself asks for an authoritative source
        # Only the current version is evidence. What changed (the earlier version and both
        # dates) is the need's state: a superseded value is never cited, nor stated as current.
        out.append(
            Finding(
                need_type=CHANGED,
                topic_key=f"{CHANGED.value}:{fact_id}",
                state={
                    "version": str(version_id),
                    "previous": str(previous_id),
                    "previous_date": old.isoformat(),
                    "date": new.isoformat(),
                    "moved_days": moved,
                },
                subjects=[subject(SubjectKind.FACT, fact_id)],
                signals=signals,
                entity_confidence=subject_confidence(ctx, owner),
                reasons=["DEADLINE_MOVED_LATER" if moved > 0 else "DEADLINE_MOVED_EARLIER"],
                valid_until=min(due, created_at + valid),
                margin=float(moved),
            )
        )
    return out


register(AT_RISK, "stated_deadlines", deadline_at_risk)
register(CHANGED, "stated_deadlines", deadline_changed)
