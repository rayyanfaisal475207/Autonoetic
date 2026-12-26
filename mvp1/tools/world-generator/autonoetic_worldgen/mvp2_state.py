"""World state at a moment, across every source a world has: documents, calendar, Gmail and
Drive (F12; mvp2/README.md §5.4, §5.6).

MVP 1's :class:`~autonoetic_worldgen.state.WorldState` counts timeline *steps* over documents and
the calendar. MVP 2 items arrive at times of their own (a message when it is sent, a Drive edit
when it is made), so this state works on times and adds what the app may read at that moment:

* a **document** version as MVP 1 decides it, at the last timeline step on or before the moment;
* a **calendar** statement once the calendar is connected;
* an **email** once Gmail is connected and the message has arrived, while it carries a selected
  label and is not deleted (a removed label excludes it at once);
* a **Drive** version once Drive is connected, while the file is picked, readable (not over the
  export limit), not trashed, unshared or deleted; earlier versions of a live file are
  ``older``, as an earlier document version is.

Resolution is MVP 1's (``state.py``): a user correction wins; then authority; at equal
authority a time-sensitive claim takes the statement learned last and a stable one is
disputed. :class:`Access` switches a whole provider off for the permission counterfactuals
(a Gmail-disconnected variant of a meeting).

Every value comes with its evidence: the exact span in the item's text (an MVP 1 transcript, an
email's new text or a Drive version's transcript), so gold built on this state resolves exactly.
"""

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from itertools import accumulate
from typing import Any, Literal

from autonoetic_contracts.enums import ClaimStability
from autonoetic_contracts.extraction import PREDICATE_STABILITY
from autonoetic_contracts.worlds import FactStatement, StepKind, TimelineStep

from autonoetic_worldgen.checks import Transcripts
from autonoetic_worldgen.drive_render import RenderedFile
from autonoetic_worldgen.email_threads import BuiltMessage, Mailbox
from autonoetic_worldgen.mvp2_spec import DriveSpec, EmailSpec
from autonoetic_worldgen.spec import Commitment, WorldSpecBundle
from autonoetic_worldgen.state import AUTHORITY_RANK, WorldState

SourceState = Literal["current", "older", "absent"]
# Why a statement the ledger places somewhere can't be read at a moment.
Unreadable = Literal[
    "not_yet",  # not uploaded, sent or connected yet
    "not_connected",  # the provider is switched off (a permission counterfactual)
    "unselected_label",  # never fetched: the message is not in a selected label
    "unpicked",  # never readable under drive.file
    "too_large",  # Drive refuses the export
    "permission_lost",  # the owner stopped sharing the file
    "deleted",  # deleted, trashed or excluded
]


@dataclass(frozen=True)
class Access:
    """Which providers the persona has connected (all of them, unless a variant says not)."""

    gmail: bool = True
    drive: bool = True


@dataclass(frozen=True)
class Known:
    state: SourceState
    since: datetime | None = None  # when the app learned it (recency at equal authority)
    why: Unreadable | None = None  # absent: the reason


@dataclass(frozen=True)
class Resolution:
    """A fact's value at a moment. ``status``: current, corrected, disputed or unknown."""

    status: str
    current: list[tuple[FactStatement, list[str]]]
    outranked: list[tuple[FactStatement, list[str]]]
    previous: list[tuple[FactStatement, list[str]]]
    correction: TimelineStep | None = None
    reason: str | None = None  # how the value was chosen among different ones

    @property
    def display(self) -> str | None:
        if self.correction is not None:
            return self.correction.corrected_value
        if self.status == "current" and self.current:
            return self.current[0][0].display
        return None


def same_value(a: object, b: object) -> bool:
    """Two statements agree: equal values, or the same day when one of them is a date only."""
    if a == b:
        return True
    days: list[tuple[date, bool]] = []
    for value in (a, b):
        if isinstance(value, datetime):
            days.append((value.date(), True))
        elif isinstance(value, date):
            days.append((value, False))
        else:
            return False
    (day_a, timed_a), (day_b, timed_b) = days
    return day_a == day_b and not (timed_a and timed_b)


class Mvp2State:
    def __init__(
        self,
        bundle: WorldSpecBundle,
        transcripts: Transcripts,
        mailbox: Mailbox,
        drive: list[RenderedFile],
        email: EmailSpec,
        drive_spec: DriveSpec,
        access: Access | None = None,
    ) -> None:
        self.bundle = bundle
        self.transcripts = transcripts
        self.mailbox = mailbox
        self.drive = drive
        self.email = email
        self.drive_spec = drive_spec
        self.access = access or Access()
        self.mvp1 = WorldState(bundle)
        self.steps = sorted(bundle.timeline.steps, key=lambda s: s.step)
        in_time = sorted(self.steps, key=lambda s: s.at)
        self._histories: dict[str, list[tuple[datetime, Resolution]]] = {}
        self._step_times = [s.at for s in in_time]
        self._last_step = list(accumulate((s.step for s in in_time), max))
        self.messages = {m.source: m for m in mailbox.messages}
        self.files = {f.spec.key: f for f in drive}
        self.self_id = bundle.persona.self_id
        self.event_calendar = {
            event["id"]: calendar_id
            for calendar_id, events in bundle.calendar.events.items()
            for event in events
        }

    # --- sources ----------------------------------------------------------------------------

    def step_at(self, at: datetime) -> int:
        """The last MVP 1 timeline step on or before ``at`` (0: none yet)."""
        index = bisect_right(self._step_times, at)
        return self._last_step[index - 1] if index else 0

    def _step_time(self, step: int) -> datetime | None:
        return next((s.at for s in self.steps if s.step == step), None)

    def known(self, source: str, at: datetime) -> Known:
        if source.startswith("gmail:"):
            return self._gmail(source, at)
        if source.startswith("drive:"):
            return self._drive(source, at)
        step = self.step_at(at)
        state = self.mvp1.source_state(source, step)
        if state == "absent":
            return Known("absent", why="deleted" if self._deleted(source, step) else "not_yet")
        return Known(state, self._step_time(self.mvp1.upload_step(source)))  # type: ignore[arg-type]

    def _deleted(self, source: str, step: int) -> bool:
        doc_id = source.partition("@")[0]
        return not source.startswith("calendar:") and not self.mvp1.present(doc_id, step)

    def _gmail(self, source: str, at: datetime) -> Known:
        message = self.messages.get(source)
        if message is None:
            raise KeyError(source)
        if not self.access.gmail:
            return Known("absent", why="not_connected")
        if at < self.email.connect_at or message.sent_at > at:
            return Known("absent", why="not_yet")
        labels, deleted = set(message.label_keys), False
        since = max(self.email.connect_at, message.sent_at)
        selected = {label.key for label in self.email.labels if label.selected}
        visible = ever = bool(labels & selected)
        for event in self.email.events:
            if event.at > at or event.thread != message.thread.thread_id:
                continue
            if event.message is not None and event.message != message.spec.key:
                continue
            if message.sent_at > event.at:  # the step touched the messages there at the time
                continue
            if event.op == "delete":
                deleted = True
            elif event.op == "label_add":
                labels |= set(event.labels)
            elif event.op == "label_remove":
                labels -= set(event.labels)
            now_visible = bool(labels & selected)
            if now_visible and not visible:
                since = event.at
            visible, ever = now_visible, ever or now_visible
        if deleted:
            return Known("absent", why="deleted")
        if not visible:
            return Known("absent", why="deleted" if ever else "unselected_label")
        return Known("current", since)

    def _drive(self, source: str, at: datetime) -> Known:
        key, _, number = source.removeprefix("drive:").partition("@")
        file = self.files[key]
        version = int(number)
        if not file.spec.picked:
            return Known("absent", why="unpicked")
        if not self.access.drive:
            return Known("absent", why="not_connected")
        if at < self.drive_spec.connect_at:
            return Known("absent", why="not_yet")
        if file.spec.export_too_large:
            return Known("absent", why="too_large")
        readable_since = self.drive_spec.connect_at
        for event in self.drive_spec.events:
            if event.file != key or event.at > at:
                continue
            if event.op in ("trash", "delete"):
                gone: Unreadable = "deleted"
                if event.op == "trash" and any(
                    e.file == key and e.op == "restore" and event.at < e.at <= at
                    for e in self.drive_spec.events
                ):
                    continue
                return Known("absent", why=gone)
            if event.op == "unshare" and not any(
                e.file == key and e.op == "reshare" and event.at < e.at <= at
                for e in self.drive_spec.events
            ):
                return Known("absent", why="permission_lost")
            if event.op in ("restore", "reshare"):
                readable_since = max(readable_since, event.at)
        live = [v.version for v in file.spec.versions if v.at <= at]
        if not live or version > max(live):
            return Known("absent", why="not_yet")
        made = file.spec.versions[version - 1].at
        since = max(readable_since, made)
        return Known("current" if version == max(live) else "older", since)

    # --- facts ------------------------------------------------------------------------------

    def resolve(self, fact_id: str, at: datetime) -> Resolution:
        fact = self.bundle.fact(fact_id)
        current: list[tuple[FactStatement, list[str]]] = []
        previous: list[tuple[FactStatement, list[str]]] = []
        learned: dict[int, datetime] = {}
        step = self.step_at(at)
        for statement in fact.statements:
            states = {
                s: self._stated(fact.predicate, statement, s, at, step) for s in statement.stated_in
            }
            live = [s for s, k in states.items() if k.state == "current"]
            older = [s for s, k in states.items() if k.state == "older"]
            times = [k.since for k in states.values() if k.since is not None]
            if times:
                learned[id(statement)] = max(times)
            if live:
                current.append((statement, live))
            elif older:
                previous.append((statement, older))
        previous.sort(key=lambda item: learned[id(item[0])], reverse=True)
        corrections = [
            s
            for s in self.steps
            if s.kind is StepKind.CORRECT and s.fact_id == fact_id and s.step <= step
        ]
        if corrections:
            return Resolution(
                "corrected", current, [], previous, corrections[-1], "user_correction"
            )
        if not current:
            return Resolution("unknown", [], [], previous)
        best = min(AUTHORITY_RANK[s.authority] for s, _ in current)
        top = [(s, src) for s, src in current if AUTHORITY_RANK[s.authority] == best]
        losers = [(s, src) for s, src in current if AUTHORITY_RANK[s.authority] != best]
        reason = (
            "authority"
            if any(not same_value(s.value, top[0][0].value) for s, _ in losers)
            else None
        )
        if all(same_value(s.value, top[0][0].value) for s, _ in top):
            return Resolution("current", top, losers, previous, None, reason)
        if PREDICATE_STABILITY[fact.predicate] is ClaimStability.TIME_SENSITIVE:
            top.sort(key=lambda item: learned[id(item[0])], reverse=True)
            newest = top[0][0].value
            winners = [item for item in top if same_value(item[0].value, newest)]
            rest = [item for item in top if not same_value(item[0].value, newest)]
            return Resolution("current", winners, rest + losers, previous, None, "recency")
        return Resolution("disputed", top, losers, previous, None, "disputed")

    def _stated(
        self, predicate: object, statement: FactStatement, source: str, at: datetime, step: int
    ) -> Known:
        """``known``; a calendar statement of an event's time or place holds only while the
        event, with the timeline's calendar changes applied, shows it (``WorldState``)."""
        known = self.known(source, at)
        if known.state != "current" or not source.startswith("calendar:"):
            return known
        since = self.mvp1.calendar_since(predicate, statement, source, step)
        if since is None:
            return known
        if since < 0:
            return Known("absent", why="not_yet")
        return Known("current", self._step_time(since) if since else known.since)

    def why_unknown(self, fact_id: str, at: datetime) -> list[tuple[str, Unreadable]]:
        """Every source of a fact and why it can't be read at ``at``."""
        out = []
        for statement in self.bundle.fact(fact_id).statements:
            for source in statement.stated_in:
                known = self.known(source, at)
                if known.state == "absent" and known.why is not None:
                    out.append((source, known.why))
        return out

    def commitment(self, commitment_id: str) -> Commitment:
        return next(c for c in self.bundle.ledger.commitments if c.commitment_id == commitment_id)

    def commitment_sources(self, commitment_id: str, at: datetime) -> list[str]:
        return [
            s
            for s in self.commitment(commitment_id).stated_in
            if self.known(s, at).state == "current"
        ]

    # --- evidence ---------------------------------------------------------------------------

    def evidence(self, kind: str, ref: str, sources: Iterable[str]) -> list[dict[str, Any]]:
        """The exact spans of a fact (``kind="fact"``) or commitment in each source."""
        rows: list[dict[str, Any]] = []
        for source in sources:
            if source.startswith("calendar:"):
                event_id = source.removeprefix("calendar:")
                rows.append(
                    {
                        "kind": "calendar",
                        "source": source,
                        "calendar_id": self.event_calendar[event_id],
                        "event_id": event_id,
                    }
                )
                continue
            if source.startswith("gmail:"):
                message = self.messages[source]
                spans = [
                    s
                    for s in message.body.spans
                    if s.kind == kind and s.ref == ref and message.origin_of(s) == source
                ]
                rows += [
                    {
                        "kind": "email",
                        "source": source,
                        "message_id": message.gmail_id,
                        "text": "email_body",
                        "char_start": s.start,
                        "char_end": s.end,
                        "quote": s.text,
                    }
                    for s in spans
                ]
                continue
            if source.startswith("drive:"):
                key, _, number = source.removeprefix("drive:").partition("@")
                file = self.files[key]
                version = file.versions[int(number) - 1]
                rows += [
                    {
                        "kind": "drive",
                        "source": source,
                        "file_id": file.file_id,
                        "version": version.version,
                        "text": f"drive/transcripts/{file.file_id}/v{version.version}.txt",
                        "char_start": s.start,
                        "char_end": s.end,
                        "quote": s.text,
                    }
                    for s in version.transcript.spans
                    if s.kind == kind and s.ref == ref
                ]
                continue
            doc_id, _, number = source.partition("@")
            transcript = self.transcripts[(doc_id, int(number))]
            rows += [
                {
                    "kind": "document",
                    "source": source,
                    "doc_id": doc_id,
                    "version": int(number),
                    "text": f"transcripts/{doc_id}/v{number}.txt",
                    "char_start": s.start,
                    "char_end": s.end,
                    "quote": s.text,
                }
                for s in transcript.spans
                if s.kind == kind and s.ref == ref
            ]
        return rows

    def text_of(self, row: dict[str, Any]) -> str | None:
        """The canonical text an evidence row points into (None for a calendar or correction)."""
        if row["kind"] == "email":
            message: BuiltMessage = self.messages[row["source"]]
            return message.body.text
        if row["kind"] == "drive":
            key, _, number = row["source"].removeprefix("drive:").partition("@")
            return self.files[key].versions[int(number) - 1].transcript.text
        if row["kind"] == "document":
            return self.transcripts[(row["doc_id"], row["version"])].text
        return None

    def fact_evidence(self, fact_id: str, resolution: Resolution) -> list[dict[str, Any]]:
        if resolution.correction is not None:
            return [
                {
                    "kind": "user_correction",
                    "step": resolution.correction.step,
                    "fact_id": fact_id,
                }
            ]
        return [
            r for _, sources in resolution.current for r in self.evidence("fact", fact_id, sources)
        ]

    def check_evidence(self, rows: Iterable[dict[str, Any]], where: str) -> list[str]:
        """Every evidence row quotes exactly the text at its offsets, and names a live item."""
        problems = []
        for row in rows:
            if row["kind"] == "calendar":
                if row["event_id"] not in self.event_calendar:
                    problems.append(f"{where}: unknown calendar event {row['event_id']}")
                continue
            if row["kind"] == "user_correction":
                if not any(
                    s.step == row["step"] and s.kind is StepKind.CORRECT for s in self.steps
                ):
                    problems.append(f"{where}: no correction at step {row['step']}")
                continue
            text = self.text_of(row)
            if text is None or text[row["char_start"] : row["char_end"]] != row["quote"]:
                problems.append(
                    f"{where}: evidence {row['source']} does not quote {row['quote']!r}"
                )
        return problems

    # --- time -------------------------------------------------------------------------------

    def moments(self) -> list[datetime]:
        """Every moment at which what the app can read may change, in order: timeline steps,
        the connections, arrivals, mailbox and Drive events, and Drive edits."""
        found = {s.at for s in self.steps}
        found |= {self.email.connect_at, self.drive_spec.connect_at}
        found |= {max(m.sent_at, self.email.connect_at) for m in self.mailbox.messages}
        found |= {e.at for e in self.email.events}
        found |= {e.at for e in self.drive_spec.events}
        found |= {
            max(v.at, self.drive_spec.connect_at) for f in self.drive_spec.files for v in f.versions
        }
        return sorted({moment.astimezone(UTC) for moment in found})  # UTC: exact arithmetic

    def end(self) -> datetime:
        return self.moments()[-1]

    def history(self, fact_id: str) -> list[tuple[datetime, Resolution]]:
        """The fact's resolution at every moment it changes (status, value or sources)."""
        if fact_id not in self._histories:
            self._histories[fact_id] = self._history_of(fact_id)
        return list(self._histories[fact_id])

    def _history_of(self, fact_id: str) -> list[tuple[datetime, Resolution]]:
        out: list[tuple[datetime, Resolution]] = []
        last: tuple[object, ...] | None = None
        for moment in self.moments():
            resolution = self.resolve(fact_id, moment)
            key = (
                resolution.status,
                resolution.display,
                tuple(sorted(s for _, src in resolution.current for s in src)),
                tuple(sorted(s for _, src in resolution.outranked for s in src)),
            )
            if key != last:
                out.append((moment, resolution))
                last = key
        return out
