"""Run the rules, pre-filter, score and classify (REQ-4.15-01 to -04, -11). Reads only.

For each finding, in order:

1. **Pre-filters** (REQ-4.15-02, REQ-4.15-11): the target is current and its value is not
   disputed; a goal awaiting a decision gives only a check-in; every cited source is permitted
   for suggestions; the user has not blocked the topic ("Don't suggest this"). A finding that
   fails one is no need, with the filter's reason code.
2. **Support** (REQ-4.15-04): one authoritative actionable signal or several independent ones.
3. **Confidence** (REQ-4.15-03): detected, uncertain or no need.

Snoozes, quiet hours and budgets are not looked at: they decide when and whether to deliver
(the gates, M3-11 to M3-13), and a need at a bad moment is still a need.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.proactive import CHECK_IN_NEED_TYPES, NeedStatus, NeedType
from sqlalchemy import select, text
from sqlalchemy.orm import Session

# Importing a rule module registers its rules.
from autonoetic.db.models import Suggestion
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.suggestions.detector import Need, urgency
from autonoetic.suggestions.needs import catchup as _catchup  # noqa: F401
from autonoetic.suggestions.needs import commitments as _commitments  # noqa: F401
from autonoetic.suggestions.needs import contradictions as _contradictions  # noqa: F401
from autonoetic.suggestions.needs import deadlines as _deadlines  # noqa: F401
from autonoetic.suggestions.needs import goal_needs as _goal_needs  # noqa: F401
from autonoetic.suggestions.needs import meetings
from autonoetic.suggestions.needs.base import (
    PURPOSE,
    Finding,
    RuleContext,
    registered_types,
    rules_for,
)
from autonoetic.suggestions.needs.confidence import (
    Scored,
    Signal,
    Support,
    rule_strength,
    score,
    support,
    unique,
)
from autonoetic.suggestions.needs.config import NeedsConfig, default_config

ALL_TYPES = frozenset(NeedType)
MAX_BRIEFS = 20  # background briefs per user and pass, as in briefs/triggers.py
BEYOND_LEAD = "BEYOND_LEAD_WINDOW"  # found by "Suggest now" before its window opens


@dataclass(frozen=True)
class Evaluated:
    finding: Finding
    scored: Scored
    support: Support
    status: NeedStatus  # detected | uncertain | no_need, after the pre-filters
    reasons: tuple[str, ...]

    @property
    def card(self) -> Need | None:
        """The need's v0 card, if its confidence allows an in-app insight (REQ-4.15-03: also
        an uncertain one). A pre-filtered need keeps its card: the delivery gates refuse it and
        record which one did (REQ-4.15-07)."""
        return self.finding.card if self.scored.status is not NeedStatus.NO_NEED else None


def _permitted(ctx: RuleContext, signals: list[Signal]) -> bool:
    for s in signals:
        if s.kind in ("app_session", "app_record"):
            continue  # the app's own record, not a source
        allowed = ctx.session.execute(
            text("SELECT retrieval_eligible(:k, :i, :p, :h, :t)"),
            {"k": s.kind, "i": s.ref, "p": PURPOSE, "h": s.history, "t": ctx.now},
        ).scalar_one()
        # A value waiting for the user's decision is neither current nor history to
        # retrieval_eligible; it is usable when one of its sources is.
        if not allowed and not (s.kind == "fact_version" and s.history and s.origins):
            return False
    return True


def _refusal(ctx: RuleContext, finding: Finding, blocked: Collection[str]) -> str | None:
    if not finding.target_current:
        return "TARGET_NOT_CURRENT"
    if finding.disputed:
        return "TARGET_DISPUTED"
    if finding.check_in_only and finding.need_type not in CHECK_IN_NEED_TYPES:
        return "CHECK_IN_ONLY"
    if not _permitted(ctx, finding.signals):
        return "SOURCE_NOT_PERMITTED"
    if finding.topic_key in blocked:
        return "TOPIC_BLOCKED"
    return None


def evaluate_finding(ctx: RuleContext, finding: Finding, blocked: Collection[str]) -> Evaluated:
    finding.signals = unique(finding.signals)
    found = support(finding.signals, ctx.config)
    strength = rule_strength(ctx.spec(finding.need_type), finding.margin)
    scored = score(strength, found, finding.entity_confidence, ctx.config)
    refusal = _refusal(ctx, finding, blocked)
    reasons = list(finding.reasons)
    if finding.beyond_lead:
        reasons.append(BEYOND_LEAD)
    if not found.sufficient:
        reasons.append("NOT_INDEPENDENT")
    elif found.authoritative:
        reasons.append("AUTHORITATIVE_SIGNAL")
    else:
        reasons.append("INDEPENDENT_SIGNALS")
    if refusal is not None:
        reasons.insert(0, refusal)
    status = scored.status if refusal is None else NeedStatus.NO_NEED
    return Evaluated(finding, scored, found, status, tuple(dict.fromkeys(reasons)))


def _blocked_topics(session: Session) -> set[str]:
    return set(
        session.scalars(select(Suggestion.topic_key).where(Suggestion.status == "dismissed"))
    )


def evaluate(ctx: RuleContext, types: Collection[NeedType] = ALL_TYPES) -> list[Evaluated]:
    """Every finding of these types' rules, evaluated: one per topic (the surest), in a fixed
    order."""
    wanted = registered_types() & frozenset(types)
    if not wanted:
        return []
    blocked = _blocked_topics(ctx.session)
    best: dict[str, Evaluated] = {}
    for need_type in NeedType:
        if need_type not in wanted:
            continue
        for rule in rules_for(need_type):
            for finding in rule(ctx):
                got = evaluate_finding(ctx, finding, blocked)
                known = best.get(finding.topic_key)
                if known is None or got.scored.need_confidence > known.scored.need_confidence:
                    best[finding.topic_key] = got
    for got in best.values():
        card = got.finding.card
        if card is not None:
            card.components["urgency"] = urgency(card.due_at, ctx.now, card.rule)
    return list(best.values())


def context(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    timezone: str,
    graph: GraphRepository | None = None,
    requested: bool = False,
    config: NeedsConfig | None = None,
) -> RuleContext:
    return RuleContext(
        session=session,
        user_id=user_id,
        now=now,
        timezone=timezone,
        config=config or default_config(),
        graph=graph,
        requested=requested,
    )


def events_to_brief(ctx: RuleContext) -> list[UUID]:
    """Meetings whose ``meeting_prep_due`` is detected and that have no live brief: what the
    background brief is made for (REQ-4.12-01), soonest first."""
    found = [
        got.finding
        for got in evaluate(ctx, {NeedType.MEETING_PREP_DUE})
        if got.status is NeedStatus.DETECTED
    ]
    have = meetings.has_live_brief(ctx)
    ids = [f.subjects[0].id for f in sorted(found, key=lambda f: (f.valid_until, f.topic_key))]
    ids = [i for i in ids if i not in have]
    usable = meetings.usable_for_planning(ctx, ids)
    return [i for i in ids if i in usable][:MAX_BRIEFS]
