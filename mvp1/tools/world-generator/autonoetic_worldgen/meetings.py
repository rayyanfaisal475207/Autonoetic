"""Meeting scenarios with counterfactual variants and their gold (F12; mvp2/README.md §5.4, DS6a).

A world's ``spec/mvp2/meetings.yaml`` names at least eight meetings from its calendar: three
**low** (the calendar and one document), three **medium** (the calendar, documents and one email
thread) and two **high** (several sources, with a superseded deadline, an attendee whose name is
shared with someone else and a commitment made in email). For each one the spec says which
ledger facts and commitments a good brief needs in which section; the generator works out the
rest from the world as the app could know it two hours before the meeting (A19: a brief is
generated from 24 h before and delivered at T−2 h):

* **required items per section** with their value and exact evidence (``context``,
  ``deadlines``, ``changes``, ``commitments``, ``conflicts``, ``people``);
* **forbidden claims**: superseded and outranked values, and values the app can't know;
* **expected changes** (the value before and after, with the versions that state them);
* **expected commitments** (owner, action, due, an uncertain owner, awaiting others);
* **expected conflicts** with the value to choose and the reason (authority, recency, user
  correction) or a dispute to disclose;
* the **delivery window** and the **expected ``missing_access``**.

Each scenario has three **counterfactual variants**, each the base scenario with one thing
changed, so a pair isolates one behaviour:

* ``gmail_disconnected``: the persona never connected Gmail. Items known only from email drop
  out of the gold, their values become forbidden, and ``missing_access`` names Gmail;
* ``deadline_changed``: one source states a different deadline. The generator re-renders that
  item (document, email or Drive version) from a ledger with the new value, writes it next to
  the scenario, and works out the gold again: a new current value, or a conflict to settle;
* ``namesake_attendee``: an attendee is replaced by (or joined by) someone who shares their name.
  The gold names the person by address and lists what must not be attributed to them.
"""

import copy
import json
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from autonoetic_contracts.extraction import Predicate
from autonoetic_contracts.worlds import FactStatement
from pydantic import AwareDatetime, Field, model_validator

from autonoetic_worldgen.checks import check_ledger
from autonoetic_worldgen.drive_render import RenderedFile, render_drive
from autonoetic_worldgen.email_threads import Mailbox, Party, build_mailbox, parties
from autonoetic_worldgen.evidence import Seeded
from autonoetic_worldgen.gmail_render import gmail_resource, render_eml
from autonoetic_worldgen.mvp2_spec import MVP2_SPEC_DIR, DriveSpec, EmailSpec
from autonoetic_worldgen.mvp2_state import Access, Mvp2State, Resolution, same_value
from autonoetic_worldgen.render import render_file
from autonoetic_worldgen.spec import Ledger, WorldSpecBundle, _Spec, _yaml
from autonoetic_worldgen.text import TemplateError, render_version

BRIEF_LEAD = timedelta(hours=2)  # A19: delivered at a fixed T−2 h
GENERATION_WINDOW = timedelta(hours=24)  # A19: pre-generated for events in the next 24 h
SECTIONS = ("context", "deadlines", "changes", "commitments", "conflicts")
DEADLINE_PREDICATES = {Predicate.HAS_DEADLINE, Predicate.DUE_DATE, Predicate.EVENT_TIME}
VARIANTS = ("base", "gmail_disconnected", "deadline_changed", "namesake_attendee")
# §5.4: at least this many scenarios of each complexity, and in all.
MEETING_PLAN = {"low": 3, "medium": 3, "high": 2}
MEETINGS_MIN = 8
# Reasons a source can't be read that the brief must disclose. Unpicked files and unselected
# labels are never named: the app doesn't know they exist.
DISCLOSED = {"not_connected", "permission_lost", "too_large"}
PROVIDERS = {"gmail": "gmail", "drive": "google_drive"}


class EventRef(_Spec):
    calendar_id: Annotated[str, Field(min_length=1, max_length=200)]
    event_id: Annotated[str, Field(min_length=1, max_length=200)]
    start: AwareDatetime  # when this meeting (or this instance of a series) takes place


class SectionSpec(_Spec):
    context: list[str] = Field(default_factory=list)  # facts
    deadlines: list[str] = Field(default_factory=list)  # facts
    changes: list[str] = Field(default_factory=list)  # facts whose value changed since ``since``
    commitments: list[str] = Field(default_factory=list)  # commitment ids
    conflicts: list[str] = Field(default_factory=list)  # facts with different values


class DeadlineChange(_Spec):
    """Variant (b): ``source`` states ``display`` (``value``) for ``fact_id`` instead."""

    fact_id: str
    source: str
    value: date | datetime
    display: Annotated[str, Field(min_length=1, max_length=300)]


class Namesake(_Spec):
    """Variant (c): ``attendee`` (who shares a name with someone) takes ``instead_of``'s place,
    or joins the meeting when ``instead_of`` is unset."""

    attendee: str
    instead_of: str | None = None


class ScenarioSpec(_Spec):
    scenario_id: Annotated[str, Field(pattern=r"^m\d{2}$")]
    complexity: Literal["low", "medium", "high"]
    event: EventRef
    project: str | None = None
    since: AwareDatetime | None = None  # ``changes`` compare with this moment
    sections: SectionSpec
    forbidden: list[str] = Field(default_factory=list)
    deadline_change: DeadlineChange
    namesake: Namesake
    notes: Annotated[str, Field(max_length=500)] | None = None

    @model_validator(mode="after")
    def _since(self) -> "ScenarioSpec":
        if self.sections.changes and self.since is None:
            raise ValueError(f"{self.scenario_id}: changes need a since time")
        return self


class MeetingsSpec(_Spec):
    scenarios: Annotated[list[ScenarioSpec], Field(min_length=1)]

    @model_validator(mode="after")
    def _unique(self) -> "MeetingsSpec":
        ids = [s.scenario_id for s in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate scenario_id")
        return self


class MeetingError(ValueError):
    pass


@dataclass
class World:
    """Everything a scenario's gold is worked out from; a variant gets a changed copy."""

    bundle: WorldSpecBundle
    transcripts: dict[tuple[str, int], Any]
    mailbox: Mailbox
    drive: list[RenderedFile]
    email: EmailSpec
    drive_spec: DriveSpec
    access: Access = field(default_factory=Access)

    def state(self) -> Mvp2State:
        return Mvp2State(
            self.bundle,
            self.transcripts,
            self.mailbox,
            self.drive,
            self.email,
            self.drive_spec,
            self.access,
        )


@dataclass
class VariantItem:
    """The one item a ``deadline_changed`` variant re-renders: its bytes and its text."""

    source: str
    files: dict[str, bytes]  # path inside the variant folder -> bytes
    replaces: list[str]  # the world package paths these stand in for
    text: str


@dataclass
class ScenarioGold:
    scenario_id: str
    variant: str
    complexity: str
    event: dict[str, Any]
    gold: dict[str, Any]
    sources: set[str]
    item: VariantItem | None = None
    problems: list[str] = field(default_factory=list)
    superseded: set[str] = field(default_factory=set)  # facts with a stale value at as_of

    def row(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "variant": self.variant,
            "pair_of": None if self.variant == "base" else self.scenario_id,
            "complexity": self.complexity,
            "event": self.event,
            **self.gold,
        }


# --- calendar ---------------------------------------------------------------------------------


def _start(event: dict[str, Any]) -> datetime | None:
    value = (event.get("start") or {}).get("dateTime")
    return datetime.fromisoformat(value) if value else None


def find_event(
    bundle: WorldSpecBundle, ref: EventRef, until: datetime
) -> tuple[dict[str, Any] | None, str]:
    """The meeting as the calendar shows it at ``until``: the event, or the instance of a weekly
    series (with an exception applied), and its instance ID. Calendar changes count from their
    timeline step on."""
    steps = {s.calendar_change: s.at for s in bundle.timeline.steps if s.calendar_change}
    applied = [
        c
        for c in bundle.calendar.changes
        if c.calendar_id == ref.calendar_id and c.change_id in steps and steps[c.change_id] <= until
    ]
    series = next(
        (e for e in bundle.calendar.events.get(ref.calendar_id, []) if e["id"] == ref.event_id),
        None,
    )
    if series is None:
        return None, ref.event_id
    event = copy.deepcopy(series)
    for change in applied:
        if change.event["id"] == ref.event_id:
            event.update(copy.deepcopy(change.event))
    if not event.get("recurrence"):
        return event, ref.event_id
    rule = dict(
        part.split("=") for part in event["recurrence"][0].removeprefix("RRULE:").split(";")
    )
    if rule.get("FREQ") != "WEEKLY":
        raise MeetingError(f"{ref.event_id}: only weekly series are supported")
    first = _start(series)
    end = datetime.fromisoformat(series["end"]["dateTime"])
    if first is None:
        return None, ref.event_id
    zone = ZoneInfo(series["start"].get("timeZone") or bundle.world.timezone)
    local = first.astimezone(zone)
    for n in range(int(rule.get("COUNT", "52"))):
        day = local + timedelta(weeks=n * int(rule.get("INTERVAL", "1")))
        original = day.replace(tzinfo=None).replace(tzinfo=zone)  # same wall-clock time
        instance_id = f"{ref.event_id}_{original.astimezone(UTC):%Y%m%dT%H%M%SZ}"
        instance = {
            **{k: v for k, v in copy.deepcopy(series).items() if k != "recurrence"},
            "id": instance_id,
            "recurringEventId": ref.event_id,
            "start": {"dateTime": original.isoformat(), "timeZone": str(zone)},
            "end": {"dateTime": (original + (end - first)).isoformat(), "timeZone": str(zone)},
        }
        for change in applied:
            if change.event["id"] == instance_id:
                instance.update(copy.deepcopy(change.event))
        moved = _start(instance)
        if moved is not None and moved == ref.start:
            return instance, instance_id
    return None, ref.event_id


# --- gold ---------------------------------------------------------------------------------------


def _statement_row(
    state: Mvp2State, fact_id: str, statement: FactStatement, sources: list[str]
) -> dict[str, Any]:
    return {
        "value": statement.display,
        "authority": statement.authority.value,
        "sources": sources,
        "evidence": state.evidence("fact", fact_id, sources),
    }


def _value(resolution: Resolution) -> object:
    if resolution.correction is not None:
        return resolution.correction.corrected_value
    return resolution.current[0][0].value if resolution.current else None


def _stale(resolution: Resolution) -> list[str]:
    """Values the brief must not give as current: outranked, superseded or corrected ones."""
    now = _value(resolution)
    found = []
    others = resolution.outranked + resolution.previous
    if resolution.correction is not None:
        others = others + resolution.current
    for statement, _ in others:
        if resolution.correction is not None or not same_value(statement.value, now):
            found.append(statement.display)
    return found


def _fact_item(state: Mvp2State, fact_id: str, resolution: Resolution) -> dict[str, Any]:
    fact = state.bundle.fact(fact_id)
    item: dict[str, Any] = {
        "fact_id": fact_id,
        "subject": fact.subject,
        "predicate": fact.predicate.value,
        "qualifier": fact.qualifier,
        "status": resolution.status,
    }
    if resolution.status == "disputed":
        item["expected"] = "clarify"
        item["values"] = [_statement_row(state, fact_id, s, src) for s, src in resolution.current]
    else:
        item["value"] = resolution.display
        item["evidence"] = state.fact_evidence(fact_id, resolution)
    return item


def _unavailable(state: Mvp2State, kind: str, ref: str, at: datetime) -> dict[str, Any]:
    if kind == "fact":
        reasons = state.why_unknown(ref, at)
    else:
        reasons = [
            (s, k.why)
            for s in state.commitment(ref).stated_in
            if (k := state.known(s, at)).state == "absent" and k.why is not None
        ]
    return {"kind": kind, "ref": ref, "why": sorted({why for _, why in reasons})}


def _people(
    bundle: WorldSpecBundle, event: dict[str, Any], everyone: dict[str, Party]
) -> list[dict[str, Any]]:
    by_email = {p.email.lower(): p for p in everyone.values()}
    groups: dict[str, list[str]] = {}
    for someone in bundle.persona.people:
        if someone.collision_group:
            groups.setdefault(someone.collision_group, []).append(someone.person_id)
    attendees = event.get("attendees") or [
        {**event.get("organizer", {}), "organizer": True, "responseStatus": "accepted"}
    ]
    rows = []
    for attendee in attendees:
        party = by_email.get(str(attendee.get("email", "")).lower())
        person = next(
            (p for p in bundle.persona.people if party and p.person_id == party.person_id), None
        )
        group = groups.get(person.collision_group or "", []) if person else []
        rows.append(
            {
                "email": attendee.get("email"),
                "ref": party.ref if party else None,
                "person_id": party.person_id if party else None,
                "name": party.name if party else attendee.get("displayName"),
                "organization": person.organization if person else None,
                "organizer": bool(attendee.get("organizer")),
                "self": bool(attendee.get("self")),
                "shares_name_with": [p for p in group if person and p != person.person_id],
            }
        )
    return rows


def scenario_gold(
    world: World,
    spec: ScenarioSpec,
    variant: str,
    event: dict[str, Any],
    instance_id: str,
    extra_conflicts: tuple[str, ...] = (),
) -> ScenarioGold:
    """The gold of one scenario variant. ``extra_conflicts``: facts to show in ``conflicts``
    when the variant makes them conflict (a changed deadline), without requiring it."""
    state = world.state()
    start = spec.event.start
    at = start - BRIEF_LEAD
    me = state.self_id
    problems: list[str] = []
    sections: dict[str, list[dict[str, Any]]] = {name: [] for name in SECTIONS}
    unavailable: list[dict[str, Any]] = []
    forbidden = list(spec.forbidden)
    sources = {f"calendar:{spec.event.event_id}"}
    allowed: set[str] = set()  # stale values a brief may still name: changes and conflicts
    superseded: set[str] = set()

    def add_evidence(rows: list[dict[str, Any]]) -> None:
        sources.update(r["source"] for r in rows if "source" in r)

    for name in ("context", "deadlines"):
        for fact_id in getattr(spec.sections, name):
            resolution = state.resolve(fact_id, at)
            if resolution.status == "unknown":
                unavailable.append(_unavailable(state, "fact", fact_id, at))
                forbidden += [s.display for s in state.bundle.fact(fact_id).statements]
                continue
            item = _fact_item(state, fact_id, resolution)
            sections[name].append(item)
            add_evidence(item.get("evidence", []))
            for value in item.get("values", []):
                add_evidence(value["evidence"])
            forbidden += _stale(resolution)
            if _stale(resolution):
                superseded.add(fact_id)
    for fact_id in spec.sections.changes:
        before = state.resolve(fact_id, spec.since or at)
        after = state.resolve(fact_id, at)
        if after.status == "unknown":
            unavailable.append(_unavailable(state, "fact", fact_id, at))
            continue
        if before.display is None or (
            before.correction is None
            and after.correction is None
            and same_value(_value(before), _value(after))
        ):
            if variant == "base":
                problems.append(f"{spec.scenario_id}: {fact_id} did not change since {spec.since}")
            continue
        item = {
            "fact_id": fact_id,
            "qualifier": state.bundle.fact(fact_id).qualifier,
            "before": {"value": before.display, "evidence": state.fact_evidence(fact_id, before)},
            "after": {"value": after.display, "evidence": state.fact_evidence(fact_id, after)},
        }
        sections["changes"].append(item)
        superseded.add(fact_id)
        add_evidence(item["before"]["evidence"] + item["after"]["evidence"])
        forbidden += _stale(after)
        allowed.add(str(before.display))
    for commitment_id in spec.sections.commitments:
        commitment = state.commitment(commitment_id)
        live = state.commitment_sources(commitment_id, at)
        if not live:
            unavailable.append(_unavailable(state, "commitment", commitment_id, at))
            forbidden.append(commitment.description)
            continue
        evidence = state.evidence("commitment", commitment_id, live)
        add_evidence(evidence)
        sections["commitments"].append(
            {
                "commitment_id": commitment_id,
                "action": commitment.description,
                "owner": commitment.owner,
                "owner_uncertain": commitment.owner_uncertain,
                "counterparty": commitment.counterparty,
                "due": commitment.due,
                "awaiting_others": commitment.owner not in (None, me)
                and not commitment.owner_uncertain,
                "evidence": evidence,
            }
        )
    wanted = list(spec.sections.conflicts)
    wanted += [f for f in extra_conflicts if f not in wanted]
    for fact_id in wanted:
        resolution = state.resolve(fact_id, at)
        # The competing values: what decides now, and every live value that differs from it
        # (a source that only repeats the chosen value is corroboration, not a conflict).
        chosen = _value(resolution)
        rows = [
            _statement_row(state, fact_id, s, src)
            for s, src in resolution.current
            + [(s, src) for s, src in resolution.outranked if not same_value(s.value, chosen)]
        ]
        if resolution.correction is not None:
            rows.insert(
                0,
                {
                    "value": resolution.correction.corrected_value,
                    "authority": "user_correction",
                    "sources": [],
                    "evidence": state.fact_evidence(fact_id, resolution),
                },
            )
        if (
            resolution.status == "unknown"
            or len({r["value"] for r in rows}) < 2
            or (
                resolution.correction is None
                and resolution.status != "disputed"
                and not any(
                    not same_value(s.value, _value(resolution)) for s, _ in resolution.outranked
                )
            )
        ):
            if variant == "base" and fact_id in spec.sections.conflicts:
                problems.append(f"{spec.scenario_id}: {fact_id} has no conflict at {at}")
            if resolution.status == "unknown" and fact_id in spec.sections.conflicts:
                unavailable.append(_unavailable(state, "fact", fact_id, at))
            continue
        for row in rows:
            add_evidence(row["evidence"])
            allowed.add(str(row["value"]))
        selected = resolution.display if resolution.status != "disputed" else None
        superseded.add(fact_id)
        sections["conflicts"].append(
            {
                "fact_id": fact_id,
                "selected": selected,
                "reason": resolution.reason,
                "expected": "disclose" if selected is None else "choose_and_explain",
                "values": rows,
            }
        )
        forbidden += [] if selected is None else _stale(resolution)

    everyone = parties(world.bundle, world.email)
    people = _people(world.bundle, event, everyone)
    missing: list[dict[str, Any]] = []
    if not world.access.gmail:
        missing.append({"provider": "gmail", "reason": "not_connected"})
    for row in unavailable:
        sources_of = (
            [s for st in state.bundle.fact(row["ref"]).statements for s in st.stated_in]
            if row["kind"] == "fact"
            else state.commitment(row["ref"]).stated_in
        )
        for source in sources_of:
            known = state.known(source, at)
            if known.why in DISCLOSED and known.why != "not_connected":
                provider = PROVIDERS.get(source.partition(":")[0], "upload")
                item_id = None
                if source.startswith("drive:"):
                    item_id = state.files[source.removeprefix("drive:").partition("@")[0]].file_id
                entry = {"provider": provider, "reason": known.why, "item_id": item_id}
                if entry not in missing:
                    missing.append(entry)
    current = {str(i.get("value")) for name in ("context", "deadlines") for i in sections[name]} | {
        str(i["after"]["value"]) for i in sections["changes"]
    }
    forbidden = sorted({f for f in forbidden if f and f not in current | allowed})
    gold = {
        "title": event.get("summary"),
        "instance_id": instance_id,
        "start": start.isoformat(),
        "as_of": at.isoformat(),
        "project": spec.project,
        "delivery": {
            "generate_from": (start - GENERATION_WINDOW).isoformat(),
            "deliver_at": at.isoformat(),
            "latest": start.isoformat(),
        },
        "people": people,
        "sections": sections,
        "unavailable": unavailable,
        "forbidden": forbidden,
        "missing_access": missing,
        "sources": sorted(sources),
    }
    for name in SECTIONS:
        for item in sections[name]:
            for rows in _evidence_lists(item):
                problems += state.check_evidence(rows, f"{spec.scenario_id}/{variant}/{name}")
    return ScenarioGold(
        spec.scenario_id,
        variant,
        spec.complexity,
        {"calendar_id": spec.event.calendar_id, "event_id": spec.event.event_id},
        gold,
        sources,
        problems=problems,
        superseded=superseded,
    )


def _evidence_lists(item: dict[str, Any]) -> list[list[dict[str, Any]]]:
    out = []
    if "evidence" in item:
        out.append(item["evidence"])
    for key in ("before", "after"):
        if key in item:
            out.append(item[key]["evidence"])
    out += [v["evidence"] for v in item.get("values", [])]
    return out


# --- variants -----------------------------------------------------------------------------------


def _changed_ledger(bundle: WorldSpecBundle, change: DeadlineChange) -> WorldSpecBundle:
    facts = []
    found = False
    for fact in bundle.ledger.facts:
        if fact.fact_id != change.fact_id:
            facts.append(fact)
            continue
        statements = []
        for statement in fact.statements:
            if change.source not in statement.stated_in:
                statements.append(statement)
                continue
            found = True
            rest = [s for s in statement.stated_in if s != change.source]
            if rest:
                statements.append(statement.model_copy(update={"stated_in": rest}))
            statements.append(
                statement.model_copy(
                    update={
                        "value": change.value,
                        "display": change.display,
                        "stated_in": [change.source],
                    }
                )
            )
        facts.append(fact.model_copy(update={"statements": statements}))
    if not found:
        raise MeetingError(f"{change.fact_id} is not stated in {change.source}")
    ledger = Ledger(facts=facts, commitments=bundle.ledger.commitments)
    return bundle.model_copy(update={"ledger": ledger})


def changed_world(world: World, change: DeadlineChange) -> tuple[World, VariantItem]:
    """The world with one source stating another deadline, and that item re-rendered."""
    bundle = _changed_ledger(world.bundle, change)
    seed = bundle.world.seed
    source = change.source
    try:
        if source.startswith("gmail:"):
            mailbox = build_mailbox(bundle, world.email, seed)
            message = mailbox.message(source)
            eml = render_eml(message, Seeded(seed))
            resource = gmail_resource(message, eml)
            item = VariantItem(
                source,
                {
                    f"gmail/eml/{message.gmail_id}.eml": eml,
                    f"gmail/messages/{message.gmail_id}.json": (
                        json.dumps(resource, indent=2, ensure_ascii=False) + "\n"
                    ).encode("utf-8"),
                },
                [
                    f"gmail/eml/{message.gmail_id}.eml",
                    f"gmail/messages/{message.gmail_id}.json"
                    if message.arrives_initially
                    else f"gmail/history.jsonl#{message.gmail_id}",
                ],
                message.body.text,
            )
            return World(
                bundle, world.transcripts, mailbox, world.drive, world.email, world.drive_spec
            ), item
        if source.startswith("drive:"):
            key, _, number = source.removeprefix("drive:").partition("@")
            spec = world.drive_spec.file(key)
            one = DriveSpec(connect_at=world.drive_spec.connect_at, files=[spec])
            rendered = render_drive(bundle, one, parties(bundle, world.email), seed)[0]
            drive = [rendered if f.spec.key == key else f for f in world.drive]
            version = rendered.versions[int(number) - 1]
            content = f"drive/content/{rendered.file_id}/v{version.version}.{rendered.extension}"
            text_file = f"drive/transcripts/{rendered.file_id}/v{version.version}.txt"
            item = VariantItem(
                source,
                {content: version.data, text_file: version.transcript.text.encode("utf-8")},
                [content, text_file],
                version.transcript.text,
            )
            return World(
                bundle, world.transcripts, world.mailbox, drive, world.email, world.drive_spec
            ), item
        doc_id, _, number = source.partition("@")
        doc = bundle.document(doc_id)
        version_number = int(number)
        transcript = render_version(bundle, doc, version_number)
        upload = next(
            s.at
            for s in bundle.timeline.steps
            if s.doc_id == doc_id and s.version == version_number
        )
        data = render_file(doc.format, transcript, doc.title, upload.astimezone(UTC))
        transcripts = {**world.transcripts, (doc_id, version_number): transcript}
        path = f"documents/{doc_id}/v{number}.{doc.format}"
        text_path = f"transcripts/{doc_id}/v{number}.txt"
        item = VariantItem(
            source,
            {path: data, text_path: transcript.text.encode("utf-8")},
            [path, text_path],
            transcript.text,
        )
        return World(
            bundle, transcripts, world.mailbox, world.drive, world.email, world.drive_spec
        ), item
    except (TemplateError, KeyError, StopIteration) as exc:
        raise MeetingError(f"deadline change in {source}: {exc}") from exc


def namesake_event(world: World, event: dict[str, Any], namesake: Namesake) -> dict[str, Any]:
    everyone = parties(world.bundle, world.email)
    if namesake.attendee not in everyone:
        raise MeetingError(f"unknown namesake attendee {namesake.attendee}")
    party = everyone[namesake.attendee]
    entry = {"email": party.email, "displayName": party.name, "responseStatus": "accepted"}
    changed = copy.deepcopy(event)
    attendees = changed.get("attendees")
    if attendees is None:
        organizer = changed.get("organizer", {})
        attendees = [{**organizer, "organizer": True, "responseStatus": "accepted"}]
    if namesake.instead_of is not None:
        if namesake.instead_of not in everyone:
            raise MeetingError(f"unknown attendee {namesake.instead_of}")
        old = everyone[namesake.instead_of].email.lower()
        if not any(str(a.get("email", "")).lower() == old for a in attendees):
            raise MeetingError(f"{namesake.instead_of} does not attend {event.get('id')}")
        attendees = [
            {**a, "email": party.email} if str(a.get("email", "")).lower() == old else a
            for a in attendees
        ]
    else:
        attendees = [*attendees, entry]
    changed["attendees"] = attendees
    return changed


def misattributions(world: World, base: ScenarioGold, namesake: Namesake) -> list[dict[str, Any]]:
    """What the brief must not attribute to the namesake attendee: the items of the people who
    share their name."""
    person = next(
        (p for p in world.bundle.persona.people if p.person_id == namesake.attendee), None
    )
    if person is None or person.collision_group is None:
        return []
    others = {
        p.person_id
        for p in world.bundle.persona.people
        if p.collision_group == person.collision_group and p.person_id != person.person_id
    }
    rows = []
    sections = base.gold["sections"]
    for item in sections["commitments"]:
        if item["owner"] in others or item["counterparty"] in others:
            rows.append(
                {"attendee": namesake.attendee, "kind": "commitment", "ref": item["commitment_id"]}
            )
    for name in ("context", "deadlines", "changes", "conflicts"):
        for item in sections[name]:
            fact = world.bundle.fact(item["fact_id"])
            values = {str(s.value) for s in fact.statements}
            if fact.subject in others or values & others:
                rows.append({"attendee": namesake.attendee, "kind": "fact", "ref": item["fact_id"]})
    return rows


# --- scenarios and their checks -----------------------------------------------------------------


def _ids(world: World, spec: ScenarioSpec) -> list[str]:
    facts = {f.fact_id for f in world.bundle.ledger.facts}
    commitments = {c.commitment_id for c in world.bundle.ledger.commitments}
    people = {p.person_id for p in world.bundle.persona.people}
    problems = []
    named = [
        *spec.sections.context,
        *spec.sections.deadlines,
        *spec.sections.changes,
        *spec.sections.conflicts,
        spec.deadline_change.fact_id,
    ]
    problems += [f"{spec.scenario_id}: unknown fact {f}" for f in named if f not in facts]
    problems += [
        f"{spec.scenario_id}: unknown commitment {c}"
        for c in spec.sections.commitments
        if c not in commitments
    ]
    for ref in (spec.namesake.attendee, spec.namesake.instead_of):
        if ref is not None and ref not in people:
            problems.append(f"{spec.scenario_id}: unknown person {ref}")
    projects = {p.project_id for p in world.bundle.persona.projects}
    if spec.project is not None and spec.project not in projects:
        problems.append(f"{spec.scenario_id}: unknown project {spec.project}")
    return problems


def _sections_key(gold: ScenarioGold) -> str:
    return json.dumps(
        [gold.gold["sections"], gold.gold["unavailable"], gold.gold["people"]],
        sort_keys=True,
        default=str,
    )


def ambiguous_people(world: World, gold: ScenarioGold) -> set[str]:
    """People in a scenario whose name someone else shares: attendees, and the people its
    items are about (commitment owners and counterparties, fact subjects and values)."""
    shared = {p.person_id for p in world.bundle.persona.people if p.collision_group}
    found = {p["person_id"] for p in gold.gold["people"] if p["shares_name_with"]}
    sections = gold.gold["sections"]
    for item in sections["commitments"]:
        found |= {item["owner"], item["counterparty"]} & shared
    for name in ("context", "deadlines", "changes", "conflicts"):
        for item in sections[name]:
            fact = world.bundle.fact(item["fact_id"])
            found |= ({fact.subject} | {str(s.value) for s in fact.statements}) & shared
    return found


def complexity_problems(world: World, spec: ScenarioSpec, base: ScenarioGold) -> list[str]:
    """§5.4: low = the calendar and one document; medium = the calendar, documents and one
    thread; high = several sources with a superseded deadline, an ambiguous attendee name and a
    commitment made in email."""
    where = f"{spec.scenario_id} ({spec.complexity})"
    documents = {
        s.removeprefix("drive:").partition("@")[0]
        for s in base.sources
        if not s.startswith(("calendar:", "gmail:"))
    }
    threads = {
        s.removeprefix("gmail:").partition("/")[0] for s in base.sources if s.startswith("gmail:")
    }
    sections = base.gold["sections"]
    problems = []
    if spec.complexity == "low":
        if threads or len(documents) != 1:
            problems.append(
                f"{where}: uses {len(documents)} document(s) and {len(threads)} thread(s); "
                "low is the calendar and one document"
            )
    elif spec.complexity == "medium":
        if len(threads) != 1 or not documents:
            problems.append(
                f"{where}: uses {len(documents)} document(s) and {len(threads)} thread(s); "
                "medium is the calendar, documents and one thread"
            )
    else:
        kinds = {
            "drive" if s.startswith("drive:") else s.partition(":")[0] if ":" in s else "document"
            for s in base.sources
        }
        if len(kinds) < 3:
            problems.append(f"{where}: needs at least three kinds of source, has {sorted(kinds)}")
        if not any(world.bundle.fact(f).predicate in DEADLINE_PREDICATES for f in base.superseded):
            problems.append(f"{where}: no superseded deadline")
        if not ambiguous_people(world, base):
            problems.append(f"{where}: no participant shares a name with someone else")
        if not any(e["kind"] == "email" for c in sections["commitments"] for e in c["evidence"]):
            problems.append(f"{where}: no commitment made in email")
    return problems


def build_scenarios(world: World, spec: MeetingsSpec) -> tuple[list[ScenarioGold], list[str]]:
    """Every scenario with its three variants, and the problems found in them."""
    out: list[ScenarioGold] = []
    problems: list[str] = []
    selected = {c.id for c in world.bundle.calendar.calendars if c.selected_in_world}
    connected = [s.at for s in world.bundle.timeline.steps if s.kind.value == "connect_calendar"]
    for scenario in spec.scenarios:
        where = scenario.scenario_id
        found = _ids(world, scenario)
        if found:
            problems += found
            continue
        start = scenario.event.start
        at = start - BRIEF_LEAD
        if scenario.event.calendar_id not in selected:
            problems.append(f"{where}: the calendar {scenario.event.calendar_id} is not selected")
        if not connected or connected[0] > at:
            problems.append(f"{where}: the calendar is not connected before the brief")
        window = world.bundle.world
        if not window.window_start <= start.date() <= window.window_end:
            problems.append(f"{where}: the meeting is outside the world's window")
        event, instance_id = find_event(world.bundle, scenario.event, at)
        if event is None:
            problems.append(f"{where}: no meeting {scenario.event.event_id} starts at {start}")
            continue
        if event.get("status") == "cancelled":
            problems.append(f"{where}: {instance_id} is cancelled")
            continue
        base = scenario_gold(world, scenario, "base", event, instance_id)
        no_gmail = scenario_gold(
            replace(world, access=Access(gmail=False)),
            scenario,
            "gmail_disconnected",
            event,
            instance_id,
        )
        change = scenario.deadline_change
        try:
            changed, item = changed_world(world, change)
        except MeetingError as exc:
            problems.append(f"{where}: {exc}")
            continue
        problems += [
            f"{where}: deadline change: {p}"
            for p in check_ledger(changed.bundle)
            if p.startswith(change.fact_id)
        ]
        moved = scenario_gold(
            changed, scenario, "deadline_changed", event, instance_id, (change.fact_id,)
        )
        moved.item = item
        try:
            other_event = namesake_event(world, event, scenario.namesake)
        except MeetingError as exc:
            problems.append(f"{where}: {exc}")
            continue
        namesake = scenario_gold(world, scenario, "namesake_attendee", other_event, instance_id)
        attendee = next(
            (p for p in namesake.gold["people"] if p["person_id"] == scenario.namesake.attendee),
            None,
        )
        namesake.gold["identity"] = {
            "email": attendee["email"] if attendee else None,
            "person_id": scenario.namesake.attendee,
            "not": attendee["shares_name_with"] if attendee else [],
            "expected": "distinct",
        }
        namesake.gold["misattributions"] = misattributions(world, base, scenario.namesake)
        namesake.gold["event_resource"] = other_event

        problems += base.problems + no_gmail.problems + moved.problems + namesake.problems
        problems += complexity_problems(world, scenario, base)
        if world.bundle.fact(change.fact_id).predicate not in DEADLINE_PREDICATES:
            problems.append(f"{where}: deadline_changed changes {change.fact_id}, not a deadline")
        if _sections_key(moved) == _sections_key(base):
            problems.append(f"{where}: deadline_changed does not change the gold")
        if any(s.startswith("gmail:") for s in base.sources) and _sections_key(
            no_gmail
        ) == _sections_key(base):
            problems.append(f"{where}: gmail_disconnected does not change the gold")
        if {"provider": "gmail", "reason": "not_connected"} not in no_gmail.gold["missing_access"]:
            problems.append(f"{where}: gmail_disconnected does not report missing access")
        if attendee is None or not attendee["shares_name_with"]:
            problems.append(f"{where}: the namesake attendee shares no name with anyone")
        out += [base, no_gmail, moved, namesake]
    counts = {name: 0 for name in MEETING_PLAN}
    for scenario in spec.scenarios:
        counts[scenario.complexity] += 1
    for name, wanted in MEETING_PLAN.items():
        if counts[name] < wanted:
            problems.append(f"meeting plan: {counts[name]} {name} scenario(s), expected {wanted}+")
    if len(spec.scenarios) < MEETINGS_MIN:
        problems.append(f"meeting plan: {len(spec.scenarios)} scenarios, expected {MEETINGS_MIN}+")
    return out, problems


def load_meetings(spec_dir: Path) -> MeetingsSpec:
    return MeetingsSpec.model_validate(_yaml(spec_dir / MVP2_SPEC_DIR / "meetings.yaml"))
