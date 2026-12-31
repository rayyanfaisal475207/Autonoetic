"""Read what a daily briefing is composed from (``compose.Inputs``), inside the user's transaction.

Only what the user can still use is read: items of connected sources that are not deleted,
active goals, open milestones, tasks and commitments, and conflicts waiting for review. A
commitment, goal or conflict is cited through its evidence only where that evidence still
resolves to an active source item.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session

from autonoetic.briefing.compose import (
    CommitmentIn,
    ConflictIn,
    EventIn,
    GoalIn,
    Inputs,
    MilestoneIn,
    TaskIn,
)
from autonoetic.commitments import views
from autonoetic.conflicts.cards import cards
from autonoetic.db.models import (
    CalendarEvent,
    Commitment,
    CommitmentEvidence,
    Entity,
    Evidence,
    GoalEvidence,
    GoalRow,
    MilestoneRow,
    Source,
    SourceItem,
    TaskRow,
)
from autonoetic.identity.features import canonical_id

CALENDAR_SOURCE = "gcal_calendar"
OPEN_MILESTONES = ("proposed", "planned", "in_progress")


def calendar_connected(session: Session) -> bool:
    """A connected calendar: a connected Google Calendar source, or any connected source that
    holds calendar events (an uploaded calendar file)."""
    holds_events = exists().where(CalendarEvent.source_id == Source.id)
    return bool(
        session.scalar(
            select(
                exists().where(
                    Source.connection_status == "connected",
                    or_(Source.source_type == CALENDAR_SOURCE, holds_events),
                )
            )
        )
    )


def _usable(session: Session, ids: list[UUID]) -> dict[UUID, UUID]:
    """Evidence ID → its source item, for evidence whose item is active."""
    if not ids:
        return {}
    rows = session.execute(
        select(Evidence.id, Evidence.source_item_id)
        .join(SourceItem, SourceItem.id == Evidence.source_item_id)
        .where(Evidence.id.in_(ids), SourceItem.status == "active")
    ).all()
    return {eid: sid for eid, sid in rows}


def _events(session: Session, today: date, zone: ZoneInfo) -> list[EventIn]:
    start = datetime.combine(today, time.min, zone)
    end = start + timedelta(days=1)
    rows = session.execute(
        select(CalendarEvent)
        .join(Source, Source.id == CalendarEvent.source_id)
        .join(SourceItem, SourceItem.id == CalendarEvent.source_item_id)
        .where(
            Source.connection_status == "connected",
            SourceItem.status == "active",
            CalendarEvent.status != "cancelled",
            or_(
                and_(CalendarEvent.start_at < end, CalendarEvent.end_at > start),
                and_(CalendarEvent.start_date <= today, CalendarEvent.end_date > today),
            ),
        )
    ).scalars()
    found = []
    for e in rows:
        timed = e.start_at is not None and e.end_at is not None and not e.all_day
        found.append(
            EventIn(
                id=e.id,
                source_item_id=e.source_item_id,
                title=(e.title or "Untitled event")[:200],
                start=e.start_at if timed else None,
                end=e.end_at if timed else None,
                all_day_date=None if timed else today,
                busy=e.transparency != "transparent",
            )
        )
    return found


def _goals(session: Session) -> tuple[list[GoalIn], list[MilestoneIn]]:
    goals = list(session.scalars(select(GoalRow).where(GoalRow.status == "active")))
    ids = [g.id for g in goals]
    milestones: dict[UUID, list[MilestoneRow]] = defaultdict(list)
    evidence: dict[UUID, list[UUID]] = defaultdict(list)
    if ids:
        for m in session.scalars(
            select(MilestoneRow)
            .where(MilestoneRow.goal_id.in_(ids), MilestoneRow.status.in_(OPEN_MILESTONES))
            .order_by(MilestoneRow.order_index, MilestoneRow.id)
        ):
            milestones[m.goal_id].append(m)
        for gid, eid in session.execute(
            select(GoalEvidence.goal_id, GoalEvidence.evidence_id).where(
                GoalEvidence.goal_id.in_(ids)
            )
        ):
            evidence[gid].append(eid)
    usable = _usable(session, [e for es in evidence.values() for e in es])

    def due(m: MilestoneRow) -> date | None:
        return m.due_date or (m.due_at.date() if m.due_at else None)

    out: list[GoalIn] = []
    dated: list[MilestoneIn] = []
    for g in goals:
        mine = [MilestoneIn(m.id, g.id, m.title, due(m)) for m in milestones[g.id]]
        dated += [m for m in mine if m.due is not None]
        pairs = tuple((e, usable[e]) for e in sorted(evidence[g.id], key=str) if e in usable)
        out.append(
            GoalIn(g.id, g.title, g.priority, g.target_date, mine[0] if mine else None, pairs)
        )
    return out, dated


def _tasks(session: Session, zone: ZoneInfo) -> list[TaskIn]:
    connected = or_(
        TaskRow.source_id.is_(None),
        exists().where(Source.id == TaskRow.source_id, Source.connection_status == "connected"),
    )
    rows = session.scalars(
        select(TaskRow).where(
            TaskRow.status == "open",
            TaskRow.hidden.is_(False),
            or_(TaskRow.due_date.is_not(None), TaskRow.due_at.is_not(None)),
            connected,
        )
    )
    out = []
    for t in rows:
        due = t.due_date or (t.due_at.astimezone(zone).date() if t.due_at else None)
        if due is not None:
            out.append(TaskIn(t.id, t.title[:200], due, t.source_item_id))
    return out


def commitment_inputs(session: Session, zone: ZoneInfo) -> list[CommitmentIn]:
    rows = list(
        session.scalars(
            select(Commitment).where(
                Commitment.status == "open", Commitment.confirmation != "rejected"
            )
        )
    )
    evidence: dict[UUID, list[UUID]] = defaultdict(list)
    if rows:
        for cid, eid in session.execute(
            select(CommitmentEvidence.commitment_id, CommitmentEvidence.evidence_id).where(
                CommitmentEvidence.commitment_id.in_([c.id for c in rows])
            )
        ):
            evidence[cid].append(eid)
    usable = _usable(session, [e for es in evidence.values() for e in es])
    out = []
    for c in rows:
        pairs = tuple((e, usable[e]) for e in sorted(evidence[c.id], key=str) if e in usable)
        if not pairs:
            continue  # no usable evidence: not shown anywhere (as the commitments list)
        owner = (
            session.get(Entity, canonical_id(session, c.owner_entity_id))
            if c.owner_entity_id
            else None
        )
        state = views.state(c, owner is not None and owner.is_self)
        due = c.due_date or (c.due_at.astimezone(zone).date() if c.due_at else None)
        name = owner.display_name if owner is not None and not owner.is_self else None
        out.append(CommitmentIn(c.id, c.description[:300], state, due, name, pairs))
    return out


def _conflicts(session: Session, now: datetime) -> list[ConflictIn]:
    out = []
    for card in cards(session, now, status="open"):
        if not card.needs_review:
            continue
        subject = card.subject.name if card.subject else "a fact"
        label = f"{subject}, {card.predicate.replace('_', ' ')}"
        if card.qualifier:
            label += f" ({card.qualifier})"
        pairs = tuple(
            (e.evidence_id, e.document_id)
            for v in card.versions
            for s in v.sources
            for e in s.evidence
        )
        out.append(ConflictIn(card.id, label[:200], tuple(dict.fromkeys(pairs))))
    return out


def gather(session: Session, *, now: datetime, time_zone: str) -> Inputs:
    zone = ZoneInfo(time_zone)
    today = now.astimezone(zone).date()
    connected = calendar_connected(session)
    goals, milestones = _goals(session)
    if not connected:
        return Inputs(now=now, time_zone=time_zone, calendar_connected=False, goals=goals)
    return Inputs(
        now=now,
        time_zone=time_zone,
        calendar_connected=True,
        events=_events(session, today, zone),
        goals=goals,
        milestones=milestones,
        tasks=_tasks(session, zone),
        commitments=commitment_inputs(session, zone),
        conflicts=_conflicts(session, now),
    )
