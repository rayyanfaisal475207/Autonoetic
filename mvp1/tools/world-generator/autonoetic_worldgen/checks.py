"""Automated consistency checks (main plan generation step 5).

Each check returns human-readable problems; a world builds only when there are none.

* every ledger statement appears in its planned document version, and every value a document
  states is a planned statement;
* versions differ only in the facts they declare (and in text only when declared);
* no unplanned dates, times, people or course codes appear outside placeholders;
* the timeline uploads every version exactly once, in order, inside the world's window;
* cases refer to real facts, steps and calendar events, and answerable cases resolve.
"""

import re
from collections import Counter
from datetime import date, datetime
from zoneinfo import ZoneInfo

from autonoetic_contracts.worlds import StepKind

from autonoetic_worldgen.spec import DocumentSpec, WorldSpecBundle
from autonoetic_worldgen.state import WorldState
from autonoetic_worldgen.text import PLACEHOLDER, Transcript, blocks_for

MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|November|December|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)
DATE_LIKE = re.compile(
    rf"\b(\d{{1,2}}\s+(?:{MONTHS})\b|(?:{MONTHS})\s+\d{{1,2}}\b|\d{{4}}-\d{{2}}-\d{{2}}|"
    rf"\d{{1,2}}/\d{{1,2}}/\d{{2,4}}|\d{{1,2}}:\d{{2}})"
)

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

Transcripts = dict[tuple[str, int], Transcript]


def _covered(transcript: Transcript, start: int, end: int, kinds: tuple[str, ...]) -> bool:
    return any(s.kind in kinds and s.start <= start and end <= s.end for s in transcript.spans)


def check_statements(bundle: WorldSpecBundle, transcripts: Transcripts) -> list[str]:
    problems: list[str] = []
    event_ids = {e["id"] for events in bundle.calendar.events.values() for e in events}
    for fact in bundle.ledger.facts:
        for statement in fact.statements:
            for source in statement.stated_in:
                if source.startswith("calendar:"):
                    if source.removeprefix("calendar:") not in event_ids:
                        problems.append(f"{fact.fact_id}: unknown calendar event {source}")
                    continue
                doc_id, _, version = source.partition("@")
                transcript = transcripts.get((doc_id, int(version or 0)))
                if transcript is None:
                    problems.append(f"{fact.fact_id}: {source} does not exist")
                    continue
                spans = [s for s in transcript.spans if s.kind == "fact" and s.ref == fact.fact_id]
                if not spans:
                    problems.append(f"{fact.fact_id}: planned in {source} but not stated there")
    for commitment in bundle.ledger.commitments:
        for source in commitment.stated_in:
            doc_id, _, version = source.partition("@")
            transcript = transcripts.get((doc_id, int(version or 0)))
            if transcript is None or not any(
                s.kind == "commitment" and s.ref == commitment.commitment_id
                for s in transcript.spans
            ):
                problems.append(f"{commitment.commitment_id}: not stated in {source}")
    return problems


def _templates(doc: DocumentSpec, version: int) -> list[str]:
    return [b.model_dump_json() for b in blocks_for(doc, version)]


def check_versions(bundle: WorldSpecBundle, transcripts: Transcripts) -> list[str]:
    problems: list[str] = []
    for doc in bundle.documents:
        for version in doc.versions[1:]:
            before = transcripts.get((doc.doc_id, version.version - 1))
            after = transcripts.get((doc.doc_id, version.version))
            if before is None or after is None:
                continue
            old = {s.ref: s.text for s in before.spans if s.kind == "fact"}
            new = {s.ref: s.text for s in after.spans if s.kind == "fact"}
            changed = {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
            unplanned = changed - set(version.changes)
            if unplanned:
                problems.append(
                    f"{doc.doc_id}@{version.version}: unplanned changes {sorted(unplanned)}"
                )
            unchanged = set(version.changes) - changed
            if unchanged:
                problems.append(
                    f"{doc.doc_id}@{version.version}: declared changes not made {sorted(unchanged)}"
                )
            if (
                _templates(doc, version.version - 1) != _templates(doc, version.version)
                and not version.text_changes
            ):
                problems.append(
                    f"{doc.doc_id}@{version.version}: text changed without text_changes"
                )
    return problems


def check_text(bundle: WorldSpecBundle, transcripts: Transcripts) -> list[str]:
    problems: list[str] = []
    names = {p.name for p in bundle.persona.people}
    codes = {p.code for p in bundle.persona.projects if p.code}
    for (doc_id, version), transcript in sorted(transcripts.items()):
        where = f"{doc_id}@{version}"
        for match in DATE_LIKE.finditer(transcript.text):
            if not _covered(transcript, match.start(), match.end(), ("fact", "commitment")):
                problems.append(f"{where}: unplanned date or time {match.group(0)!r}")
        for name in names | codes:
            for match in re.finditer(re.escape(name), transcript.text):
                if not _covered(
                    transcript,
                    match.start(),
                    match.end(),
                    ("entity", "mention", "commitment", "fact"),
                ):
                    problems.append(f"{where}: {name!r} written literally; use a placeholder")
        for block in transcript.blocks:
            cells = block.cells or ()
            if any(a == b for a, b in zip(cells, cells[1:], strict=False)):
                problems.append(
                    f"{where}: adjacent identical table cells {cells} (the parser merges them)"
                )
    return problems


def _within(bundle: WorldSpecBundle, when: datetime) -> bool:
    day = when.date()
    return bundle.world.window_start <= day <= bundle.world.window_end


def check_timeline(bundle: WorldSpecBundle) -> list[str]:
    problems: list[str] = []
    steps = bundle.timeline.steps
    if [s.step for s in steps] != list(range(1, len(steps) + 1)):
        problems.append("timeline steps must be numbered 1, 2, 3 … in order")
    for earlier, later in zip(steps, steps[1:], strict=False):
        if later.at < earlier.at:
            problems.append(f"step {later.step} happens before step {earlier.step}")
    uploads = Counter(
        (s.doc_id, s.version) for s in steps if s.kind in (StepKind.UPLOAD, StepKind.REPLACE)
    )
    change_ids = {c.change_id for c in bundle.calendar.changes}
    fact_ids = {f.fact_id for f in bundle.ledger.facts}
    goal_ids = {g.goal_id for g in bundle.persona.goals}
    seen: set[tuple[str, int]] = set()
    for step in steps:
        if not _within(bundle, step.at):
            problems.append(f"step {step.step} is outside the world's window")
        if step.kind in (StepKind.UPLOAD, StepKind.REPLACE):
            if step.doc_id is None or step.version is None:
                problems.append(f"step {step.step}: upload needs doc_id and version")
                continue
            expected = StepKind.UPLOAD if step.version == 1 else StepKind.REPLACE
            if step.kind is not expected:
                problems.append(
                    f"step {step.step}: version {step.version} must be a {expected.value}"
                )
            if step.version > 1 and (step.doc_id, step.version - 1) not in seen:
                problems.append(
                    f"step {step.step}: {step.doc_id} v{step.version} before v{step.version - 1}"
                )
            seen.add((step.doc_id, step.version))
        elif step.kind is StepKind.DELETE and not any(d == step.doc_id for d, _ in seen):
            problems.append(f"step {step.step}: deletes {step.doc_id} before it was uploaded")
        elif step.kind is StepKind.CORRECT and (
            step.fact_id not in fact_ids or not step.corrected_value
        ):
            problems.append(
                f"step {step.step}: a correction needs a known fact_id and corrected_value"
            )
        elif step.kind is StepKind.CALENDAR_CHANGE and step.calendar_change not in change_ids:
            problems.append(f"step {step.step}: unknown calendar change {step.calendar_change}")
        elif step.kind is StepKind.GOAL_CHANGE and step.goal_id not in goal_ids:
            problems.append(f"step {step.step}: unknown goal {step.goal_id}")
    for doc in bundle.documents:
        for version in doc.versions:
            count = uploads.get((doc.doc_id, version.version), 0)
            if count != 1:
                problems.append(
                    f"{doc.doc_id} v{version.version} is uploaded {count} times (must be 1)"
                )
    if sum(1 for s in steps if s.kind is StepKind.CONNECT_CALENDAR) > 1:
        problems.append("the calendar is connected more than once")
    return problems


def check_calendar(bundle: WorldSpecBundle) -> list[str]:
    """A calendar statement of an event's time or place holds only while the event shows it,
    so every value the event shows along the timeline (before and after each change) needs a
    statement from that event; otherwise gold has nothing from the calendar while it shows the
    other value."""
    state = WorldState(bundle)
    problems: list[str] = []
    for fact in bundle.ledger.facts:
        for source in sorted(
            {s for st in fact.statements for s in st.stated_in if s.startswith("calendar:")}
        ):
            stated = [st for st in fact.statements if source in st.stated_in]
            for step, shown in state.calendar_values(fact.predicate, source):
                if shown is not None and not any(state.shows(st, shown) for st in stated):
                    problems.append(
                        f"{fact.fact_id}: {source} shows {shown} from step {step}, "
                        "which no statement from it states"
                    )
    return problems


def check_ledger(bundle: WorldSpecBundle) -> list[str]:
    problems: list[str] = []
    zone = ZoneInfo(bundle.world.timezone)
    subjects = (
        {"self"}
        | {p.person_id for p in bundle.persona.people}
        | {p.project_id for p in bundle.persona.projects}
    )
    ids = Counter(f.fact_id for f in bundle.ledger.facts)
    problems += [f"duplicate fact_id {k}" for k, n in ids.items() if n > 1]
    for fact in bundle.ledger.facts:
        if fact.subject not in subjects:
            problems.append(f"{fact.fact_id}: unknown subject {fact.subject}")
        for statement in fact.statements:
            value = statement.value
            if isinstance(value, datetime) and value.tzinfo is None:
                problems.append(f"{fact.fact_id}: datetime values need a UTC offset")
            if isinstance(value, date) and not isinstance(value, datetime):
                in_range = (
                    bundle.world.window_start.year - 1
                    <= value.year
                    <= bundle.world.window_end.year + 1
                )
                if not in_range:
                    problems.append(f"{fact.fact_id}: date {value} is far outside the window")
        for statement in fact.statements:  # time zones: offsets match the world's zone (DST)
            value = statement.value
            if isinstance(value, datetime) and value.tzinfo is not None:
                local = value.astimezone(zone)
                if local.utcoffset() != value.utcoffset():
                    problems.append(
                        f"{fact.fact_id}: {value.isoformat()} has offset {value:%z} but "
                        f"{bundle.world.timezone} is {local:%z} on that date"
                    )
        for statement in fact.statements:  # date arithmetic: weekday names match the value
            value = statement.value
            if isinstance(value, date):
                day = value.date() if isinstance(value, datetime) else value
                named = [w for w in WEEKDAYS if w in statement.display]
                if named and named != [day.strftime("%A")]:
                    problems.append(
                        f"{fact.fact_id}: {statement.display!r} but {day} is a {day:%A}"
                    )
    for commitment in bundle.ledger.commitments:
        for ref in (commitment.owner, commitment.counterparty):
            if ref is not None and ref not in subjects:
                problems.append(f"{commitment.commitment_id}: unknown person {ref}")
    return problems


def check_cases(bundle: WorldSpecBundle, state: WorldState) -> list[str]:
    problems: list[str] = []
    last = len(bundle.timeline.steps)
    fact_ids = {f.fact_id for f in bundle.ledger.facts}
    events = {(cal, e["id"]) for cal, items in bundle.calendar.events.items() for e in items}
    events |= {(c.calendar_id, c.event["id"]) for c in bundle.calendar.changes}  # e.g. exceptions
    ids = Counter(c.id for c in bundle.cases)
    problems += [f"duplicate case id {k}" for k, n in ids.items() if n > 1]
    for case in bundle.cases:
        where = f"case {case.id}"
        if case.at_step > last:
            problems.append(f"{where}: step {case.at_step} is after the last step")
        for fact_id in case.facts:
            if fact_id not in fact_ids:
                problems.append(f"{where}: unknown fact {fact_id}")
                continue
            resolution = state.resolve(fact_id, case.at_step)
            if case.expect == "answer" and not case.historical and resolution.display is None:
                problems.append(
                    f"{where}: {fact_id} has no current value at step {case.at_step} "
                    f"({resolution.status})"
                )
            if case.historical and not resolution.previous:
                problems.append(
                    f"{where}: {fact_id} has no superseded value at step {case.at_step}"
                )
            if case.expect == "clarify" and resolution.status != "disputed":
                problems.append(f"{where}: expects clarify but {fact_id} is {resolution.status}")
        for ref in case.calendar:
            if (ref.get("calendar_id"), ref.get("event_id")) not in events:
                problems.append(f"{where}: unknown calendar event {ref}")
        if case.expect == "answer" and not case.facts and not case.calendar:
            problems.append(f"{where}: an answerable case needs facts or calendar evidence")
        if case.expect == "answer" and case.calendar and not case.answer:
            problems.append(f"{where}: calendar cases need an explicit answer")
        if PLACEHOLDER.search(case.question):
            problems.append(f"{where}: placeholders are not allowed in questions")
    return problems


def run_checks(bundle: WorldSpecBundle, transcripts: Transcripts, state: WorldState) -> list[str]:
    return [
        *check_ledger(bundle),
        *check_timeline(bundle),
        *check_statements(bundle, transcripts),
        *check_calendar(bundle),
        *check_versions(bundle, transcripts),
        *check_text(bundle, transcripts),
        *check_cases(bundle, state),
    ]
