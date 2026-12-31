"""What the upcoming meetings are about: their people and projects, read from the graph.

* **Participants**: persons who ATTEND or ORGANIZE the event (the user's own entity is never
  linked to events in the graph). Confidence as in briefs: 0.95 when an address of theirs was
  on the invitation, 0.75 for a name alone.
* **Projects**: one that at least two participants currently work on or are members of (0.85),
  or one the title names (0.6 or 0.5), as the brief pipeline links them.
"""

import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select, text

from autonoetic.briefs.resolve import (
    CONFIDENCE,
    EMAIL_IDENTITY,
    MIN_SHARED_WORKS_ON,
    NAME_IDENTITY,
    keyword_matches,
)
from autonoetic.calendar.occurrences import next_of_each, occurrences
from autonoetic.db.models import CalendarEvent, SourceItem
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.suggestions.needs.base import PURPOSE, RuleContext

ATTENDANCE = (RelType.ATTENDS, RelType.ORGANIZES)
MEMBERSHIP = (RelType.WORKS_ON, RelType.MEMBER_OF)
MAX_EVENTS = 100


@dataclass(frozen=True)
class UpcomingEvent:
    id: UUID
    source_item_id: UUID
    origin: str
    title: str
    start_at: datetime
    status: str
    participants: dict[UUID, float] = field(default_factory=dict)
    projects: dict[UUID, float] = field(default_factory=dict)
    recurring: bool = False  # an occurrence of a series: ``start_at`` is that occurrence's

    @property
    def confidence(self) -> float:
        """That the meeting really is with someone else, or else about a project."""
        links = self.participants or self.projects
        return max(links.values(), default=0.0)


def _by_email(ctx: RuleContext, item_id: UUID) -> set[UUID]:
    """The people whose address (not only a name) was on the event."""
    return set(
        ctx.session.scalars(
            text(
                "SELECT DISTINCT entity_canonical_id(entity_id) FROM entity_aliases"
                " WHERE source_item_id = :i AND alias_type = 'email'"
                " AND role IN ('organizer', 'attendee')"
            ),
            {"i": item_id},
        )
    )


def _projects_of(ctx: RuleContext, person: UUID) -> frozenset[UUID]:
    cache: dict[UUID, frozenset[UUID]] = ctx.cache.setdefault("projects_of", {})
    if person not in cache:
        refs = ctx.neighbours(NodeLabel.PERSON, person, rel_types=MEMBERSHIP)
        cache[person] = frozenset(r.canonical_id for r in refs if r.label is NodeLabel.PROJECT)
    return cache[person]


def _known_projects(ctx: RuleContext) -> list[tuple[UUID, str]]:
    """Projects known from a source usable for suggestions, by name."""
    if "known_projects" not in ctx.cache:
        rows = ctx.session.execute(
            text(
                "SELECT e.id, e.display_name FROM entities e WHERE e.entity_type = 'project'"
                " AND e.status = 'active' AND (EXISTS (SELECT 1 FROM facts f"
                "   JOIN fact_versions v ON v.fact_id = f.id"
                "   WHERE entity_canonical_id(f.subject_entity_id) = e.id"
                "   AND retrieval_eligible('fact_version', v.id, :p, true, :now))"
                " OR EXISTS (SELECT 1 FROM entity_aliases a"
                "   JOIN source_items i ON i.id = a.source_item_id"
                "   WHERE entity_canonical_id(a.entity_id) = e.id AND i.status = 'active'"
                "   AND source_eligible(i.source_id, :p)))"
                " ORDER BY e.display_name, e.id"
            ),
            {"p": PURPOSE, "now": ctx.now},
        ).all()
        ctx.cache["known_projects"] = [(r[0], r[1]) for r in rows]
    known: list[tuple[UUID, str]] = ctx.cache["known_projects"]
    return known


def _linked(ctx: RuleContext, row: tuple[UUID, UUID, str, str, datetime, str]) -> UpcomingEvent:
    event_id, item_id, _origin, title, _start, _status = row
    people = {
        r.canonical_id
        for r in ctx.neighbours(NodeLabel.EVENT, event_id, rel_types=ATTENDANCE)
        if r.label is NodeLabel.PERSON
    }
    by_email = _by_email(ctx, item_id) if people else set()
    participants = {p: EMAIL_IDENTITY if p in by_email else NAME_IDENTITY for p in people}
    projects = {m.entity_id: m.confidence for m in keyword_matches(title, _known_projects(ctx))}
    shared: dict[UUID, int] = {}
    for person in people:
        for project in _projects_of(ctx, person):
            shared[project] = shared.get(project, 0) + 1
    for project, count in shared.items():
        if count >= MIN_SHARED_WORKS_ON:
            projects[project] = CONFIDENCE["works_on"]
    return UpcomingEvent(*row, participants=participants, projects=projects)


def upcoming(ctx: RuleContext, until: datetime) -> list[UpcomingEvent]:
    """Timed events that start after now and by ``until``, soonest first, each with its links:
    a recurring event by its next occurrence (one per series). An event is read from the graph
    once per pass."""
    linked: dict[tuple[UUID, datetime], UpcomingEvent] = ctx.cache.setdefault("events", {})
    found = occurrences(
        ctx.session,
        ctx.now,
        until + timedelta(microseconds=1),
        where=[
            CalendarEvent.source_item_id.in_(
                select(SourceItem.id).where(SourceItem.status == "active")
            )
        ],
        include_all_day=False,
        include_cancelled=True,
    )
    starting = next_of_each(
        o for o in found if o.start_at is not None and ctx.now < o.start_at <= until
    )[:MAX_EVENTS]
    origins = dict(
        ctx.session.execute(
            select(SourceItem.id, SourceItem.origin_fingerprint).where(
                SourceItem.id.in_({o.source_item_id for o in starting})
            )
        ).all()
    )
    out = []
    for o in starting:
        start = o.start_at
        if start is None:
            continue
        key = (o.event_id, start)
        if key not in linked:
            row = (o.event_id, o.source_item_id, origins.get(o.source_item_id, ""),
                   o.title or "", start, o.status)  # fmt: skip
            linked[key] = dataclasses.replace(_linked(ctx, row), recurring=o.recurring)
        out.append(linked[key])
    return out
