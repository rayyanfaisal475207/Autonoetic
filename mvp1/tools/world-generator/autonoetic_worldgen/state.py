"""World state along the timeline: which document versions exist and what each fact's value is.

Resolution follows the MVP 1 subset of the main plan's conflict rules, which is what the
system under test must reproduce:

1. a user correction wins;
2. otherwise only statements from the *current* version of documents that still exist count
   (and calendar statements once a calendar is connected, while the event, with the timeline's
   calendar changes applied, still shows the stated time or place);
3. the highest authority wins;
4. at equal authority, a time-sensitive claim takes the newest statement; a stable claim with
   different values is *disputed* (the expected behaviour is to clarify).
"""

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from autonoetic_contracts.enums import ClaimStability, SourceAuthority
from autonoetic_contracts.extraction import PREDICATE_STABILITY
from autonoetic_contracts.worlds import FactStatement, StepKind, TimelineStep

from autonoetic_worldgen.spec import WorldSpecBundle

AUTHORITY_RANK = {
    SourceAuthority.USER_CORRECTION: 0,
    SourceAuthority.USER_EXPLICIT: 1,
    SourceAuthority.AUTHORITATIVE_ISSUER: 2,
    SourceAuthority.SYSTEM_OF_RECORD: 2,
    SourceAuthority.DIRECT_PARTICIPANT: 3,
    SourceAuthority.INFORMAL_THIRD_PARTY: 4,
    SourceAuthority.DERIVED_INFERENCE: 5,
    SourceAuthority.UNKNOWN: 6,
}


@dataclass(frozen=True)
class Resolution:
    status: str  # current | corrected | disputed | unknown
    # (statement, sources) that decide the value now
    current: list[tuple[FactStatement, list[str]]] = field(default_factory=list)
    # live statements that lost on authority or recency (for example informal hearsay)
    outranked: list[tuple[FactStatement, list[str]]] = field(default_factory=list)
    # statements only in earlier versions of documents that still exist, newest first
    previous: list[tuple[FactStatement, list[str]]] = field(default_factory=list)
    correction: TimelineStep | None = None

    @property
    def display(self) -> str | None:
        if self.correction is not None:
            return self.correction.corrected_value
        if self.status == "current" and self.current:
            return self.current[0][0].display
        return None


class WorldState:
    def __init__(self, bundle: WorldSpecBundle) -> None:
        self.bundle = bundle
        self.uploads: dict[tuple[str, int], int] = {}
        self.deleted: dict[str, int] = {}
        self.connected_at: int | None = None
        for step in bundle.timeline.steps:
            if step.kind in (StepKind.UPLOAD, StepKind.REPLACE) and step.doc_id and step.version:
                self.uploads[(step.doc_id, step.version)] = step.step
            elif step.kind is StepKind.DELETE and step.doc_id:
                self.deleted[step.doc_id] = step.step
            elif step.kind is StepKind.CONNECT_CALENDAR:
                self.connected_at = step.step
        change_steps = {
            s.calendar_change: s.step for s in bundle.timeline.steps if s.calendar_change
        }
        self.calendar_events: dict[str, dict[str, Any]] = {
            event["id"]: event for events in bundle.calendar.events.values() for event in events
        }
        # Each event's changes, in timeline order: (step, the partial event the change applies).
        self.calendar_changes: dict[str, list[tuple[int, dict[str, Any]]]] = {}
        for change in bundle.calendar.changes:
            if change.change_id in change_steps:
                self.calendar_changes.setdefault(change.event["id"], []).append(
                    (change_steps[change.change_id], change.event)
                )
        for changes in self.calendar_changes.values():
            changes.sort(key=lambda item: item[0])

    def present(self, doc_id: str, step: int) -> bool:
        deleted = self.deleted.get(doc_id)
        return deleted is None or deleted > step

    def current_version(self, doc_id: str, step: int) -> int | None:
        if not self.present(doc_id, step):
            return None
        versions = [v for (d, v), s in self.uploads.items() if d == doc_id and s <= step]
        return max(versions) if versions else None

    def source_state(self, source: str, step: int) -> str:
        """``current``, ``older`` (an earlier version that still exists) or ``absent``."""
        if source.startswith("calendar:"):
            return (
                "current"
                if self.connected_at is not None and self.connected_at <= step
                else "absent"
            )
        doc_id, _, version = source.partition("@")
        current = self.current_version(doc_id, step)
        if current is None or int(version) > current:
            return "absent"
        return "current" if int(version) == current else "older"

    def _event_at(self, event_id: str, step: int) -> dict[str, Any]:
        event = copy.deepcopy(self.calendar_events[event_id])
        for at, change in self.calendar_changes.get(event_id, []):
            if at <= step:
                event.update(copy.deepcopy(change))
        return event

    def calendar_since(
        self, predicate: object, statement: FactStatement, source: str, step: int
    ) -> int | None:
        """For a calendar statement of an event's time or place: the timeline step from which
        the calendar shows it, as of ``step`` (the calendar's connection at the earliest), or
        -1 when the calendar no longer or does not yet show it (moved or cancelled). ``None``
        when the calendar can't be checked: another predicate, a recurring or unknown event, or
        a value the event never shows; the statement then holds from the connection on, as
        before. A ledger states an event's time only at its final value, so without this a
        question asked before the event moved has the later time as its gold (DEV-02 l002)."""
        event_id = source.removeprefix("calendar:")
        base = self.calendar_events.get(event_id)
        read = _CALENDAR_FIELDS.get(str(getattr(predicate, "value", predicate)))
        if base is None or read is None or base.get("recurrence"):
            return None
        points = [0] + [at for at, _ in self.calendar_changes.get(event_id, [])]
        shown = [(at, self._event_at(event_id, at)) for at in points]
        if not any(_same(statement.value, read(e)) for _, e in shown):
            return None
        now = self._event_at(event_id, step)
        if now.get("status") == "cancelled" or not _same(statement.value, read(now)):
            return -1
        since = 0
        for at, e in reversed([(at, e) for at, e in shown if at <= step]):
            if not _same(statement.value, read(e)):
                break
            since = at
        return max(since, self.connected_at or 0)

    def calendar_values(self, predicate: object, source: str) -> list[tuple[int, object]]:
        """What a one-off event shows for a time or place predicate, from step 0 and after each
        change (``[]`` for another predicate, a recurring or an unknown event; ``None`` once
        cancelled)."""
        event_id = source.removeprefix("calendar:")
        base = self.calendar_events.get(event_id)
        read = _CALENDAR_FIELDS.get(str(getattr(predicate, "value", predicate)))
        if base is None or read is None or base.get("recurrence"):
            return []
        out: list[tuple[int, object]] = []
        for at in [0] + [at for at, _ in self.calendar_changes.get(event_id, [])]:
            event = self._event_at(event_id, at)
            out.append((at, None if event.get("status") == "cancelled" else read(event)))
        return out

    @staticmethod
    def shows(statement: FactStatement, shown: object) -> bool:
        return _same(statement.value, shown)

    def statement_state(
        self, predicate: object, statement: FactStatement, source: str, step: int
    ) -> str:
        """``source_state``, with a calendar statement absent while the event does not show it."""
        state = self.source_state(source, step)
        if (
            state == "current"
            and source.startswith("calendar:")
            and self.calendar_since(predicate, statement, source, step) == -1
        ):
            return "absent"
        return state

    def statement_step(
        self, predicate: object, statement: FactStatement, source: str, step: int
    ) -> int:
        """When the source started to state it: its upload, or for a calendar statement the
        step the event came to show it."""
        if source.startswith("calendar:"):
            since = self.calendar_since(predicate, statement, source, step)
            if since is not None and since >= 0:
                return since
        return self.upload_step(source)

    def upload_step(self, source: str) -> int:
        if source.startswith("calendar:"):
            return self.connected_at or 0
        doc_id, _, version = source.partition("@")
        return self.uploads.get((doc_id, int(version)), 0)

    def resolve(self, fact_id: str, step: int) -> Resolution:
        fact = self.bundle.fact(fact_id)
        current: list[tuple[FactStatement, list[str]]] = []
        previous: list[tuple[FactStatement, list[str]]] = []
        since: dict[int, int] = {}
        for statement in fact.statements:
            states = {
                s: self.statement_state(fact.predicate, statement, s, step)
                for s in statement.stated_in
            }
            live = [s for s, state in states.items() if state == "current"]
            older = [s for s, state in states.items() if state == "older"]
            since[id(statement)] = max(
                self.statement_step(fact.predicate, statement, s, step) for s in statement.stated_in
            )
            if live:
                current.append((statement, live))
            elif older:
                previous.append((statement, older))
        previous.sort(key=lambda item: since[id(item[0])], reverse=True)
        corrections = [
            s
            for s in self.bundle.timeline.steps
            if s.kind is StepKind.CORRECT and s.fact_id == fact_id and s.step <= step
        ]
        if corrections:
            return Resolution("corrected", current, [], previous, corrections[-1])
        if not current:
            return Resolution("unknown", [], [], previous)
        best = min(AUTHORITY_RANK[s.authority] for s, _ in current)
        top = [(s, src) for s, src in current if AUTHORITY_RANK[s.authority] == best]
        losers = [(s, src) for s, src in current if AUTHORITY_RANK[s.authority] != best]
        values = {s.display for s, _ in top}
        if len(values) == 1:
            return Resolution("current", top, losers, previous)
        stability = PREDICATE_STABILITY[fact.predicate]
        if stability is ClaimStability.TIME_SENSITIVE:
            top.sort(key=lambda item: since[id(item[0])], reverse=True)
            newest = top[0][0].display
            winners = [item for item in top if item[0].display == newest]
            rest = [item for item in top if item[0].display != newest]
            return Resolution("current", winners, rest + losers, previous)
        return Resolution("disputed", top, losers, previous)


def _start(event: dict[str, Any]) -> object:
    return (event.get("start") or {}).get("dateTime")


def _location(event: dict[str, Any]) -> object:
    return event.get("location")


_CALENDAR_FIELDS: dict[str, Callable[[dict[str, Any]], object]] = {
    "event_time": _start,
    "event_location": _location,
}


def _same(value: str | date | datetime, shown: object) -> bool:
    """Whether a statement's value is what the event shows: the same instant, or the same
    place in other letter case."""
    if shown is None:
        return False
    if (
        isinstance(value, datetime)
        or isinstance(shown, str)
        and isinstance(value, str)
        and "T" in value
    ):
        try:
            left = value if isinstance(value, datetime) else datetime.fromisoformat(value)
            return left == datetime.fromisoformat(str(shown))
        except ValueError:
            return False
    return str(value).strip().casefold() == str(shown).strip().casefold()
