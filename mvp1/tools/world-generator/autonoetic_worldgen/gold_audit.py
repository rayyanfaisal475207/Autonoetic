"""Audit a built world's gold against the world's own sources (``audit-gold``).

The specification checks (``check``, ``check-google``) look at the specification. This audit
looks at what the build wrote: every gold item in ``cases/``, ``mvp2/cases.jsonl`` and
``mvp2/gold/`` must agree with the sources it cites. It applies the same rules to every world
and names no document:

- **span:** a quoted span is exactly the text at ``[char_start, char_end)`` of its source;
- **time:** no evidence source appears after the question is asked;
- **answer:** every value in the gold answer (each number, month and weekday) is in the quotes of
  its evidence or in the question, for the answer or one of its accepted variants. An item that
  cites a source without a quote (a calendar event, a header, a correction) is not judged on
  this rule;
- **entity:** a relation's subject, owner and object (when the object is an entity, not text)
  are entities of the persona.

Reranking pairs (E15) are checked at both of their moments: the answer is in the quotes of the
items graded 2, and ``held_items`` are exactly the first answer's items that still hold it.

MVP 3's gold (``mvp3/gold/``, M3-19) gets the same rules, and the ones its new sources need:

- **replay:** a quote from the calendar, a task, a contact, a repository, a goal or an app
  record is what that source's built file shows at the case's moment (``gold_replay.py``);
- **exists:** every allowed source exists by the trigger time;
- **subject:** the goal, milestone, event, commitment, fact or session of a case exists;
- **variant:** a counterfactual names its base case and the gold fields its change moves;
- **holds:** a ledger statement of ``mvp3/ledger.jsonl`` is true at the start of each of its
  intervals and no longer true at the end.

It writes nothing and refuses a locked-test world.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from autonoetic_worldgen.gold_replay import FIXTURE_KINDS, Replay, dig, moment
from autonoetic_worldgen.layout import ALLOWED_PARTITIONS, LockedPartitionError, world_partition

_NAMES = {
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday",
}  # fmt: skip


@dataclass
class GoldAudit:
    world_id: str
    items: int = 0
    problems: list[str] = field(default_factory=list)
    unjudged: int = 0
    statements: int = 0  # rows of mvp3/ledger.jsonl replayed


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).split()


def _values(text: str) -> set[str]:
    return {w for w in _words(text) if any(c.isdigit() for c in w) or w in _NAMES}


class _World:
    def __init__(self, root: Path) -> None:
        self.root = root
        timeline = [r for f in sorted((root / "timeline").glob("*.jsonl")) for r in _rows(f)]
        self.step_at = {r["step"]: _time(r["at"]) for r in timeline}
        self.doc_at: dict[tuple[str, int], datetime | None] = {}
        for r in timeline:
            if r.get("doc_id") and r.get("version"):
                self.doc_at.setdefault((r["doc_id"], r["version"]), _time(r["at"]))
        self.messages = {m["message_id"]: m for m in _rows(root / "mvp2" / "messages.jsonl")}
        self.drive = {d["file_id"]: d for d in _rows(root / "mvp2" / "drive_files.jsonl")}
        persona = yaml.safe_load((root / "persona.yaml").read_text(encoding="utf-8")) or {}
        self.entities: set[str] = {persona.get("self_id", "")}
        for value in persona.values():
            for entry in value if isinstance(value, list) else []:
                if isinstance(entry, dict):
                    self.entities.update(
                        str(v) for k, v in entry.items() if k.endswith("_id") or k == "organization"
                    )

    def text(self, ev: dict[str, Any]) -> str | None:
        candidates: list[Path] = []
        if "/" in str(ev.get("text", "")):
            candidates += [self.root / ev["text"], self.root / "mvp2" / ev["text"]]
        if ev.get("kind") == "document" and ev.get("doc_id"):
            name = f"v{ev.get('version', 1)}.txt"
            candidates.append(self.root / "transcripts" / ev["doc_id"] / name)
        if ev.get("kind") == "email" and ev.get("message_id"):
            candidates.append(self.root / "mvp2" / "email_transcripts" / f"{ev['message_id']}.txt")
        for path in candidates:
            if path.is_file():
                return path.read_text(encoding="utf-8")
        return None

    def appears(self, ev: dict[str, Any]) -> datetime | None:
        kind = ev.get("kind")
        if kind == "document":
            return self.doc_at.get((ev.get("doc_id", ""), ev.get("version", 1)))
        if kind == "drive" and (file := self.drive.get(ev.get("file_id", ""))):
            versions = file.get("versions") or []
            index = ev.get("version", 1) - 1
            return _time(versions[index].get("at")) if 0 <= index < len(versions) else None
        if kind == "email" and (message := self.messages.get(ev.get("message_id", ""))):
            return _time(message.get("sent_at"))
        return None


def _check(
    world: _World,
    audit: GoldAudit,
    item: str,
    evidence: list[dict[str, Any]],
    asked: datetime | None,
    answers: list[str],
    question: str = "",
) -> None:
    audit.items += 1
    quotes: list[str] = []
    for ev in evidence:
        quote = ev.get("quote") or ""
        quotes.append(quote)
        if quote and "char_start" in ev:
            text = world.text(ev)
            if text is None:
                audit.problems.append(f"{item}: span: no text for {ev.get('source')}")
            elif text[ev["char_start"] : ev["char_end"]] != quote:
                found = text[ev["char_start"] : ev["char_end"]]
                audit.problems.append(
                    f"{item}: span: {ev.get('source')} [{ev['char_start']}:{ev['char_end']}] "
                    f"is {found!r}, not {quote!r}"
                )
        appears = world.appears(ev)
        if asked and appears and appears > asked:
            audit.problems.append(
                f"{item}: time: {ev.get('source')} appears {appears.isoformat()}, "
                f"after the question at {asked.isoformat()}"
            )
    answers = [a for a in answers if a]
    if not answers or not evidence:
        return
    if not all(quotes):
        audit.unjudged += 1
        return
    quoted = set(_words(" ".join([*quotes, question])))
    if not any(_values(a) <= quoted for a in answers):
        missing = sorted(_values(answers[0]) - quoted)
        audit.problems.append(f"{item}: answer: {', '.join(missing)} in no quote of its evidence")


def audit_gold(world_dir: Path) -> GoldAudit:
    """Audit a built world's gold; nothing is written."""
    partition = world_partition(world_dir)
    if partition not in ALLOWED_PARTITIONS:
        raise LockedPartitionError(f"refused: {world_dir.name} is in the {partition} partition")
    world = _World(world_dir)
    audit = GoldAudit(world_id=world_dir.name)

    def answers(case: dict[str, Any]) -> list[str]:
        gold = case.get("gold_answer")
        return [gold] if isinstance(gold, str) else []

    for case in _rows(world_dir / "cases" / "cases.jsonl"):
        if case.get("expected_behaviour") == "answer":
            variants = [*answers(case), *(case.get("acceptable_variants") or [])]
            asked = world.step_at.get(case.get("time_point"))
            evidence = case.get("gold_evidence") or []
            question = case.get("question", "")
            _check(world, audit, case["case_id"], evidence, asked, variants, question)
    for case in _rows(world_dir / "mvp2" / "cases.jsonl"):
        if case.get("expected_behaviour") == "answer":
            variants = [*answers(case), *(case.get("acceptable_variants") or [])]
            asked = _time(case.get("asked_at"))
            evidence = case.get("gold_evidence") or []
            question = case.get("question", "")
            _check(world, audit, case["case_id"], evidence, asked, variants, question)
    for name in ("forgetting", "longitudinal"):
        for case in _rows(world_dir / "mvp2" / "gold" / f"{name}.jsonl"):
            if case.get("expected_behaviour") == "answer":
                asked = _time(case.get("asked_at") or case.get("at"))
                evidence = case.get("evidence") or []
                question = case.get("question", "")
                _check(world, audit, case["case_id"], evidence, asked, answers(case), question)
    for conflict in _rows(world_dir / "mvp2" / "gold" / "conflicts.jsonl"):
        for value in conflict.get("values") or []:
            item = f"{conflict['conflict_id']} ({value.get('value')})"
            evidence = value.get("evidence") or []
            asked = _time(conflict.get("at"))
            _check(world, audit, item, evidence, asked, [str(value.get("value"))])
    for relation in _rows(world_dir / "mvp2" / "gold" / "relations.jsonl"):
        _check(world, audit, relation["relation_id"], relation.get("evidence") or [], None, [])
        for side in ("subject", "owner", "object"):
            value = relation.get(side)
            if value and " " not in value and value not in world.entities:
                name = relation["relation_id"]
                audit.problems.append(f"{name}: entity: {side} {value!r} is no persona entity")
    _audit_rerank(world, audit)
    if (world_dir / "mvp3" / "gold").is_dir():
        _audit_mvp3(world, audit)
    return audit


# --- E15 ----------------------------------------------------------------------------------------


def _audit_rerank(world: _World, audit: GoldAudit) -> None:
    for pair in _rows(world.root / "mvp2" / "gold" / "rerank.jsonl"):
        name = pair["pair_id"]
        grades = []
        for side in ("first", "second"):
            part = pair[side]
            grades.append({i["item_id"]: i["relevance"] for i in part["items"]})
            stating = [ev for i in part["items"] if i["relevance"] == 2 for ev in i["evidence"]]  # noqa: PLR2004
            if not stating:
                audit.problems.append(f"{name} ({side}): no item answers the question")
            answers = [part["answer"], *(ev.get("quote", "") for ev in stating)]
            _check(world, audit, f"{name} ({side})", stating, _time(part["at"]), answers)
            older = [ev for i in part["items"] if i["relevance"] != 2 for ev in i["evidence"]]  # noqa: PLR2004
            audit.items -= 1  # the superseded items belong to the same gold item
            _check(world, audit, f"{name} ({side})", older, _time(part["at"]), [])
        if "held_items" not in pair:
            continue  # built before the pairs were balanced
        shown = {k for k, grade in grades[0].items() if grade}
        held = sorted(k for k, grade in grades[1].items() if grade == 2 and k in shown)  # noqa: PLR2004
        if held != sorted(pair["held_items"]) or bool(held) != (pair["kind"] == "held"):
            audit.problems.append(f"{name}: held items {pair['held_items']}, the grades say {held}")


# --- MVP 3 --------------------------------------------------------------------------------------


def _spoken(quote: str) -> str:
    """An ISO date or time in the words a suggestion uses for it."""
    try:
        when = datetime.fromisoformat(quote)
    except ValueError:
        return quote.removesuffix(".0")
    return f"{quote} {when:%A} {when.day} {when:%B %Y %H %M}"


def _exists(world: _World, replay: Replay, source: str, at: datetime) -> bool:
    """Whether the source exists by ``at``: MVP 1 and 2 items by their own time, the rest by
    the built files."""
    provider, _, key = source.partition(":")
    if provider == "gmail":
        found = [m for m in world.messages.values() if m.get("source") == source]
        return any((when := _time(m.get("sent_at"))) and when <= at for m in found)
    if provider == "drive":
        file, _, version = key.partition("@")
        rows = [d for d in world.drive.values() if d.get("key") == file]
        if not rows:
            return False
        when = _time(rows[0]["versions"][int(version) - 1].get("at"))
        return when is not None and when <= at
    if provider == "calendar":
        return any(since <= at for since, _ in replay.events.get(key, []))
    if provider in ("tasks", "contacts", "github"):
        return replay.first_seen(source) <= at
    if provider == "app":
        return True  # the app's own records are replayed through their evidence
    document, _, version = source.partition("@")
    when = world.doc_at.get((document, int(version or 1)))
    return when is not None and when <= at


def _audit_evidence(
    world: _World, replay: Replay, audit: GoldAudit, row: dict[str, Any], at: datetime
) -> None:
    name = row["case_id"]
    for ev in row["evidence"]:
        if moment(ev["since"]) > at:
            audit.problems.append(f"{name}: time: {ev['source']} is read after {at.isoformat()}")
        if ev.get("from_change"):
            if "counterfactual_of" not in row:
                audit.problems.append(f"{name}: replay: {ev['source']} is not in the built files")
            continue
        if ev["kind"] not in {*FIXTURE_KINDS, "calendar", "goal_record", "app_record", "activity",
                              "user_correction"}:  # fmt: skip
            continue  # documents, email and Drive: the span rule
        shown = replay.value(ev, at)
        if shown is None or ("quote" in ev and str(shown) != ev["quote"]):
            audit.problems.append(
                f"{name}: replay: {ev['source']} shows {shown!r}, not {ev.get('quote')!r}"
            )


def _audit_mvp3(world: _World, audit: GoldAudit) -> None:
    root, replay = world.root, Replay(world.root)
    folder = root / "mvp3" / "gold"
    rows = [*_rows(folder / "proactive.jsonl"), *_rows(folder / "planning.jsonl")]
    by_id = {r["case_id"]: r for r in rows}
    records = {key for _, key in replay.records}
    ledger = [*_rows(root / "ledger" / "ledger.jsonl"), *_rows(root / "mvp2" / "ledger.jsonl")]
    known = records | {r.get("fact_id") for r in ledger} | {r.get("commitment_id") for r in ledger}
    known |= {r["id"] for r in replay.app} | set(replay.events)
    # What a case is about has a name, and a name's numbers ("Coursework 1") are no claim.
    names = {key: str(versions[0]["title"]) for (_, key), versions in replay.records.items()}
    names |= {key: str(h[0][1].get("summary")) for key, h in replay.events.items() if h}
    for r in ledger:
        if r.get("qualifier"):
            names.setdefault(str(r.get("fact_id")), str(r["qualifier"]))
    for row in rows:
        name, at = row["case_id"], moment(row["at"])
        text = row.get("recommendation") or {}
        spoken = [{**ev, "quote": ev.get("quote") or ""} for ev in row["evidence"]]
        texts = [ev for ev in spoken if ev["kind"] in ("document", "email", "drive")]
        _check(world, audit, name, texts, at, [])
        _audit_evidence(world, replay, audit, row, at)
        gone = {n["why"] for n in row["allowed_evidence"]["not_allowed"]} & {"permission_lost"}
        if not row["evidence"] and not gone:  # only a lost source leaves nothing to cite
            audit.problems.append(f"{name}: evidence: none")
        state = row["world_state"].get("subject") or {}
        subject = [str(v) for v in (row.get("subject") or {}).values() if v is not True]
        subject += [g["goal"] for g in row.get("goals") or []]
        quoted = [_spoken(ev["quote"]) for ev in spoken] + [_spoken(str(v)) for v in _flat(state)]
        quoted += [names.get(key.partition("_")[0], "") for key in subject]
        for said in (text.get("example"), *(text.get("should_mention") or [])):
            if said and (missing := _values(said) - set(_words(" ".join(quoted)))):
                audit.problems.append(f"{name}: answer: {sorted(missing)} in none of its evidence")
        for source in row["allowed_evidence"]["sources"]:
            if not _exists(world, replay, source, at):
                audit.problems.append(f"{name}: exists: {source} is not there yet")
        for key in subject:
            if key not in known and key.partition("_")[0] not in known:
                audit.problems.append(f"{name}: subject: {key} does not exist")
        if base := row.get("counterfactual_of"):
            moved = row["changed_fields"]
            if base not in by_id or not moved:
                audit.problems.append(f"{name}: variant: no base case or nothing changes")
            for path in moved:
                if base in by_id and dig(row, path) == dig(by_id[base], path):
                    audit.problems.append(f"{name}: variant: {path} is the same as in {base}")
    for contact in _rows(folder / "contacts.jsonl"):
        audit.items += 1
        ev = {"kind": "contact", "container": "contacts", "item_id": contact["resource_name"]}
        at = moment(contact["since"])
        shown = replay.value({**ev, "field": "emailAddresses"}, at) or []
        if [e["value"] for e in shown] != contact["emails"]:
            audit.problems.append(f"{contact['contact_id']}: replay: other addresses")
        entity = (contact["entity"] or "").removeprefix("person:")
        if entity and entity not in world.entities:
            audit.problems.append(f"{contact['contact_id']}: entity: no persona entity {entity}")
    _audit_statements(replay, audit)


def _flat(value: Any) -> list[Any]:
    if isinstance(value, dict):
        return [x for v in value.values() for x in _flat(v)]
    if isinstance(value, list):
        return [x for v in value for x in _flat(v)]
    return [] if value is None else [value]


def _audit_statements(replay: Replay, audit: GoldAudit) -> None:
    """A statement holds only while its source shows it."""
    for row in _rows(replay.root / "mvp3" / "ledger.jsonl"):
        audit.statements += 1
        for span in row["holds"]:
            at = moment(span["from"])
            if not _states(replay.shown(row["source"], at), span["field"], row["value"]):
                audit.problems.append(f"{row['source']}: holds: {row['value']} not shown at {at}")
            end = moment(span["until"]) if span["until"] else None
            if end and _states(replay.shown(row["source"], end), span["field"], row["value"]):
                audit.problems.append(
                    f"{row['source']}: holds: {row['value']} still shown at {end}"
                )


def _states(item: dict[str, Any] | None, name: str, value: str) -> bool:
    if item is None or item.get("deleted") or dig(item, "metadata.deleted"):
        return False
    shown = dig(item, name)
    if name == "due":
        return str(shown or "")[:10] == value
    if name == "merged_at":
        return (value == "merged") == (shown is not None)
    if name == "status":
        return bool((value == "completed") == (shown == "completed"))
    return bool(shown == value)
