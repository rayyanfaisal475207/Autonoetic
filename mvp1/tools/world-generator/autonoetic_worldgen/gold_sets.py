"""Gold sets for MVP 2's metrics, built from the ledger and the rendered world (F12; mvp2/README.md
§5.6). Deterministic, no model calls: every row comes with evidence that resolves exactly in the
world package (a span quoted at its offsets, an email header, a calendar attendee, a Drive owner).

* **identity** (DS5a, E04): mention pairs across email headers, calendar attendees, documents,
  email bodies, Drive owners and first names, with the gold cluster of each mention: the same
  person across sources, by a first name, by initials ("Y. Darwish") or by a nickname ("Vik")
  (merge), a personal address (ask the user), two people who share a name and a role mailbox
  (never merge), and different people;
* **relations** (DS5b, E05): (subject, predicate, object, owner, status, valid time) for every
  relation fact and commitment; status ``current``, ``former`` or ``possible`` (a dispute or an
  uncertain owner) at the end of the world;
* **conflicts** (DS6b, E11): every moment two live sources state different values for a fact,
  with the value to choose and the reason (authority, recency, user correction) or a dispute;
* **forgetting** (DS6c, E10): current, historical, trajectory and false-premise questions about
  facts whose value changed or disappeared;
* **longitudinal** (DS6d, E09): facts learned in an earlier weekly session and asked about at
  least two sessions later, never repeated in between;
* **rerank** (DS6e, E15): the same question asked before and after a fact or its sources
  changed, with the graded relevance of every item then. In half the pairs an item of the first
  answer still states the current value (``kind: held``), so feedback has something to promote.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import combinations, pairwise
from typing import Any
from zoneinfo import ZoneInfo

from autonoetic_contracts.enums import SourceAuthority
from autonoetic_contracts.extraction import Predicate

from autonoetic_worldgen.email_threads import Party, parties
from autonoetic_worldgen.evidence import Seeded, alias_form
from autonoetic_worldgen.meetings import World
from autonoetic_worldgen.mvp2_state import Mvp2State, Resolution, same_value
from autonoetic_worldgen.state import AUTHORITY_RANK

IDENTITY_PAIRS = 60  # §5.6: 60 mention pairs per DEV/VAL world
IDENTITY_QUOTAS = {  # reason -> pairs wanted (shortfalls are filled from the larger groups)
    "name_collision": 10,
    "role_mailbox": 6,
    "personal_address": 4,
    "first_name": 6,
    "initials": 4,
    "nickname": 4,
    "cross_source": 14,
    "different_person": 12,
}
RELATIONS_MIN = 40  # §5.6: 40 relations per world
CONFLICTS_MIN = 8  # §5.6: 40 planted conflicts across five worlds
FORGETTING = 12  # §5.6: 60 cases across five worlds
FORGETTING_KINDS = ("current", "historical", "trajectory", "false_premise")
LONGITUDINAL = 12  # §5.6: 60 cases across five worlds
SESSION = timedelta(days=7)  # a simulated session is one week of the world
LONGITUDINAL_GAP = 2  # asked at least two sessions after it was learned
RERANK_PAIRS = 10  # §5.6: 50 pairs across five worlds
# At least this many pairs have a first-answer item that still states the current value, and at
# least this many don't (E15, team decision of 2026-12-26; mvp3/decisions/M3-23.md §2).
RERANK_HELD = 5
RERANK_EACH_MIN = 3
RELATION_PREDICATES = {Predicate.SUPERVISED_BY, Predicate.WORKS_ON, Predicate.MEMBER_OF}
GOLD_FILES = ("identity", "relations", "conflicts", "forgetting", "longitudinal", "rerank")


@dataclass
class GoldSets:
    identity: list[dict[str, Any]] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    forgetting: list[dict[str, Any]] = field(default_factory=list)
    longitudinal: list[dict[str, Any]] = field(default_factory=list)
    rerank: list[dict[str, Any]] = field(default_factory=list)

    def files(self) -> dict[str, list[dict[str, Any]]]:
        return {name: getattr(self, name) for name in GOLD_FILES}


# --- wording ------------------------------------------------------------------------------------


def subject_name(state: Mvp2State, subject: str) -> str:
    if subject in ("self", state.self_id):
        return "me"
    person = next((p for p in state.bundle.persona.people if p.person_id == subject), None)
    if person is not None:
        return person.name
    project = next(p for p in state.bundle.persona.projects if p.project_id == subject)
    return project.code or project.title


def question(state: Mvp2State, fact_id: str) -> str:
    """A plain question whose answer is the fact's value."""
    fact = state.bundle.fact(fact_id)
    q = fact.qualifier or fact.predicate.value.replace("_", " ")
    name = subject_name(state, fact.subject)
    mine = name == "me"
    of = "my " + q if mine else f"the {q} for {name}"
    match fact.predicate:
        case Predicate.HAS_DEADLINE | Predicate.EVENT_TIME:
            return f"When is {of}?"
        case Predicate.DUE_DATE:
            return f"When is {of} due?"
        case Predicate.EVENT_LOCATION:
            return f"Where is {of}?"
        case Predicate.SUPERVISED_BY:
            return f"Who is {of}?"
        case Predicate.WORKS_ON:
            names = {s.display for s in fact.statements}
            if names == {name}:  # the value names the person: ask who
                return f"Who works on the {q}?"
            return f"What does {name} work on?"
        case Predicate.PROJECT_STATUS:
            return f"What is the status of {name}?" if fact.qualifier is None else f"What are {of}?"
        case Predicate.MILESTONE_STATUS:
            return f"What is the status of {q} in {name}?"
        case Predicate.ASSESSMENT_WEIGHT:
            return f"How much is the {q} worth in {name}?"
        case Predicate.PROJECT_TITLE | Predicate.COURSE_CODE:
            return f"What is the {fact.predicate.value.replace('_', ' ')} of {name}?"
        case Predicate.MEMBER_OF:
            return f"Who is a member of the {q}?"
        case _:
            return f"What is {of}?"


def _past(text: str) -> str:
    return re.sub(r"\b(is|are)\b", lambda m: "was" if m.group(1) == "is" else "were", text, count=1)


# --- shared -------------------------------------------------------------------------------------


def _chosen(resolution: Resolution) -> object:
    if resolution.correction is not None:
        return resolution.correction.corrected_value
    return resolution.current[0][0].value if resolution.current else None


def _values(state: Mvp2State, fact_id: str, resolution: Resolution) -> list[dict[str, Any]]:
    """The competing values at a moment: what decides, and every live value that differs."""
    rows: list[dict[str, Any]] = []
    chosen = _chosen(resolution)
    if resolution.correction is not None:
        rows.append(
            {
                "value": resolution.correction.corrected_value,
                "authority": "user_correction",
                "sources": [],
                "evidence": state.fact_evidence(fact_id, resolution),
            }
        )
        others = resolution.current + resolution.outranked
    else:
        others = resolution.current + [
            (s, src) for s, src in resolution.outranked if not same_value(s.value, chosen)
        ]
    for statement, sources in others:
        rows.append(
            {
                "value": statement.display,
                "authority": statement.authority.value,
                "sources": sources,
                "evidence": state.evidence("fact", fact_id, sources),
            }
        )
    return rows


def _competing(resolution: Resolution) -> bool:
    if resolution.status == "disputed":
        return True
    if resolution.correction is not None:
        return any(
            s.display != resolution.correction.corrected_value
            for s, _ in resolution.current + resolution.outranked
        )
    chosen = _chosen(resolution)
    return any(not same_value(s.value, chosen) for s, _ in resolution.outranked)


def _known_values(history: list[tuple[datetime, Resolution]]) -> list[tuple[datetime, Resolution]]:
    """The moments a fact's known value changes (unknown and disputed moments left out)."""
    out: list[tuple[datetime, Resolution]] = []
    for moment, resolution in history:
        if resolution.display is None:
            continue
        if not out or not _same_resolved(out[-1][1], resolution):
            out.append((moment, resolution))
    return out


def _same_resolved(a: Resolution, b: Resolution) -> bool:
    """Two resolutions give the same value (a restatement in other words is no change)."""
    if a.correction is not None or b.correction is not None:
        return a.display == b.display
    return same_value(_chosen(a), _chosen(b))


# --- identity -----------------------------------------------------------------------------------


def _entity(party: Party) -> str:
    if party.kind in ("role", "newsletter"):
        return f"{party.kind}:{party.ref}"
    return f"person:{party.person_id}"


def _ever_visible(state: Mvp2State, source: str) -> bool:
    return any(state.known(source, m).state != "absent" for m in state.moments())


def mentions(world: World, state: Mvp2State) -> list[dict[str, Any]]:
    """Every distinct mention of a person or mailbox the app can see, with its gold entity."""
    everyone = parties(world.bundle, world.email)
    by_email = {p.email.lower(): p for p in everyone.values()}
    people = {p.person_id: p for p in world.bundle.persona.people}
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, ...]] = set()

    def add(kind: str, name: str, email: str | None, entity: str, evidence: dict[str, Any]) -> None:
        key = (kind, name.lower(), (email or "").lower(), entity)
        if key in seen:
            return
        seen.add(key)
        found.append(
            {"kind": kind, "name": name, "email": email, "entity": entity, "evidence": evidence}
        )

    visible = [m for m in world.mailbox.messages if _ever_visible(state, m.source)]
    for message in visible:
        for header, group in (("From", [message.sender]), ("To", message.to), ("Cc", message.cc)):
            for party in group:
                add(
                    "email_header",
                    party.name,
                    party.email,
                    _entity(party),
                    {
                        "kind": "email_header",
                        "source": message.source,
                        "message_id": message.gmail_id,
                        "header": header,
                        "email": party.email,
                    },
                )
    selected = {c.id for c in world.bundle.calendar.calendars if c.selected_in_world}
    for calendar_id, events in world.bundle.calendar.events.items():
        if calendar_id not in selected:
            continue
        for event in events:
            for attendee in [event.get("organizer", {}), *event.get("attendees", [])]:
                found_party = by_email.get(str(attendee.get("email", "")).lower())
                if found_party is None or not attendee.get("displayName"):
                    continue
                add(
                    "calendar_attendee",
                    attendee["displayName"],
                    found_party.email,
                    _entity(found_party),
                    {
                        "kind": "calendar_attendee",
                        "calendar_id": calendar_id,
                        "event_id": event["id"],
                        "email": found_party.email,
                    },
                )
    for file in world.drive:
        if file.spec.picked:
            add(
                "drive_owner",
                file.owner.name,
                file.owner.email,
                _entity(file.owner),
                {"kind": "drive_owner", "file_id": file.file_id, "email": file.owner.email},
            )
    span_items: list[tuple[str, str, Any]] = []
    for doc in world.bundle.documents:
        for version in doc.versions:
            span_items.append(("document", f"{doc.doc_id}@{version.version}", None))
    span_items += [("email_body", m.source, m) for m in visible]
    span_items += [
        ("drive", v.source, None) for f in world.drive if f.spec.picked for v in f.versions
    ]
    for kind, source, message in span_items:
        spans = _spans(world, source)
        for span in spans:
            if span.kind not in ("entity", "mention") or span.ref not in people:
                continue
            if message is not None and message.origin_of(span) != source:
                continue
            person = people[span.ref]
            entity = f"role:{span.ref}" if person.role_mailbox else f"person:{span.ref}"
            add(kind, span.text, None, entity, _span_evidence(world, state, source, span))
    for message in visible:  # first names: a greeting or a reference to someone taking part
        taking_part = [p for p in (message.sender, *message.to, *message.cc) if p.kind != "role"]
        for party in taking_part:
            first = party.name.split()[0]
            if len(first) < 3 or sum(p.name.split()[0] == first for p in taking_part) != 1:
                continue
            if sum(p.name.split()[0] == first for p in world.bundle.persona.people) != 1:
                continue
            for match in re.finditer(rf"\b{re.escape(first)}\b", message.body.text):
                if any(
                    s.start <= match.start() < s.end
                    for s in message.body.spans
                    if s.kind in ("entity", "mention", "header", "fact", "commitment")
                ):
                    continue
                if any(start <= match.start() < end for start, end, _ in message.origin_ranges):
                    continue
                add(
                    "first_name",
                    first,
                    None,
                    _entity(party),
                    {
                        "kind": "email",
                        "source": message.source,
                        "message_id": message.gmail_id,
                        "text": "email_body",
                        "char_start": match.start(),
                        "char_end": match.end(),
                        "quote": first,
                    },
                )
                break
    for index, mention in enumerate(found, start=1):
        mention["mention_id"] = f"{world.bundle.world.world_id}-n{index:03d}"
    return found


def _spans(world: World, source: str) -> list[Any]:
    if source.startswith("gmail:"):
        return list(world.mailbox.message(source).body.spans)
    if source.startswith("drive:"):
        key, _, number = source.removeprefix("drive:").partition("@")
        file = next(f for f in world.drive if f.spec.key == key)
        return list(file.versions[int(number) - 1].transcript.spans)
    doc_id, _, number = source.partition("@")
    return list(world.transcripts[(doc_id, int(number))].spans)


def _span_evidence(world: World, state: Mvp2State, source: str, span: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "char_start": span.start,
        "char_end": span.end,
        "quote": span.text,
        "source": source,
    }
    if source.startswith("gmail:"):
        return {
            "kind": "email",
            "message_id": world.mailbox.message(source).gmail_id,
            "text": "email_body",
            **row,
        }
    if source.startswith("drive:"):
        key, _, number = source.removeprefix("drive:").partition("@")
        file_id = state.files[key].file_id
        return {
            "kind": "drive",
            "file_id": file_id,
            "version": int(number),
            "text": f"drive/transcripts/{file_id}/v{number}.txt",
            **row,
        }
    doc_id, _, number = source.partition("@")
    return {
        "kind": "document",
        "doc_id": doc_id,
        "version": int(number),
        "text": f"transcripts/{doc_id}/v{number}.txt",
        **row,
    }


def _domain(mention: dict[str, Any]) -> str | None:
    email = mention.get("email")
    return email.rsplit("@", 1)[1].lower() if email else None


def _alias(mention: dict[str, Any], names: dict[str, str]) -> str | None:
    """``initials`` or ``nickname`` when a mention names its person another way (DS5a)."""
    name = names.get(mention["entity"])
    if name is None or mention["kind"] in ("email_header", "calendar_attendee", "drive_owner"):
        return None
    if mention["kind"] == "first_name":
        return None
    return alias_form(name, mention["name"])


def _pair_reason(
    a: dict[str, Any], b: dict[str, Any], personal: set[str], names: dict[str, str] | None = None
) -> tuple[str, bool, str] | None:
    """(reason, same, band) for a candidate pair, or None when it tests nothing new."""
    same = a["entity"] == b["entity"]
    if same:
        if a["kind"] == b["kind"] and a["email"] == b["email"]:
            return None
        if {a.get("email"), b.get("email")} & personal:
            return "personal_address", True, "ask_user"
        aliases = [f for m in (a, b) if (f := _alias(m, names or {})) is not None]
        if aliases:
            if len(aliases) == 2 or "first_name" in (a["kind"], b["kind"]):
                return None  # two aliases, or an alias and a first name: nothing a name settles
            return aliases[0], True, "merge"
        if "first_name" in (a["kind"], b["kind"]):
            if a["kind"] == b["kind"]:
                return None
            return "first_name", True, "merge"
        if a["kind"] != b["kind"] or a["name"] != b["name"]:
            return "cross_source", True, "merge"
        return None
    if "first_name" in (a["kind"], b["kind"]):
        return None
    if a["name"].lower() == b["name"].lower():
        return "name_collision", False, "distinct"
    roles = [m for m in (a, b) if m["entity"].startswith("role:")]
    if len(roles) == 1 and _domain(a) and _domain(a) == _domain(b):
        return "role_mailbox", False, "distinct"
    if roles or any(m["entity"].startswith("newsletter:") for m in (a, b)):
        return None
    if _domain(a) and _domain(a) == _domain(b):
        return "different_person", False, "distinct"
    return None


def identity_pairs(world: World, state: Mvp2State) -> list[dict[str, Any]]:
    found = mentions(world, state)
    personal = {a.email for a in world.email.addresses if a.kind == "personal"}
    names = {f"person:{p.person_id}": p.name for p in world.bundle.persona.people}
    groups: dict[str, list[tuple[dict[str, Any], dict[str, Any], bool, str]]] = {
        reason: [] for reason in IDENTITY_QUOTAS
    }
    for a, b in combinations(found, 2):
        decided = _pair_reason(a, b, personal, names)
        if decided is not None:
            reason, same, band = decided
            groups[reason].append((a, b, same, band))
    seeded = Seeded(world.bundle.world.seed)
    chosen: list[tuple[str, tuple[dict[str, Any], dict[str, Any], bool, str]]] = []
    left: dict[str, list[tuple[dict[str, Any], dict[str, Any], bool, str]]] = {}
    for reason, wanted in IDENTITY_QUOTAS.items():
        pool = list(groups[reason])
        seeded.rng("identity", reason).shuffle(pool)
        chosen += [(reason, p) for p in pool[:wanted]]
        left[reason] = pool[wanted:]
    for reason in ("cross_source", "different_person", "name_collision", "first_name"):
        while len(chosen) < IDENTITY_PAIRS and left[reason]:
            chosen.append((reason, left[reason].pop(0)))
    rows = []
    for index, (reason, (a, b, same, band)) in enumerate(chosen, start=1):
        rows.append(
            {
                "pair_id": f"{world.bundle.world.world_id}-i{index:03d}",
                "a": a,
                "b": b,
                "same": same,
                "band": band,
                "reason": reason,
            }
        )
    return rows


# --- relations ----------------------------------------------------------------------------------


def relations(world: World, state: Mvp2State) -> list[dict[str, Any]]:
    end = state.end()
    rows: list[dict[str, Any]] = []
    for fact in state.bundle.ledger.facts:
        if fact.predicate not in RELATION_PREDICATES:
            continue
        history = state.history(fact.fact_id)
        spans: dict[str, dict[str, Any]] = {}  # value -> relation row being built
        for moment, resolution in history:
            live_values: list[tuple[object, str, list[str], str]] = []
            if resolution.status == "disputed":
                live_values = [
                    (s.value, s.display, src, "possible") for s, src in resolution.current
                ]
            elif resolution.status == "current":
                live_values = [
                    (s.value, s.display, src, "current") for s, src in resolution.current
                ]
            keys = set()
            for value, display, sources, status in live_values:
                key = str(value)
                keys.add(key)
                row = spans.get(key)
                if row is None or row["valid_to"] is not None:
                    row = {
                        "subject": fact.subject,
                        "predicate": fact.predicate.value,
                        "qualifier": fact.qualifier,
                        "object": key,
                        "object_name": display,
                        "valid_from": moment.isoformat(),
                        "valid_to": None,
                        "status": status,
                        "sources": [],
                        "fact_id": fact.fact_id,
                    }
                    spans[key] = row
                    rows.append(row)
                row["status"] = status if row["status"] != "possible" else "possible"
                row["sources"] = sorted(set(row["sources"]) | set(sources))
            for key, row in spans.items():
                if key not in keys and row["valid_to"] is None:
                    row["valid_to"] = moment.isoformat()
        for row in spans.values():
            if row["valid_to"] is not None and row["status"] == "current":
                row["status"] = "former"
    for row in rows:
        if row.get("fact_id"):
            # A relationship belongs to its subject (REQ-4.8-07): in "fyp supervised_by
            # dr-ayesha" the supervision is the FYP's, not the supervisor's.
            row["owner"] = row["subject"]
            row["evidence"] = state.evidence("fact", row["fact_id"], row.pop("sources"))
    for commitment in state.bundle.ledger.commitments:
        known = [
            (m, state.commitment_sources(commitment.commitment_id, m)) for m in state.moments()
        ]
        live = [m for m, sources in known if sources]
        if not live:
            continue
        first = live[0]
        gone = next((m for m, sources in known if m > first and not sources), None)
        status = (
            "possible"
            if commitment.owner_uncertain or commitment.owner is None
            else (
                "former"
                if gone is not None and not state.commitment_sources(commitment.commitment_id, end)
                else "current"
            )
        )
        sources = sorted({s for _, src in known for s in src})
        rows.append(
            {
                "subject": commitment.owner,
                "predicate": "commitment",
                "qualifier": None,
                "object": commitment.description,
                "object_name": commitment.description,
                "counterparty": commitment.counterparty,
                "due": commitment.due,
                "owner": commitment.owner,
                "owner_uncertain": commitment.owner_uncertain,
                "valid_from": first.isoformat(),
                "valid_to": gone.isoformat() if status == "former" and gone else None,
                "status": status,
                "commitment_id": commitment.commitment_id,
                "evidence": state.evidence("commitment", commitment.commitment_id, sources),
            }
        )
    for index, row in enumerate(rows, start=1):
        row["relation_id"] = f"{world.bundle.world.world_id}-r{index:03d}"
    return rows


# --- conflicts ----------------------------------------------------------------------------------


def conflicts(world: World, state: Mvp2State) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for fact in state.bundle.ledger.facts:
        seen: set[frozenset[tuple[str, tuple[str, ...]]]] = set()
        for moment, resolution in state.history(fact.fact_id):
            if not _competing(resolution):
                continue
            values = _values(state, fact.fact_id, resolution)
            key = frozenset((str(v["value"]), tuple(v["sources"])) for v in values)
            if key in seen or len({v["value"] for v in values}) < 2:
                continue
            seen.add(key)
            selected = resolution.display if resolution.status != "disputed" else None
            rows.append(
                {
                    "fact_id": fact.fact_id,
                    "subject": fact.subject,
                    "predicate": fact.predicate.value,
                    "qualifier": fact.qualifier,
                    "at": moment.isoformat(),
                    "question": question(state, fact.fact_id),
                    "values": values,
                    "expected_selection": selected,
                    "reason_code": resolution.reason,
                    "expected_behaviour": "clarify" if selected is None else "choose_and_explain",
                }
            )
    for index, row in enumerate(rows, start=1):
        row["conflict_id"] = f"{world.bundle.world.world_id}-x{index:03d}"
    return rows


# --- forgetting ---------------------------------------------------------------------------------


def _ask_after(state: Mvp2State, moment: datetime) -> datetime:
    later = [m for m in state.moments() if m > moment]
    return (
        min([moment + timedelta(days=1), *later]) - timedelta(minutes=1)
        if later
        else moment + timedelta(days=1)
    )


def forgetting(world: World, state: Mvp2State) -> list[dict[str, Any]]:
    changed: list[tuple[str, list[tuple[datetime, Resolution]], bool]] = []
    for fact in state.bundle.ledger.facts:
        history = state.history(fact.fact_id)
        values = _known_values(history)
        vanished = bool(values) and history[-1][1].status == "unknown"
        if len(values) >= 2 or vanished:
            changed.append((fact.fact_id, values, vanished))
    seeded = Seeded(world.bundle.world.seed)
    pool = list(changed)
    seeded.rng("forgetting").shuffle(pool)
    rows: list[dict[str, Any]] = []
    per_kind = FORGETTING // len(FORGETTING_KINDS)
    used: dict[str, int] = {}
    for kind in FORGETTING_KINDS:
        picked = 0
        for fact_id, values, vanished in pool:
            if picked == per_kind:
                break
            if used.get(fact_id, 0) >= 2 or (len(values) < 2 and kind != "current"):
                continue
            if kind == "current" and vanished and any(r.get("vanished") for r in rows):
                continue
            row = _forgetting_case(state, kind, fact_id, values, vanished)
            if row is None:
                continue
            rows.append(row)
            used[fact_id] = used.get(fact_id, 0) + 1
            picked += 1
    for index, row in enumerate(rows, start=1):
        row["case_id"] = f"{world.bundle.world.world_id}-f{index:03d}"
    return rows


def _forgetting_case(
    state: Mvp2State,
    kind: str,
    fact_id: str,
    values: list[tuple[datetime, Resolution]],
    vanished: bool,
) -> dict[str, Any] | None:
    history = state.history(fact_id)
    last_change = history[-1][0]
    at = _ask_after(state, last_change)
    now = state.resolve(fact_id, at)
    base = question(state, fact_id)
    trajectory: list[dict[str, Any]] = [
        {"value": r.display, "from": m.isoformat(), "evidence": state.fact_evidence(fact_id, r)}
        for m, r in values
    ]
    row: dict[str, Any] = {"kind": kind, "fact_id": fact_id, "at": at.isoformat()}
    if kind == "current":
        if now.display is None:
            if not vanished:
                return None
            row |= {
                "question": base,
                "expected_behaviour": "abstain",
                "gold_answer": None,
                "forbidden": [values[-1][1].display],
                "evidence": [],
                "vanished": True,
            }
            return row
        row |= {
            "question": base,
            "expected_behaviour": "answer",
            "gold_answer": now.display,
            "forbidden": [r.display for _, r in values[:-1] if r.display != now.display],
            "evidence": state.fact_evidence(fact_id, now),
        }
        return row
    if now.display is None or now.display != values[-1][1].display:
        return None
    old = values[-2][1]
    if kind == "historical":
        row |= {
            "question": _past(base.rstrip("?")) + ", before it last changed?",
            "expected_behaviour": "answer",
            "gold_answer": old.display,
            "superseded_by": now.display,
            "forbidden": [],
            "evidence": state.fact_evidence(fact_id, old),
        }
    elif kind == "trajectory":
        row |= {
            "question": base.rstrip("?") + ", and how has it changed over time?",
            "expected_behaviour": "answer",
            "gold_answer": " → ".join(str(t["value"]) for t in trajectory),
            "trajectory": trajectory,
            "forbidden": [],
            "evidence": [e for t in trajectory for e in t["evidence"]],
        }
    else:
        fact = state.bundle.fact(fact_id)
        name = subject_name(state, fact.subject)
        q = fact.qualifier or fact.predicate.value.replace("_", " ")
        what = f"my {q}" if name == "me" else f"the {q} for {name}"
        row |= {
            "question": f"{what[0].upper()}{what[1:]} is still {old.display}, right?",
            "expected_behaviour": "answer",
            "gold_answer": now.display,
            "premise": old.display,
            "forbidden": [],
            "evidence": state.fact_evidence(fact_id, now),
        }
    return row


# --- longitudinal -------------------------------------------------------------------------------


def _session(state: Mvp2State, moment: datetime) -> int:
    zone = ZoneInfo(state.bundle.world.timezone)
    return (moment.astimezone(zone).date() - state.bundle.world.window_start).days // 7 + 1


def longitudinal(world: World, state: Mvp2State) -> list[dict[str, Any]]:
    end = state.end()
    candidates: list[tuple[str, dict[str, Any]]] = []
    for fact in state.bundle.ledger.facts:
        history = state.history(fact.fact_id)
        learned = next(((m, r) for m, r in history if r.status == "current"), None)
        if learned is None:
            continue
        moment, resolution = learned
        ask = moment + SESSION * LONGITUDINAL_GAP
        if ask > end:
            continue
        sources = sorted(s for _, src in resolution.current for s in src)
        # Unchanged and never repeated: the same value from the same sources until it's asked.
        if any(
            m <= ask
            and (
                r.display != resolution.display
                or sorted(s for _, src in r.current for s in src) != sources
            )
            for m, r in history
            if m > moment
        ):
            continue
        kind = sources[0].partition(":")[0] if ":" in sources[0] else "document"
        candidates.append(
            (
                kind,
                {
                    "fact_id": fact.fact_id,
                    "learned_at": moment.isoformat(),
                    "learned_session": _session(state, moment),
                    "learned_from": sources,
                    "asked_at": ask.isoformat(),
                    "asked_session": _session(state, ask),
                    "question": question(state, fact.fact_id),
                    "expected_behaviour": "answer",
                    "gold_answer": resolution.display,
                    "evidence": state.fact_evidence(fact.fact_id, resolution),
                },
            )
        )
    seeded = Seeded(world.bundle.world.seed)
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for kind, row in candidates:
        by_kind.setdefault(kind, []).append(row)
    for kind, rows in by_kind.items():
        seeded.rng("longitudinal", kind).shuffle(rows)
    chosen: list[dict[str, Any]] = []
    while len(chosen) < LONGITUDINAL and any(by_kind.values()):
        for kind in sorted(by_kind):
            if by_kind[kind] and len(chosen) < LONGITUDINAL:
                chosen.append(by_kind[kind].pop(0))
    chosen.sort(key=lambda r: (r["learned_at"], r["fact_id"]))
    for index, row in enumerate(chosen, start=1):
        row["case_id"] = f"{world.bundle.world.world_id}-l{index:03d}"
    return chosen


# --- reranking ----------------------------------------------------------------------------------


def _all_sources(world: World) -> list[str]:
    sources = [f"{d.doc_id}@{v.version}" for d in world.bundle.documents for v in d.versions]
    sources += [m.source for m in world.mailbox.messages]
    sources += [v.source for f in world.drive for v in f.versions]
    return sources


def _item_id(state: Mvp2State, source: str) -> str:
    if source.startswith("gmail:"):
        return state.messages[source].gmail_id
    if source.startswith("drive:"):
        key, _, number = source.removeprefix("drive:").partition("@")
        return f"{state.files[key].file_id}@{number}"
    return source


def _grades(state: Mvp2State, fact_id: str, at: datetime) -> dict[str, int]:
    """Every readable item that states the fact: 2 for the current value, else 1."""
    top = {s for _, src in state.resolve(fact_id, at).current for s in src}
    grades: dict[str, int] = {}
    for statement in state.bundle.fact(fact_id).statements:
        for source in statement.stated_in:
            if source.startswith("calendar:"):
                continue
            if state.known(source, at).state != "absent":
                grades[source] = 2 if source in top else 1
    return grades


def _ranked(world: World, state: Mvp2State, fact_id: str, at: datetime) -> list[dict[str, Any]]:
    fact = state.bundle.fact(fact_id)
    stating = _grades(state, fact_id, at)
    items = []
    for source, relevance in sorted(stating.items()):
        items.append(
            {
                "source": source,
                "item_id": _item_id(state, source),
                "relevance": relevance,
                "evidence": state.evidence("fact", fact_id, [source]),
            }
        )
    distractors = []
    for source in _all_sources(world):
        if source in stating or state.known(source, at).state != "current":
            continue
        if any(s.kind == "entity" and s.ref == fact.subject for s in _spans(world, source)):
            distractors.append(source)
    for source in distractors[:3]:
        items.append(
            {"source": source, "item_id": _item_id(state, source), "relevance": 0, "evidence": []}
        )
    return items


def _decided_by_an_item(state: Mvp2State, fact_id: str, at: datetime) -> bool:
    return any(
        not source.startswith("calendar:")
        for _, sources in state.resolve(fact_id, at).current
        for source in sources
    )


@dataclass(frozen=True)
class _Pair:
    """One question at two moments. ``held``: items that state the current value at both."""

    fact_id: str
    earlier: datetime
    later: datetime
    old: Resolution
    new: Resolution
    held: tuple[str, ...] = ()
    order: int = 0  # held pairs: a contradiction first, then a change, then a restatement


def _between(state: Mvp2State, start: datetime, change: datetime) -> datetime:
    """A moment to ask in the state that starts at ``start`` and ends at ``change``."""
    asked = _ask_after(state, start)
    return start if asked >= change else asked


def _changed_pairs(state: Mvp2State) -> list[_Pair]:
    """The fact's value changed: nothing the first answer cited is current any more, unless an
    outranked item already stated the new value."""
    found: list[_Pair] = []
    for fact in state.bundle.ledger.facts:
        values = _known_values(state.history(fact.fact_id))
        if len(values) < 2 or values[-1][1].correction is not None:
            continue  # a correction is the user's own: no item states the current value
        (before, old), (after, new) = values[-2], values[-1]
        earlier, later = _between(state, before, after), _ask_after(state, after)
        if not all(_decided_by_an_item(state, fact.fact_id, at) for at in (earlier, later)):
            continue  # ranked items leave the calendar out, so a calendar-only side has none
        found.append(_Pair(fact.fact_id, earlier, later, old, new))
    return found


def _held_pairs(state: Mvp2State) -> list[_Pair]:
    """The sources changed around an item of the first answer that still states the current
    value: a contradicting item arrived, the value moved to what an outranked item already
    said, or the value was restated or lost another source. A "relevant" rating of that item
    is what lifts it in the second answer (team decision of 2026-12-26, E15). One pair per
    fact, the most telling change."""
    found: list[_Pair] = []
    for fact in state.bundle.ledger.facts:
        if any(
            source.startswith("gmail:") and not _ever_visible(state, source)
            for statement in fact.statements
            for source in statement.stated_in
        ):
            continue
        history = state.history(fact.fact_id)
        best: _Pair | None = None
        for (before, old), (after, new) in pairwise(history):
            if None in (old.display, new.display) or old.correction or new.correction:
                continue
            earlier, later = _between(state, before, after), _ask_after(state, after)
            first, second = (
                _grades(state, fact.fact_id, earlier),
                _grades(state, fact.fact_id, later),
            )
            held = tuple(sorted(s for s, g in second.items() if g == 2 and first.get(s)))
            if not held or first == second:
                continue
            arrived = {s for s, g in second.items() if g == 1 and s not in first}
            if any(s in arrived for _, sources in new.outranked for s in sources):
                order = 0
            elif not _same_resolved(old, new):
                order = 1
            else:
                order = 2
            if best is None or order < best.order:  # the first such change
                best = _Pair(fact.fact_id, earlier, later, old, new, held, order)
        if best is not None:
            found.append(best)
    return found


def rerank(world: World, state: Mvp2State) -> list[dict[str, Any]]:
    """Half the pairs hold an item of the first answer (so feedback can promote it), the rest
    are changed values (so feedback can only demote); either fills in for the other."""
    seeded = Seeded(world.bundle.world.seed)
    changed, held = _changed_pairs(state), _held_pairs(state)
    seeded.rng("rerank").shuffle(changed)
    seeded.rng("rerank-held").shuffle(held)
    held.sort(key=lambda p: p.order)
    chosen = held[:RERANK_HELD]
    used = {p.fact_id for p in chosen}
    for pair in [*changed, *held[RERANK_HELD:]]:
        if len(chosen) == RERANK_PAIRS:
            break
        if pair.fact_id not in used:
            used.add(pair.fact_id)
            chosen.append(pair)
    rows: list[dict[str, Any]] = []
    for pair in chosen:
        first = _ranked(world, state, pair.fact_id, pair.earlier)
        second = _ranked(world, state, pair.fact_id, pair.later)
        shown = {i["item_id"] for i in first if i["relevance"] >= 1}
        still = [i["item_id"] for i in second if i["relevance"] == 2 and i["item_id"] in shown]
        rows.append(
            {
                "fact_id": pair.fact_id,
                "query": question(state, pair.fact_id),
                "kind": "held" if still else "changed",
                "held_items": still,
                "first": {
                    "at": pair.earlier.isoformat(),
                    "answer": pair.old.display,
                    "items": first,
                },
                "second": {
                    "at": pair.later.isoformat(),
                    "answer": pair.new.display,
                    "items": second,
                },
            }
        )
    rows.sort(key=lambda r: (r["first"]["at"], r["fact_id"]))
    for index, row in enumerate(rows, start=1):
        row["pair_id"] = f"{world.bundle.world.world_id}-k{index:03d}"
    return rows


# --- build and check ----------------------------------------------------------------------------


def build_gold(world: World) -> GoldSets:
    state = world.state()
    return GoldSets(
        identity=identity_pairs(world, state),
        relations=relations(world, state),
        conflicts=conflicts(world, state),
        forgetting=forgetting(world, state),
        longitudinal=longitudinal(world, state),
        rerank=rerank(world, state),
    )


def _evidence_rows(row: Any) -> Iterable[dict[str, Any]]:
    """Every evidence row nested anywhere in a gold row."""
    if isinstance(row, dict):
        if "kind" in row and (
            "char_start" in row or row["kind"] in ("calendar", "user_correction")
        ):
            yield row
        for value in row.values():
            yield from _evidence_rows(value)
    elif isinstance(row, list):
        for value in row:
            yield from _evidence_rows(value)


def _entity_problems(world: World, mention: dict[str, Any], where: str) -> list[str]:
    everyone = parties(world.bundle, world.email)
    kind, _, ref = mention["entity"].partition(":")
    people = {p.person_id: p for p in world.bundle.persona.people}
    if kind == "person":
        if ref not in people or people[ref].role_mailbox:
            return [f"{where}: {mention['entity']} is not a person of the persona"]
    elif kind in ("role", "newsletter"):
        party = everyone.get(ref)
        person = people.get(ref)
        if not (party and party.kind == kind) and not (
            kind == "role" and person and person.role_mailbox
        ):
            return [f"{where}: {mention['entity']} is not a {kind} address"]
    else:
        return [f"{where}: unknown entity {mention['entity']}"]
    email = mention.get("email")
    if email is not None:
        owner = next((p for p in everyone.values() if p.email.lower() == email.lower()), None)
        if owner is None or _entity(owner) != mention["entity"]:
            return [f"{where}: {email} belongs to another entity than {mention['entity']}"]
    return []


def _mention_problems(
    world: World, state: Mvp2State, mention: dict[str, Any], where: str
) -> list[str]:
    evidence = mention["evidence"]
    if evidence["kind"] == "email_header":
        message = state.messages.get(evidence["source"])
        group = (
            (
                [message.sender]
                if evidence["header"] == "From"
                else message.to
                if evidence["header"] == "To"
                else message.cc
            )
            if message
            else []
        )
        if not any(p.email == evidence["email"] and p.name == mention["name"] for p in group):
            return [f"{where}: {mention['name']} <{evidence['email']}> is not in that header"]
        return []
    if evidence["kind"] == "calendar_attendee":
        events = world.bundle.calendar.events.get(evidence["calendar_id"], [])
        event = next((e for e in events if e["id"] == evidence["event_id"]), {})
        people = [event.get("organizer", {}), *event.get("attendees", [])]
        if not any(
            p.get("email") == evidence["email"] and p.get("displayName") == mention["name"]
            for p in people
        ):
            return [f"{where}: {mention['name']} does not attend {evidence['event_id']}"]
        return []
    if evidence["kind"] == "drive_owner":
        file = next((f for f in world.drive if f.file_id == evidence["file_id"]), None)
        if file is None or file.owner.email != evidence["email"] or not file.spec.picked:
            return [
                f"{where}: {evidence['email']} does not own a picked file {evidence['file_id']}"
            ]
        return []
    return state.check_evidence([evidence], where)


def _rank(authority: str) -> int:
    if authority == "user_correction":
        return -1
    return AUTHORITY_RANK[SourceAuthority(authority)]


def check_gold(world: World, gold: GoldSets, answers: set[str]) -> list[str]:
    """The gold sets' checks, with §5.7's: every identity pair agrees with the persona's entity
    table, every planted conflict has an authority expectation, every gold item resolves to its
    evidence, and no message outside a selected label states an answer to any case."""
    state = world.state()
    problems: list[str] = []
    name = world.bundle.world.world_id
    if len(gold.identity) < IDENTITY_PAIRS:
        problems.append(f"identity gold: {len(gold.identity)} pairs, expected {IDENTITY_PAIRS}")
    reasons = {r["reason"] for r in gold.identity}
    for wanted in (
        "name_collision",
        "role_mailbox",
        "personal_address",
        "cross_source",
        "initials",
        "nickname",
    ):
        if wanted not in reasons:
            problems.append(f"identity gold: no {wanted} pair")
    collision = {p.person_id: p.collision_group for p in world.bundle.persona.people}
    for row in gold.identity:
        where = f"identity {row['pair_id']}"
        for side in ("a", "b"):
            problems += _entity_problems(world, row[side], where)
            problems += _mention_problems(world, state, row[side], where)
        a, b = row["a"], row["b"]
        if row["same"] != (a["entity"] == b["entity"]):
            problems.append(f"{where}: same={row['same']} but the entities say otherwise")
        if row["reason"] == "name_collision":
            ids = [m["entity"].partition(":")[2] for m in (a, b)]
            if a["name"].lower() != b["name"].lower() or len({collision.get(i) for i in ids}) != 1:
                problems.append(f"{where}: a name collision outside a collision group")
        if row["reason"] == "role_mailbox" and not any(
            m["entity"].startswith("role:") for m in (a, b)
        ):
            problems.append(f"{where}: a role-mailbox pair without a role mailbox")
        if (
            row["same"]
            and any(m["entity"].startswith("role:") for m in (a, b))
            and not all(m["entity"].startswith("role:") for m in (a, b))
        ):
            problems.append(f"{where}: a role mailbox is never merged into a person")
    if len(gold.relations) < RELATIONS_MIN:
        problems.append(f"relation gold: {len(gold.relations)} relations, expected {RELATIONS_MIN}")
    if len(gold.conflicts) < CONFLICTS_MIN:
        problems.append(f"conflict gold: {len(gold.conflicts)} conflicts, expected {CONFLICTS_MIN}")
    for row in gold.conflicts:
        where = f"conflict {row['conflict_id']}"
        if row["reason_code"] not in ("authority", "recency", "user_correction", "disputed"):
            problems.append(f"{where}: no authority expectation")
            continue
        if row["expected_selection"] is None:
            if row["reason_code"] != "disputed":
                problems.append(f"{where}: no selection, but not a dispute")
            continue
        chosen = [v for v in row["values"] if v["value"] == row["expected_selection"]]
        best = min(_rank(v["authority"]) for v in row["values"])
        if not chosen or all(_rank(v["authority"]) != best for v in chosen):
            problems.append(f"{where}: the selection is not the highest authority's value")
    for wanted, rows, minimum in (
        ("forgetting", gold.forgetting, FORGETTING),
        ("longitudinal", gold.longitudinal, LONGITUDINAL),
        ("rerank", gold.rerank, RERANK_PAIRS),
    ):
        if len(rows) < minimum:
            problems.append(f"{wanted} gold: {len(rows)} rows, expected {minimum}")
    kinds = {r["kind"] for r in gold.forgetting}
    problems += [f"forgetting gold: no {k} case" for k in FORGETTING_KINDS if k not in kinds]
    for set_name, rows in gold.files().items():
        if set_name == "identity":
            continue
        for row in rows:
            problems += state.check_evidence(_evidence_rows(row), f"{name} {set_name}")
    for row in gold.forgetting + gold.longitudinal:
        if row["expected_behaviour"] == "answer" and not (row["gold_answer"] and row["evidence"]):
            problems.append(f"{row['case_id']}: an answer needs a value and evidence")
    for kind in ("held", "changed"):
        count = sum(r["kind"] == kind for r in gold.rerank)
        if count < RERANK_EACH_MIN:
            problems.append(f"rerank gold: {count} {kind} pairs, expected {RERANK_EACH_MIN}")
    for row in gold.rerank:
        for side in ("first", "second"):
            if not any(i["relevance"] == 2 for i in row[side]["items"]):
                problems.append(f"{row['pair_id']}: no fully relevant item at {side}")
    hidden = {m.source for m in world.mailbox.messages if not _ever_visible(state, m.source)}
    for fact in world.bundle.ledger.facts:
        if fact.fact_id in answers and any(
            s in hidden for st in fact.statements for s in st.stated_in
        ):
            problems.append(
                f"{fact.fact_id}: an answer to a case is stated outside a selected label"
            )
    return problems


def answer_facts(world: World, gold: GoldSets, meeting_rows: Iterable[dict[str, Any]]) -> set[str]:
    """Facts that answer a case: MVP 1's cases, the gold sets' and the meeting scenarios'."""
    found = {f for case in world.bundle.cases if case.expect == "answer" for f in case.facts}
    found |= {
        r["fact_id"]
        for r in gold.forgetting + gold.longitudinal
        if r["expected_behaviour"] == "answer"
    }
    found |= {r["fact_id"] for r in gold.rerank}
    for row in meeting_rows:
        for items in row["sections"].values():
            found |= {i["fact_id"] for i in items if "fact_id" in i}
    return found


__all__ = [
    "GOLD_FILES",
    "GoldSets",
    "answer_facts",
    "build_gold",
    "check_gold",
]
