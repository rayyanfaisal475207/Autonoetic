"""Compose a daily briefing from the user's records (REQ-4.19-01). Pure: no database, no model.

Sections, in order:

* ``schedule``: today's calendar events (local day), earliest first.
* ``priorities``: at most three active goals, ranked by the goal's priority, then the nearest
  of its next open milestone's due date and its target date, then title.
* ``deadlines``: open tasks, open milestones, goal target dates and the user's own commitments
  due within ``deadline_days`` local days, overdue ones included and marked.
* ``commitments``: open commitments the user owns, or is awaiting from someone else, or whose
  owner is still unclear, due within ``commitment_days`` or with no due date.
* ``conflicts``: facts with competing values waiting for review, and today's overlapping events.
* ``focus``: one recommendation: the first priority (its next milestone when it has one), with
  the longest free block of the rest of today's working hours when a calendar is connected.

Every item carries its citations (the records it was read from); an item with none is dropped,
so nothing in a briefing is uncited. Without a connected calendar the briefing lists goals only
(``priorities``) with a disclosure.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic.briefing.config import BriefingConfig

SECTIONS = ("schedule", "priorities", "deadlines", "commitments", "conflicts", "focus")
Scope = Literal["full", "goals_only"]
NO_CALENDAR = (
    "No calendar is connected, so this briefing lists your goals only. Connect a calendar to "
    "see your schedule, deadlines, commitments and conflicts."
)
PRIORITY_RANK = {"high": 0, "normal": 1, "low": 2}
FAR = date.max


@dataclass(frozen=True)
class Citation:
    kind: str  # calendar_event | goal | milestone | task | commitment | conflict | evidence
    id: UUID
    source_item_id: UUID | None = None

    def out(self) -> dict[str, str]:
        found = {"kind": self.kind, "id": str(self.id)}
        if self.source_item_id is not None:
            found["source_item_id"] = str(self.source_item_id)
        return found


@dataclass(frozen=True)
class EventIn:
    id: UUID
    source_item_id: UUID
    title: str
    start: datetime | None  # timed events
    end: datetime | None
    all_day_date: date | None = None  # all-day events
    busy: bool = True  # transparency 'transparent' is free time


@dataclass(frozen=True)
class MilestoneIn:
    id: UUID
    goal_id: UUID
    title: str
    due: date | None


@dataclass(frozen=True)
class GoalIn:
    id: UUID
    title: str
    priority: str
    target_date: date | None
    next_milestone: MilestoneIn | None = None
    evidence: tuple[tuple[UUID, UUID], ...] = ()  # (evidence ID, source item ID)


@dataclass(frozen=True)
class TaskIn:
    id: UUID
    title: str
    due: date
    source_item_id: UUID | None = None


@dataclass(frozen=True)
class CommitmentIn:
    id: UUID
    description: str
    state: str  # mine | awaiting_others | owner_unclear
    due: date | None
    owner_name: str | None = None
    evidence: tuple[tuple[UUID, UUID], ...] = ()


@dataclass(frozen=True)
class ConflictIn:
    id: UUID
    label: str
    evidence: tuple[tuple[UUID, UUID], ...] = ()


@dataclass(frozen=True)
class Inputs:
    now: datetime
    time_zone: str
    calendar_connected: bool
    events: Sequence[EventIn] = ()
    goals: Sequence[GoalIn] = ()
    milestones: Sequence[MilestoneIn] = ()  # open milestones with a due date
    tasks: Sequence[TaskIn] = ()  # open tasks with a due date
    commitments: Sequence[CommitmentIn] = ()
    conflicts: Sequence[ConflictIn] = ()


@dataclass(frozen=True)
class Item:
    key: str
    text: str
    citations: tuple[Citation, ...]
    detail: dict[str, Any] = field(default_factory=dict)

    def out(self) -> dict[str, Any]:
        return {
            "id": self.key,
            "text": self.text,
            **self.detail,
            "citations": [c.out() for c in self.citations],
        }


@dataclass(frozen=True)
class Composed:
    local_date: date
    scope: Scope
    disclosure: str | None
    sections: dict[str, list[Item]]

    def out(self) -> dict[str, list[dict[str, Any]]]:
        return {name: [i.out() for i in self.sections.get(name, [])] for name in SECTIONS}

    def source_item_ids(self) -> list[UUID]:
        found = {
            c.source_item_id
            for items in self.sections.values()
            for i in items
            for c in i.citations
            if c.source_item_id is not None
        }
        return sorted(found, key=str)


def _evidence(pairs: Sequence[tuple[UUID, UUID]]) -> tuple[Citation, ...]:
    return tuple(Citation("evidence", eid, sid) for eid, sid in pairs)


def _local_day(today: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(today, time.min, zone)
    return start, datetime.combine(today + timedelta(days=1), time.min, zone)


def _today_events(inputs: Inputs, today: date, zone: ZoneInfo) -> list[EventIn]:
    start, end = _local_day(today, zone)
    found = [
        e
        for e in inputs.events
        if (e.all_day_date == today)
        or (e.start is not None and e.end is not None and e.start < end and e.end > start)
    ]
    return sorted(found, key=lambda e: (e.start or start, e.title, str(e.id)))


def _hhmm(at: datetime, zone: ZoneInfo) -> str:
    return at.astimezone(zone).strftime("%H:%M")


def _schedule(events: list[EventIn], zone: ZoneInfo) -> list[Item]:
    items = []
    for e in events:
        detail: dict[str, Any] = {"all_day": e.start is None}
        if e.start is not None and e.end is not None:
            detail |= {"start": e.start.isoformat(), "end": e.end.isoformat()}
            text = f"{_hhmm(e.start, zone)}–{_hhmm(e.end, zone)} {e.title}"
        else:
            text = f"All day: {e.title}"
        cite = (Citation("calendar_event", e.id, e.source_item_id),)
        items.append(Item(f"event:{e.id}", text, cite, detail))
    return items


def _goal_date(goal: GoalIn) -> date:
    dates = [d for d in (goal.target_date, goal.next_milestone and goal.next_milestone.due) if d]
    return min(dates) if dates else FAR


def ranked_goals(goals: Sequence[GoalIn]) -> list[GoalIn]:
    return sorted(
        goals,
        key=lambda g: (PRIORITY_RANK.get(g.priority, 1), _goal_date(g), g.title.lower(), str(g.id)),
    )


def _goal_citations(goal: GoalIn) -> tuple[Citation, ...]:
    cites = [Citation("goal", goal.id)]
    if goal.next_milestone is not None:
        cites.append(Citation("milestone", goal.next_milestone.id))
    return (*cites, *_evidence(goal.evidence))


def _priorities(goals: list[GoalIn], limit: int) -> list[Item]:
    items = []
    for g in goals[:limit]:
        detail: dict[str, Any] = {"goal_id": str(g.id), "priority": g.priority}
        text = g.title
        if g.next_milestone is not None:
            detail["next_milestone"] = g.next_milestone.title
            text = f"{g.title}: next, {g.next_milestone.title}"
            if g.next_milestone.due is not None:
                detail["due_date"] = g.next_milestone.due.isoformat()
        elif g.target_date is not None:
            detail["due_date"] = g.target_date.isoformat()
        items.append(Item(f"goal:{g.id}", text, _goal_citations(g), detail))
    return items


def _due_item(key: str, text: str, due: date, today: date, cites: tuple[Citation, ...]) -> Item:
    overdue = due < today
    when = "overdue since" if overdue else "due"
    label = "today" if due == today else due.isoformat()
    shown = f"{text} ({when} {label})"
    return Item(key, shown, cites, {"due_date": due.isoformat(), "overdue": overdue})


def _deadlines(inputs: Inputs, today: date, config: BriefingConfig) -> list[Item]:
    last = today + timedelta(days=config.deadline_days)
    dated: list[tuple[date, Item]] = []
    for t in inputs.tasks:
        if t.due <= last:
            cite: tuple[Citation, ...] = (Citation("task", t.id, t.source_item_id),)
            dated.append((t.due, _due_item(f"task:{t.id}", t.title, t.due, today, cite)))
    for m in inputs.milestones:
        if m.due is not None and m.due <= last:
            cite = (Citation("milestone", m.id), Citation("goal", m.goal_id))
            dated.append((m.due, _due_item(f"milestone:{m.id}", m.title, m.due, today, cite)))
    for g in inputs.goals:
        if g.target_date is not None and g.target_date <= last:
            cite = (Citation("goal", g.id), *_evidence(g.evidence))
            item = _due_item(f"goal-target:{g.id}", g.title, g.target_date, today, cite)
            dated.append((g.target_date, item))
    for c in inputs.commitments:
        if c.state == "mine" and c.due is not None and c.due <= last:
            cite = (Citation("commitment", c.id), *_evidence(c.evidence))
            dated.append(
                (c.due, _due_item(f"commitment-due:{c.id}", c.description, c.due, today, cite))
            )
    dated.sort(key=lambda pair: (pair[0], pair[1].text.lower(), pair[1].key))
    return [item for _, item in dated[: config.max_items]]


def _commitments(inputs: Inputs, today: date, config: BriefingConfig) -> list[Item]:
    last = today + timedelta(days=config.commitment_days)
    shown = [
        c
        for c in inputs.commitments
        if c.state in ("mine", "awaiting_others", "owner_unclear")
        and (c.due is None or c.due <= last)
    ]
    shown.sort(key=lambda c: (c.due or FAR, c.description.lower(), str(c.id)))
    items = []
    for c in shown[: config.max_items]:
        if c.state == "awaiting_others":
            text = f"Awaiting {c.owner_name or 'someone else'}: {c.description}"
        elif c.state == "owner_unclear":
            text = f"Owner unclear: {c.description}"
        else:
            text = c.description
        detail: dict[str, Any] = {"state": c.state}
        if c.due is not None:
            detail["due_date"] = c.due.isoformat()
        cite = (Citation("commitment", c.id), *_evidence(c.evidence))
        items.append(Item(f"commitment:{c.id}", text, cite, detail))
    return items


def _overlaps(events: list[EventIn], zone: ZoneInfo) -> list[Item]:
    timed = sorted(
        (
            (e.start, e.end, e)
            for e in events
            if e.busy and e.start is not None and e.end is not None
        ),
        key=lambda t: (t[0], str(t[2].id)),
    )
    items = []
    for i, (a_start, a_end, a) in enumerate(timed):
        for b_start, b_end, b in timed[i + 1 :]:
            if a_start < b_end and b_start < a_end:
                text = (
                    f"{a.title} ({_hhmm(a_start, zone)}) overlaps "
                    f"{b.title} ({_hhmm(b_start, zone)})"
                )
                cites = (
                    Citation("calendar_event", a.id, a.source_item_id),
                    Citation("calendar_event", b.id, b.source_item_id),
                )
                items.append(Item(f"overlap:{a.id}:{b.id}", text, cites, {"type": "overlap"}))
    return items


def _conflicts(inputs: Inputs, events: list[EventIn], zone: ZoneInfo, limit: int) -> list[Item]:
    items = [
        Item(
            f"conflict:{c.id}",
            f"Conflicting values to review: {c.label}",
            (Citation("conflict", c.id), *_evidence(c.evidence)),
            {"type": "fact"},
        )
        for c in sorted(inputs.conflicts, key=lambda c: (c.label.lower(), str(c.id)))
    ]
    return (_overlaps(events, zone) + items)[:limit]


def free_block(
    events: list[EventIn], today: date, now: datetime, zone: ZoneInfo, config: BriefingConfig
) -> tuple[datetime, datetime] | None:
    """The longest free block in the rest of today's working hours, if one is long enough."""
    start = max(datetime.combine(today, config.work_start, zone), now.astimezone(zone))
    end = datetime.combine(today, config.work_end, zone)
    if start >= end:
        return None
    busy = sorted(
        (max(e.start, start), min(e.end, end))
        for e in events
        if e.busy and e.start is not None and e.end is not None and e.start < end and e.end > start
    )
    best: tuple[datetime, datetime] | None = None
    cursor = start
    for b_start, b_end in [*busy, (end, end)]:
        if b_start > cursor and (best is None or b_start - cursor > best[1] - best[0]):
            best = (cursor, b_start)
        cursor = max(cursor, b_end)
    if best is None or best[1] - best[0] < config.min_focus:
        return None
    return best


def _focus(
    goals: list[GoalIn],
    events: list[EventIn],
    inputs: Inputs,
    today: date,
    zone: ZoneInfo,
    config: BriefingConfig,
) -> list[Item]:
    if not goals:
        return []
    top = goals[0]
    target = top.next_milestone.title if top.next_milestone else top.title
    text = f"Focus on {target}" + (f" ({top.title})" if top.next_milestone else "")
    detail: dict[str, Any] = {"goal_id": str(top.id)}
    if inputs.calendar_connected:
        block = free_block(events, today, inputs.now, zone, config)
        if block is not None:
            text += f" in your free time {_hhmm(block[0], zone)}–{_hhmm(block[1], zone)}"
            detail |= {"start": block[0].isoformat(), "end": block[1].isoformat()}
    return [Item(f"focus:{top.id}", text, _goal_citations(top), detail)]


def _cited(items: list[Item]) -> list[Item]:
    return [i for i in items if i.citations]


def compose(inputs: Inputs, config: BriefingConfig) -> Composed:
    zone = ZoneInfo(inputs.time_zone)
    today = inputs.now.astimezone(zone).date()
    goals = ranked_goals(inputs.goals)
    priorities = _priorities(goals, config.max_priorities)
    if not inputs.calendar_connected:
        sections: dict[str, list[Item]] = {name: [] for name in SECTIONS}
        sections["priorities"] = _cited(priorities)
        return Composed(today, "goals_only", NO_CALENDAR, sections)
    events = _today_events(inputs, today, zone)
    found = {
        "schedule": _schedule(events, zone),
        "priorities": priorities,
        "deadlines": _deadlines(inputs, today, config),
        "commitments": _commitments(inputs, today, config),
        "conflicts": _conflicts(inputs, events, zone, config.max_items),
        "focus": _focus(goals, events, inputs, today, zone, config),
    }
    return Composed(today, "full", None, {k: _cited(v) for k, v in found.items()})
