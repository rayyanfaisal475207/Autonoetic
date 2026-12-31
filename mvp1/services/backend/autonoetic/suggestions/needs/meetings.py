"""``meeting_prep_due`` (REQ-4.15-01, REQ-4.12-01).

A timed event in the next 24 hours, with at least one other participant or a linked project,
and no brief the user has viewed. A brief that is ready but not opened leaves the need open: its
card is that brief, at its delivery time (T−2 h, A19).
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.proactive import NeedType, SubjectKind
from sqlalchemy import text

from autonoetic.suggestions import detector as v0
from autonoetic.suggestions.needs.base import Finding, RuleContext, register, subject, subject_of
from autonoetic.suggestions.needs.evidence import chunk_signals, event_signal, fact_signals
from autonoetic.suggestions.needs.links import UpcomingEvent, upcoming

TYPE = NeedType.MEETING_PREP_DUE
MAX_PROJECTS = 5  # subjects named beside the event


def _briefs(ctx: RuleContext) -> dict[UUID, list[tuple[datetime | None, bool]]]:
    """Events with a live brief: for each, the start it was made for and whether the user
    has viewed it."""
    rows = ctx.session.execute(
        text(
            "SELECT calendar_event_id, event_start_at, viewed_at IS NOT NULL OR status = 'viewed'"
            " FROM meeting_briefs WHERE status <> 'outdated' AND calendar_event_id IS NOT NULL"
        )
    ).all()
    out: dict[UUID, list[tuple[datetime | None, bool]]] = {}
    for event_id, start, viewed in rows:
        out.setdefault(event_id, []).append((start, viewed))
    return out


def _brief(
    briefs: dict[UUID, list[tuple[datetime | None, bool]]], event: UpcomingEvent
) -> bool | None:
    """Whether this occurrence has a live brief that was viewed (None: no live brief). A
    series' brief is for one occurrence only."""
    entries = briefs.get(event.id, [])
    if event.recurring:
        entries = [e for e in entries if e[0] == event.start_at]
    return any(viewed for _, viewed in entries) if entries else None


def _cards(ctx: RuleContext) -> dict[UUID, v0.Need]:
    windows = v0.HORIZON if ctx.requested else v0.LEAD
    until = ctx.now + windows[TYPE.value]
    found = v0.meeting_prep_due(ctx.session, ctx.now, until, ctx.timezone)
    return {subject_of(card): card for card in found}


def meeting_prep_due(ctx: RuleContext) -> list[Finding]:
    briefs, cards = _briefs(ctx), _cards(ctx)
    lead = ctx.spec(TYPE).lead
    out = []
    for event in upcoming(ctx, ctx.until(TYPE)):
        if not event.participants and not event.projects:
            continue
        brief = _brief(briefs, event)
        if brief:
            continue
        card = cards.get(event.id)
        signals = [event_signal(event.id, event.source_item_id, event.origin)]
        if card is not None:  # the documents or facts its card cites
            refs = card.evidence
            signals += chunk_signals(ctx, [r.ref for r in refs if r.kind == "chunk"])
            signals += fact_signals(
                ctx, [r.ref for r in refs if r.kind == "fact_version"], actionable=False
            )
        reasons = ["NO_BRIEF_VIEWED", "BRIEF_READY" if brief is not None else "NO_BRIEF"]
        if event.participants:
            reasons.append("HAS_OTHER_PARTICIPANT")
        if event.projects:
            reasons.append("HAS_LINKED_PROJECT")
        projects = sorted(event.projects, key=lambda p: (-event.projects[p], str(p)))
        out.append(
            Finding(
                need_type=TYPE,
                topic_key=f"{TYPE.value}:{event.id}",
                state={"start": event.start_at.isoformat(), "status": event.status},
                subjects=[
                    subject(SubjectKind.CALENDAR_EVENT, event.id),
                    *(subject(SubjectKind.PROJECT, p) for p in projects[:MAX_PROJECTS]),
                ],
                signals=signals,
                entity_confidence=event.confidence,
                reasons=reasons,
                valid_until=event.start_at,
                target_current=event.status != "cancelled",
                beyond_lead=lead is not None and event.start_at > ctx.now + lead,
                card=card,
            )
        )
    return out


def has_live_brief(ctx: RuleContext) -> set[UUID]:
    return set(_briefs(ctx))


def usable_for_planning(ctx: RuleContext, event_ids: list[UUID]) -> set[UUID]:
    """Of these events, the ones a brief may be made from (its purpose is ``planning``). A
    series starts in the past, so it is left out: briefs are made for one-off events and
    exceptions, which have their own start."""
    return set(
        ctx.session.scalars(
            text(
                "SELECT id FROM calendar_events WHERE id = ANY(:ids) AND start_at > :now"
                " AND calendar_event_eligible(id, 'planning')"
            ),
            {"ids": event_ids, "now": ctx.now},
        )
    )


register(TYPE, "meetings", meeting_prep_due)
