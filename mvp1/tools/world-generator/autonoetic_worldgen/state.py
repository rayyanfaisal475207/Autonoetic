"""World state along the timeline: which document versions exist and what each fact's value is.

Resolution follows the MVP 1 subset of the main plan's conflict rules, which is what the
system under test must reproduce:

1. a user correction wins;
2. otherwise only statements from the *current* version of documents that still exist count
   (and calendar statements once a calendar is connected);
3. the highest authority wins;
4. at equal authority, a time-sensitive claim takes the newest statement; a stable claim with
   different values is *disputed* (the expected behaviour is to clarify).
"""

from dataclasses import dataclass, field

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

    def upload_step(self, source: str) -> int:
        if source.startswith("calendar:"):
            return self.connected_at or 0
        doc_id, _, version = source.partition("@")
        return self.uploads.get((doc_id, int(version)), 0)

    def resolve(self, fact_id: str, step: int) -> Resolution:
        fact = self.bundle.fact(fact_id)
        current: list[tuple[FactStatement, list[str]]] = []
        previous: list[tuple[FactStatement, list[str]]] = []
        for statement in fact.statements:
            states = {s: self.source_state(s, step) for s in statement.stated_in}
            live = [s for s, state in states.items() if state == "current"]
            older = [s for s, state in states.items() if state == "older"]
            if live:
                current.append((statement, live))
            elif older:
                previous.append((statement, older))
        previous.sort(key=lambda item: max(self.upload_step(s) for s in item[1]), reverse=True)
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
            top.sort(key=lambda item: max(self.upload_step(s) for s in item[1]), reverse=True)
            newest = top[0][0].display
            winners = [item for item in top if item[0].display == newest]
            rest = [item for item in top if item[0].display != newest]
            return Resolution("current", winners, rest + losers, previous)
        return Resolution("disputed", top, losers, previous)
